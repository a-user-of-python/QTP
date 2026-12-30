import Foundation

/// Structural validation mirroring qtp/resolver.py `validate_pack` plus
/// the closed-schema rules from schema/qtp-pack.schema.json (allowed keys,
/// enums, ranges, id/version patterns), so a pack that passes here also
/// passes the schema. Returns error strings; empty means valid.
public enum PackValidation {
    private static let topKeys: Set<String> = [
        "format", "id", "version", "title", "match", "config", "modes",
        "rationale", "evidence"
    ]
    private static let configKeys: [String: Set<String>] = [
        "tcg": ["tb_size_mb", "threading", "icount_shift"],
        "cpu": ["model", "vcpus", "topology", "features_enable",
                "features_disable"],
        "memory": ["ram_mb", "balloon", "balloon_target_mb", "prealloc",
                   "hugepages"],
        "display": ["device", "max_width", "max_height", "refresh_hz_cap"],
        "disk": ["interface", "cache", "aio", "format", "cluster_size_kb",
                 "preallocation", "discard", "detect_zeroes", "queues"],
        "network": ["device", "mtu", "queues"],
        "input": ["pointer"],
        "io": ["iothreads"],
        "snapshot": ["resume", "name", "invalidate_on"],
        "drivers": ["required"],
        "thermal": ["steps", "curve"]
    ]

    private static func intValue(_ value: Any?) -> Int? {
        (value as? NSNumber)?.intValue
    }

    private static func checkConfig(_ config: [String: Any], prefix: String,
                                    errors: inout [String]) {
        for (section, raw) in config {
            guard let allowed = configKeys[section] else {
                errors.append("\(prefix).\(section): unknown config section")
                continue
            }
            guard let values = raw as? [String: Any] else {
                errors.append("\(prefix).\(section) is not an object")
                continue
            }
            for key in values.keys where !allowed.contains(key) {
                errors.append("\(prefix).\(section).\(key): unknown key")
            }
        }
        let cpu = config["cpu"] as? [String: Any] ?? [:]
        if let vcpus = intValue(cpu["vcpus"]), !(1...256).contains(vcpus) {
            errors.append("\(prefix).cpu.vcpus out of range 1..256")
        }
        if let topo = cpu["topology"] as? [String: Any],
           let vcpus = intValue(cpu["vcpus"]) {
            let product = (intValue(topo["sockets"]) ?? 1)
                * (intValue(topo["cores"]) ?? 1)
                * (intValue(topo["threads"]) ?? 1)
            if product != vcpus {
                errors.append("\(prefix).cpu.topology product \(product) "
                              + "!= vcpus \(vcpus)")
            }
        }
        let memory = config["memory"] as? [String: Any] ?? [:]
        if let ram = intValue(memory["ram_mb"]), ram < 16 {
            errors.append("\(prefix).memory.ram_mb below 16")
        }
        if let target = intValue(memory["balloon_target_mb"]),
           let ram = intValue(memory["ram_mb"]), target >= ram {
            errors.append("\(prefix).memory.balloon_target_mb must be "
                          + "below ram_mb")
        }
        let tcg = config["tcg"] as? [String: Any] ?? [:]
        if let tb = intValue(tcg["tb_size_mb"]), !(1...4096).contains(tb) {
            errors.append("\(prefix).tcg.tb_size_mb out of range 1..4096")
        }
        if let threading = tcg["threading"] as? String,
           !["single", "multi"].contains(threading) {
            errors.append("\(prefix).tcg.threading not single/multi")
        }
        let display = config["display"] as? [String: Any] ?? [:]
        if let w = intValue(display["max_width"]), w < 320 {
            errors.append("\(prefix).display.max_width below 320")
        }
        if let h = intValue(display["max_height"]), h < 200 {
            errors.append("\(prefix).display.max_height below 200")
        }
        if let refresh = intValue(display["refresh_hz_cap"]),
           !(1...240).contains(refresh) {
            errors.append("\(prefix).display.refresh_hz_cap out of 1..240")
        }
        let network = config["network"] as? [String: Any] ?? [:]
        if let mtu = intValue(network["mtu"]), !(576...9000).contains(mtu) {
            errors.append("\(prefix).network.mtu out of range 576..9000")
        }

        let drivers = config["drivers"] as? [String: Any] ?? [:]
        for raw in drivers["required"] as? [[String: Any]] ?? [] {
            guard let name = raw["name"] as? String, !name.isEmpty else {
                errors.append("drivers.required entries need a name")
                continue
            }
            let allowed: Set<String> = ["name", "kind", "source",
                                        "fallback_device"]
            for key in raw.keys where !allowed.contains(key) {
                errors.append("driver \(name): unknown key \(key)")
            }
            if let source = raw["source"] as? String,
               !["guest-bundled", "user-supplied",
                 "frontend-provided"].contains(source) {
                errors.append("driver \(name): source must declare "
                              + "provenance; packs never bundle driver blobs")
            }
            if let kind = raw["kind"] as? String,
               !["virtio-net", "virtio-blk", "virtio-gpu", "balloon",
                 "other"].contains(kind) {
                errors.append("driver \(name): unknown kind")
            }
            for banned in ["blob", "url", "path"] where raw[banned] != nil {
                errors.append("driver \(name): packs declare drivers, "
                              + "they do not carry or fetch them")
            }
        }

        let thermal = config["thermal"] as? [String: Any] ?? [:]
        let steps = thermal["steps"] as? [[String: Any]] ?? []
        for step in steps {
            if (step["name"] as? String)?.isEmpty ?? true {
                errors.append("thermal.steps entries need a name")
            }
            if let scale = (step["resolution_scale"] as? NSNumber)?
                .doubleValue, !(0.1...1.0).contains(scale) {
                errors.append("thermal step resolution_scale out of 0.1..1.0")
            }
        }
        for entry in thermal["curve"] as? [[String: Any]] ?? [] {
            if !steps.isEmpty, let step = intValue(entry["step"]),
               step >= steps.count {
                errors.append("thermal.curve step index beyond thermal.steps")
            }
            if let state = entry["expected_state"] as? String,
               !qtpThermalStates.contains(state) {
                errors.append("thermal.curve expected_state is not a state")
            }
        }
    }

    public static func validate(pack: [String: Any]) -> [String] {
        var errors: [String] = []
        for key in pack.keys where !topKeys.contains(key) {
            errors.append("unknown top-level key: \(key)")
        }
        if pack["format"] as? String != PackGenerator.format {
            errors.append("format must be '\(PackGenerator.format)'")
        }
        for key in ["id", "version", "title", "match", "config", "evidence"]
        where pack[key] == nil {
            errors.append("missing required key: \(key)")
        }
        if let id = pack["id"] as? String,
           id.range(of: "^[a-z0-9][a-z0-9_-]*$",
                    options: .regularExpression) == nil {
            errors.append("id must match ^[a-z0-9][a-z0-9_-]*$")
        }
        if let version = pack["version"] as? String,
           version.range(of: "^[0-9]+\\.[0-9]+\\.[0-9]+$",
                         options: .regularExpression) == nil {
            errors.append("version must be semver X.Y.Z")
        }
        let evidence = pack["evidence"] as? [String: Any] ?? [:]
        let status = evidence["status"] as? String
        if status != "unmeasured" && status != "measured" {
            errors.append("evidence.status must be 'unmeasured' or 'measured'")
        }
        if status == "measured",
           (evidence["records"] as? [Any])?.isEmpty ?? true {
            errors.append("measured evidence requires records")
        }
        let match = pack["match"] as? [String: Any] ?? [:]
        for key in match.keys
        where !["guest", "host", "exclude"].contains(key) {
            errors.append("match has unknown key: \(key)")
        }
        checkConfig(pack["config"] as? [String: Any] ?? [:],
                    prefix: "config", errors: &errors)
        for (mode, raw) in pack["modes"] as? [String: Any] ?? [:] {
            checkConfig(raw as? [String: Any] ?? [:],
                        prefix: "modes.\(mode)", errors: &errors)
        }
        return errors
    }

    /// Mirror of resolver match scoring (weights from docs/RESOLVER.md).
    /// Returns nil if the pack does not match or is excluded.
    public static func matchScore(pack: [String: Any],
                                  guest: [String: Any],
                                  host: [String: Any]) -> Int? {
        let weights: [String: Int] = [
            "host.chip": 8, "host.platform": 4, "host.jit_available": 4,
            "host.thermal_class": 2, "guest.arch": 8, "guest.os_family": 4,
            "guest.workload": 2
        ]
        let match = pack["match"] as? [String: Any] ?? [:]
        let profiles: [String: [String: Any]] = ["guest": guest, "host": host]
        var score = 0
        for side in ["guest", "host"] {
            for (key, want) in match[side] as? [String: Any] ?? [:] {
                let have = profiles[side]?[key]
                if let list = want as? [String] {
                    guard let have = have as? String, list.contains(have)
                    else { return nil }
                } else if let wantBool = want as? Bool {
                    guard (have as? Bool) == wantBool else { return nil }
                } else {
                    return nil
                }
                score += weights["\(side).\(key)"] ?? 1
            }
        }
        let exclude = (match["exclude"] as? [String: Any])?["host"]
            as? [String: Any] ?? [:]
        if let below = intValue(exclude["ram_mb_below"]),
           (intValue(host["ram_mb"]) ?? 0) < below {
            return nil
        }
        return score
    }
}
