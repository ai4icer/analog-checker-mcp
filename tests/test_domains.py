"""Known-value tests for domain checkers (hand-computed expectations)."""
import math
import unittest

from analog_agent_skills.domains import (
    adc_fom, ldo_check, opamp_check, em_check, cdac_mismatch, thermal_check)


class TestAdcFom(unittest.TestCase):
    def test_enob_known(self):
        # SNDR 62 dB -> ENOB = 60.24/6.02 = 10.0066...
        r = adc_fom(62.0, 1e-3, 100e6)
        self.assertAlmostEqual(r["enob_bits"], 60.24 / 6.02, places=9)

    def test_walden_schreier_known(self):
        r = adc_fom(62.0, 1e-3, 100e6)
        enob = 60.24 / 6.02
        self.assertAlmostEqual(r["walden_fom_j_per_conv"],
                               1e-3 / (2 ** enob * 100e6), places=18)
        # BW defaults to fs/2 = 50 MHz; Schreier = 62 + 10log10(50e6/1e-3)
        self.assertAlmostEqual(r["schreier_fom_db"],
                               62 + 10 * math.log10(50e6 / 1e-3), places=9)

    def test_bad_inputs(self):
        with self.assertRaises(ValueError):
            adc_fom(62.0, 0, 100e6)
        with self.assertRaises(ValueError):
            adc_fom(float("nan"), 1e-3, 100e6)


class TestLdo(unittest.TestCase):
    def test_known(self):
        r = ldo_check(3.3, 1.8, 0.1, 50e-6, psrr_db=60, psrr_req_db=50)
        self.assertAlmostEqual(r["dropout_v"], 1.5, places=12)
        self.assertAlmostEqual(r["efficiency"],
                               1.8 * 0.1 / (3.3 * (0.1 + 50e-6)), places=12)
        self.assertEqual(r["verdict"], "pass")
        self.assertAlmostEqual(r["psrr_margin_db"], 10.0, places=12)

    def test_vout_above_vin_rejected(self):
        with self.assertRaises(ValueError):
            ldo_check(1.8, 3.3, 0.1, 0)


class TestOpamp(unittest.TestCase):
    def test_known(self):
        # gm=1mS, Cc=1pF -> GBW=1e-3/(2pi*1e-12)=159.15 MHz; SR=100uA/1pF=100 V/us
        r = opamp_check(1e-3, 1e-12, 100e-6)
        self.assertAlmostEqual(r["gbw_hz"], 1e-3 / (2 * math.pi * 1e-12), places=3)
        self.assertAlmostEqual(r["slew_rate_v_per_us"], 100.0, places=9)
        # en = sqrt(8*k*300*(2/3)/(3*1e-3)) ~ 2.71 nV/sqrtHz
        self.assertAlmostEqual(r["en_nv_per_sqrt_hz"], 2.71, places=2)


class TestEm(unittest.TestCase):
    def test_known(self):
        # 10 mA in 2um x 0.5um -> J = 0.01 A/um^2; jmax 0.02 -> pass, margin 2x
        r = em_check(10e-3, 2.0, 0.5, 0.02, ivia_max_a=2e-3)
        self.assertAlmostEqual(r["j_a_per_um2"], 0.01, places=12)
        self.assertEqual(r["verdict"], "pass")
        self.assertAlmostEqual(r["margin_ratio"], 2.0, places=12)
        self.assertEqual(r["vias_required"], 5)

    def test_fail_and_temp_warning(self):
        r = em_check(100e-3, 2.0, 0.5, 0.02, temp_c=125, jmax_temp_c=110)
        self.assertEqual(r["verdict"], "fail")
        self.assertIn("warning", r)


class TestCdac(unittest.TestCase):
    def test_known(self):
        # A_C=0.5 %*um, area=25 um2 -> sigma_unit=0.1%; 10-bit DNL sigma
        # = sqrt(1024)*0.001 = 0.032 LSB
        r = cdac_mismatch(10, 25.0, 0.5)
        self.assertAlmostEqual(r["sigma_unit_pct"], 0.1, places=12)
        self.assertAlmostEqual(r["sigma_dnl_msb_lsb"], 0.032, places=12)


class TestThermal(unittest.TestCase):
    def test_known(self):
        r = thermal_check(2.0, 30.0, tamb_c=25.0, tj_max_c=125.0)
        self.assertAlmostEqual(r["tj_c"], 85.0, places=12)
        self.assertEqual(r["verdict"], "pass")
        self.assertAlmostEqual(r["margin_c"], 40.0, places=12)


class TestInputValidation(unittest.TestCase):
    """Non-numeric / bool / NaN inputs must fail fast naming the argument,
    never crash with TypeError or silently produce a verdict."""

    def test_string_and_bool_rejected(self):
        with self.assertRaises(ValueError):
            adc_fom(60.0, "1mW", 1e6)
        with self.assertRaises(ValueError):
            thermal_check(True, 30.0)
        with self.assertRaises(ValueError):
            cdac_mismatch(True, 25.0, 0.5)

    def test_nan_optional_args_rejected(self):
        nan = float("nan")
        with self.assertRaises(ValueError):
            ldo_check(1.8, 1.2, 0.01, 1e-4, psrr_db=nan, psrr_req_db=60.0)
        with self.assertRaises(ValueError):
            em_check(0.01, 1.0, 0.5, 0.02, temp_c=nan, jmax_temp_c=85.0)
        with self.assertRaises(ValueError):
            thermal_check(1.0, 30.0, tj_max_c=float("inf"))


if __name__ == "__main__":
    unittest.main()
