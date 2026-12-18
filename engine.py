"""혼합 유체 물성 계산 엔진 (CoolProp HEOS 기반).

compute(components, basis, T_K, P_Pa) -> Result
  components : [(CoolProp 유체명, 분율), ...]   분율 합이 1이 아니어도 자동 정규화
  basis      : "mole" | "mass"
"""
import math
import re

import CoolProp
import CoolProp.CoolProp as CP

MAX_COMPONENTS = 10

# 자주 쓰는 유체의 한글명 (검색/표시용)
KOREAN = {
    "Hydrogen": "수소", "Ammonia": "암모니아", "Nitrogen": "질소", "Oxygen": "산소",
    "Argon": "아르곤", "Helium": "헬륨", "Neon": "네온", "Air": "공기",
    "Water": "물", "CarbonDioxide": "이산화탄소", "CarbonMonoxide": "일산화탄소",
    "Methane": "메탄", "Ethane": "에탄", "Propane": "프로판", "n-Butane": "노말부탄",
    "IsoButane": "이소부탄", "Ethylene": "에틸렌", "Propylene": "프로필렌",
    "HydrogenSulfide": "황화수소", "SulfurDioxide": "이산화황", "Methanol": "메탄올",
    "Ethanol": "에탄올", "n-Pentane": "노말펜탄", "n-Hexane": "노말헥산",
    "Krypton": "크립톤", "Xenon": "제논", "Toluene": "톨루엔", "Benzene": "벤젠",
    "Acetone": "아세톤", "NitrousOxide": "아산화질소", "Deuterium": "중수소",
    "ParaHydrogen": "파라수소", "OrthoHydrogen": "오르토수소",
}

PHASE_KO = {
    CP.iphase_liquid: "액체",
    CP.iphase_gas: "기체",
    CP.iphase_supercritical: "초임계",
    CP.iphase_supercritical_gas: "초임계 (기체측)",
    CP.iphase_supercritical_liquid: "초임계 (액체측)",
    CP.iphase_twophase: "2상 (기액혼합)",
    CP.iphase_critical_point: "임계점",
    CP.iphase_unknown: "알 수 없음",
}


FORMULA_OVERRIDE = {"Ammonia": "NH3", "Water": "H2O", "HydrogenSulfide": "H2S",
                    "Methanol": "CH3OH", "Ethanol": "C2H5OH", "HeavyWater": "D2O"}


def _formula(name):
    if name in FORMULA_OVERRIDE:
        return FORMULA_OVERRIDE[name]
    try:
        f = CP.get_fluid_param_string(name, "formula")
        f = re.sub(r"_\{(\d+)\}", r"\1", f).replace("{", "").replace("}", "").replace("_", "")
        f = re.sub(r"(?<=[A-Za-z])1(?!\d)", "", f)   # H3N1 -> H3N
        return "" if f.upper() in ("N/A", "") else f
    except Exception:
        return ""


def fluid_catalog():
    """[(표시명, CoolProp명, 검색키)] 정렬된 목록"""
    out = []
    for name in CP.FluidsList():
        f = _formula(name)
        ko = KOREAN.get(name, "")
        tags = ", ".join(t for t in (f, ko) if t)
        disp = f"{name} ({tags})" if tags else name
        key = " ".join((name, f, ko, CP.get_fluid_param_string(name, "aliases"))).lower()
        out.append((disp, name, key))
    out.sort(key=lambda t: (t[1] not in KOREAN, t[0].lower()))   # 자주 쓰는 유체 먼저
    return out


# --------------------------------------------------------------- 이원 상호작용
_estimated_pairs = set()   # 이 프로세스에서 추정 규칙을 적용한 쌍


def _cas(name):
    return CP.get_fluid_param_string(name, "CAS")


def _has_pair(ca, cb):
    """CoolProp은 쌍을 한 방향(CAS 순서)으로만 저장하므로 호출 측에서 양방향 확인"""
    try:
        CP.get_mixture_binary_pair_data(ca, cb, "betaT")
        return True
    except Exception:
        return False


def _ensure_binary_pairs(names):
    """CoolProp에 상호작용 계수가 없는 쌍은 Lorentz-Berthelot(모든 계수=1)로 추정 적용.
    추정이 적용된 쌍의 목록을 반환."""
    estimated = []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = names[i], names[j]
            key = frozenset((a, b))
            if key in _estimated_pairs:
                estimated.append((a, b))
                continue
            ca, cb = _cas(a), _cas(b)
            if not (_has_pair(ca, cb) or _has_pair(cb, ca)):
                CP.apply_simple_mixing_rule(ca, cb, "Lorentz-Berthelot")
                _estimated_pairs.add(key)
                estimated.append((a, b))
    return estimated


def _linear_rule(a, b):
    """CoolProp 'linear' 혼합칙의 (gammaT, gammaV). betaT=betaV=1."""
    Ta, Tb = CP.PropsSI("Tcrit", a), CP.PropsSI("Tcrit", b)
    ra, rb = CP.PropsSI("rhomolar_critical", a), CP.PropsSI("rhomolar_critical", b)
    gT = (Ta + Tb) / (2 * math.sqrt(Ta * Tb))
    gV = 4 * (1 / ra + 1 / rb) / (ra ** (-1 / 3) + rb ** (-1 / 3)) ** 3
    return gT, gV


def bip_sensitivity(names, x, T, P, rho, est):
    """추정 계수(Lorentz-Berthelot) 대신 linear 혼합칙을 쓸 때의 밀도 상대편차 [%].
    두 추정 규칙의 차이로 계수 불확도를 가늠한다. 계산 실패 시 None.
    (해당 AbstractState에만 계수를 바꾸므로 전역 설정은 그대로)"""
    try:
        B = CP.AbstractState("HEOS", "&".join(names))
        B.set_mole_fractions(x)
        for a, b in est:
            i, j = names.index(a), names.index(b)
            gT, gV = _linear_rule(a, b)
            B.set_binary_interaction_double(i, j, "gammaT", gT)
            B.set_binary_interaction_double(i, j, "gammaV", gV)
        B.update(CP.PT_INPUTS, P, T)
        return abs(B.rhomass() - rho) / rho * 100
    except Exception:
        return None



# --------------------------------------------------------------- 기체 혼합물 수송물성
P_DILUTE = 1.0   # Pa, 희박기체 기준 압력


def _phi(mi, mj, Mi, Mj):
    return (1 + (mi / mj) ** 0.5 * (Mj / Mi) ** 0.25) ** 2 / (8 * (1 + Mi / Mj)) ** 0.5


def _gas_mixture_transport(names, x, T, P, AS):
    """희박기체: Wilke(점도) / Wassiljewa-Mason-Saxena(열전도도)
    + 고압 보정: CoolProp 혼합물 모델의 (T,P) 값과 희박 값의 차이(잔류항)를 더함.
    CoolProp 기본 혼합 점도 모델은 H2 혼합물에서 실측보다 20~30 % 낮게 나와 이 방식을 사용."""
    mu = [CP.PropsSI("V", "T", T, "P", P_DILUTE, n) for n in names]
    la = [CP.PropsSI("L", "T", T, "P", P_DILUTE, n) for n in names]
    M = [CP.PropsSI("M", n) for n in names]
    N = len(names)
    den = [sum(x[j] * _phi(mu[i], mu[j], M[i], M[j]) for j in range(N)) for i in range(N)]
    mu0 = sum(x[i] * mu[i] / den[i] for i in range(N))
    la0 = sum(x[i] * la[i] / den[i] for i in range(N))
    mu_res = la_res = 0.0
    try:
        D = CP.AbstractState("HEOS", "&".join(names))
        D.set_mole_fractions(x)
        D.update(CP.PT_INPUTS, P_DILUTE, T)
        mu_res = AS.viscosity() - D.viscosity()
        la_res = AS.conductivity() - D.conductivity()
    except Exception:
        pass
    return mu0 + mu_res, la0 + la_res

# --------------------------------------------------------------- 결과 정의
# (키, 한글명, 단위종류)
PROPERTIES = [
    ("phase", "상 (Phase)", None),
    ("quality", "건도 (기상 몰분율)", "dimensionless"),
    ("M", "몰질량 M", "molar_mass"),
    ("rho", "밀도 ρ", "density"),
    ("v", "비체적 v", "specific_volume"),
    ("Z", "압축계수 Z", "dimensionless"),
    ("cp", "정압비열 Cp", "specific_heat"),
    ("cv", "정적비열 Cv", "specific_heat"),
    ("k", "비열비 k = Cp/Cv", "dimensionless"),
    ("cp0", "이상기체 정압비열 Cp⁰", "specific_heat"),
    ("h", "엔탈피 h", "enthalpy"),
    ("s", "엔트로피 s", "specific_heat"),
    ("u", "내부에너지 u", "enthalpy"),
    ("w", "음속 a", "speed"),
    ("mu", "점도 μ", "viscosity"),
    ("nu", "동점도 ν", "kinematic_viscosity"),
    ("lam", "열전도도 λ", "conductivity"),
    ("Pr", "프란틀 수 Pr", "dimensionless"),
    ("beta", "체적팽창계수 β", "inverse_temperature"),
    ("jt", "줄-톰슨 계수 μJT", "jt"),
    ("Tc", "임계온도 Tc (의사)", "temperature"),
    ("Pc", "임계압력 Pc (의사)", "pressure"),
]


class Result:
    def __init__(self):
        self.values = {}          # 키 -> SI 값 (또는 phase 문자열)
        self.mole_fractions = []  # [(name, x)]
        self.mass_fractions = []  # [(name, w)]
        self.warnings = []
        self.infos = []           # 계산 방법 등 참고 사항 (주의가 아닌 설명)
        self.bip_dev = None       # 상호작용 계수 추정에 따른 밀도 편차 [%]
        self.errors = {}          # 키 -> 실패 사유
        self.M = None             # kg/mol
        self.phase_info = None    # phase_analysis() 결과


def _clean(components):
    comps = [(n, float(x)) for n, x in components if n and x not in (None, "")]
    comps = [(n, x) for n, x in comps if x > 0]
    if not comps:
        raise ValueError("성분을 하나 이상 입력하세요 (분율 > 0).")
    # 같은 성분 중복 입력 시 합산
    merged = {}
    for n, x in comps:
        merged[n] = merged.get(n, 0.0) + x
    return list(merged.items())


def compute(components, basis, T, P, phase=True):
    """T [K], P [Pa]. phase=True 이면 기액 상 판정(기포점/이슬점 탐색)도 수행"""
    res = Result()
    comps = _clean(components)
    if len(comps) < sum(1 for n, x in components if n and x not in (None, "") and float(x) > 0):
        res.warnings.append("같은 성분이 여러 번 입력되어 분율을 합산했습니다.")

    if len(comps) > MAX_COMPONENTS:
        raise ValueError(f"성분은 최대 {MAX_COMPONENTS}개까지 입력할 수 있습니다 (현재 {len(comps)}개).")
    names = [n for n, _ in comps]
    raw = [x for _, x in comps]
    total = sum(raw)
    if abs(total - 1.0) > 1e-9 and abs(total - 100.0) > 1e-7:
        res.warnings.append(f"분율 합계 {total:g} → 1로 정규화하여 계산했습니다.")
    frac = [x / total for x in raw]

    Mi = [CP.PropsSI("M", n) for n in names]        # kg/mol
    if basis == "mass":
        mol = [w / m for w, m in zip(frac, Mi)]
        s = sum(mol)
        x = [m / s for m in mol]
        w = frac
    else:
        x = frac
        mw = [xi * m for xi, m in zip(x, Mi)]
        s = sum(mw)
        w = [m / s for m in mw]
    res.mole_fractions = list(zip(names, x))
    res.mass_fractions = list(zip(names, w))

    if T <= 0:
        raise ValueError("절대온도는 0 K보다 커야 합니다.")
    if P <= 0:
        raise ValueError("절대압력은 0보다 커야 합니다 (게이지압 입력 시 대기압 이하 확인).")

    est = _ensure_binary_pairs(names) if len(names) > 1 else []

    AS = CP.AbstractState("HEOS", "&".join(names))
    if len(names) > 1:
        AS.set_mole_fractions(x)
    M = AS.molar_mass()
    res.M = M
    res.values["M"] = M

    try:
        AS.update(CP.PT_INPUTS, P, T)
    except Exception as e:
        msg = str(e)
        res.errors["_flash"] = msg
        hint = ""
        if len(names) > 1:
            hint = (" 혼합물의 2상(기액공존) 영역이거나 계산이 수렴하지 않는 조건일 수 있습니다. "
                    "온도를 높이거나 압력을 낮춰 확인해 보세요.")
        raise RuntimeError(f"상태 계산 실패: {msg}{hint}") from e

    def get(key, fn):
        try:
            v = fn()
            if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
                raise ValueError("유효하지 않은 값")
            res.values[key] = v
        except Exception as e:
            res.errors[key] = str(e).splitlines()[0][:200]

    ph = AS.phase()
    res.values["phase"] = PHASE_KO.get(ph, str(ph))
    twophase = ph == CP.iphase_twophase
    if twophase:
        get("quality", AS.Q)
        res.warnings.append("2상(기액공존) 영역입니다. 밀도·엔탈피 등은 기액 평균값이며, "
                            "Cp·Cv·음속·수송물성 등은 2상에서 정의되지 않아 표시하지 않습니다.")

    get("rho", AS.rhomass)
    get("v", lambda: 1.0 / AS.rhomass())
    get("Z", AS.compressibility_factor)
    get("cp", AS.cpmass)
    get("cv", AS.cvmass)
    get("k", lambda: AS.cpmass() / AS.cvmass())
    get("cp0", AS.cp0mass)
    get("h", AS.hmass)
    get("s", AS.smass)
    get("u", AS.umass)
    get("w", AS.speed_sound)

    gas_like = ph in (CP.iphase_gas, CP.iphase_supercritical_gas, CP.iphase_supercritical)
    if len(names) > 1 and gas_like:
        try:
            mu_v, la_v = _gas_mixture_transport(names, x, T, P, AS)
            mu_f, la_f = (lambda: mu_v), (lambda: la_v)
            res.infos.append("수송물성 계산 방법: Wilke(점도)·Mason-Saxena(열전도도) 기체 혼합칙 + CoolProp 고밀도 보정. "
                             "일반적인 기체 혼합물에서 대략 ±5 % 이내.")
        except Exception:
            mu_f, la_f = AS.viscosity, AS.conductivity
    else:
        mu_f, la_f = AS.viscosity, AS.conductivity
        if len(names) > 1 and not twophase:
            res.warnings.append("액체 혼합물 수송물성은 CoolProp 추정 모델 값으로, 오차가 클 수 있습니다.")
    get("mu", mu_f)
    get("nu", lambda: mu_f() / AS.rhomass())
    get("lam", la_f)
    get("Pr", lambda: AS.cpmass() * mu_f() / la_f())
    get("beta", AS.isobaric_expansion_coefficient)
    get("jt", lambda: AS.first_partial_deriv(CP.iT, CP.iP, CP.iHmass))
    get("Tc", AS.T_critical)
    get("Pc", AS.p_critical)

    if twophase:
        for key in ("cp", "cv", "k", "w", "mu", "nu", "lam", "Pr", "beta", "jt"):
            res.values.pop(key, None)
            res.errors[key] = "2상 영역에서 정의되지 않음"

    if est and "rho" in res.values:
        _bip_message(res, est, names, x, T, P, twophase, gas_like)

    res.phase_info = None
    if phase:
        try:
            res.phase_info = phase_analysis(names, x, T, P)
        except Exception as e:
            res.errors["phase_info"] = str(e).splitlines()[0][:200]

    for key in ("mu", "lam"):
        if key in res.errors and len(names) > 1 and "2상" not in res.errors[key]:
            res.warnings.append("일부 수송물성(점도/열전도도)은 이 혼합물 조합에서 CoolProp 모델이 지원되지 않습니다.")
            break
    return res


BIP_DEV_WARN = 1.0   # % : 이 이상이면 주의로 표시


def _bip_message(res, est, names, x, T, P, twophase, gas_like):
    """추정 계수 사용 안내. 현재 조건의 밀도 편차를 계산해 영향이 작으면 참고, 크면 주의로 표시."""
    pairs = ", ".join(f"{_formula(a) or a}–{_formula(b) or b}" for a, b in est)
    dev = bip_sensitivity(names, x, T, P, res.values["rho"], est)
    res.bip_dev = dev
    dev_txt = "계산 불가 (상 경계 부근)" if dev is None else f"약 ±{dev:.2g} %"
    base = (f"상호작용 계수 문헌값이 없어 추정 혼합칙(Lorentz-Berthelot)을 쓴 성분쌍: {pairs}. "
            f"혼합칙에 따른 밀도 차이 {dev_txt}")
    Z = res.values.get("Z", 1.0)
    serious = twophase or not gas_like or dev is None or dev >= BIP_DEV_WARN or Z < 0.9
    if serious:
        where = "2상" if twophase else ("액체" if not gas_like else "고압/비이상 기체")
        res.warnings.append(f"[주의] {base}. {where} 영역이라 밀도 외에 이슬점·기포점, 액상 조성은 "
                            "이보다 오차가 클 수 있습니다.")
    else:
        res.infos.append(f"{base} → 기체 영역이라 영향이 작습니다 (이슬점·기포점은 더 민감).")


def density(mole_fractions, T, P):
    """주어진 몰조성 [(name, x)]의 T[K], P[Pa]에서 질량밀도 [kg/m³]와 상 코드를 반환.
    유량의 '실제기체 기준' 표준 체적 환산에 사용."""
    names = [n for n, _ in mole_fractions]
    x = [v for _, v in mole_fractions]
    if len(names) > 1:
        _ensure_binary_pairs(names)
    AS = CP.AbstractState("HEOS", "&".join(names))
    if len(names) > 1:
        AS.set_mole_fractions(x)
    AS.update(CP.PT_INPUTS, P, T)
    return AS.rhomass(), AS.phase()


# =============================================================== 상(Phase) 판정
# 판정 코드: "L" 액체, "V" 기체(증기), "TP" 2상, "SC" 초임계
VERDICT_KO = {"L": "액체 (Liquid)", "V": "기체 (Vapor)", "TP": "2상 (Liquid + Vapor)", "SC": "초임계 (Supercritical)"}


def _cls(ph):
    if ph == CP.iphase_twophase:
        return "TP"
    if ph in (CP.iphase_liquid, CP.iphase_supercritical_liquid):
        return "L"
    if ph in (CP.iphase_supercritical, CP.iphase_critical_point):
        return "SC"
    return "V"


def _classifier(names, x):
    AS = CP.AbstractState("HEOS", "&".join(names))
    if len(names) > 1:
        AS.set_mole_fractions(x)

    def f(T, P):
        try:
            AS.update(CP.PT_INPUTS, P, T)
            return _cls(AS.phase())
        except Exception:
            return None
    return f, AS


def _walk(f, x0, sign, mode, lo, hi, c0, target, max_iter=400):
    """x0에서 sign 방향으로 이동하며 분류가 c0 -> target 으로 바뀌는 경계를 찾는다.
    mode "T": 가산 스텝(1 K에서 시작, 최대 4 K) / "P": 곱셈 스텝(×1.02에서 시작, 최대 ×1.25).
    c0에서 target이 아닌 다른 분류로 바로 넘어가면(좁은 2상 구간을 건너뜀) 그 구간을 촘촘히 재탐색.
    반환 경계값 또는 None"""
    def nxt(a, st):
        return a + sign * st if mode == "T" else a * (1 + st) ** sign

    a = x0
    step, smax = (1.0, 4.0) if mode == "T" else (0.02, 0.25)
    b = None
    for _ in range(max_iter):
        b = nxt(a, step)
        if b < lo or b > hi:
            return None
        cb = f(b)
        if cb is None:
            return None
        if cb == target:
            break
        if cb != c0:
            # 건너뛴 구간을 1/20 간격으로 재탐색
            found = False
            for k in range(1, 20):
                m = a + (b - a) * k / 20 if mode == "T" else a * (b / a) ** (k / 20)
                cm = f(m)
                if cm == target:
                    b, found = m, True
                    break
                if cm != c0:
                    break
                a = m
            if not found:
                return None
            break
        a = b
        step = min(step * 2, smax)
    else:
        return None
    for _ in range(60):            # 이분법: a는 c0, b는 target
        m = 0.5 * (a + b) if mode == "T" else math.sqrt(a * b)
        cm = f(m)
        if cm == c0:
            a = m
        elif cm == target:
            b = m
        else:
            break
        if (mode == "T" and abs(b - a) < 0.005) or (mode == "P" and abs(b / a - 1) < 1e-5):
            break
    return 0.5 * (a + b) if mode == "T" else math.sqrt(a * b)


def _boundary(f, AS, x0, other, sign, mode, lo, hi, c0, target, q):
    """경계(기포점 q=0 / 이슬점 q=1) 탐색. mode "T"면 압력 other 고정, "P"면 온도 other 고정.
    CoolProp 포화 계산값을 먼저 시도해
    경계 양쪽 PT 판정으로 검증되면 채택, 아니면 _walk로 직접 탐색."""
    try:
        if mode == "T":
            AS.update(CP.PQ_INPUTS, other, q)
            cand = AS.T()
            d = 0.05
            ok = f(cand - sign * d) == c0 and f(cand + sign * d) == target
        else:
            AS.update(CP.QT_INPUTS, q, other)
            cand = AS.p()
            ok = f(cand * (1 - 1e-3) ** sign) == c0 and f(cand * (1 + 1e-3) ** sign) == target
        if ok and (cand - x0) * sign > 0:
            return cand
    except Exception:
        pass
    return _walk(f, x0, sign, mode, lo, hi, c0, target)


def phase_analysis(names, x, T, P):
    """기액 상 판정. 반환 dict (SI 단위):
      verdict        : "L" | "V" | "TP" | "SC"
      T_bubble, T_dew: 현재 압력에서의 기포점/이슬점 온도 [K] (찾은 경우)
      P_bubble, P_dew: 현재 온도에서의 기포점/이슬점 압력 [Pa]
      subcool, superheat : 과냉도/과열도 [K]
      vapor_frac_mol, vapor_frac_mass, rho_liq, rho_vap, x_liq, y_vap (2상일 때)
      notes          : 설명 문자열 목록
    """
    out = {"notes": []}
    pure = len(names) == 1
    f, AS = _classifier(names, x)
    c0 = f(T, P)
    if c0 is None:
        raise RuntimeError("상태 계산 실패")
    try:
        Tc, Pc = AS.T_critical(), AS.p_critical()
    except Exception:
        Tc = Pc = None

    if pure:
        if Tc and Pc and T >= Tc and P >= Pc:
            c0 = "SC"
        elif c0 == "SC":
            c0 = "V" if (Pc and P < Pc) else "L"
        if Pc and P < Pc:
            try:
                AS.update(CP.PQ_INPUTS, P, 0)
                out["T_bubble"] = out["T_dew"] = AS.T()
            except Exception:
                pass
        if Tc and T < Tc:
            try:
                AS.update(CP.QT_INPUTS, 0, T)
                out["P_bubble"] = out["P_dew"] = AS.p()
            except Exception:
                pass
        if c0 == "L" and Tc and T < Tc and Pc and P >= Pc:
            out["notes"].append("임계압력 이상의 압축액체 영역입니다 (가열해도 비등 없음).")
    else:
        Tlo = max(AS.Tmin() if AS.Tmin() > 0 else 1.0, 1.0)
        Thi = min(max(AS.Tmax(), T * 1.5), 3000.0)
        Plo, Phi = 100.0, max(AS.pmax(), P * 2, 1e8)
        fT = lambda t: f(t, P)
        fP = lambda p: f(T, p)
        AS2 = CP.AbstractState("HEOS", "&".join(names))
        AS2.set_mole_fractions(x)

        def bT(sign, c, tgt, q):
            return _boundary(fT, AS2, T, P, sign, "T", Tlo, Thi, c, tgt, q)

        def bP(sign, c, tgt, q):
            return _boundary(fP, AS2, P, T, sign, "P", Plo, Phi, c, tgt, q)

        found = {}
        if c0 == "TP":
            found["T_dew"] = bT(+1, "TP", "V", 1)
            found["T_bubble"] = bT(-1, "TP", "L", 0)
            found["P_dew"] = bP(-1, "TP", "V", 1)
            found["P_bubble"] = bP(+1, "TP", "L", 0)
        elif c0 in ("V", "SC"):
            found["T_dew"] = bT(-1, c0, "TP", 1)
            found["P_dew"] = bP(+1, c0, "TP", 1)
        elif c0 == "L":
            found["T_bubble"] = bT(+1, "L", "TP", 0)
            found["P_bubble"] = bP(-1, "L", "TP", 0)
        out.update({k: v for k, v in found.items() if v is not None})
        if c0 == "TP" and "T_bubble" not in out:
            out["notes"].append("기포점 온도를 찾지 못했습니다. H2·N2처럼 액체에 거의 녹지 않는 성분이 있으면 기포점이 "
                                "매우 낮거나 없을 수 있고, 성분의 최저 적용온도(응고점 등)보다 낮을 수도 있습니다.")
        if c0 == "SC" and "T_dew" in out:
            out["notes"].append("냉각하면 2상 영역에 들어갑니다 (표시된 이슬점 온도).")
        if c0 in ("V", "SC") and "T_dew" not in out:
            out["notes"].append("현재 압력에서 냉각해도 응축(2상)이 일어나지 않습니다 "
                                "(임계 응축압력 이상이거나 계산 범위 밖).")
        if c0 == "L" and "T_bubble" not in out:
            out["notes"].append("현재 압력에서 가열해도 비등(2상)이 일어나지 않습니다 "
                                "(임계압력 이상의 밀집유체이거나 계산 범위 밖).")

    out["verdict"] = c0
    if c0 == "V" and "T_dew" in out and out["T_dew"] < T:
        out["superheat"] = T - out["T_dew"]
    if c0 == "L" and "T_bubble" in out and out["T_bubble"] > T:
        out["subcool"] = out["T_bubble"] - T
    if Tc and Pc:
        out["Tc"], out["Pc"] = Tc, Pc

    if c0 == "TP":
        AS.update(CP.PT_INPUTS, P, T)
        try:
            q = AS.Q()
            out["vapor_frac_mol"] = q
            out["rho_liq"] = AS.saturated_liquid_keyed_output(CP.iDmass)
            out["rho_vap"] = AS.saturated_vapor_keyed_output(CP.iDmass)
            if pure:
                out["x_liq"] = out["y_vap"] = [1.0]
                M = AS.molar_mass()
                out["vapor_frac_mass"] = q
            else:
                xl = list(AS.mole_fractions_liquid())
                yv = list(AS.mole_fractions_vapor())
                Mi = [CP.PropsSI("M", n) for n in names]
                ML = sum(a * m for a, m in zip(xl, Mi))
                MV = sum(a * m for a, m in zip(yv, Mi))
                out["x_liq"], out["y_vap"] = xl, yv
                out["vapor_frac_mass"] = q * MV / (q * MV + (1 - q) * ML)
        except Exception as e:
            out["notes"].append(f"2상 세부값 계산 실패: {str(e).splitlines()[0][:100]}")
    return out


def coolprop_version():
    return CoolProp.__version__
