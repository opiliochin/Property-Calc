"""핵심 계산 검증: python -m unittest discover -s tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import engine  # noqa: E402
import flow as F  # noqa: E402
import units as U  # noqa: E402


class TestUnits(unittest.TestCase):
    def test_round_trip_all_units(self):
        M = 0.0128
        for qty, ulist in U.UNITS.items():
            for u in ulist:
                with self.subTest(qty=qty, unit=u.label):
                    self.assertAlmostEqual(u.from_si(u.to_si(123.456, M), M), 123.456, places=6)

    def test_known_values(self):
        self.assertAlmostEqual(U.get("temperature", "°C").to_si(25), 298.15)
        self.assertAlmostEqual(U.get("temperature", "°F").to_si(32), 273.15)
        self.assertAlmostEqual(U.get("pressure", "bar(g)").to_si(0), 101325.0)
        self.assertAlmostEqual(U.get("pressure", "kgf/cm²(a)").to_si(1), 98066.5)
        self.assertAlmostEqual(U.get("pressure", "psia").to_si(14.696), 101325.4, places=0)
        self.assertAlmostEqual(U.get("specific_heat", "kcal/kg·°C").to_si(1), 4186.8)
        # 1 J/mol·K, M = 2 g/mol  ->  500 J/kg·K
        self.assertAlmostEqual(U.get("specific_heat", "J/mol·K").to_si(1, 0.002), 500.0)

    def test_presets_reference_valid_units(self):
        for name, p in U.PRESETS.items():
            for qty, label in p.items():
                self.assertIn(label, U.labels(qty), f"{name}: {qty}={label}")


class TestFlow(unittest.TestCase):
    def test_normal_m3_per_kmol(self):
        ctx = F.FlowContext(M=0.028, rho=1.0)
        # 1 kmol/h  ->  22.414 Nm³/h (이상기체, 0 °C, 1 atm)
        self.assertAlmostEqual(ctx.convert(1, "kmol/h", "Nm³/h (0°C)"), 22.414, places=3)

    def test_mass_mole_actual(self):
        ctx = F.FlowContext(M=0.002, rho=0.5)
        self.assertAlmostEqual(ctx.convert(3600, "kg/h", "kg/s"), 1.0)
        self.assertAlmostEqual(ctx.convert(1, "kg/s", "mol/s"), 500.0)
        self.assertAlmostEqual(ctx.convert(1, "kg/s", "m³/s (실제)"), 2.0)

    def test_round_trip(self):
        ctx = F.FlowContext(M=0.0128, rho=5.17)
        for a in F.labels():
            for b in F.labels():
                with self.subTest(a=a, b=b):
                    self.assertAlmostEqual(ctx.convert(ctx.convert(7.5, a, b), b, a), 7.5, places=9)

    def test_scf_definition(self):
        ctx = F.FlowContext(M=0.016, rho=1.0)
        # 1 lbmol ≈ 379.5 SCF (60 °F, 14.696 psia)
        self.assertAlmostEqual(ctx.convert(1, "lbmol/h", "SCFH (60°F)"), 379.5, delta=0.3)


class TestEngine(unittest.TestCase):
    def test_nitrogen_density(self):
        r = engine.compute([("Nitrogen", 1)], "mole", 273.15, 101325)
        self.assertAlmostEqual(r.values["rho"], 1.2504, places=3)

    def test_water_liquid(self):
        r = engine.compute([("Water", 1)], "mole", 298.15, 101325)
        self.assertEqual(r.values["phase"], "액체")
        self.assertAlmostEqual(r.values["rho"], 997.0, delta=0.5)
        self.assertAlmostEqual(r.values["cp"], 4181.0, delta=5)

    def test_h2_nh3_n2_ideal_gas_limit(self):
        r = engine.compute([("Hydrogen", 50), ("Ammonia", 20), ("Nitrogen", 30)], "mole", 298.15, 1e5)
        M = 0.5 * 2.01588e-3 + 0.2 * 17.03052e-3 + 0.3 * 28.0134e-3
        self.assertAlmostEqual(r.M, M, places=6)
        self.assertAlmostEqual(r.values["rho"], 1e5 * M / (8.314462618 * 298.15), delta=0.002)
        self.assertTrue(any("Lorentz-Berthelot" in w for w in r.warnings + r.infos))

    def test_h2_n2_viscosity_wilke(self):
        # H2/N2 75/25, 25 °C, 1 bar: 문헌값 약 15 µPa·s (CoolProp 기본 모델은 ~10.6)
        r = engine.compute([("Hydrogen", 0.75), ("Nitrogen", 0.25)], "mole", 298.15, 1e5)
        self.assertAlmostEqual(r.values["mu"] * 1e6, 15.2, delta=0.5)

    def test_mass_basis(self):
        r = engine.compute([("Hydrogen", 0.5), ("Nitrogen", 0.5)], "mass", 300, 1e5)
        x = dict(r.mole_fractions)
        self.assertAlmostEqual(x["Hydrogen"], (0.5 / 2.01588) / (0.5 / 2.01588 + 0.5 / 28.0134), places=5)

    def test_two_phase_hides_cp(self):
        r = engine.compute([("Hydrogen", 0.1), ("Ammonia", 0.9)], "mass", 253.15, 20e5)
        self.assertIn("2상", r.values["phase"])
        self.assertNotIn("cp", r.values)
        self.assertIn("quality", r.values)

    def test_max_components(self):
        names = ["Hydrogen", "Nitrogen", "Methane", "Ethane", "Propane", "Argon",
                 "Oxygen", "CarbonDioxide", "Helium", "n-Butane", "Ammonia"]
        with self.assertRaises(ValueError):
            engine.compute([(n, 1) for n in names], "mole", 300, 1e5)
        r = engine.compute([(n, 1) for n in names[:10]], "mole", 400, 1e5)
        self.assertEqual(len(r.mole_fractions), 10)

    def test_invalid_pressure(self):
        with self.assertRaises(ValueError):
            engine.compute([("Nitrogen", 1)], "mole", 300, -1)


class TestBipMessage(unittest.TestCase):
    MIX = [("Hydrogen", 50), ("Ammonia", 20), ("Nitrogen", 30)]

    def test_gas_is_info_with_deviation(self):
        r = engine.compute(self.MIX, "mole", 298.15, 10e5, phase=False)
        self.assertAlmostEqual(r.bip_dev, 0.385, delta=0.05)
        self.assertTrue(any("±" in n and "H2–NH3" in n for n in r.infos))
        self.assertFalse(any("상호작용" in w for w in r.warnings))

    def test_twophase_is_warning(self):
        r = engine.compute(self.MIX, "mole", 250, 200e5, phase=False)
        self.assertTrue(any(w.startswith("[주의] 상호작용") for w in r.warnings))

    def test_known_pair_no_message(self):
        r = engine.compute([("Methane", .9), ("Ethane", .1)], "mole", 300, 30e5, phase=False)
        self.assertIsNone(r.bip_dev)
        self.assertFalse(any("상호작용" in m for m in r.warnings + r.infos))

    def test_transport_note_is_info(self):
        r = engine.compute(self.MIX, "mole", 298.15, 10e5, phase=False)
        self.assertTrue(any("수송물성" in n for n in r.infos))
        self.assertFalse(any("수송물성" in w for w in r.warnings))


if __name__ == "__main__":
    unittest.main()


class TestPhase(unittest.TestCase):
    def pa(self, names, x, T, P):
        if len(names) > 1:
            engine._ensure_binary_pairs(names)
        return engine.phase_analysis(names, x, T, P)

    def test_pure_water_liquid_subcool(self):
        r = self.pa(["Water"], [1], 298.15, 101325)
        self.assertEqual(r["verdict"], "L")
        self.assertAlmostEqual(r["T_bubble"], 373.124, delta=0.01)   # 100 °C 근처 (ITS-90)
        self.assertAlmostEqual(r["subcool"], 373.124 - 298.15, delta=0.01)

    def test_pure_superheated_steam(self):
        r = self.pa(["Water"], [1], 423.15, 101325)
        self.assertEqual(r["verdict"], "V")
        self.assertAlmostEqual(r["superheat"], 423.15 - 373.124, delta=0.01)

    def test_pure_supercritical(self):
        self.assertEqual(self.pa(["CarbonDioxide"], [1], 323.15, 100e5)["verdict"], "SC")

    def test_mixture_two_phase_matches_saturation(self):
        # 프로판/부탄 50:50, 5 bar: 기포점 19.58 °C, 이슬점 33.18 °C 사이
        r = self.pa(["Propane", "n-Butane"], [0.5, 0.5], 300.0, 5e5)
        self.assertEqual(r["verdict"], "TP")
        self.assertAlmostEqual(r["T_bubble"] - 273.15, 19.58, delta=0.05)
        self.assertAlmostEqual(r["T_dew"] - 273.15, 33.18, delta=0.05)
        self.assertTrue(0 < r["vapor_frac_mol"] < 1)
        # 물질수지: z = (1-q)·x + q·y
        q = r["vapor_frac_mol"]
        for z, xl, yv in zip([0.5, 0.5], r["x_liq"], r["y_vap"]):
            self.assertAlmostEqual((1 - q) * xl + q * yv, z, places=4)

    def test_mixture_liquid_finds_bubble_across_narrow_band(self):
        # 메탄/에탄 90:10, 30 bar, -123 °C: 2상 구간(-91 ~ -68 °C)을 건너뛰지 않고 기포점 탐색
        r = self.pa(["Methane", "Ethane"], [0.9, 0.1], 150.0, 30e5)
        self.assertEqual(r["verdict"], "L")
        self.assertAlmostEqual(r["T_bubble"] - 273.15, -91.06, delta=0.1)

    def test_h2_nh3_n2_vapor_dew_point(self):
        r = self.pa(["Hydrogen", "Ammonia", "Nitrogen"], [0.5, 0.2, 0.3], 298.15, 10e5)
        self.assertEqual(r["verdict"], "V")
        self.assertLess(r["T_dew"], 298.15)
        self.assertGreater(r["superheat"], 0)


class TestPipe(unittest.TestCase):
    def test_velocity(self):
        import pipe
        # 물 1 kg/s, ρ=1000, D=0.1 m -> Q=0.001 m³/s, A=0.0078540 m², v=0.12732 m/s
        r = pipe.velocity(1.0, 1000.0, 0.1, mu=1e-3, a=1500.0)
        self.assertAlmostEqual(r["v"], 0.127324, places=5)
        self.assertAlmostEqual(r["Re"], 12732.4, delta=0.5)
        self.assertIn("난류", r["regime"])
        self.assertAlmostEqual(pipe.to_m(2, "inch"), 0.0508)

    def test_laminar(self):
        import pipe
        self.assertIn("층류", pipe.regime(1000))
        self.assertIn("천이", pipe.regime(3000))

    def test_invalid(self):
        import pipe
        with self.assertRaises(ValueError):
            pipe.velocity(1.0, 1000.0, 0.0)
