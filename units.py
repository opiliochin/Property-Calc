"""단위 변환 모듈.

모든 계산은 SI 기준(K, Pa, kg/m3, J/kg·K ...)으로 수행하고,
표시/입력 시에만 사용자가 고른 단위로 변환한다.
몰 기준 단위(J/mol·K, kmol/m3 등)는 혼합물 몰질량 M[kg/mol]을 사용한다.
"""

P_ATM = 101325.0          # Pa, 게이지압 기준 대기압
KGF_CM2 = 98066.5         # Pa
PSI = 6894.757293168      # Pa
MMHG = 133.322387415      # Pa
KCAL = 4186.8             # J (International Table)
BTU_LB = 2326.0           # J/kg
BTU_LB_F = 4186.8         # J/kg·K
LB = 0.45359237           # kg
FT = 0.3048               # m


class Unit:
    """to_si(value, M) / from_si(value_si, M). M은 혼합물 몰질량 [kg/mol]."""

    def __init__(self, label, to_si, from_si):
        self.label = label
        self._to = to_si
        self._from = from_si

    def to_si(self, v, M=None):
        return self._to(v, M)

    def from_si(self, v, M=None):
        return self._from(v, M)


def lin(label, factor):
    """1 [label] = factor [SI]"""
    return Unit(label, lambda v, M: v * factor, lambda v, M: v / factor)


def molar(label, factor_per_mol):
    """몰 기준 단위. 1 [label] = factor_per_mol [J/mol...]. 질량기준 SI = 몰기준 / M[kg/mol]"""
    return Unit(label,
                lambda v, M: v * factor_per_mol / M,
                lambda v, M: v * M / factor_per_mol)


def molar_density(label, factor):
    """1 [label] = factor mol/m3  ->  rho_mass = n * M"""
    return Unit(label, lambda v, M: v * factor * M, lambda v, M: v / M / factor)


# ---------------------------------------------------------------- 단위 정의
UNITS = {
    "temperature": [
        Unit("°C", lambda v, M: v + 273.15, lambda v, M: v - 273.15),
        Unit("K", lambda v, M: v, lambda v, M: v),
        Unit("°F", lambda v, M: (v - 32) * 5 / 9 + 273.15, lambda v, M: (v - 273.15) * 9 / 5 + 32),
        Unit("°R", lambda v, M: v * 5 / 9, lambda v, M: v * 9 / 5),
    ],
    "pressure": [
        lin("bar(a)", 1e5),
        Unit("bar(g)", lambda v, M: v * 1e5 + P_ATM, lambda v, M: (v - P_ATM) / 1e5),
        lin("kPa(a)", 1e3),
        Unit("kPa(g)", lambda v, M: v * 1e3 + P_ATM, lambda v, M: (v - P_ATM) / 1e3),
        lin("MPa(a)", 1e6),
        Unit("MPa(g)", lambda v, M: v * 1e6 + P_ATM, lambda v, M: (v - P_ATM) / 1e6),
        lin("Pa", 1.0),
        lin("atm", P_ATM),
        lin("kgf/cm²(a)", KGF_CM2),
        Unit("kgf/cm²(g)", lambda v, M: v * KGF_CM2 + P_ATM, lambda v, M: (v - P_ATM) / KGF_CM2),
        lin("psia", PSI),
        Unit("psig", lambda v, M: v * PSI + P_ATM, lambda v, M: (v - P_ATM) / PSI),
        lin("mbar", 100.0),
        lin("mmHg(torr)", MMHG),
    ],
    "density": [
        lin("kg/m³", 1.0),
        lin("g/cm³", 1000.0),
        lin("g/L", 1.0),
        lin("lb/ft³", LB / FT**3),
        molar_density("kmol/m³", 1000.0),
        molar_density("mol/L", 1000.0),
        molar_density("mol/m³", 1.0),
    ],
    "specific_volume": [
        lin("m³/kg", 1.0),
        lin("L/kg", 1e-3),
        lin("cm³/g", 1e-3),
        lin("ft³/lb", FT**3 / LB),
        Unit("m³/kmol", lambda v, M: v / (M * 1000.0), lambda v, M: v * M * 1000.0),
        Unit("L/mol", lambda v, M: v / (M * 1000.0), lambda v, M: v * M * 1000.0),
    ],
    "specific_heat": [   # Cp, Cv, s
        lin("kJ/kg·K", 1e3),
        lin("J/kg·K", 1.0),
        lin("kcal/kg·°C", KCAL),
        lin("Btu/lb·°F", BTU_LB_F),
        molar("kJ/kmol·K", 1.0),   # kJ/kmol = J/mol
        molar("J/mol·K", 1.0),
        molar("kcal/kmol·°C", KCAL / 1000.0),
    ],
    "enthalpy": [
        lin("kJ/kg", 1e3),
        lin("J/kg", 1.0),
        lin("kcal/kg", KCAL),
        lin("Btu/lb", BTU_LB),
        molar("kJ/kmol", 1.0),
        molar("J/mol", 1.0),
        molar("kcal/kmol", KCAL / 1000.0),
    ],
    "viscosity": [
        lin("cP (mPa·s)", 1e-3),
        lin("Pa·s", 1.0),
        lin("µPa·s", 1e-6),
        lin("P (poise)", 0.1),
        lin("kg/m·h", 1 / 3600.0),
        lin("lb/ft·s", LB / FT),
        lin("lb/ft·h", LB / FT / 3600.0),
    ],
    "kinematic_viscosity": [
        lin("cSt (mm²/s)", 1e-6),
        lin("m²/s", 1.0),
        lin("St (cm²/s)", 1e-4),
        lin("m²/h", 1 / 3600.0),
        lin("ft²/s", FT**2),
    ],
    "conductivity": [
        lin("W/m·K", 1.0),
        lin("mW/m·K", 1e-3),
        lin("kcal/m·h·°C", KCAL / 3600.0),
        lin("Btu/h·ft·°F", 1.730734666),
    ],
    "speed": [
        lin("m/s", 1.0),
        lin("km/h", 1 / 3.6),
        lin("ft/s", FT),
    ],
    "molar_mass": [
        lin("g/mol (kg/kmol)", 1e-3),
        lin("kg/mol", 1.0),
    ],
    "dimensionless": [
        lin("-", 1.0),
    ],
    "inverse_temperature": [
        lin("1/K", 1.0),
        Unit("1/°F", lambda v, M: v * 9 / 5, lambda v, M: v * 5 / 9),
    ],
    "jt": [   # Joule-Thomson 계수
        lin("K/bar", 1e-5),
        lin("K/MPa", 1e-6),
        lin("K/Pa", 1.0),
        lin("°F/psi", (5 / 9) / PSI),
    ],
}


def labels(qty):
    return [u.label for u in UNITS[qty]]


def get(qty, label):
    for u in UNITS[qty]:
        if u.label == label:
            return u
    return UNITS[qty][0]


# ---------------------------------------------------------------- 프리셋
PRESETS = {
    "SI (kJ, bar)": {
        "temperature": "°C", "pressure": "bar(a)", "density": "kg/m³",
        "specific_volume": "m³/kg", "specific_heat": "kJ/kg·K", "enthalpy": "kJ/kg",
        "viscosity": "cP (mPa·s)", "kinematic_viscosity": "cSt (mm²/s)",
        "conductivity": "W/m·K", "speed": "m/s", "molar_mass": "g/mol (kg/kmol)",
        "inverse_temperature": "1/K", "jt": "K/bar",
    },
    "공학 (kcal, kgf/cm²)": {
        "temperature": "°C", "pressure": "kgf/cm²(g)", "density": "kg/m³",
        "specific_volume": "m³/kg", "specific_heat": "kcal/kg·°C", "enthalpy": "kcal/kg",
        "viscosity": "cP (mPa·s)", "kinematic_viscosity": "cSt (mm²/s)",
        "conductivity": "kcal/m·h·°C", "speed": "m/s", "molar_mass": "g/mol (kg/kmol)",
        "inverse_temperature": "1/K", "jt": "K/bar",
    },
    "몰 기준 (kmol)": {
        "temperature": "°C", "pressure": "bar(a)", "density": "kmol/m³",
        "specific_volume": "m³/kmol", "specific_heat": "kJ/kmol·K", "enthalpy": "kJ/kmol",
        "viscosity": "cP (mPa·s)", "kinematic_viscosity": "cSt (mm²/s)",
        "conductivity": "W/m·K", "speed": "m/s", "molar_mass": "g/mol (kg/kmol)",
        "inverse_temperature": "1/K", "jt": "K/bar",
    },
    "Imperial (Btu, psi)": {
        "temperature": "°F", "pressure": "psia", "density": "lb/ft³",
        "specific_volume": "ft³/lb", "specific_heat": "Btu/lb·°F", "enthalpy": "Btu/lb",
        "viscosity": "cP (mPa·s)", "kinematic_viscosity": "cSt (mm²/s)",
        "conductivity": "Btu/h·ft·°F", "speed": "ft/s", "molar_mass": "g/mol (kg/kmol)",
        "inverse_temperature": "1/°F", "jt": "°F/psi",
    },
}
