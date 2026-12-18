"""유량 단위 환산.

모든 유량은 질량유량 kg/s를 기준으로 서로 환산한다.
  질량유량       : 그대로
  몰유량         : × 몰질량 M
  실제 체적유량  : × 운전 조건(T, P) 밀도 ρ
  표준 체적유량  : × 기준 상태(Tref, Pref) 밀도 ρref
                   - 이상기체 기준(기본): ρref = Pref·M / (R·Tref)   → 22.414 Nm³/kmol
                   - 실제기체 기준       : 같은 조성으로 상태방정식 계산
"""
R = 8.314462618          # J/mol·K
LB = 0.45359237
FT3 = 0.3048 ** 3
US_GAL = 3.785411784e-3  # m³
BBL = 0.158987294928     # m³

# 기준 상태: 키 -> (설명, T[K], P[Pa])
REFS = {
    "N": ("0 °C, 101.325 kPa", 273.15, 101325.0),
    "S15": ("15 °C, 101.325 kPa", 288.15, 101325.0),
    "S20": ("20 °C, 101.325 kPa", 293.15, 101325.0),
    "SCF": ("60 °F, 14.696 psia", (60 - 32) * 5 / 9 + 273.15, 14.696 * 6894.757293168),
}

GROUPS = [
    ("mass", "질량 유량"),
    ("mole", "몰 유량"),
    ("actual", "실제 체적유량 (운전 T·P)"),
    ("std", "표준 체적유량"),
]

H, MIN, D = 3600.0, 60.0, 86400.0

# (표시명, 종류, 1 단위 = factor [kg/s | mol/s | m³/s], 기준상태 키)
FLOW_UNITS = [
    ("kg/h", "mass", 1 / H, None),
    ("kg/s", "mass", 1.0, None),
    ("kg/min", "mass", 1 / MIN, None),
    ("t/h", "mass", 1000 / H, None),
    ("t/d", "mass", 1000 / D, None),
    ("lb/h", "mass", LB / H, None),
    ("lb/s", "mass", LB, None),

    ("kmol/h", "mole", 1000 / H, None),
    ("kmol/s", "mole", 1000.0, None),
    ("kmol/d", "mole", 1000 / D, None),
    ("mol/s", "mole", 1.0, None),
    ("lbmol/h", "mole", 1000 * LB / H, None),

    ("m³/h (실제)", "actual", 1 / H, None),
    ("m³/s (실제)", "actual", 1.0, None),
    ("m³/min (실제)", "actual", 1 / MIN, None),
    ("m³/d (실제)", "actual", 1 / D, None),
    ("L/min (실제)", "actual", 1e-3 / MIN, None),
    ("L/s (실제)", "actual", 1e-3, None),
    ("ACFM (ft³/min)", "actual", FT3 / MIN, None),
    ("ft³/h (실제)", "actual", FT3 / H, None),
    ("US gpm", "actual", US_GAL / MIN, None),
    ("bbl/d", "actual", BBL / D, None),

    ("Nm³/h (0°C)", "std", 1 / H, "N"),
    ("Nm³/min (0°C)", "std", 1 / MIN, "N"),
    ("Nm³/d (0°C)", "std", 1 / D, "N"),
    ("Sm³/h (15°C)", "std", 1 / H, "S15"),
    ("Sm³/d (15°C)", "std", 1 / D, "S15"),
    ("Sm³/h (20°C)", "std", 1 / H, "S20"),
    ("SCFM (60°F)", "std", FT3 / MIN, "SCF"),
    ("SCFH (60°F)", "std", FT3 / H, "SCF"),
    ("MMSCFD (60°F)", "std", 1e6 * FT3 / D, "SCF"),
]

_BY_LABEL = {u[0]: u for u in FLOW_UNITS}


def labels():
    return [u[0] for u in FLOW_UNITS]


class FlowContext:
    """M [kg/mol], rho [kg/m³, 운전조건], ref_density(key) -> ρref [kg/m³]"""

    def __init__(self, M, rho, ref_density=None):
        self.M = M
        self.rho = rho
        self._ref = ref_density or (lambda key: ideal_ref_density(M, key))

    def factor(self, label):
        """1 [label] 이 몇 kg/s 인지"""
        _, kind, f, ref = _BY_LABEL[label]
        if kind == "mass":
            return f
        if kind == "mole":
            return f * self.M
        if kind == "actual":
            if not self.rho:
                raise ValueError("운전 조건 밀도가 없어 실제 체적유량을 계산할 수 없습니다.")
            return f * self.rho
        return f * self._ref(ref)

    def to_kg_s(self, value, label):
        return value * self.factor(label)

    def from_kg_s(self, mdot, label):
        return mdot / self.factor(label)

    def convert(self, value, from_label, to_label):
        return self.from_kg_s(self.to_kg_s(value, from_label), to_label)


def ideal_ref_density(M, key):
    _, T, P = REFS[key]
    return P * M / (R * T)


def unit_info(label):
    return _BY_LABEL[label]
