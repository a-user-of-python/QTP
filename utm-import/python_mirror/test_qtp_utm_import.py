#!/usr/bin/env python3
"""Host tests for the .qtp -> UTM importer (Python mirror).

Run: python3 -m unittest discover -s utm-import/python_mirror -v
(or utm-import/run-tests.sh)

These execute the mirror of the Swift rules in ../Sources. The Swift
suite in ../Tests pins the same expectations for hosts with a Swift
toolchain; check_swift.py is only a sanity check, not a compile.
"""
import copy
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(HERE, "..", "..")
sys.path.insert(0, HERE)
sys.path.insert(0, REPO)

from qtp_utm_import import (  # noqa: E402
    QTPImportError, import_pack, parse_pack, validate_pack)

with open(os.path.join(REPO, "packs", "utm-se-iphone13",
                       "pack.json"), encoding="utf-8") as fh:
    EXAMPLE = json.load(fh)

HOST = dict(host_ram_mb=4096, host_core_count=6, platform="ios",
            jit_available=False,
            guest_drivers_available=["virtio_net", "virtio_blk",
                                     "virtio_gpu", "virtio_balloon"])

EXPECTED_ARGV = [
    "-accel", "tcg,tb-size=128,thread=single",
    "-cpu", "max",
    "-smp", "2,sockets=1,cores=2,threads=1",
    "-m", "1536",
    "-device", "virtio-balloon-pci",
    "-device", "virtio-gpu-pci,xres=1280,yres=800",
    "-drive",
    "file=<disk>,format=qcow2,cache=writeback,aio=threads,discard=unmap",
    "-netdev", "user,id=net0",
    "-device", "virtio-net-pci,netdev=net0",
    "-device", "usb-tablet",
]


def mutated(fn):
    pack = copy.deepcopy(EXAMPLE)
    fn(pack)
    return pack


def errors_of(pack):
    try:
        parse_pack(pack)
    except QTPImportError as exc:
        return exc.errors
    return []


class TestExampleImport(unittest.TestCase):
    def test_example_argv_concrete(self):
        result = import_pack(copy.deepcopy(EXAMPLE), **HOST)
        self.assertEqual(result["qemu_arguments"], EXPECTED_ARGV)
        self.assertEqual(result["evidence_status"], "unmeasured")

    def test_argv_parity_with_reference_resolver(self):
        from qtp.resolver import load_packs, resolve
        packs, diagnostics = load_packs(os.path.join(REPO, "packs"))
        self.assertEqual(diagnostics, [])
        resolved = resolve(
            guest={"arch": "aarch64", "os_family": "linux",
                   "workload": "desktop",
                   "drivers_available":
                       HOST["guest_drivers_available"]},
            host={"platform": "ios", "chip": "apple-a15",
                  "perf_cores": 2, "efficiency_cores": 4,
                  "ram_mb": 4096, "jit_available": False,
                  "thermal_class": "phone"},
            packs=packs)
        result = import_pack(copy.deepcopy(EXAMPLE), **HOST)
        self.assertEqual(result["qemu_arguments"], resolved.argv)

    def test_utm_config_values(self):
        utm = import_pack(copy.deepcopy(EXAMPLE), **HOST)["utm_config"]
        self.assertEqual(utm["cpuModel"], "max")
        self.assertEqual(utm["cpuCount"], 2)
        self.assertEqual(utm["cpuTopology"],
                         {"sockets": 1, "cores": 2, "threads": 1})
        self.assertEqual(utm["tcgTBSizeMB"], 128)
        self.assertEqual(utm["tcgThreading"], "single")
        self.assertEqual(utm["memoryMB"], 1536)
        self.assertTrue(utm["balloonEnabled"])
        self.assertEqual(utm["balloonTargetMB"], 1024)
        self.assertEqual(utm["displayDevice"], "virtio-gpu-pci")
        self.assertEqual((utm["displayWidth"], utm["displayHeight"]),
                         (1280, 800))
        self.assertEqual(utm["displayRefreshHzCap"], 30)
        self.assertEqual(utm["diskInterface"], "virtio")
        self.assertEqual(utm["diskClusterSizeKB"], 64)
        self.assertEqual(utm["networkDevice"], "virtio-net-pci")
        self.assertEqual(utm["pointerDevice"], "usb-tablet")
        # Snapshot requested but capability off: downgraded, explained.
        self.assertEqual(utm["snapshotResume"], "off")
        self.assertEqual(utm["snapshotName"], "qtp-boot")

    def test_thermal_profile_carried(self):
        result = import_pack(copy.deepcopy(EXAMPLE), **HOST)
        steps = result["thermal_profile"]["steps"]
        self.assertEqual([s["name"] for s in steps],
                         ["full", "warm", "hot", "critical"])
        self.assertEqual(steps[2]["vcpusCap"], 1)
        self.assertEqual(steps[2]["resolutionScale"], 0.7)
        self.assertEqual(result["thermal_profile"]["curve"][0],
                         {"afterSeconds": 300, "expectedState": "fair",
                          "step": 1})

    def test_snapshot_diagnostic_not_silent(self):
        result = import_pack(copy.deepcopy(EXAMPLE), **HOST)
        self.assertTrue(any("snapshot.resume prefer -> off" in d
                            for d in result["diagnostics"]))
        self.assertNotIn("-loadvm", result["qemu_arguments"])

    def test_snapshot_argv_when_capability_on(self):
        result = import_pack(copy.deepcopy(EXAMPLE),
                             capabilities={"snapshot_resume": True},
                             **HOST)
        self.assertEqual(result["utm_config"]["snapshotResume"],
                         "prefer")
        self.assertEqual(result["qemu_arguments"][-2:],
                         ["-loadvm", "qtp-boot"])

    def test_modes(self):
        sustained = import_pack(copy.deepcopy(EXAMPLE),
                                mode="sustained", **HOST)
        self.assertEqual(sustained["utm_config"]["cpuCount"], 1)
        self.assertEqual(sustained["utm_config"]["displayWidth"], 1024)
        battery = import_pack(copy.deepcopy(EXAMPLE), mode="battery",
                              **HOST)
        self.assertEqual(battery["utm_config"]["memoryMB"], 1024)
        perf = import_pack(copy.deepcopy(EXAMPLE), mode="performance",
                           **HOST)
        self.assertEqual(perf["utm_config"]["cpuCount"], 3)

    def test_unknown_mode_clear_error(self):
        with self.assertRaises(QTPImportError) as ctx:
            import_pack(copy.deepcopy(EXAMPLE), mode="turbo", **HOST)
        self.assertIn("available: battery, performance, sustained",
                      str(ctx.exception))

    def test_example_output_file_current(self):
        out = subprocess.run(
            [sys.executable,
             os.path.join(HERE, "..", "examples", "import_example.py")],
            capture_output=True, text=True, check=True).stdout
        with open(os.path.join(HERE, "..", "examples",
                               "example-output.txt"),
                  encoding="utf-8") as fh:
            self.assertEqual(out, fh.read())


class TestValidation(unittest.TestCase):
    def test_invalid_json(self):
        self.assertIn("invalid JSON", errors_of("{not json")[0])

    def test_not_an_object(self):
        self.assertEqual(validate_pack([1, 2]),
                         ["pack: must be a JSON object"])

    def test_wrong_format_and_missing_keys_collected(self):
        errs = errors_of({"format": "qtp-pack/2"})
        self.assertTrue(any("pack.format" in e for e in errs))
        self.assertTrue(any("pack.id: required" in e for e in errs))
        self.assertGreater(len(errs), 4)  # collects, not fail-fast

    def test_unknown_keys_rejected(self):
        errs = errors_of(mutated(lambda p: p.update(surprise=1)))
        self.assertIn("pack.surprise: unknown key", errs)
        errs = errors_of(mutated(
            lambda p: p["config"]["cpu"].update(turbo=True)))
        self.assertIn("pack.config.cpu.turbo: unknown key", errs)

    def test_bad_id_and_version(self):
        errs = errors_of(mutated(lambda p: p.update(id="Bad ID!")))
        self.assertTrue(any("pack.id" in e for e in errs))
        errs = errors_of(mutated(lambda p: p.update(version="1.0")))
        self.assertTrue(any("pack.version" in e for e in errs))

    def test_ranges_and_enums(self):
        cases = [
            (lambda p: p["config"]["memory"].update(ram_mb=8),
             "ram_mb"),
            (lambda p: p["config"]["tcg"].update(tb_size_mb=99999),
             "tb_size_mb"),
            (lambda p: p["config"]["network"].update(mtu=100), "mtu"),
            (lambda p: p["config"]["cpu"].update(vcpus=0), "vcpus"),
            (lambda p: p["config"]["disk"].update(cache="fast"),
             "cache"),
            (lambda p: p["config"]["display"].update(max_width=100),
             "max_width"),
        ]
        for fn, needle in cases:
            errs = errors_of(mutated(fn))
            self.assertTrue(any(needle in e for e in errs),
                            f"{needle}: {errs}")

    def test_bool_is_not_an_int_and_float_is_not_an_int(self):
        errs = errors_of(mutated(
            lambda p: p["config"]["cpu"].update(vcpus=True)))
        self.assertTrue(any("vcpus: must be an integer" in e
                            for e in errs))
        errs = errors_of(mutated(
            lambda p: p["config"]["memory"].update(ram_mb=1536.5)))
        self.assertTrue(any("ram_mb: must be an integer" in e
                            for e in errs))

    def test_argv_injection_names_rejected(self):
        for section, key, value in [
                ("cpu", "model", "max,evil=1"),
                ("display", "device", "virtio-gpu-pci,file=/etc/passwd"),
                ("network", "device", "e1000 netdev=x"),
                ("input", "pointer", "-device"),
                ("disk", "interface", "virtio;rm")]:
            errs = errors_of(mutated(
                lambda p, s=section, k=key, v=value:
                p["config"][s].update({k: v})))
            self.assertTrue(any("plain name" in e for e in errs),
                            f"{section}.{key}={value}: {errs}")

    def test_topology_mismatch_rejected(self):
        errs = errors_of(mutated(
            lambda p: p["config"]["cpu"]["topology"].update(cores=4)))
        self.assertTrue(any("sockets*cores*threads (4)" in e
                            for e in errs))

    def test_feature_both_enabled_and_disabled(self):
        def fn(p):
            p["config"]["cpu"]["features_enable"] = ["sve"]
            p["config"]["cpu"]["features_disable"] = ["sve"]
        self.assertTrue(any("both enabled and disabled" in e
                            for e in errors_of(mutated(fn))))

    def test_measured_evidence_requires_records(self):
        errs = errors_of(mutated(
            lambda p: p.update(evidence={"status": "measured"})))
        self.assertTrue(any("measured evidence requires records" in e
                            for e in errs))

    def test_thermal_curve_step_out_of_range(self):
        errs = errors_of(mutated(
            lambda p: p["config"]["thermal"]["curve"].append(
                {"after_seconds": 10, "step": 99})))
        self.assertTrue(any("beyond thermal.steps" in e for e in errs))

    def test_thermal_resolution_scale_range(self):
        errs = errors_of(mutated(
            lambda p: p["config"]["thermal"]["steps"][0].update(
                resolution_scale=2.0)))
        self.assertTrue(any("resolution_scale" in e for e in errs))

    def test_mode_config_validated_too(self):
        errs = errors_of(mutated(
            lambda p: p["modes"]["battery"]["memory"].update(ram_mb=1)))
        self.assertTrue(any("pack.modes.battery.memory.ram_mb" in e
                            for e in errs))


class TestDeclareOnlyDrivers(unittest.TestCase):
    def test_blob_url_path_rejected(self):
        for key in ("blob", "url", "path", "download"):
            def fn(p, k=key):
                p["config"]["drivers"]["required"][0][k] = "x"
            errs = errors_of(mutated(fn))
            self.assertTrue(
                any("declare-only" in e for e in errs),
                f"{key}: {errs}")

    def test_bad_source_rejected(self):
        errs = errors_of(mutated(
            lambda p: p["config"]["drivers"]["required"][0].update(
                source="downloaded")))
        self.assertTrue(any("source" in e for e in errs))

    def test_fallbacks_applied_when_guest_lacks_drivers(self):
        host = dict(HOST, guest_drivers_available=[])
        result = import_pack(copy.deepcopy(EXAMPLE), **host)
        utm = result["utm_config"]
        self.assertEqual(utm["networkDevice"], "e1000")
        self.assertEqual(utm["diskInterface"], "ide-hd")
        self.assertEqual(utm["displayDevice"], "ramfb")
        self.assertFalse(utm["balloonEnabled"])
        self.assertTrue(all(d["satisfied"] is False
                            for d in result["driver_declarations"]))
        self.assertIn("e1000,netdev=net0", result["qemu_arguments"])

    def test_unknown_availability_no_guess(self):
        host = dict(HOST, guest_drivers_available=None)
        result = import_pack(copy.deepcopy(EXAMPLE), **host)
        self.assertEqual(result["utm_config"]["networkDevice"],
                         "virtio-net-pci")
        self.assertTrue(all(d["satisfied"] is None
                            for d in result["driver_declarations"]))
        self.assertTrue(any("availability unknown" in d
                            for d in result["diagnostics"]))

    def test_missing_driver_no_fallback_warns(self):
        def fn(p):
            del p["config"]["drivers"]["required"][0]["fallback_device"]
        host = dict(HOST, guest_drivers_available=[])
        result = import_pack(mutated(fn), **host)
        self.assertTrue(any(d.startswith("WARNING driver virtio_net")
                            for d in result["diagnostics"]))
        self.assertEqual(result["utm_config"]["networkDevice"],
                         "virtio-net-pci")


class TestClampsAndCapabilities(unittest.TestCase):
    def test_ram_clamp_60_percent(self):
        host = dict(HOST, host_ram_mb=2048)
        result = import_pack(copy.deepcopy(EXAMPLE), **host)
        self.assertEqual(result["utm_config"]["memoryMB"],
                         int(2048 * 0.6))
        self.assertTrue(any("clamped 1536" in d
                            for d in result["diagnostics"]))

    def test_vcpu_clamp_fixes_topology(self):
        host = dict(HOST, host_core_count=1)
        result = import_pack(copy.deepcopy(EXAMPLE), **host)
        self.assertEqual(result["utm_config"]["cpuCount"], 1)
        self.assertIn("1,sockets=1,cores=1,threads=1",
                      result["qemu_arguments"])

    def test_tcg_multi_downgraded_on_ios_without_jit(self):
        pack = mutated(lambda p: p["config"]["tcg"].update(
            threading="multi"))
        result = import_pack(pack, **HOST)
        self.assertEqual(result["utm_config"]["tcgThreading"], "single")
        host = dict(HOST, jit_available=True)
        result = import_pack(copy.deepcopy(pack), **host)
        self.assertEqual(result["utm_config"]["tcgThreading"], "multi")

    def test_queues_without_iothreads_reduced(self):
        def fn(p):
            p["config"]["disk"]["queues"] = 4
            p["config"]["network"]["queues"] = 4
        result = import_pack(mutated(fn), **HOST)
        self.assertEqual(result["utm_config"]["diskQueues"], 1)
        self.assertEqual(result["utm_config"]["networkQueues"], 1)

    def test_iothreads_capability_and_argv(self):
        pack = mutated(lambda p: p["config"]["io"].update(iothreads=2))
        off = import_pack(copy.deepcopy(pack), **HOST)
        self.assertEqual(off["utm_config"]["ioThreads"], 0)
        on = import_pack(copy.deepcopy(pack),
                         capabilities={"iothreads": True}, **HOST)
        self.assertEqual(on["utm_config"]["ioThreads"], 2)
        self.assertIn("iothread,id=iothread1", on["qemu_arguments"])

    def test_hugepages_and_aio_downgrades(self):
        def fn(p):
            p["config"]["memory"]["hugepages"] = {
                "mode": "prefer", "size_mb": 2}
            p["config"]["disk"]["aio"] = "io_uring"
        result = import_pack(mutated(fn), **HOST)
        self.assertEqual(result["utm_config"]["hugepagesMode"], "off")
        self.assertEqual(result["utm_config"]["diskAIO"], "threads")
        self.assertTrue(any("hugepages" in d
                            for d in result["diagnostics"]))

    def test_balloon_target_dropped_when_not_below_ram(self):
        pack = mutated(lambda p: p["config"]["memory"].update(
            balloon_target_mb=1536))
        result = import_pack(pack, **HOST)
        self.assertIsNone(result["utm_config"]["balloonTargetMB"])

    def test_cpu_features_and_icount_render(self):
        def fn(p):
            p["config"]["cpu"]["features_enable"] = ["sve"]
            p["config"]["cpu"]["features_disable"] = ["pauth"]
            p["config"]["tcg"]["icount_shift"] = 3
        result = import_pack(mutated(fn), **HOST)
        self.assertIn("max,+sve,-pauth", result["qemu_arguments"])
        self.assertIn("shift=3", result["qemu_arguments"])

    def test_disk_path_comma_rejected(self):
        with self.assertRaises(QTPImportError):
            import_pack(copy.deepcopy(EXAMPLE),
                        disk_image_path="/tmp/a,b.qcow2", **HOST)

    def test_minimal_pack_gets_safe_defaults(self):
        pack = {"format": "qtp-pack/1", "id": "mini__host",
                "version": "0.0.1", "title": "Mini",
                "match": {}, "config": {},
                "evidence": {"status": "unmeasured"}}
        result = import_pack(pack, guest_drivers_available=[])
        self.assertEqual(result["utm_config"]["memoryMB"], 512)
        self.assertEqual(result["utm_config"]["cpuCount"], 1)
        self.assertIsNone(result["thermal_profile"])
        self.assertTrue(any("no step ladder" in d
                            for d in result["diagnostics"]))


class TestSwiftSources(unittest.TestCase):
    def test_swift_sanity_check_passes(self):
        proc = subprocess.run(
            [sys.executable,
             os.path.join(HERE, "..", "tools", "check_swift.py")],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout)

    def test_swift_sources_foundation_only(self):
        sources = os.path.join(HERE, "..", "Sources", "QTPUTMImport")
        for name in os.listdir(sources):
            with open(os.path.join(sources, name),
                      encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if line.startswith("import "):
                        self.assertEqual(line, "import Foundation",
                                         name)


if __name__ == "__main__":
    unittest.main()
