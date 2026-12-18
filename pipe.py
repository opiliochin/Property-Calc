"""배관 유속 계산 (내경 기준, 단상 또는 2상 균질류 가정)."""
import math

# 1 [단위] = factor [m]
DIAMETER_UNITS = {"mm": 1e-3, "cm": 1e-2, "m": 1.0, "inch": 0.0254}


def diameter_labels():
    return list(DIAMETER_UNITS)


def to_m(value, unit):
    return value * DIAMETER_UNITS[unit]


def regime(Re):
    if Re < 2300:
        return "층류 (Laminar)"
    if Re < 4000:
        return "천이 (Transition)"
    return "난류 (Turbulent)"


def velocity(mdot, rho, D, mu=None, a=None):
    """mdot [kg/s], rho [kg/m³], D [m], mu [Pa·s], a 음속 [m/s]
    반환 dict: A [m²], v [m/s], rho_v2 [Pa], Re, regime, Mach (가능한 것만)"""
    if D <= 0:
        raise ValueError("내경은 0보다 커야 합니다.")
    if not rho or rho <= 0:
        raise ValueError("밀도가 없어 유속을 계산할 수 없습니다.")
    A = math.pi * D * D / 4.0
    Q = mdot / rho
    v = Q / A
    out = {"A": A, "Q": Q, "v": v, "rho_v2": rho * v * v, "G": mdot / A}
    if mu:
        Re = rho * v * D / mu
        out["Re"] = Re
        out["regime"] = regime(Re)
    if a:
        out["Mach"] = v / a
    return out
