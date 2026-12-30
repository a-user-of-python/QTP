import Foundation

public enum GeneratorError: Error, Equatable {
    /// No honest pack can be generated for this pairing (message says why).
    case cannotGenerate(String)
    case unknownGuest(String)
    case unknownGovernorMode(String)
}

/// Declared, never bundled: name/kind/source/fallback only. A pack carries
/// no driver blobs, URLs, or paths; validation rejects them.
public struct DriverDeclaration: Equatable {
    public var name: String
    /// virtio-net | virtio-blk | virtio-gpu | balloon | other
    public var kind: String
    /// guest-bundled | user-supplied | frontend-provided
    public var source: String
    public var fallbackDevice: String

    public init(name: String, kind: String, source: String,
                fallbackDevice: String) {
        self.name = name
        self.kind = kind
        self.source = source
        self.fallbackDevice = fallbackDevice
    }

    public var packDictionary: [String: Any] {
        ["name": name, "kind": kind, "source": source,
         "fallback_device": fallbackDevice]
    }

    public static func virtioSet(source: String) -> [DriverDeclaration] {
        [
            DriverDeclaration(name: "virtio_net", kind: "virtio-net",
                              source: source, fallbackDevice: "e1000"),
            DriverDeclaration(name: "virtio_blk", kind: "virtio-blk",
                              source: source, fallbackDevice: "ide-hd"),
            DriverDeclaration(name: "virtio_gpu", kind: "virtio-gpu",
                              source: source, fallbackDevice: "ramfb"),
            DriverDeclaration(name: "virtio_balloon", kind: "balloon",
                              source: source, fallbackDevice: "none")
        ]
    }
}

public struct GuestProfile: Equatable {
    public var id: String
    public var title: String
    public var arch: String          // "aarch64" | "x86_64"
    public var osFamily: String      // "windows" | "linux"
    public var workloads: [String]
    public var minRamMB: Int
    public var preferredRamMB: Int
    public var maxRamMB: Int
    public var preferredVcpus: Int
    public var maxVcpus: Int
    public var displayMaxWidth: Int
    public var displayMaxHeight: Int
    public var drivers: [DriverDeclaration]
    /// Relative sustained-load factor used only to shift the hypothesised
    /// heat curve earlier/later (1.0 = baseline). Not a measured quantity.
    public var thermalLoad: Double
    public var notes: String
}

public enum GuestProfiles {
    public static let all: [GuestProfile] = [
        GuestProfile(
            id: "windows-11-arm64", title: "Windows 11 ARM64",
            arch: "aarch64", osFamily: "windows", workloads: ["desktop"],
            minRamMB: 4096, preferredRamMB: 6144, maxRamMB: 8192,
            preferredVcpus: 4, maxVcpus: 6,
            displayMaxWidth: 1920, displayMaxHeight: 1200,
            // virtio-win drivers are user-supplied; the pack only declares
            // the need and the emulated fallback for each device.
            drivers: DriverDeclaration.virtioSet(source: "user-supplied"),
            thermalLoad: 1.25,
            notes: "Windows desktop workload; virtio drivers declared as "
                + "user-supplied, never bundled."),
        GuestProfile(
            id: "linux-arm64-desktop", title: "Linux ARM64 desktop",
            arch: "aarch64", osFamily: "linux",
            workloads: ["desktop", "sbc-image"],
            minRamMB: 1024, preferredRamMB: 3072, maxRamMB: 6144,
            preferredVcpus: 4, maxVcpus: 6,
            displayMaxWidth: 1920, displayMaxHeight: 1200,
            drivers: DriverDeclaration.virtioSet(source: "guest-bundled"),
            thermalLoad: 1.0,
            notes: "Mainline Linux arm64 ships virtio drivers."),
        GuestProfile(
            id: "linux-arm64-server", title: "Linux ARM64 server (headless)",
            arch: "aarch64", osFamily: "linux", workloads: ["server"],
            minRamMB: 512, preferredRamMB: 2048, maxRamMB: 4096,
            preferredVcpus: 2, maxVcpus: 4,
            displayMaxWidth: 1280, displayMaxHeight: 800,
            drivers: [
                DriverDeclaration(name: "virtio_net", kind: "virtio-net",
                                  source: "guest-bundled",
                                  fallbackDevice: "e1000"),
                DriverDeclaration(name: "virtio_blk", kind: "virtio-blk",
                                  source: "guest-bundled",
                                  fallbackDevice: "ide-hd"),
                DriverDeclaration(name: "virtio_balloon", kind: "balloon",
                                  source: "guest-bundled",
                                  fallbackDevice: "none")
            ],
            thermalLoad: 0.8,
            notes: "Headless: display cap is a console framebuffer only."),
        GuestProfile(
            id: "linux-arm64-sbc", title: "Linux ARM64 SBC image",
            arch: "aarch64", osFamily: "linux", workloads: ["sbc-image"],
            minRamMB: 512, preferredRamMB: 1536, maxRamMB: 4096,
            preferredVcpus: 2, maxVcpus: 4,
            displayMaxWidth: 1280, displayMaxHeight: 800,
            drivers: DriverDeclaration.virtioSet(source: "guest-bundled"),
            thermalLoad: 0.8,
            notes: "Single-board-computer image run as a VM guest."),
        GuestProfile(
            id: "linux-x86_64-desktop",
            title: "Linux x86_64 desktop (emulated)",
            arch: "x86_64", osFamily: "linux", workloads: ["desktop"],
            minRamMB: 2048, preferredRamMB: 4096, maxRamMB: 6144,
            preferredVcpus: 2, maxVcpus: 4,
            displayMaxWidth: 1280, displayMaxHeight: 800,
            drivers: DriverDeclaration.virtioSet(source: "guest-bundled"),
            thermalLoad: 1.5,
            notes: "Cross-architecture emulation on an ARM host; sizing is "
                + "deliberately conservative and unmeasured.")
    ]

    public static func profile(id: String) throws -> GuestProfile {
        guard let guest = all.first(where: { $0.id == id }) else {
            throw GeneratorError.unknownGuest(id)
        }
        return guest
    }
}
