import XCTest
@testable import QTPUTMImport

/// Swift-side tests. These need a Swift toolchain (`swift test` in
/// utm-import/); hosts without one run the Python mirror suite, which
/// pins the same expectations. Keep the two in agreement.
final class QTPUTMImportTests: XCTestCase {

    // Trimmed copy of packs/utm-se-iphone13/pack.json fields that
    // affect argv/UTM values, so this file is self-contained.
    let exampleJSON = """
    {
      "format": "qtp-pack/1",
      "id": "debian-arm64__iphone13-utmse",
      "version": "0.1.0",
      "title": "Debian arm64 desktop on iPhone 13 (UTM SE)",
      "match": {"guest": {"arch": ["aarch64"]},
                "host": {"platform": ["ios"], "jit_available": false}},
      "config": {
        "tcg": {"tb_size_mb": 128, "threading": "single",
                "icount_shift": null},
        "cpu": {"model": "max", "vcpus": 2,
                "topology": {"sockets": 1, "cores": 2, "threads": 1}},
        "memory": {"ram_mb": 1536, "balloon": true,
                   "balloon_target_mb": 1024},
        "display": {"device": "virtio-gpu-pci", "max_width": 1280,
                    "max_height": 800, "refresh_hz_cap": 30},
        "disk": {"interface": "virtio", "cache": "writeback",
                 "aio": "threads", "format": "qcow2",
                 "discard": "unmap"},
        "network": {"device": "virtio-net-pci", "mtu": null,
                    "queues": 1},
        "input": {"pointer": "usb-tablet"},
        "io": {"iothreads": 0},
        "snapshot": {"resume": "prefer", "name": "qtp-boot"},
        "drivers": {"required": [
          {"name": "virtio_net", "kind": "virtio-net",
           "source": "guest-bundled", "fallback_device": "e1000"}]},
        "thermal": {
          "steps": [{"name": "full", "resolution_scale": 1.0},
                    {"name": "hot", "vcpus_cap": 1,
                     "refresh_hz_cap": 15,
                     "resolution_scale": 0.7}],
          "curve": [{"after_seconds": 900,
                     "expected_state": "serious", "step": 1}]}
      },
      "modes": {"sustained": {"cpu": {"vcpus": 1,
                    "topology": {"sockets": 1, "cores": 1,
                                 "threads": 1}}}},
      "evidence": {"status": "unmeasured"}
    }
    """

    func exampleOptions() -> QTPImportOptions {
        QTPImportOptions(hostRAMMB: 4096, hostCoreCount: 6,
                         guestDriversAvailable: ["virtio_net"])
    }

    func testExampleImportArgv() throws {
        let result = try QTPUTMImporter.importPack(
            Data(exampleJSON.utf8), options: exampleOptions())
        XCTAssertEqual(result.qemuArguments, [
            "-accel", "tcg,tb-size=128,thread=single",
            "-cpu", "max",
            "-smp", "2,sockets=1,cores=2,threads=1",
            "-m", "1536",
            "-device", "virtio-balloon-pci",
            "-device", "virtio-gpu-pci,xres=1280,yres=800",
            "-drive",
            "file=<disk>,format=qcow2,cache=writeback,aio=threads,"
                + "discard=unmap",
            "-netdev", "user,id=net0",
            "-device", "virtio-net-pci,netdev=net0",
            "-device", "usb-tablet",
        ])
        XCTAssertEqual(result.utmConfig.memoryMB, 1536)
        XCTAssertEqual(result.utmConfig.displayRefreshHzCap, 30)
        XCTAssertEqual(result.utmConfig.snapshotResume, "off")
        XCTAssertEqual(result.thermalProfile?.steps.count, 2)
        XCTAssertEqual(result.driverDeclarations.first?.satisfied, true)
        XCTAssertTrue(result.diagnostics.contains {
            $0.contains("snapshot.resume prefer -> off")
        })
    }

    func testModeApplies() throws {
        var options = exampleOptions()
        options.mode = "sustained"
        let result = try QTPUTMImporter.importPack(
            Data(exampleJSON.utf8), options: options)
        XCTAssertEqual(result.utmConfig.cpuCount, 1)
    }

    func testUnknownModeThrows() {
        var options = exampleOptions()
        options.mode = "turbo"
        XCTAssertThrowsError(try QTPUTMImporter.importPack(
            Data(exampleJSON.utf8), options: options))
    }

    func testDriverBlobRejected() {
        let json = exampleJSON.replacingOccurrences(
            of: "\"fallback_device\": \"e1000\"",
            with: "\"url\": \"https://example.invalid/drv\"")
        XCTAssertThrowsError(try QTPPackParser.parse(json: json)) {
            error in
            XCTAssertTrue(String(describing: error)
                .contains("declare-only"))
        }
    }

    func testArgvInjectionRejected() {
        let json = exampleJSON.replacingOccurrences(
            of: "\"model\": \"max\"",
            with: "\"model\": \"max,evil=1\"")
        XCTAssertThrowsError(try QTPPackParser.parse(json: json))
    }

    func testDriverFallbackWhenGuestLacksDriver() throws {
        var options = exampleOptions()
        options.guestDriversAvailable = []
        let result = try QTPUTMImporter.importPack(
            Data(exampleJSON.utf8), options: options)
        XCTAssertEqual(result.utmConfig.networkDevice, "e1000")
        XCTAssertEqual(result.driverDeclarations.first?.satisfied, false)
    }

    func testInvalidPackCollectsErrors() {
        XCTAssertThrowsError(try QTPPackParser.parse(
            json: "{\"format\": \"nope\"}")) { error in
            guard let importError = error as? QTPImportError else {
                return XCTFail("expected QTPImportError")
            }
            XCTAssertGreaterThan(importError.errors.count, 3)
        }
    }
}
