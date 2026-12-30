import Foundation

/// Generates valid `qtp-pack/1` packs from a device x guest pairing.
///
/// Every generated pack is `evidence.status == "unmeasured"`: the sizing
/// rules below are starting hypotheses for A/B measurement under
/// docs/BENCHMARKS.md, not performance claims. Drivers are declared only.
/// Per-device calibration is a separate sidecar (see `Calibration`), never
/// part of the pack. This mirrors python/qtp_generator.py; keep in sync.
public enum PackGenerator {
    public static let format = "qtp-pack/1"
    public static let generatorVersion = "0.1.0"

    private struct Sizing {
        var ramMB: Int
        var batteryRamMB: Int
        var balloonTargetMB: Int?
        var vcpus: [String: Int]   // performance / balanced / battery
        var displayWidth: Int
        var displayHeight: Int
        var tbSizeMB: Int
        var refreshHzCap: Int
        var excludeRamBelowMB: Int
    }

    private static func floorTo(_ value: Int, _ step: Int) -> Int {
        max(step, (value / step) * step)
    }

    /// Deterministic starting-hypothesis sizing:
    /// - Guest RAM: guest-preferred, capped at 50% of host RAM on phones /
    ///   60% on tablets (the resolver clamps at 60%), floored to 512 MB.
    ///   Refuses if the cap is below the guest minimum instead of
    ///   generating a pack that cannot boot the guest.
    /// - vCPUs: balanced = perf cores + 1 (host UI/I/O headroom),
    ///   performance = total cores - 2, battery = perf cores (max 2);
    ///   each clamped to [1, guest max] and the host core count, and
    ///   ordered battery <= balanced <= performance.
    /// - Display: phone cap 1280x800, tablet cap 1600x1200, further
    ///   capped by the guest. Refresh cap 30 Hz base.
    /// - TB cache: larger where RAM allows on JIT-less hosts.
    private static func sizing(device: DeviceProfile, guest: GuestProfile,
                               jitAvailable: Bool) throws -> Sizing {
        let ramFraction = device.thermalClass == "tablet" ? 0.6 : 0.5
        let ramCap = Int(Double(device.ramMB) * ramFraction)
        guard ramCap >= guest.minRamMB else {
            throw GeneratorError.cannotGenerate(
                "\(guest.title) needs at least \(guest.minRamMB) MB guest "
                + "RAM; \(device.marketingName) (\(device.ramMB) MB host) "
                + "caps guest RAM at \(ramCap) MB under the "
                + "\(Int(ramFraction * 100))% rule. Refusing to generate a "
                + "pack that cannot boot the guest.")
        }
        var ramMB = floorTo(min(guest.preferredRamMB, guest.maxRamMB, ramCap),
                            512)
        ramMB = max(ramMB, guest.minRamMB)
        let batteryRamMB = max(guest.minRamMB, floorTo(ramMB * 3 / 4, 512))

        func clampVcpus(_ n: Int) -> Int {
            max(1, min(n, guest.maxVcpus, device.totalCores))
        }
        var vcpus: [String: Int] = [
            "balanced": clampVcpus(min(guest.preferredVcpus,
                                       device.perfCores + 1)),
            "performance": clampVcpus(device.totalCores - 2),
            "battery": clampVcpus(min(2, device.perfCores))
        ]
        vcpus["battery"] = min(vcpus["battery"]!, vcpus["balanced"]!)
        vcpus["performance"] = max(vcpus["performance"]!, vcpus["balanced"]!)

        var displayWidth = device.thermalClass == "tablet" ? 1600 : 1280
        var displayHeight = device.thermalClass == "tablet" ? 1200 : 800
        displayWidth = min(displayWidth, guest.displayMaxWidth)
        displayHeight = min(displayHeight, guest.displayMaxHeight)

        let tbSizeMB: Int
        if jitAvailable {
            tbSizeMB = 128
        } else if device.ramMB >= 8192 {
            tbSizeMB = 256
        } else if device.ramMB >= 6144 {
            tbSizeMB = 128
        } else {
            tbSizeMB = 64
        }

        return Sizing(
            ramMB: ramMB,
            batteryRamMB: batteryRamMB,
            balloonTargetMB: ramMB >= 1024
                ? max(256, floorTo(ramMB / 2, 256)) : nil,
            vcpus: vcpus,
            displayWidth: displayWidth,
            displayHeight: displayHeight,
            tbSizeMB: tbSizeMB,
            refreshHzCap: 30,
            excludeRamBelowMB: Int(Double(guest.minRamMB) / ramFraction))
    }

    private static func thermalSection(device: DeviceProfile,
                                       guest: GuestProfile,
                                       sizing: Sizing) -> [String: Any] {
        let steps: [[String: Any]] = [
            ["name": "full", "vcpus_cap": NSNull(),
             "refresh_hz_cap": sizing.refreshHzCap,
             "resolution_scale": 1.0],
            ["name": "warm", "vcpus_cap": sizing.vcpus["balanced"]!,
             "refresh_hz_cap": 20, "resolution_scale": 0.85],
            ["name": "hot", "vcpus_cap": sizing.vcpus["battery"]!,
             "refresh_hz_cap": 15, "resolution_scale": 0.7],
            ["name": "critical", "vcpus_cap": 1,
             "refresh_hz_cap": 10, "resolution_scale": 0.5]
        ]
        // Heavier guests / tighter envelopes heat sooner. Hypothesis only;
        // per-device calibration shifts these times on the real unit.
        let fairBase = device.thermalClass == "tablet" ? 600.0 : 300.0
        let seriousBase = device.thermalClass == "tablet" ? 1500.0 : 900.0
        let curve: [[String: Any]] = [
            ["after_seconds": Int(fairBase / guest.thermalLoad),
             "expected_state": "fair", "step": 1],
            ["after_seconds": Int(seriousBase / guest.thermalLoad),
             "expected_state": "serious", "step": 2]
        ]
        return ["steps": steps, "curve": curve]
    }

    /// Generate a pack dictionary. `jitAvailable` defaults to false
    /// (iOS-class hosts). Throws if the pairing cannot honestly boot.
    public static func generate(device: DeviceProfile, guest: GuestProfile,
                                jitAvailable: Bool = false,
                                version: String = generatorVersion) throws
        -> [String: Any] {
        let s = try sizing(device: device, guest: guest,
                           jitAvailable: jitAvailable)
        let v = s.vcpus

        func cpuBlock(_ n: Int) -> [String: Any] {
            ["model": "max", "vcpus": n,
             "topology": ["sockets": 1, "cores": n, "threads": 1],
             "features_enable": [String](),
             "features_disable": [String]()]
        }

        var hostMatch: [String: Any] = [
            "platform": [device.platform],
            "jit_available": jitAvailable,
            "thermal_class": [device.thermalClass]
        ]
        if let chip = device.chip {
            hostMatch["chip"] = [chip]
        }

        let ramPercent = device.thermalClass == "tablet" ? "60" : "50"
        let pack: [String: Any] = [
            "format": format,
            "id": "\(guest.id)__\(device.slug)",
            "version": version,
            "title": "\(guest.title) on \(device.marketingName) "
                + "(\(device.identifier)) — generated, unmeasured",
            "match": [
                "guest": ["arch": [guest.arch],
                          "os_family": [guest.osFamily],
                          "workload": guest.workloads],
                "host": hostMatch,
                "exclude": ["host": ["ram_mb_below": s.excludeRamBelowMB]]
            ] as [String: Any],
            "config": [
                "tcg": ["tb_size_mb": s.tbSizeMB,
                        "threading": jitAvailable ? "multi" : "single",
                        "icount_shift": NSNull()],
                "cpu": cpuBlock(v["balanced"]!),
                "memory": ["ram_mb": s.ramMB, "balloon": true,
                           "balloon_target_mb": s.balloonTargetMB
                               .map { $0 as Any } ?? NSNull(),
                           "prealloc": false,
                           "hugepages": ["mode": "off",
                                         "size_mb": NSNull()]],
                "display": ["device": "virtio-gpu-pci",
                            "max_width": s.displayWidth,
                            "max_height": s.displayHeight,
                            "refresh_hz_cap": s.refreshHzCap],
                "disk": ["interface": "virtio", "cache": "writeback",
                         "aio": "threads", "format": "qcow2",
                         "cluster_size_kb": 64, "preallocation": "off",
                         "discard": "unmap", "detect_zeroes": "off",
                         "queues": 1],
                "network": ["device": "virtio-net-pci", "mtu": NSNull(),
                            "queues": 1],
                "input": ["pointer": "usb-tablet"],
                "io": ["iothreads": 0],
                "snapshot": ["resume": "prefer", "name": "qtp-boot",
                             "invalidate_on": ["image-change",
                                               "config-change"]],
                "drivers": ["required": guest.drivers.map {
                    $0.packDictionary
                }],
                "thermal": thermalSection(device: device, guest: guest,
                                          sizing: s)
            ] as [String: Any],
            // Governor mode variants, merged over config by the resolver.
            "modes": [
                "performance": [
                    "cpu": cpuBlock(v["performance"]!),
                    "display": ["refresh_hz_cap":
                                    min(60, device.displayRefreshHz)]
                ] as [String: Any],
                "balanced": [
                    "cpu": cpuBlock(v["balanced"]!),
                    "display": ["max_width": s.displayWidth,
                                "max_height": s.displayHeight,
                                "refresh_hz_cap": s.refreshHzCap]
                ] as [String: Any],
                "battery": [
                    "cpu": cpuBlock(v["battery"]!),
                    "display": ["max_width": max(640, s.displayWidth * 4 / 5),
                                "max_height": max(480,
                                                  s.displayHeight * 4 / 5),
                                "refresh_hz_cap": 15],
                    "memory": ["ram_mb": s.batteryRamMB]
                ] as [String: Any]
            ] as [String: Any],
            "rationale": [
                "tcg.tb_size_mb": "Starting hypothesis for A/B measurement: "
                    + "interpreter re-translation cost vs RAM on a JIT-less "
                    + "host. Not a claim — see evidence.",
                "tcg.threading": jitAvailable
                    ? "Multi-thread TCG where the host permits JIT."
                    : "Single-thread TCG is the safe baseline on JIT-less "
                        + "iOS-class hosts.",
                "cpu.vcpus": "Balanced hypothesis: perf cores + 1 "
                    + "(\(device.perfCores)+1) leaves host UI/I/O headroom. "
                    + "Performance/battery modes bracket it. To be A/B "
                    + "measured.",
                "memory.ram_mb": "Guest-preferred RAM capped at "
                    + "\(ramPercent)% of \(device.ramMB) MB host RAM to "
                    + "avoid host memory-pressure kills; resolver also "
                    + "clamps.",
                "display.max_width": "Framebuffer-cost hypothesis: capping "
                    + "guest resolution reduces redraw cost on an "
                    + "interpreted GPU path. To be measured.",
                "display.refresh_hz_cap": "Hypothesis: interpreted display "
                    + "path cannot usefully exceed this in balanced mode. "
                    + "To be measured.",
                "disk.interface": "virtio where guest drivers exist; cheaper "
                    + "than emulated IDE/SATA.",
                "disk.discard": "Guest trim passed to qcow2 keeps the image "
                    + "small on device storage; correctness check required "
                    + "in benchmarks.",
                "network.device": "virtio-net where guest drivers exist; "
                    + "cheaper than emulated e1000-class NICs.",
                "input.pointer": "usb-tablet gives absolute pointer "
                    + "positioning, avoiding pointer-grab weirdness on "
                    + "touch hosts.",
                "snapshot.resume": "Resume from saved boot state instead of "
                    + "cold boot where the frontend supports it; "
                    + "invalidated on image/config change. Unmeasured.",
                "drivers.required": "Declared only, never bundled: "
                    + (guest.osFamily == "windows"
                        ? "virtio drivers are user-supplied for this guest; "
                            + "emulated fallbacks named."
                        : "this guest ships virtio drivers; fallbacks named "
                            + "for guests that do not."),
                "thermal.curve": "Hypothesis heat curve for this pairing, "
                    + "unmeasured. Per-device calibration (sidecar, never "
                    + "in the pack) shifts it in time for the individual "
                    + "unit.",
                "modes": "performance/balanced/battery are the "
                    + "thermal-governor user modes; the governor steps the "
                    + "ladder in config.thermal and never overrides the "
                    + "user's mode upward. Critical state forces the "
                    + "bottom step."
            ],
            "evidence": [
                "status": "unmeasured",
                "notes": "Generated by QTP generator-core "
                    + "v\(generatorVersion) from the nominal device table "
                    + "(\(device.identifier), known=\(device.known)) and "
                    + "the \(guest.id) guest profile. Every value is a "
                    + "starting hypothesis for docs/BENCHMARKS.md A/B runs "
                    + "on real hardware. No performance claim is made."
            ]
        ]

        let errors = PackValidation.validate(pack: pack)
        guard errors.isEmpty else {
            throw GeneratorError.cannotGenerate(
                "generated pack failed validation: "
                + errors.joined(separator: "; "))
        }
        return pack
    }

    /// Convenience: identifier + guest id -> (pack, calibration template).
    public static func generate(identifier: String, guestID: String,
                                jitAvailable: Bool = false,
                                probe: ProbeOverrides = ProbeOverrides(),
                                governorMode: String = "balanced") throws
        -> (pack: [String: Any], calibration: Calibration) {
        let device = DeviceCatalog.detect(identifier: identifier, probe: probe)
        let guest = try GuestProfiles.profile(id: guestID)
        let pack = try generate(device: device, guest: guest,
                                jitAvailable: jitAvailable)
        let calibration = try Calibration.template(for: device,
                                                   governorMode: governorMode)
        return (pack, calibration)
    }

    public static func jsonData(pack: [String: Any]) throws -> Data {
        var data = try JSONSerialization.data(
            withJSONObject: pack, options: [.prettyPrinted, .sortedKeys])
        data.append(contentsOf: [0x0A])
        return data
    }
}
