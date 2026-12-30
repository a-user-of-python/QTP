import Foundation

/// Ordered thermal states, coolest first (iOS ProcessInfo.thermalState
/// maps 1:1; see docs/THERMAL-GOVERNOR.md).
public let qtpThermalStates = ["nominal", "fair", "serious", "critical"]

/// One user-facing thermal mode. Mirrors the reference governor policy in
/// qtp/thermal.py: critical forces the bottom step in every mode, battery
/// never runs fully flat-out, and cooling recovery is hysteresis-gated.
public struct GovernorProfile: Equatable {
    public var name: String            // performance | balanced | battery
    public var stepAt: [String: Int]   // thermal state -> minimum step index
    public var recoverAfterSeconds: Double
    public var stepFloor: Int          // minimum step even when cool
}

public enum GovernorProfiles {
    public static let performance = GovernorProfile(
        name: "performance",
        stepAt: ["nominal": 0, "fair": 0, "serious": 1, "critical": 3],
        recoverAfterSeconds: 30, stepFloor: 0)
    public static let balanced = GovernorProfile(
        name: "balanced",
        stepAt: ["nominal": 0, "fair": 1, "serious": 2, "critical": 3],
        recoverAfterSeconds: 60, stepFloor: 0)
    public static let battery = GovernorProfile(
        name: "battery",
        stepAt: ["nominal": 1, "fair": 2, "serious": 3, "critical": 3],
        recoverAfterSeconds: 120, stepFloor: 1)

    public static let all: [String: GovernorProfile] = [
        "performance": performance,
        "balanced": balanced,
        "battery": battery
    ]

    public static func profile(name: String) throws -> GovernorProfile {
        guard let profile = all[name] else {
            throw GeneratorError.unknownGovernorMode(name)
        }
        return profile
    }
}

/// Per-device learned thermal behaviour. This is a sidecar document the
/// frontend persists for one unit; it is NEVER embedded in a pack (the
/// qtp-pack/1 schema is closed, and calibration describes this unit, not
/// the model). Field names match qtp/thermal.py `Calibration`.
/// `observations == 0` means uncalibrated: pack thresholds apply as
/// written and must be labelled so.
public struct Calibration: Equatable {
    public var deviceIdentifier: String
    public var chip: String?
    /// Thermal states gained per minute under VM load (EMA).
    public var heatRate: Double = 0
    /// Thermal states shed per minute after stepping down (EMA).
    public var coolRate: Double = 0
    /// Observed seconds from nominal under load to serious (EMA).
    public var secondsToSerious: Double = 0
    public var observations: Int = 0
    public var governorMode: String = "balanced"

    public init(deviceIdentifier: String, chip: String? = nil,
                governorMode: String = "balanced") {
        self.deviceIdentifier = deviceIdentifier
        self.chip = chip
        self.governorMode = governorMode
    }

    public var calibrated: Bool { observations > 0 }

    public static func template(for device: DeviceProfile,
                                governorMode: String = "balanced") throws
        -> Calibration {
        _ = try GovernorProfiles.profile(name: governorMode)
        return Calibration(deviceIdentifier: device.identifier,
                           chip: device.chip, governorMode: governorMode)
    }

    private func ema(_ current: Double, _ sample: Double,
                     alpha: Double = 0.3) -> Double {
        if observations == 0 || current == 0 { return sample }
        return current + alpha * (sample - current)
    }

    public mutating func observeTransition(from fromState: String,
                                           to toState: String,
                                           elapsedSeconds: Double) {
        guard elapsedSeconds > 0, fromState != toState,
              let from = qtpThermalStates.firstIndex(of: fromState),
              let to = qtpThermalStates.firstIndex(of: toState) else { return }
        let delta = to - from
        let rate = Double(abs(delta)) / (elapsedSeconds / 60.0)
        if delta > 0 {
            heatRate = ema(heatRate, rate)
        } else {
            coolRate = ema(coolRate, rate)
        }
        observations += 1
    }

    public mutating func observeTimeToSerious(seconds: Double) {
        guard seconds > 0 else { return }
        secondsToSerious = ema(secondsToSerious, seconds)
        observations += 1
    }

    /// Bounded heat-curve time scaling, mirroring qtp/thermal.py: a unit
    /// that heats faster than the pack curve implies gets anticipation
    /// earlier (scale < 1), a cool unit later (scale > 1), bounded to
    /// [0.4, 2.5]. Uncalibrated returns 1.0 (curve as written).
    public func curveTimeScale(impliedHeatRate: Double) -> Double {
        guard calibrated, heatRate > 0, impliedHeatRate > 0 else { return 1.0 }
        return max(0.4, min(2.5, impliedHeatRate / heatRate))
    }

    public var sidecarDictionary: [String: Any] {
        [
            "format": "qtp-calibration/1",
            "device_identifier": deviceIdentifier,
            "chip": chip.map { $0 as Any } ?? NSNull(),
            "governor_mode": governorMode,
            "calibrated": calibrated,
            "heat_rate": heatRate,
            "cool_rate": coolRate,
            "seconds_to_serious": secondsToSerious,
            "observations": observations,
            "notes": "Per-device calibration. Persisted by the frontend for "
                + "this unit only; never shipped inside a pack. "
                + "observations=0 means uncalibrated."
        ]
    }

    public func sidecarJSONData() throws -> Data {
        var data = try JSONSerialization.data(
            withJSONObject: sidecarDictionary,
            options: [.prettyPrinted, .sortedKeys])
        data.append(contentsOf: [0x0A])
        return data
    }
}
