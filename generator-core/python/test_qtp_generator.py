"""Host tests for the QTP generator-core Python mirror.

Run: python3 -m unittest discover -s generator-core/python -v
(or ./generator-core/run_tests.sh from the repo root)

These tests exercise generator logic only. They do not import the
reference resolver; validate_pack/match_score here mirror its rules as
read from qtp/resolver.py, and one test additionally validates generated
packs against schema/qtp-pack.schema.json as data when the `jsonschema`
package is available.
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import qtp_generator as gen

HERE = os.path.dirname(os.path.abspath(__file__))
GENERATOR_CORE = os.path.dirname(HERE)
REPO = os.path.dirname(GENERATOR_CORE)


class DeviceDetectionTests(unittest.TestCase):
    def test_known_iphone(self):
        d = gen.detect_device("iPhone17,1")
        self.assertTrue(d.known)
        self.assertEqual(d.marketing_name, "iPhone 16 Pro")
        self.assertEqual(d.chip, "apple-a18-pro")
        self.assertEqual(d.ram_mb, 8192)
        self.assertEqual((d.perf_cores, d.efficiency_cores), (2, 4))
        self.assertEqual(d.thermal_class, "phone")
        self.assertGreater(d.display_width_px, 0)
        self.assertEqual(d.display_refresh_hz, 120)

    def test_known_ipad(self):
        d = gen.detect_device("iPad15,3")
        self.assertTrue(d.known)
        self.assertEqual(d.chip, "apple-m3")
        self.assertEqual(d.thermal_class, "tablet")
        self.assertEqual(d.total_cores, 8)

    def test_unknown_iphone_fallback_is_conservative(self):
        d = gen.detect_device("iPhone99,9")
        self.assertFalse(d.known)
        self.assertIsNone(d.chip)
        self.assertEqual(d.thermal_class, "phone")
        self.assertEqual(d.ram_mb, 4096)

    def test_unknown_ipad_and_garbage_fallback(self):
        self.assertEqual(gen.detect_device("iPad99,1").thermal_class, "tablet")
        self.assertFalse(gen.detect_device("").known)
        self.assertFalse(gen.detect_device(None).known)

    def test_probe_overrides_win_over_table(self):
        d = gen.detect_device("iPhone17,1", {"ram_mb": 12288, "bogus": 1})
        self.assertEqual(d.ram_mb, 12288)
        self.assertEqual(d.chip, "apple-a18-pro")

    def test_table_has_no_duplicate_identifiers(self):
        self.assertEqual(len(gen.DEVICES_BY_IDENTIFIER),
                         len(gen._DEVICES))
        for d in gen._DEVICES:
            self.assertGreater(d.ram_mb, 0)
            self.assertGreater(d.total_cores, 0)
            self.assertIn(d.thermal_class, ("phone", "tablet"))


class GuestProfileTests(unittest.TestCase):
    def test_required_guests_exist(self):
        for guest_id in ("windows-11-arm64", "linux-arm64-desktop",
                         "linux-arm64-server", "linux-x86_64-desktop"):
            self.assertIn(guest_id, gen.GUEST_PROFILES)

    def test_windows_drivers_user_supplied_declare_only(self):
        guest = gen.guest_profile("windows-11-arm64")
        self.assertTrue(guest.drivers)
        for driver in guest.drivers:
            self.assertEqual(driver.source, "user-supplied")
            declared = driver.to_pack_dict()
            self.assertEqual(set(declared),
                             {"name", "kind", "source", "fallback_device"})

    def test_unknown_guest_raises(self):
        with self.assertRaises(gen.GeneratorError):
            gen.guest_profile("plan9-arm64")


class GenerationTests(unittest.TestCase):
    def test_iphone_class_windows11_pack(self):
        pack, sidecar = gen.generate("iPhone17,1", "windows-11-arm64")
        self.assertEqual(gen.validate_pack(pack), [])
        self.assertEqual(pack["format"], "qtp-pack/1")
        self.assertEqual(pack["id"], "windows-11-arm64__iphone17-1")
        self.assertEqual(pack["evidence"]["status"], "unmeasured")
        self.assertIn("unmeasured", pack["title"])
        # 8 GB phone, 50% cap -> 4096 MB; guest minimum is 4096 MB.
        self.assertEqual(pack["config"]["memory"]["ram_mb"], 4096)
        self.assertEqual(pack["match"]["host"]["chip"], ["apple-a18-pro"])
        self.assertEqual(pack["match"]["host"]["jit_available"], False)
        self.assertEqual(pack["match"]["guest"]["arch"], ["aarch64"])
        self.assertEqual(pack["match"]["guest"]["os_family"], ["windows"])
        self.assertEqual(pack["config"]["tcg"]["threading"], "single")
        # Sidecar is separate and uncalibrated.
        self.assertEqual(sidecar["format"], "qtp-calibration/1")
        self.assertEqual(sidecar["observations"], 0)
        self.assertFalse(sidecar["calibrated"])
        self.assertNotIn("calibration", json.dumps(pack).lower()
                         .replace("per-device calibration (sidecar", ""))

    def test_modes_are_governor_modes_and_ordered(self):
        pack, _ = gen.generate("iPhone17,1", "windows-11-arm64")
        self.assertEqual(set(pack["modes"]),
                         {"performance", "balanced", "battery"})
        vcpus = {m: pack["modes"][m]["cpu"]["vcpus"] for m in pack["modes"]}
        self.assertLessEqual(vcpus["battery"], vcpus["balanced"])
        self.assertLessEqual(vcpus["balanced"], vcpus["performance"])
        self.assertEqual(pack["config"]["cpu"]["vcpus"], vcpus["balanced"])
        for mode in pack["modes"].values():
            topo = mode["cpu"]["topology"]
            self.assertEqual(topo["sockets"] * topo["cores"] * topo["threads"],
                             mode["cpu"]["vcpus"])
        # Battery RAM never drops below the guest minimum.
        self.assertGreaterEqual(pack["modes"]["battery"]["memory"]["ram_mb"],
                                4096)

    def test_thermal_ladder_and_curve(self):
        pack, _ = gen.generate("iPhone17,1", "windows-11-arm64")
        thermal = pack["config"]["thermal"]
        self.assertEqual([s["name"] for s in thermal["steps"]],
                         ["full", "warm", "hot", "critical"])
        for entry in thermal["curve"]:
            self.assertLess(entry["step"], len(thermal["steps"]))
            self.assertIn(entry["expected_state"], gen.THERMAL_STATES)
        scales = [s["resolution_scale"] for s in thermal["steps"]]
        self.assertEqual(scales, sorted(scales, reverse=True))

    def test_tablet_gets_more_ram_and_display(self):
        pack, _ = gen.generate("iPad16,5", "linux-arm64-desktop")
        self.assertEqual(gen.validate_pack(pack), [])
        # 8 GB tablet, 60% cap = 4915 -> guest preferred 3072 wins.
        self.assertEqual(pack["config"]["memory"]["ram_mb"], 3072)
        self.assertEqual(pack["config"]["display"]["max_width"], 1600)
        self.assertEqual(pack["match"]["host"]["thermal_class"], ["tablet"])

    def test_refuses_pairing_below_guest_minimum(self):
        # 4 GB iPhone 13: 50% cap = 2048 MB < Windows 11 minimum 4096 MB.
        with self.assertRaises(gen.GeneratorError):
            gen.generate("iPhone14,5", "windows-11-arm64")
        # Unknown device (assumed 4 GB) likewise refuses Windows, but can
        # still generate a Linux pack with no chip match.
        with self.assertRaises(gen.GeneratorError):
            gen.generate("iPhone99,9", "windows-11-arm64")
        pack, _ = gen.generate("iPhone99,9", "linux-arm64-desktop")
        self.assertEqual(gen.validate_pack(pack), [])
        self.assertNotIn("chip", pack["match"]["host"])

    def test_every_known_device_guest_pairing_is_valid_or_refused(self):
        generated = refused = 0
        for device in gen._DEVICES:
            for guest_id in gen.GUEST_PROFILES:
                try:
                    pack = gen.generate_pack(device, guest_id)
                except gen.GeneratorError:
                    refused += 1
                    continue
                generated += 1
                self.assertEqual(gen.validate_pack(pack), [],
                                 f"{device.identifier} x {guest_id}")
                self.assertEqual(pack["evidence"]["status"], "unmeasured")
                # RAM never exceeds the resolver's 60% clamp.
                self.assertLessEqual(pack["config"]["memory"]["ram_mb"],
                                     int(device.ram_mb * 0.6))
                self.assertLessEqual(pack["config"]["cpu"]["vcpus"],
                                     device.total_cores)
        self.assertGreater(generated, 100)
        self.assertGreater(refused, 0)

    def test_generated_pack_matches_its_own_profiles(self):
        device = gen.detect_device("iPhone17,1")
        guest = gen.guest_profile("windows-11-arm64")
        pack = gen.generate_pack(device, guest)
        score = gen.match_score(pack, gen.guest_profile_dict(guest),
                                gen.host_profile_dict(device))
        # chip 8 + platform 4 + jit 4 + thermal 2 + arch 8 + os 4 + workload 2
        self.assertEqual(score, 32)
        # Wrong chip / low RAM host must not match.
        other = gen.detect_device("iPhone14,5")
        self.assertIsNone(gen.match_score(
            pack, gen.guest_profile_dict(guest),
            gen.host_profile_dict(other)))

    def test_jit_host_uses_multi_thread_tcg(self):
        pack, _ = gen.generate("iPad16,5", "linux-arm64-desktop", jit_available=True)
        self.assertEqual(pack["config"]["tcg"]["threading"], "multi")
        self.assertEqual(pack["match"]["host"]["jit_available"], True)


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.pack, _ = gen.generate("iPhone17,1", "windows-11-arm64")

    def test_tampered_packs_are_rejected(self):
        import copy
        cases = []
        p = copy.deepcopy(self.pack); p["format"] = "qtp-pack/2"; cases.append(p)
        p = copy.deepcopy(self.pack); p["calibration"] = {}; cases.append(p)
        p = copy.deepcopy(self.pack)
        p["config"]["drivers"]["required"][0]["url"] = "https://example.invalid/x"
        cases.append(p)
        p = copy.deepcopy(self.pack)
        p["config"]["drivers"]["required"][0]["source"] = "bundled"
        cases.append(p)
        p = copy.deepcopy(self.pack)
        p["config"]["thermal"]["curve"][0]["step"] = 99; cases.append(p)
        p = copy.deepcopy(self.pack); p["evidence"] = {"status": "measured"}
        cases.append(p)
        p = copy.deepcopy(self.pack); p["id"] = "Bad ID!"; cases.append(p)
        p = copy.deepcopy(self.pack)
        p["config"]["memory"]["balloon_target_mb"] = 999999; cases.append(p)
        p = copy.deepcopy(self.pack); p["config"]["cpu"]["vcpus"] = 5
        cases.append(p)  # topology product mismatch
        for i, bad in enumerate(cases):
            self.assertNotEqual(gen.validate_pack(bad), [], f"case {i}")


class GovernorAndCalibrationTests(unittest.TestCase):
    def test_governor_profiles(self):
        self.assertEqual(set(gen.GOVERNOR_PROFILES),
                         {"performance", "balanced", "battery"})
        # Critical forces the bottom step in every mode; battery has a floor.
        for profile in gen.GOVERNOR_PROFILES.values():
            self.assertEqual(profile.step_at["critical"], 3)
        self.assertEqual(gen.GOVERNOR_PROFILES["battery"].step_floor, 1)
        self.assertEqual(gen.GOVERNOR_PROFILES["performance"].step_at["fair"], 0)
        self.assertLess(gen.GOVERNOR_PROFILES["performance"].recover_after_s,
                        gen.GOVERNOR_PROFILES["battery"].recover_after_s)

    def test_calibration_ema_and_curve_scale_bounds(self):
        cal = gen.Calibration.template_for(gen.detect_device("iPhone17,1"))
        self.assertFalse(cal.calibrated)
        self.assertEqual(cal.curve_time_scale(0.2), 1.0)
        cal.observe_transition("nominal", "fair", 300)  # 0.2 states/min
        self.assertTrue(cal.calibrated)
        self.assertAlmostEqual(cal.heat_rate, 0.2)
        self.assertAlmostEqual(cal.curve_time_scale(0.2), 1.0)
        # Much faster-heating unit: anticipation earlier, bounded at 0.4.
        hot = gen.Calibration("iPhone17,1")
        hot.observe_transition("nominal", "serious", 60)  # 2 states/min
        self.assertEqual(hot.curve_time_scale(0.2), 0.4)
        cal.observe_time_to_serious(720)
        self.assertGreater(cal.seconds_to_serious, 0)
        sidecar = cal.to_sidecar_dict()
        self.assertEqual(sidecar["observations"], cal.observations)
        self.assertIn("never shipped inside a pack", sidecar["notes"])


class ExamplePackAndSchemaTests(unittest.TestCase):
    def test_shipped_example_pack_is_current_and_valid(self):
        path = os.path.join(GENERATOR_CORE, "examples",
                            "iphone16pro-windows11-arm64.qtp.json")
        with open(path, encoding="utf-8") as fh:
            shipped = json.load(fh)
        regenerated, _ = gen.generate("iPhone17,1", "windows-11-arm64")
        self.assertEqual(shipped, regenerated)
        self.assertEqual(gen.validate_pack(shipped), [])
        self.assertEqual(shipped["evidence"]["status"], "unmeasured")

    def test_generated_packs_validate_against_json_schema(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema not installed")
        schema_path = os.path.join(REPO, "schema", "qtp-pack.schema.json")
        if not os.path.exists(schema_path):
            self.skipTest("schema not present in this checkout")
        with open(schema_path, encoding="utf-8") as fh:
            schema = json.load(fh)
        validator = jsonschema.Draft202012Validator(schema)
        for identifier, guest_id in [
                ("iPhone17,1", "windows-11-arm64"),
                ("iPad16,5", "linux-arm64-desktop"),
                ("iPhone14,5", "linux-arm64-sbc"),
                ("iPhone99,9", "linux-arm64-server"),
                ("iPad15,3", "linux-x86_64-desktop")]:
            pack, _ = gen.generate(identifier, guest_id)
            errors = sorted(validator.iter_errors(pack),
                            key=lambda e: list(e.path))
            self.assertEqual([e.message for e in errors], [],
                             f"{identifier} x {guest_id}")


class SwiftParityTests(unittest.TestCase):
    """The Swift core cannot be compiled on every host; at minimum the
    device/guest tables must not drift from the tested Python mirror."""

    def _swift_sources(self):
        root = os.path.join(GENERATOR_CORE, "Sources", "QTPGeneratorCore")
        text = ""
        for name in sorted(os.listdir(root)):
            if name.endswith(".swift"):
                with open(os.path.join(root, name), encoding="utf-8") as fh:
                    text += fh.read()
        return text

    def test_swift_table_contains_every_device_and_guest(self):
        swift = self._swift_sources()
        for device in gen._DEVICES:
            self.assertIn(f'"{device.identifier}"', swift, device.identifier)
            self.assertIn(f'"{device.chip}"', swift, device.identifier)
        for guest_id in gen.GUEST_PROFILES:
            self.assertIn(f'"{guest_id}"', swift, guest_id)
        for mode in gen.GOVERNOR_PROFILES:
            self.assertIn(f'"{mode}"', swift, mode)

    def test_swift_is_foundation_only(self):
        swift = self._swift_sources()
        imports = {line.split()[1] for line in swift.splitlines()
                   if line.startswith("import ")}
        self.assertLessEqual(imports, {"Foundation"})


if __name__ == "__main__":
    unittest.main()
