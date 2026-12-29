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


if __name__ == "__main__":
    unittest.main()


class TestPackSections(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packs, _ = load_packs(os.path.join(ROOT, "packs"))

    def test_driver_fallback_when_guest_lacks_driver(self):
        guest = dict(GUEST, drivers_available=["virtio_blk"])
        result = resolve(guest, HOST, self.packs)
        self.assertEqual(result.config["network"]["device"], "e1000")
        self.assertEqual(result.config["display"]["device"], "ramfb")
        self.assertFalse(result.config["memory"]["balloon"])
        self.assertTrue(any("fallback" in line
                            for line in result.explanation))

    def test_drivers_present_no_fallback(self):
        guest = dict(GUEST, drivers_available=[
            "virtio_net", "virtio_blk", "virtio_gpu", "virtio_balloon"])
        result = resolve(guest, HOST, self.packs)
        self.assertEqual(result.config["network"]["device"],
                         "virtio-net-pci")

    def test_driver_blob_rejected(self):
        pack = copy.deepcopy(self.packs[0])
        pack["config"]["drivers"]["required"][0]["url"] = "https://x/y"
        self.assertTrue(validate_pack(pack))

    def test_capability_fallbacks_honest(self):
        overrides = {
            "memory": {"hugepages": {"mode": "require", "size_mb": 2}},
            "disk": {"aio": "io_uring"},
            "io": {"iothreads": 2},
            "snapshot": {"resume": "require", "name": "qtp-boot"},
        }
        host = dict(HOST, capabilities={"iothreads": False})
        result = resolve(GUEST, host, self.packs, user_overrides=overrides)
        self.assertEqual(result.config["memory"]["hugepages"]["mode"], "off")
        self.assertEqual(result.config["disk"]["aio"], "threads")
        self.assertEqual(result.config["io"]["iothreads"], 0)
        self.assertEqual(result.config["snapshot"]["resume"], "off")
        self.assertNotIn("-loadvm", result.argv)

    def test_capabilities_present_render_argv(self):
        host = dict(HOST, capabilities={
            "hugepages": True, "io_uring": True, "iothreads": True,
            "snapshot_resume": True})
        overrides = {"io": {"iothreads": 1}, "disk": {"queues": 2},
                     "network": {"mtu": 9000, "queues": 2},
                     "cpu": {"features_enable": ["sve"],
                             "features_disable": ["pmu"]}}
        guest = dict(GUEST, drivers_available=[
            "virtio_net", "virtio_blk", "virtio_gpu", "virtio_balloon"])
        result = resolve(guest, host, self.packs, user_overrides=overrides)
        joined = " ".join(result.argv)
        self.assertIn("-loadvm qtp-boot", joined)
        self.assertIn("iothread,id=iothread0", joined)
        self.assertIn("num-queues=2", joined)
        self.assertIn("mtu=9000", joined)
        self.assertIn("+sve", joined)
        self.assertIn("-pmu", joined)

    def test_thermal_section_in_example_pack(self):
        thermal = self.packs[0]["config"]["thermal"]
        self.assertEqual(len(thermal["steps"]), 4)
        self.assertTrue(thermal["curve"])
        self.assertEqual(validate_pack(self.packs[0]), [])
