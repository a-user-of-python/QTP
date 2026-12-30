import Foundation

// Local copy of the qtp-pack/1 schema types (see ../schema/qtp-pack.schema.json
// and ../docs/PACK-FORMAT.md in the repository root).
// This app intentionally does not depend on generator-core/; when that module
// lands, `PackGenerating` is the seam it can replace.

enum ThermalProfile: String, CaseIterable, Identifiable {
    case performance
    case balanced
    case battery

    var id: String { rawValue }

    var label: String {
        switch self {
        case .performance: return "Performance"
        case .balanced: return "Balanced"
        case .battery: return "Battery"
        }
    }

    /// Standard pack mode name for this profile (PACK-FORMAT.md: modes are
    /// `performance`, `sustained`, `battery`; "balanced" is the UI name for
    /// the sustained mode).
    var modeName: String {
        switch self {
        case .performance: return "performance"
        case .balanced: return "sustained"
        case .battery: return "battery"
        }
    }

    var summary: String {
        switch self {
        case .performance:
            return "Largest cache and refresh cap. Expect more heat; unmeasured."
        case .balanced:
            return "Middle settings intended to sustain. Unmeasured."
        case .battery:
            return "Fewest vCPUs and lowest refresh cap. Unmeasured."
        }
    }
}

struct GuestPreset: Identifiable, Hashable {
    let id: String          // e.g. "debian-arm64"
    let label: String
    let arch: String        // "aarch64" or "x86_64"
    let osFamily: String    // "linux" or "windows"
    let defaultWorkload: String
    let defaultRAMMB: Int
    let driverSource: String // guest-bundled / user-supplied

    static let all: [GuestPreset] = [
        GuestPreset(id: "debian-arm64", label: "Debian (arm64)", arch: "aarch64",
                    osFamily: "linux", defaultWorkload: "desktop",
                    defaultRAMMB: 1536, driverSource: "guest-bundled"),
        GuestPreset(id: "ubuntu-arm64", label: "Ubuntu (arm64)", arch: "aarch64",
                    osFamily: "linux", defaultWorkload: "desktop",
                    defaultRAMMB: 2048, driverSource: "guest-bundled"),
        GuestPreset(id: "fedora-arm64", label: "Fedora (arm64)", arch: "aarch64",
                    osFamily: "linux", defaultWorkload: "desktop",
                    defaultRAMMB: 2048, driverSource: "guest-bundled"),
        GuestPreset(id: "alpine-arm64", label: "Alpine (arm64)", arch: "aarch64",
                    osFamily: "linux", defaultWorkload: "server",
                    defaultRAMMB: 512, driverSource: "guest-bundled"),
        GuestPreset(id: "windows11-arm64", label: "Windows 11 (ARM64)", arch: "aarch64",
                    osFamily: "windows", defaultWorkload: "desktop",
                    defaultRAMMB: 4096, driverSource: "user-supplied"),
        GuestPreset(id: "debian-x86_64", label: "Debian (x86_64)", arch: "x86_64",
                    osFamily: "linux", defaultWorkload: "desktop",
                    defaultRAMMB: 1536, driverSource: "guest-bundled"),
        GuestPreset(id: "windows-x86_64", label: "Windows (x86_64)", arch: "x86_64",
                    osFamily: "windows", defaultWorkload: "desktop",
                    defaultRAMMB: 3072, driverSource: "user-supplied"),
    ]
}

struct GeneratorInput {
    var guest: GuestPreset
    var workload: String
    var profile: ThermalProfile
    var ramMB: Int
    var vcpus: Int
    var displayWidth: Int
    var refreshHzCap: Int
    var jitAvailable: Bool
    var host: HostInfo
    var imageName: String? = nil
}

/// Seam for generator-core. The local implementation below is a stub that
/// builds a schema-valid, explicitly unmeasured pack from the UI choices;
/// it makes no performance claim.
protocol PackGenerating {
    func makePack(_ input: GeneratorInput) -> QTPPack
    func encode(_ pack: QTPPack) throws -> Data
}

struct LocalPackGenerator: PackGenerating {
    func encode(_ pack: QTPPack) throws -> Data {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        return try encoder.encode(pack)
    }

    func makePack(_ input: GeneratorInput) -> QTPPack {
        let host = input.host
        let ram = max(256, input.ramMB)
        let vcpus = max(1, input.vcpus)
        let width = max(640, input.displayWidth)
        let height = max(400, (width * 5 / 8 / 8) * 8) // 16:10, multiple of 8
        let refresh = max(10, input.refreshHzCap)

        let tbSize: Int
        switch input.profile {
        case .performance: tbSize = 256
        case .balanced: tbSize = 128
        case .battery: tbSize = 64
        }

        let drivers = [
            QTPPack.Driver(name: "virtio_net", kind: "virtio-net",
                           source: input.guest.driverSource, fallbackDevice: "e1000"),
            QTPPack.Driver(name: "virtio_blk", kind: "virtio-blk",
                           source: input.guest.driverSource, fallbackDevice: "ide-hd"),
            QTPPack.Driver(name: "virtio_gpu", kind: "virtio-gpu",
                           source: input.guest.driverSource, fallbackDevice: "ramfb"),
            QTPPack.Driver(name: "virtio_balloon", kind: "balloon",
                           source: input.guest.driverSource, fallbackDevice: "none"),
        ]

        let config = QTPPack.Config(
            tcg: .init(tbSizeMB: tbSize, threading: "single"),
            cpu: .init(model: "max", vcpus: vcpus,
                       topology: .init(sockets: 1, cores: vcpus, threads: 1),
                       featuresEnable: [], featuresDisable: []),
            memory: .init(ramMB: ram, balloon: true,
                          balloonTargetMB: max(256, ram * 2 / 3 / 256 * 256),
                          prealloc: false,
                          hugepages: .init(mode: "off", sizeMB: nil)),
            display: .init(device: "virtio-gpu-pci", maxWidth: width,
                           maxHeight: height, refreshHzCap: refresh),
            disk: .init(interface: "virtio", cache: "writeback", aio: "threads",
                        format: "qcow2", clusterSizeKB: 64,
                        preallocation: "off", discard: "unmap",
                        detectZeroes: "off", queues: 1),
            network: .init(device: "virtio-net-pci", mtu: nil, queues: 1),
            input: .init(pointer: "usb-tablet"),
            io: .init(iothreads: 0),
            snapshot: .init(resume: "prefer", name: "qtp-boot",
                            invalidateOn: ["image-change", "config-change"]),
            drivers: .init(required: drivers),
            thermal: .init(
                steps: [
                    .init(name: "full", vcpusCap: nil,
                          resolutionScale: 1.0, refreshHzCap: refresh),
                    .init(name: "warm", vcpusCap: vcpus,
                          resolutionScale: 0.85, refreshHzCap: max(10, refresh * 2 / 3)),
                    .init(name: "hot", vcpusCap: 1,
                          resolutionScale: 0.7, refreshHzCap: max(10, refresh / 2)),
                    .init(name: "critical", vcpusCap: 1,
                          resolutionScale: 0.5, refreshHzCap: 10),
                ],
                curve: [
                    .init(afterSeconds: 300, step: 1, expectedState: "fair"),
                    .init(afterSeconds: 900, step: 2, expectedState: "serious"),
                ]))

        // All three standard modes are always emitted so a frontend/governor
        // can switch at runtime; the selected profile is the base config.
        let perfVCPUs = min(max(vcpus, vcpus + 1), max(1, host.processorCount))
        let batteryRAM = max(512, ram * 2 / 3 / 256 * 256)
        let modes: [String: QTPPack.Config] = [
            "performance": QTPPack.Config(
                cpu: .init(vcpus: perfVCPUs,
                           topology: .init(sockets: 1, cores: perfVCPUs, threads: 1)),
                display: .init(maxWidth: width, maxHeight: height,
                               refreshHzCap: max(refresh, 30))),
            "sustained": QTPPack.Config(
                cpu: .init(vcpus: max(1, vcpus - 1),
                           topology: .init(sockets: 1, cores: max(1, vcpus - 1), threads: 1)),
                display: .init(maxWidth: max(640, width * 4 / 5 / 8 * 8),
                               maxHeight: max(400, height * 4 / 5 / 8 * 8),
                               refreshHzCap: max(10, refresh * 2 / 3))),
            "battery": QTPPack.Config(
                cpu: .init(vcpus: 1,
                           topology: .init(sockets: 1, cores: 1, threads: 1)),
                memory: .init(ramMB: batteryRAM),
                display: .init(maxWidth: min(width, 1024),
                               maxHeight: min(height, 640),
                               refreshHzCap: 15)),
        ]

        let hostSlug = host.machineIdentifier
            .lowercased()
            .map { $0.isLetter || $0.isNumber ? $0 : "-" }
            .reduce(into: "") { acc, ch in
                if ch == "-" && acc.last == "-" { return }
                acc.append(ch)
            }
            .trimmingCharacters(in: CharacterSet(charactersIn: "-"))

        return QTPPack(
            format: "qtp-pack/1",
            id: "\(input.guest.id)__\(hostSlug.isEmpty ? "ios" : hostSlug)-\(input.profile.modeName)",
            version: "0.1.0",
            title: "\(input.guest.label) on \(host.modelName) (\(input.profile.label)) — generated, unmeasured",
            match: QTPPack.Match(
                guest: .init(arch: [input.guest.arch],
                             osFamily: [input.guest.osFamily],
                             workload: [input.workload]),
                host: .init(platform: ["ios"],
                            jitAvailable: input.jitAvailable,
                            thermalClass: [host.thermalClass]),
                exclude: .init(host: .init(ramMBBelow: ram))),
            config: config,
            modes: modes,
            rationale: [
                "guest.image": input.imageName.map { "Pack generated for image file \($0) found in the app Documents folder (no file picker). Guest preset was guessed from the filename; verify it matches the image." } ?? "No image file selected; guest preset chosen manually.",
                "tcg.tb_size_mb": "Starting hypothesis for the \(input.profile.label) profile; A/B measure per docs/BENCHMARKS.md. Not a claim.",
                "tcg.threading": "Single-thread TCG is the safe baseline where multi-thread support varies by build.",
                "cpu.vcpus": "Chosen in the generator; fewer vCPUs than host cores leaves headroom for host UI/I/O. To be measured.",
                "memory.ram_mb": "Chosen in the generator as a fraction of this host's \(host.physicalMemoryMB) MB RAM; resolver also clamps by host RAM.",
                "display.max_width": "Framebuffer cap hypothesis: smaller guest resolution reduces redraw cost on an interpreted GPU path. To be measured.",
                "display.refresh_hz_cap": "Hypothesis: interpreted display path cannot usefully exceed this; cap saves host redraw work. To be measured.",
                "disk.interface": "virtio where guest drivers exist; declared drivers carry fallbacks for guests that do not.",
                "drivers.required": "Declared only, never bundled. Source: \(input.guest.driverSource).",
                "input.pointer": "usb-tablet gives absolute pointer positioning on touch hosts.",
                "io.iothreads": "Zero until a frontend is known to support dedicated I/O threads on this host.",
                "snapshot.resume": "Resume from saved boot state where the frontend supports it; invalidated on image/config change. Unmeasured.",
                "thermal.curve": "Hypothesis heat curve, unmeasured. Governor calibration replaces it with this device's learned behaviour.",
            ],
            evidence: QTPPack.Evidence(
                status: "unmeasured",
                notes: "Generated by QTP Generator from user choices on \(host.modelName) (\(host.machineIdentifier)), iOS \(host.systemVersion). No benchmark has been run and no performance claim is made. Measure under docs/BENCHMARKS.md before publishing numbers."))
    }
}

// MARK: - qtp-pack/1 Codable types (subset copy; optionals are omitted, which
// the schema allows — every config field is optional).

struct QTPPack: Codable {
    var format: String
    var id: String
    var version: String
    var title: String
    var match: Match
    var config: Config
    var modes: [String: Config]?
    var rationale: [String: String]?
    var evidence: Evidence

    struct Match: Codable {
        var guest: Guest?
        var host: Host?
        var exclude: Exclude?
        struct Guest: Codable {
            var arch: [String]?
            var osFamily: [String]?
            var workload: [String]?
            enum CodingKeys: String, CodingKey {
                case arch, workload
                case osFamily = "os_family"
            }
        }
        struct Host: Codable {
            var platform: [String]?
            var chip: [String]?
            var jitAvailable: Bool?
            var thermalClass: [String]?
            enum CodingKeys: String, CodingKey {
                case platform, chip
                case jitAvailable = "jit_available"
                case thermalClass = "thermal_class"
            }
        }
        struct Exclude: Codable {
            var host: HostExclude?
            struct HostExclude: Codable {
                var ramMBBelow: Int?
                enum CodingKeys: String, CodingKey {
                    case ramMBBelow = "ram_mb_below"
                }
            }
        }
    }

    struct Evidence: Codable {
        var status: String
        var notes: String?
    }

    struct Driver: Codable {
        var name: String
        var kind: String?
        var source: String?
        var fallbackDevice: String?
        enum CodingKeys: String, CodingKey {
            case name, kind, source
            case fallbackDevice = "fallback_device"
        }
    }

    struct Config: Codable {
        var tcg: TCG?
        var cpu: CPU?
        var memory: Memory?
        var display: Display?
        var disk: Disk?
        var network: Network?
        var input: Input?
        var io: IO?
        var snapshot: Snapshot?
        var drivers: Drivers?
        var thermal: Thermal?

        struct TCG: Codable {
            var tbSizeMB: Int?
            var threading: String?
            var icountShift: Int?
            enum CodingKeys: String, CodingKey {
                case threading
                case tbSizeMB = "tb_size_mb"
                case icountShift = "icount_shift"
            }
        }
        struct CPU: Codable {
            var model: String?
            var vcpus: Int?
            var topology: Topology?
            var featuresEnable: [String]?
            var featuresDisable: [String]?
            enum CodingKeys: String, CodingKey {
                case model, vcpus, topology
                case featuresEnable = "features_enable"
                case featuresDisable = "features_disable"
            }
            struct Topology: Codable {
                var sockets: Int?
                var cores: Int?
                var threads: Int?
            }
        }
        struct Memory: Codable {
            var ramMB: Int?
            var balloon: Bool?
            var balloonTargetMB: Int?
            var prealloc: Bool?
            var hugepages: Hugepages?
            enum CodingKeys: String, CodingKey {
                case balloon, prealloc, hugepages
                case ramMB = "ram_mb"
                case balloonTargetMB = "balloon_target_mb"
            }
            struct Hugepages: Codable {
                var mode: String?
                var sizeMB: Int?
                enum CodingKeys: String, CodingKey {
                    case mode
                    case sizeMB = "size_mb"
                }
            }
        }
        struct Display: Codable {
            var device: String?
            var maxWidth: Int?
            var maxHeight: Int?
            var refreshHzCap: Int?
            enum CodingKeys: String, CodingKey {
                case device
                case maxWidth = "max_width"
                case maxHeight = "max_height"
                case refreshHzCap = "refresh_hz_cap"
            }
        }
        struct Disk: Codable {
            var interface: String?
            var cache: String?
            var aio: String?
            var format: String?
            var clusterSizeKB: Int?
            var preallocation: String?
            var discard: String?
            var detectZeroes: String?
            var queues: Int?
            enum CodingKeys: String, CodingKey {
                case interface, cache, aio, format, preallocation, discard, queues
                case clusterSizeKB = "cluster_size_kb"
                case detectZeroes = "detect_zeroes"
            }
        }
        struct Network: Codable {
            var device: String?
            var mtu: Int?
            var queues: Int?
        }
        struct Input: Codable {
            var pointer: String?
        }
        struct IO: Codable {
            var iothreads: Int?
        }
        struct Snapshot: Codable {
            var resume: String?
            var name: String?
            var invalidateOn: [String]?
            enum CodingKeys: String, CodingKey {
                case resume, name
                case invalidateOn = "invalidate_on"
            }
        }
        struct Drivers: Codable {
            var required: [Driver]?
        }
        struct Thermal: Codable {
            var steps: [Step]?
            var curve: [CurvePoint]?
            struct Step: Codable {
                var name: String
                var vcpusCap: Int?
                var resolutionScale: Double?
                var refreshHzCap: Int?
                enum CodingKeys: String, CodingKey {
                    case name
                    case vcpusCap = "vcpus_cap"
                    case resolutionScale = "resolution_scale"
                    case refreshHzCap = "refresh_hz_cap"
                }
            }
            struct CurvePoint: Codable {
                var afterSeconds: Double
                var step: Int
                var expectedState: String?
                enum CodingKeys: String, CodingKey {
                    case step
                    case afterSeconds = "after_seconds"
                    case expectedState = "expected_state"
                }
            }
        }
    }
}
