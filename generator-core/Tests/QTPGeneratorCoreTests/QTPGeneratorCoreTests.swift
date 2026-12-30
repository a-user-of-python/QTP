import XCTest
@testable import QTPGeneratorCore

final class QTPGeneratorCoreTests: XCTestCase {
    func testKnownAndUnknownDeviceDetection() {
        let phone = DeviceCatalog.detect(identifier: "iPhone17,1")
        XCTAssertTrue(phone.known)
        XCTAssertEqual(phone.chip, "apple-a18-pro")
        XCTAssertEqual(phone.ramMB, 8192)
        XCTAssertEqual(phone.totalCores, 6)
        XCTAssertEqual(phone.slug, "iphone17-1")

        let unknown = DeviceCatalog.detect(identifier: "iPhone99,9")
        XCTAssertFalse(unknown.known)
        XCTAssertNil(unknown.chip)
        XCTAssertEqual(unknown.thermalClass, "phone")
        XCTAssertEqual(DeviceCatalog.detect(identifier: "iPad99,1")
            .thermalClass, "tablet")

        let probed = DeviceCatalog.detect(
            identifier: "iPhone17,1", probe: ProbeOverrides(ramMB: 12288))
        XCTAssertEqual(probed.ramMB, 12288)
    }

    func testWindowsPackForIPhoneClassDevice() throws {
        let (pack, calibration) = try PackGenerator.generate(
            identifier: "iPhone17,1", guestID: "windows-11-arm64")
        XCTAssertEqual(PackValidation.validate(pack: pack), [])
        XCTAssertEqual(pack["format"] as? String, "qtp-pack/1")
        XCTAssertEqual(pack["id"] as? String,
                       "windows-11-arm64__iphone17-1")
        let evidence = pack["evidence"] as? [String: Any]
        XCTAssertEqual(evidence?["status"] as? String, "unmeasured")
        let config = pack["config"] as? [String: Any]
        let memory = config?["memory"] as? [String: Any]
        XCTAssertEqual(memory?["ram_mb"] as? Int, 4096)
        let modes = pack["modes"] as? [String: Any] ?? [:]
        XCTAssertEqual(Set(modes.keys),
                       ["performance", "balanced", "battery"])
        XCTAssertFalse(calibration.calibrated)
        XCTAssertEqual(calibration.observations, 0)
        // Pack must serialise as JSON.
        XCTAssertFalse(try PackGenerator.jsonData(pack: pack).isEmpty)
    }

    func testRefusesPairingBelowGuestMinimum() {
        XCTAssertThrowsError(try PackGenerator.generate(
            identifier: "iPhone14,5", guestID: "windows-11-arm64"))
    }

    func testEveryPairingValidOrRefused() {
        var generated = 0
        for device in DeviceCatalog.all {
            for guest in GuestProfiles.all {
                if let pack = try? PackGenerator.generate(device: device,
                                                          guest: guest) {
                    generated += 1
                    XCTAssertEqual(PackValidation.validate(pack: pack), [],
                                   "\(device.identifier) x \(guest.id)")
                }
            }
        }
        XCTAssertGreaterThan(generated, 100)
    }

    func testCalibrationLearningAndBounds() throws {
        var calibration = try Calibration.template(
            for: DeviceCatalog.detect(identifier: "iPhone17,1"))
        XCTAssertEqual(calibration.curveTimeScale(impliedHeatRate: 0.2), 1.0)
        calibration.observeTransition(from: "nominal", to: "fair",
                                      elapsedSeconds: 300)
        XCTAssertTrue(calibration.calibrated)
        XCTAssertEqual(calibration.heatRate, 0.2, accuracy: 0.0001)
        XCTAssertEqual(calibration.curveTimeScale(impliedHeatRate: 0.2), 1.0,
                       accuracy: 0.0001)
    }

    func testGovernorProfiles() {
        XCTAssertEqual(Set(GovernorProfiles.all.keys),
                       ["performance", "balanced", "battery"])
        for profile in GovernorProfiles.all.values {
            XCTAssertEqual(profile.stepAt["critical"], 3)
        }
        XCTAssertEqual(GovernorProfiles.battery.stepFloor, 1)
    }
}
