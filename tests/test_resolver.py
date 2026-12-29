import copy
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from qtp.resolver import load_packs, match_score, resolve, validate_pack

ROOT = os.path.join(os.path.dirname(__file__), "..")
GUEST = {"arch": "aarch64", "os_family": "linux", "workload": "desktop"}
HOST = {"platform": "ios", "chip": "apple-a15", "perf_cores": 2,
        "efficiency_cores": 4, "ram_mb": 4096, "jit_available": False,
        "thermal_class": "phone"}


class TestExamplePack(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packs, cls.diags = load_packs(os.path.join(ROOT, "packs"))

    def test_loads_clean(self):
        self.assertEqual(self.diags, [])
        self.assertEqual(len(self.packs), 1)

    def test_matches_iphone13(self):
        self.assertIsNotNone(match_score(self.packs[0], GUEST, HOST))

    def test_excluded_low_ram(self):
        host = dict(HOST, ram_mb=2048)
        self.assertIsNone(match_score(self.packs[0], GUEST, host))

    def test_no_match_wrong_arch(self):
        guest = dict(GUEST, arch="x86_64")
        self.assertIsNone(match_score(self.packs[0], guest, HOST))

    def test_resolve_argv_and_explanation(self):
        result = resolve(GUEST, HOST, self.packs)
        self.assertEqual(result.pack_id, "debian-arm64__iphone13-utmse")
        self.assertIn("tb-size=128", " ".join(result.argv))
        self.assertTrue(any("unmeasured" in line
                            for line in result.explanation))

    def test_mode_and_user_override_win(self):
        result = resolve(GUEST, HOST, self.packs, mode="sustained",
                         user_overrides={"memory": {"ram_mb": 1024}})
        self.assertEqual(result.config["cpu"]["vcpus"], 1)
        self.assertEqual(result.config["memory"]["ram_mb"], 1024)

    def test_ram_clamp(self):
        result = resolve(GUEST, HOST, self.packs,
                         user_overrides={"memory": {"ram_mb": 99999}})
        self.assertLessEqual(result.config["memory"]["ram_mb"], 2457)

    def test_no_pack_falls_back_to_defaults(self):
        result = resolve({"arch": "riscv64"}, HOST, self.packs)
        self.assertIsNone(result.pack_id)
        self.assertEqual(result.config["cpu"]["vcpus"], 1)


class TestValidation(unittest.TestCase):
    def test_bad_format_rejected(self):
        with open(os.path.join(ROOT, "packs", "utm-se-iphone13",
                               "pack.json")) as fh:
            pack = json.load(fh)
        bad = copy.deepcopy(pack)
        bad["format"] = "qtp-pack/99"
        self.assertTrue(validate_pack(bad))

    def test_measured_without_records_rejected(self):
        with open(os.path.join(ROOT, "packs", "utm-se-iphone13",
                               "pack.json")) as fh:
            pack = json.load(fh)
        bad = copy.deepcopy(pack)
        bad["evidence"] = {"status": "measured"}
        self.assertTrue(validate_pack(bad))


class TestTranslationCache(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packs, _ = load_packs(os.path.join(ROOT, "packs"))

    def test_persistent_intent_reports_volatile_achieved(self):
        result = resolve(GUEST, HOST, self.packs)
        self.assertEqual(
            result.config["translation_cache"]["tier"], "persistent")
        self.assertTrue(any("achieved" in line and "volatile" in line
                            for line in result.explanation))
        self.assertTrue(any("W^X" in line for line in result.explanation))

    def test_budget_clamped_against_host_and_guest_ram(self):
        result = resolve(GUEST, HOST, self.packs, user_overrides={
            "translation_cache": {"budget_mb": 99999,
                                  "budget_fraction_of_host_ram": None}})
        budget = result.config["translation_cache"]["budget_mb"]
        guest_ram = result.config["memory"]["ram_mb"]
        self.assertLessEqual(budget + guest_ram, int(HOST["ram_mb"] * 0.85))

    def test_persistent_without_content_hash_rejected(self):
        pack = copy.deepcopy(self.packs[0])
        pack["config"]["translation_cache"]["validate"] = "none"
        self.assertTrue(any("content-hash" in e
                            for e in validate_pack(pack)))


if __name__ == "__main__":
    unittest.main()
