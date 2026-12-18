"""결과 표시용 공용 로직 (데스크톱 GUI · 웹 앱이 함께 사용).

계산 결과(engine.Result)를 사람이 읽는 문자열 표로 바꾼다:
숫자 서식, 물성 표, 상 판정 표/요약, 유량 환산·배관 유속 표.
"""
import engine
import flow as F
import pipe
import units as U

PHASE_COLOR = {"V": "#1565c0", "L": "#2e7d32", "TP": "#e65100", "SC": "#6a1b9a"}
STD_BASIS = {"ideal": "이상기체 (22.414 Nm³/kmol)", "real": "실제기체 (상태방정식)"}
METHOD_NOTE = ("판정 방법: 현재 T·P에서 상 안정성(flash) 계산 → 온도/압력을 바꿔가며 2상 경계를 탐색. "
               "순수 유체는 포화곡선을 직접 사용합니다.")
HS_NOTE = ("엔탈피/엔트로피 기준상태는 CoolProp 기본값(유체별 IIR/NBP 등)이므로 "
           "절대값보다 차이(Δh, Δs)로 사용하세요.")


class Formatter:
    """유효숫자와 사용자 단위 설정(units: 물리량 -> 단위 표시명)을 담는 서식기"""

    def __init__(self, units, digits=6):
        self.units = units
        self.digits = max(3, min(10, int(digits)))

    def num(self, v):
        d = self.digits
        if v == 0:
            return "0"
        a = abs(v)
        if 1e-4 <= a < 10 ** d:
            return f"{v:.{d}g}"
        return f"{v:.{d - 1}e}"

    def t(self, K):
        u = self.units.get("temperature", "°C")
        return f"{self.num(U.get('temperature', u).from_si(K))} {u}"

    def p(self, Pa):
        u = self.units.get("pressure", "bar(a)")
        return f"{self.num(U.get('pressure', u).from_si(Pa))} {u}"

    def dT(self, K):
        u = self.units.get("temperature", "°C")
        return f"{self.num(K * 1.8)} °F" if u in ("°F", "°R") else f"{self.num(K)} K"


# ------------------------------------------------------------------ 물성 표
def property_value(res, key, qty, unit_label, fm):
    """물성 하나의 표시 문자열 (값 없으면 "")"""
    if key in res.values:
        v = res.values[key]
        if key == "phase" and res.phase_info:
            return engine.VERDICT_KO[res.phase_info["verdict"]]
        if qty is None:
            return str(v)
        return fm.num(U.get(qty, unit_label).from_si(v, res.M))
    if key in res.errors:
        return "— " + ("2상 영역에서 정의되지 않음" if "2상" in res.errors[key] else "계산 불가")
    return ""


def property_rows(res, fm):
    """[(물성명, 값, 단위)] — 단위는 fm.units 설정을 따름"""
    rows = []
    for key, name, qty in engine.PROPERTIES:
        unit = fm.units.get(qty, U.labels(qty)[0]) if qty else ""
        val = property_value(res, key, qty, unit, fm)
        if val:
            rows.append((name, val, unit if qty != "dimensionless" else "-"))
    return rows


def error_messages(res):
    names = {k: n for k, n, _ in engine.PROPERTIES}
    return [f"{names.get(k, k)}: 계산 불가 ({v})" for k, v in res.errors.items()
            if k not in ("Tc", "Pc") and "2상" not in v]


# ------------------------------------------------------------------ 상 판정
def phase_rows(res, fm):
    """[(항목, 값)] 상 판정 표"""
    pi = res.phase_info if res else None
    if not pi:
        return []
    pure = len(res.mole_fractions) == 1
    v = pi["verdict"]
    rows = [("판정", engine.VERDICT_KO[v]),
            ("현재 조건", f"{fm.t(res.T)},  {fm.p(res.P)}")]
    dash = "— (해당 없음/찾지 못함)"
    if pure:
        rows.append(("포화온도 (현재 압력)", fm.t(pi["T_dew"]) if "T_dew" in pi else "— (임계압력 이상)"))
        rows.append(("포화압력 (현재 온도)", fm.p(pi["P_dew"]) if "P_dew" in pi else "— (임계온도 이상)"))
    else:
        rows.append(("기포점 온도 (현재 압력, 첫 기포)", fm.t(pi["T_bubble"]) if "T_bubble" in pi else dash))
        rows.append(("이슬점 온도 (현재 압력, 첫 액적)", fm.t(pi["T_dew"]) if "T_dew" in pi else dash))
        rows.append(("기포점 압력 (현재 온도)", fm.p(pi["P_bubble"]) if "P_bubble" in pi else dash))
        rows.append(("이슬점 압력 (현재 온도)", fm.p(pi["P_dew"]) if "P_dew" in pi else dash))
    if "subcool" in pi:
        rows.append(("과냉도 (기포점까지 여유)", fm.dT(pi["subcool"])))
    if "superheat" in pi:
        rows.append(("과열도 (이슬점까지 여유)", fm.dT(pi["superheat"])))
    if v == "TP":
        du = fm.units.get("density", "kg/m³")

        def dens(r):
            return f"{fm.num(U.get('density', du).from_si(r, res.M))} {du}"
        if "vapor_frac_mol" in pi:
            rows.append(("기상 분율 (몰 기준)", f"{fm.num(pi['vapor_frac_mol'] * 100)} %"))
        if "vapor_frac_mass" in pi:
            rows.append(("기상 분율 (질량 기준)", f"{fm.num(pi['vapor_frac_mass'] * 100)} %"))
        if "rho_liq" in pi:
            rows.append(("액상 밀도", dens(pi["rho_liq"])))
            rows.append(("기상 밀도", dens(pi["rho_vap"])))
    if "Tc" in pi:
        rows.append(("임계온도 Tc" + ("" if pure else " (혼합물)"), fm.t(pi["Tc"])))
        rows.append(("임계압력 Pc" + ("" if pure else " (혼합물)"), fm.p(pi["Pc"])))
    return rows


def phase_summary(res, fm):
    """색 띠에 표시할 한 줄 요약 (없으면 None)"""
    pi = res.phase_info if res else None
    if not pi:
        return None
    v = pi["verdict"]
    pure = len(res.mole_fractions) == 1
    txt = "상 판정: " + engine.VERDICT_KO[v]
    if "superheat" in pi:
        txt += f"   ·   과열도 {fm.dT(pi['superheat'])} ({'포화' if pure else '이슬점'} {fm.t(pi['T_dew'])})"
    elif "subcool" in pi:
        txt += f"   ·   과냉도 {fm.dT(pi['subcool'])} ({'포화' if pure else '기포점'} {fm.t(pi['T_bubble'])})"
    elif v == "TP" and "vapor_frac_mol" in pi:
        txt += f"   ·   기상 분율 {fm.num(pi['vapor_frac_mol'] * 100)} mol%"
        if "vapor_frac_mass" in pi:
            txt += f" / {fm.num(pi['vapor_frac_mass'] * 100)} wt%"
    return txt


def vle_rows(res):
    """2상일 때 [(성분, 전체%, 액상%, 기상%)]"""
    pi = res.phase_info if res else None
    if not pi or pi["verdict"] != "TP" or "x_liq" not in pi:
        return []
    return [(n, f"{z * 100:.4f}", f"{xl * 100:.4f}", f"{yv * 100:.4f}")
            for (n, z), xl, yv in zip(res.mole_fractions, pi["x_liq"], pi["y_vap"])]


def phase_notes(res):
    pi = res.phase_info if res else None
    return (list(pi.get("notes", [])) if pi else []) + [METHOD_NOTE]


# ------------------------------------------------------------------ 유량 · 배관
class RefDensity:
    """표준상태 밀도 계산기. 실제기체 기준이면 상태방정식(결과 캐시), 실패/비기체면 이상기체로 대체"""

    def __init__(self, res, std_key):
        self.res, self.std_key = res, std_key
        self.cache = {}   # key -> (rho, 사유 또는 None)

    def __call__(self, key):
        res = self.res
        if self.std_key == "ideal":
            return F.ideal_ref_density(res.M, key)
        if key not in self.cache:
            _, T, P = F.REFS[key]
            try:
                rho, ph = engine.density(res.mole_fractions, T, P)
                gas = ph in (engine.CP.iphase_gas, engine.CP.iphase_supercritical_gas,
                             engine.CP.iphase_supercritical)
                self.cache[key] = (rho, None if gas else "기준상태에서 기체가 아님")
            except Exception:
                self.cache[key] = (F.ideal_ref_density(res.M, key), "계산 실패 → 이상기체 값 사용")
        return self.cache[key][0]

    def notes(self):
        if self.std_key != "real":
            return []
        return [f"표준상태 {F.REFS[k][0]}: {why}" for k, (_, why) in self.cache.items() if why]


def pipe_group(res, mdot, pipe_id_text, pipe_unit, fm):
    """(그룹명, [(항목, 값)]) 또는 None"""
    txt = (pipe_id_text or "").strip()
    if not txt:
        return None
    twophase = bool(res.phase_info and res.phase_info.get("verdict") == "TP")
    try:
        D = pipe.to_m(float(txt), pipe_unit)
        r = pipe.velocity(mdot, res.values.get("rho"), D,
                          None if twophase else res.values.get("mu"),
                          None if twophase else res.values.get("w"))
    except Exception as e:
        return ("배관 유속", [("계산 불가", str(e))])
    f = fm.num
    items = [
        ("내경 D", f"{f(D * 1000)} mm  ({f(D / 0.0254)} in)"),
        ("단면적 A", f"{f(r['A'])} m²"),
        ("실제 체적유량 Q", f"{f(r['Q'] * 3600)} m³/h"),
        ("유속 v", f"{f(r['v'])} m/s  ({f(r['v'] / 0.3048)} ft/s)"),
        ("질량유속 G", f"{f(r['G'])} kg/m²·s"),
        ("운동량 ρv²", f"{f(r['rho_v2'])} Pa (kg/m·s²)"),
    ]
    if "Re" in r:
        items.append(("레이놀즈 수 Re", f"{f(r['Re'])}  → {r['regime']}"))
    if "Mach" in r and res.phase_info and res.phase_info.get("verdict") in ("V", "SC"):
        items.append(("마하 수 v/a", f(r["Mach"])))
    title = f"배관 유속 (내경 {txt} {pipe_unit})"
    if twophase:
        title += " — 2상 균질류 가정(평균 밀도), Re 미산정"
    return (title, items)


def flow_groups(res, flow_text, flow_unit, ref, fm, pipe_id_text="", pipe_unit="mm"):
    """유량 환산·배관 유속 표.
    반환 (groups, 안내문): groups = [(그룹명, [(단위/항목, 값)])] 또는 None (그때 안내문)"""
    if res is None:
        return None, "계산 후 표시됩니다."
    txt = (flow_text or "").strip()
    if not txt:
        return None, "유량을 입력하면 모든 유량 단위로 환산됩니다."
    try:
        v = float(txt)
    except ValueError:
        return None, f"유량 '{txt}'이(가) 숫자가 아닙니다."
    ctx = F.FlowContext(res.M, res.values.get("rho"), ref)
    try:
        mdot = ctx.to_kg_s(v, flow_unit)
    except Exception as e:
        return None, f"환산 불가: {e}"
    groups = []
    for kind, gname in F.GROUPS:
        if kind == "std":
            gname += " — " + ("이상기체 기준" if ref.std_key == "ideal" else "실제기체 기준")
        items = []
        for label in F.labels():
            if F.unit_info(label)[1] != kind:
                continue
            try:
                items.append((label, fm.num(ctx.from_kg_s(mdot, label))))
            except Exception:
                items.append((label, "— 계산 불가"))
        groups.append((gname, items))
    pg = pipe_group(res, mdot, pipe_id_text, pipe_unit, fm)
    if pg:
        groups.insert(0, pg)
    return groups, None


def flow_info(res, flow_text, flow_unit, groups, ref, fm):
    """유량 표 위에 보여줄 요약 줄과 주의 목록"""
    info = (f"입력: {flow_text} {flow_unit}   |   운전 밀도 ρ = "
            f"{fm.num(res.values['rho']) if 'rho' in res.values else '-'} kg/m³,  "
            f"M = {res.M * 1000:.4f} g/mol")
    if groups and groups[0][0].startswith("배관 유속"):
        v = dict(groups[0][1]).get("유속 v")
        if v:
            info += f"   |   유속 {v}"
    notes = []
    if res.phase_info and res.phase_info.get("verdict") == "TP":
        notes.append("2상 영역: 실제 체적유량은 기액 평균 밀도 기준입니다.")
    notes += ref.notes()
    return info, notes


# ------------------------------------------------------------------ 내보내기
def export_rows(res, fm, cond_T, cond_P, flow_text="", flow_unit="", groups=None):
    """CSV/클립보드용 [[물성, 값, 단위]]"""
    rows = [["조건", cond_T, ""], ["", cond_P, ""],
            ["조성 (몰%)", ", ".join(f"{n} {x * 100:.4g}" for n, x in res.mole_fractions), ""],
            ["조성 (질량%)", ", ".join(f"{n} {w * 100:.4g}" for n, w in res.mass_fractions), ""]]
    rows += [list(r) for r in property_rows(res, fm)]
    rows += [["상 판정 · " + k, v, ""] for k, v in phase_rows(res, fm)]
    if groups:
        rows.append(["유량 입력", flow_text, flow_unit])
        for gname, items in groups:
            for label, val in items:
                rows.append([gname, val, label])
    return rows
