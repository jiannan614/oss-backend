"""抽卡软保底模拟器 · 门禁测试。

跑法：python -m unittest（在本目录下）或 python -m unittest test_core -v
裁决数：纯硬 p0=0.004、H=100 → S(99)=0.6725±0.001，E=82.55±0.01。
"""

import unittest

from core import (
    PityConfig,
    analyze,
    analyze_up,
    build_p,
    padded_stats,
    parse_custom,
    same_endpoint_shapes,
)
from presets import PRESETS, get_preset, preset_analysis, target_expectation


class TestGateBenchmark(unittest.TestCase):
    """机械门禁：纯硬基准一眼裁决。"""

    def test_hard_benchmark(self):
        a = analyze(build_p(PityConfig(p0=0.004, H=100, template="hard")))
        self.assertAlmostEqual(a.S[99], 0.6725, delta=0.001)
        self.assertAlmostEqual(a.E, 82.55, delta=0.01)
        self.assertEqual(a.S[100], 0.0)
        self.assertAlmostEqual(a.conscience, 0.1745, delta=0.001)

    def test_soft_example(self):
        cfg = PityConfig(p0=0.004, H=100, M=66, p_end=0.30,
                         template="power", alpha=2)
        p = build_p(cfg)
        a = analyze(p)
        hard = analyze(build_p(PityConfig(p0=0.004, H=100, template="hard")))
        self.assertTrue(all(p[k] >= p[k - 1] for k in range(1, 100)))
        self.assertEqual(p[99], 1.0)
        self.assertAlmostEqual(p[98], 0.30, delta=1e-9)
        self.assertGreater(a.S[99], 0)
        self.assertLess(a.S[99], hard.S[99])


class TestTemplateInvariants(unittest.TestCase):
    """全模板不变量：p_k∈[0,1]、单调不减、S 单调不增、S(H)=0、p_H=1。"""

    def _check(self, cfg):
        p = build_p(cfg)
        a = analyze(p, no_pity=cfg.no_pity, p0=cfg.p0)
        self.assertEqual(len(p), cfg.H)
        for k in range(cfg.H):
            self.assertGreaterEqual(p[k], 0)
            self.assertLessEqual(p[k], 1)
            if k > 0:
                self.assertGreaterEqual(p[k], p[k - 1])
                self.assertLessEqual(a.S[k + 1], a.S[k] + 1e-12)
        if not cfg.no_pity:
            self.assertEqual(p[cfg.H - 1], 1.0)
            self.assertEqual(a.S[cfg.H], 0.0)
        return a

    def test_all_templates(self):
        for template in ("hard", "linear", "step", "exp", "power"):
            for lin_mode in ("end", "delta"):
                if template != "linear" and lin_mode == "delta":
                    continue
                with self.subTest(template=template, lin_mode=lin_mode):
                    self._check(PityConfig(
                        p0=0.006, H=90, M=74, p_end=0.966, template=template,
                        lin_mode=lin_mode, delta=0.06, step_len=5, alpha=2,
                    ))

    def test_custom_template(self):
        a = self._check(PityConfig(
            p0=0.004, H=10, template="custom",
            custom_text="1*5, 5, 10, 20, 40, 100",
        ))
        self.assertEqual(a.S[10], 0.0)

    def test_no_pity_mode(self):
        cfg = PityConfig(p0=0.01, H=600, template="hard", no_pity=True)
        p = build_p(cfg)
        a = analyze(p, no_pity=True, p0=cfg.p0)
        self.assertEqual(p[599], 0.01)  # 不强制为 1
        self.assertGreater(a.S[600], 0)
        self.assertAlmostEqual(a.S[500], 0.0066, delta=0.0005)
        self.assertEqual(a.E, 100.0)  # 几何期望 1/p0
        self.assertIsNone(a.conscience)

    def test_invalid_params_raise(self):
        with self.assertRaises(ValueError):
            build_p(PityConfig(p0=0.006, H=90, M=90, template="linear"))
        with self.assertRaises(ValueError):
            build_p(PityConfig(p0=1.5, H=90, template="hard"))
        with self.assertRaises(ValueError):
            build_p(PityConfig(p0=0.006, H=1, template="hard"))


class TestCustomParsing(unittest.TestCase):
    """自定义序列校验：非法输入报错，不静默修正。"""

    def test_bad_length(self):
        with self.assertRaises(ValueError):
            parse_custom("1*5, 100", 10)

    def test_non_monotonic(self):
        with self.assertRaises(ValueError):
            parse_custom("5, 4, 6, 7, 8, 9, 10, 20, 40, 100", 10)

    def test_bad_token(self):
        with self.assertRaises(ValueError):
            parse_custom("1*9, abc", 10)

    def test_out_of_range(self):
        with self.assertRaises(ValueError):
            parse_custom("1*9, 150", 10)

    def test_empty(self):
        with self.assertRaises(ValueError):
            parse_custom("", 10)

    def test_repeat_shorthand(self):
        vals = parse_custom("0.4*65, 100", 66)
        self.assertEqual(len(vals), 66)
        self.assertAlmostEqual(vals[0], 0.004)
        self.assertEqual(vals[-1], 1.0)


class TestPresets(unittest.TestCase):
    """25 条预设全量体检（阴阳师无保底除外）。"""

    def test_count_and_groups(self):
        self.assertEqual(len(PRESETS), 25)
        ids = [pr.id for pr in PRESETS]
        self.assertEqual(len(ids), len(set(ids)))

    def test_all_presets_invariants(self):
        for pr in PRESETS:
            with self.subTest(preset=pr.id):
                a = preset_analysis(pr)
                self.assertIn(pr.curve, ("A", "B"))
                self.assertTrue(pr.a_name and pr.a_worst)
                self.assertTrue(pr.b_name and pr.b_worst and pr.b_kind)
                self.assertTrue(pr.tag)
                for k in range(a.H):
                    self.assertGreaterEqual(a.p[k], 0)
                    self.assertLessEqual(a.p[k], 1)
                    if k > 0:
                        self.assertGreaterEqual(a.p[k], a.p[k - 1])
                        self.assertLessEqual(a.S[k + 1], a.S[k] + 1e-12)
                if a.no_pity:
                    self.assertGreater(a.S[a.H], 0)
                    self.assertGreater(a.E, 0)
                else:
                    self.assertEqual(a.S[a.H], 0.0)
                    self.assertGreater(a.E, 0)
                    self.assertLessEqual(a.E, a.H)

    def test_onmyoji_no_pity(self):
        a = preset_analysis(get_preset("onmyoji"))
        self.assertAlmostEqual(a.S[500], 0.0066, delta=0.0005)
        self.assertEqual(a.E, 100.0)
        self.assertIsNone(a.conscience)
        self.assertEqual(a.p[599], 0.01)

    def test_full_up_a_equals_b(self):
        for pid in ("wuwa-weapon", "pgr", "snowbreak-select"):
            pr = get_preset(pid)
            a = preset_analysis(pr)
            self.assertEqual(pr.b_kind, "full")
            self.assertAlmostEqual(target_expectation(pr, a), a.E)

    def test_lock_expectation_factor(self):
        pr = get_preset("mihoyo-role")  # 50/50 → 1.5E
        a = preset_analysis(pr)
        self.assertAlmostEqual(target_expectation(pr, a), 1.5 * a.E)
        pr = get_preset("hsr-lc")  # 75/25 → 1.25E
        a = preset_analysis(pr)
        self.assertAlmostEqual(target_expectation(pr, a), 1.25 * a.E)

    def test_unmodeled_target_is_none(self):
        # 终末地无锁定、方舟占比随池而异、NIKKE 券跨池：不编数
        for pid in ("endfield", "arknights", "nikke", "onmyoji"):
            pr = get_preset(pid)
            self.assertIsNone(target_expectation(pr, preset_analysis(pr)), pid)

    def test_b_curve_target_is_curve_E(self):
        for pid in ("fgo", "bluearchive", "priconne", "umamusume", "gbf", "hi3"):
            pr = get_preset(pid)
            a = preset_analysis(pr)
            self.assertEqual(pr.curve, "B")
            self.assertAlmostEqual(target_expectation(pr, a), a.E)


class TestUpAndPadded(unittest.TestCase):
    def test_up_convolution_expectation(self):
        a = analyze(build_p(PityConfig(p0=0.006, H=90, M=74, template="linear",
                                       lin_mode="delta", delta=0.06)))
        for q, factor in ((0.5, 1.5), (0.75, 1.25), (1.0, 1.0)):
            u = analyze_up(a, q)
            self.assertAlmostEqual(u.E, factor * a.E, delta=1e-6)
            self.assertEqual(u.worst, 90 if q >= 1 else 180)
            self.assertAlmostEqual(u.cdf[-1], 1.0, delta=1e-9)

    def test_padded_stats(self):
        a = analyze(build_p(PityConfig(p0=0.004, H=100, template="hard")))
        ps = padded_stats(a, 50)
        self.assertIsNotNone(ps)
        self.assertAlmostEqual(ps.reach_rate, 0.996 ** 50, delta=1e-9)
        self.assertAlmostEqual(ps.next_p, 0.004)
        self.assertIsNone(padded_stats(a, 0))
        self.assertIsNone(padded_stats(a, 100))

    def test_padded_no_pity_memoryless(self):
        cfg = PityConfig(p0=0.01, H=600, template="hard", no_pity=True)
        a = analyze(build_p(cfg), no_pity=True, p0=cfg.p0)
        ps = padded_stats(a, 300, no_pity=True, p0=cfg.p0)
        self.assertEqual(ps.remaining_E, 100.0)
        self.assertIsNone(ps.full_rate)


class TestConscienceAndShapes(unittest.TestCase):
    def test_conscience_ordering_same_endpoints(self):
        def shape_e(alpha):
            cfg = PityConfig(p0=0.004, H=100, M=66, p_end=0.30,
                             template="power", alpha=alpha)
            return analyze(build_p(cfg))

        hard = analyze(build_p(PityConfig(p0=0.004, H=100, template="hard")))
        c05, c2, c8 = shape_e(0.5), shape_e(2), shape_e(8)
        self.assertGreater(c05.conscience, c2.conscience)
        self.assertGreater(c2.conscience, c8.conscience)
        self.assertGreater(c8.conscience, hard.conscience)
        self.assertLess(c05.E, c2.E)
        self.assertLess(c2.E, c8.E)
        self.assertLess(c8.E, hard.E)

    def test_same_endpoint_shapes(self):
        rows = same_endpoint_shapes(0.004, 100, 66, 0.30)
        self.assertEqual(len(rows), 8)  # 7 种形状 + 纯硬参照
        for name, a in rows[:-1]:
            self.assertAlmostEqual(a.p[98], 0.30, delta=0.02, msg=name)
            self.assertEqual(a.S[100], 0.0)


if __name__ == "__main__":
    unittest.main()
