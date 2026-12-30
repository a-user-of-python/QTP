import Foundation

/// Nominal host description derived from a model identifier such as
/// "iPhone17,1". The table is nominal: a frontend probe (physical RAM,
/// processor count, display) always wins over it via `ProbeOverrides`.
public struct DeviceProfile: Equatable {
    public var identifier: String
    public var marketingName: String
    /// Pack match slug, e.g. "apple-a18-pro". Nil for unknown devices, in
    /// which case generated packs omit the chip match entirely.
    public var chip: String?
    public var ramMB: Int
    public var perfCores: Int
    public var efficiencyCores: Int
    public var displayWidthPx: Int
    public var displayHeightPx: Int
    public var displayRefreshHz: Int
    /// "phone" or "tablet" (pack `match.host.thermal_class`).
    public var thermalClass: String
    public var platform: String
    /// False for the unknown-device fallback profile.
    public var known: Bool

    public init(identifier: String, marketingName: String, chip: String?,
                ramMB: Int, perfCores: Int, efficiencyCores: Int,
                displayWidthPx: Int, displayHeightPx: Int,
                displayRefreshHz: Int, thermalClass: String,
                platform: String = "ios", known: Bool = true) {
        self.identifier = identifier
        self.marketingName = marketingName
        self.chip = chip
        self.ramMB = ramMB
        self.perfCores = perfCores
        self.efficiencyCores = efficiencyCores
        self.displayWidthPx = displayWidthPx
        self.displayHeightPx = displayHeightPx
        self.displayRefreshHz = displayRefreshHz
        self.thermalClass = thermalClass
        self.platform = platform
        self.known = known
    }

    public var totalCores: Int { perfCores + efficiencyCores }

    /// Lowercase hyphen slug used in pack ids, e.g. "iphone17-1".
    public var slug: String {
        var out = ""
        for scalar in identifier.lowercased().unicodeScalars {
            if CharacterSet.alphanumerics.contains(scalar) {
                out.unicodeScalars.append(scalar)
            } else if !out.isEmpty && !out.hasSuffix("-") {
                out.append("-")
            }
        }
        while out.hasSuffix("-") { out.removeLast() }
        return out
    }
}

/// Measured values from the frontend that override the nominal table.
public struct ProbeOverrides {
    public var ramMB: Int?
    public var perfCores: Int?
    public var efficiencyCores: Int?
    public var displayWidthPx: Int?
    public var displayHeightPx: Int?
    public var displayRefreshHz: Int?

    public init(ramMB: Int? = nil, perfCores: Int? = nil,
                efficiencyCores: Int? = nil, displayWidthPx: Int? = nil,
                displayHeightPx: Int? = nil, displayRefreshHz: Int? = nil) {
        self.ramMB = ramMB
        self.perfCores = perfCores
        self.efficiencyCores = efficiencyCores
        self.displayWidthPx = displayWidthPx
        self.displayHeightPx = displayHeightPx
        self.displayRefreshHz = displayRefreshHz
    }
}

public enum DeviceCatalog {
    private static func iphone(_ id: String, _ name: String, _ chip: String,
                               _ ramGB: Int, _ w: Int, _ h: Int,
                               _ hz: Int) -> DeviceProfile {
        DeviceProfile(identifier: id, marketingName: name, chip: chip,
                      ramMB: ramGB * 1024, perfCores: 2, efficiencyCores: 4,
                      displayWidthPx: w, displayHeightPx: h,
                      displayRefreshHz: hz, thermalClass: "phone")
    }

    private static func ipad(_ id: String, _ name: String, _ chip: String,
                             _ ramGB: Int, _ perf: Int, _ eff: Int,
                             _ w: Int, _ h: Int, _ hz: Int) -> DeviceProfile {
        DeviceProfile(identifier: id, marketingName: name, chip: chip,
                      ramMB: ramGB * 1024, perfCores: perf,
                      efficiencyCores: eff, displayWidthPx: w,
                      displayHeightPx: h, displayRefreshHz: hz,
                      thermalClass: "tablet")
    }

    /// Nominal table for recent devices. RAM is the base configuration
    /// where a model ships in multiple RAM tiers (iPad Pro); a runtime
    /// probe overrides. M4 iPad Pro low-storage tiers are 9-core (3P+6E);
    /// the table uses the 10-core nominal and the probe is authoritative.
    public static let all: [DeviceProfile] = [
        // iPhone 13 / SE (3rd gen) / 14 -- A15
        iphone("iPhone14,2", "iPhone 13 Pro", "apple-a15", 6, 1170, 2532, 120),
        iphone("iPhone14,3", "iPhone 13 Pro Max", "apple-a15", 6, 1284, 2778, 120),
        iphone("iPhone14,4", "iPhone 13 mini", "apple-a15", 4, 1080, 2340, 60),
        iphone("iPhone14,5", "iPhone 13", "apple-a15", 4, 1170, 2532, 60),
        iphone("iPhone14,6", "iPhone SE (3rd generation)", "apple-a15", 4, 750, 1334, 60),
        iphone("iPhone14,7", "iPhone 14", "apple-a15", 6, 1170, 2532, 60),
        iphone("iPhone14,8", "iPhone 14 Plus", "apple-a15", 6, 1284, 2778, 60),
        // iPhone 14 Pro / 15 -- A16
        iphone("iPhone15,2", "iPhone 14 Pro", "apple-a16", 6, 1179, 2556, 120),
        iphone("iPhone15,3", "iPhone 14 Pro Max", "apple-a16", 6, 1290, 2796, 120),
        iphone("iPhone15,4", "iPhone 15", "apple-a16", 6, 1179, 2556, 60),
        iphone("iPhone15,5", "iPhone 15 Plus", "apple-a16", 6, 1290, 2796, 60),
        // iPhone 15 Pro -- A17 Pro
        iphone("iPhone16,1", "iPhone 15 Pro", "apple-a17-pro", 8, 1179, 2556, 120),
        iphone("iPhone16,2", "iPhone 15 Pro Max", "apple-a17-pro", 8, 1290, 2796, 120),
        // iPhone 16 family -- A18 / A18 Pro
        iphone("iPhone17,1", "iPhone 16 Pro", "apple-a18-pro", 8, 1206, 2622, 120),
        iphone("iPhone17,2", "iPhone 16 Pro Max", "apple-a18-pro", 8, 1320, 2868, 120),
        iphone("iPhone17,3", "iPhone 16", "apple-a18", 8, 1179, 2556, 60),
        iphone("iPhone17,4", "iPhone 16 Plus", "apple-a18", 8, 1290, 2796, 60),
        iphone("iPhone17,5", "iPhone 16e", "apple-a18", 8, 1170, 2532, 60),
        // iPad mini / Air
        ipad("iPad14,1", "iPad mini (6th generation)", "apple-a15", 4, 2, 4, 1488, 2266, 60),
        ipad("iPad14,2", "iPad mini (6th generation)", "apple-a15", 4, 2, 4, 1488, 2266, 60),
        ipad("iPad13,16", "iPad Air (5th generation)", "apple-m1", 8, 4, 4, 1640, 2360, 60),
        ipad("iPad13,17", "iPad Air (5th generation)", "apple-m1", 8, 4, 4, 1640, 2360, 60),
        ipad("iPad14,8", "iPad Air 11-inch (M2)", "apple-m2", 8, 4, 4, 1640, 2360, 60),
        ipad("iPad14,9", "iPad Air 11-inch (M2)", "apple-m2", 8, 4, 4, 1640, 2360, 60),
        ipad("iPad14,10", "iPad Air 13-inch (M2)", "apple-m2", 8, 4, 4, 2048, 2732, 60),
        ipad("iPad14,11", "iPad Air 13-inch (M2)", "apple-m2", 8, 4, 4, 2048, 2732, 60),
        ipad("iPad15,3", "iPad Air 11-inch (M3)", "apple-m3", 8, 4, 4, 1640, 2360, 60),
        ipad("iPad15,4", "iPad Air 11-inch (M3)", "apple-m3", 8, 4, 4, 1640, 2360, 60),
        ipad("iPad15,5", "iPad Air 13-inch (M3)", "apple-m3", 8, 4, 4, 2048, 2732, 60),
        ipad("iPad15,6", "iPad Air 13-inch (M3)", "apple-m3", 8, 4, 4, 2048, 2732, 60),
        // iPad Pro
        ipad("iPad13,4", "iPad Pro 11-inch (M1)", "apple-m1", 8, 4, 4, 1668, 2388, 120),
        ipad("iPad13,5", "iPad Pro 11-inch (M1)", "apple-m1", 8, 4, 4, 1668, 2388, 120),
        ipad("iPad13,6", "iPad Pro 11-inch (M1)", "apple-m1", 8, 4, 4, 1668, 2388, 120),
        ipad("iPad13,7", "iPad Pro 11-inch (M1)", "apple-m1", 8, 4, 4, 1668, 2388, 120),
        ipad("iPad13,8", "iPad Pro 12.9-inch (M1)", "apple-m1", 8, 4, 4, 2048, 2732, 120),
        ipad("iPad13,9", "iPad Pro 12.9-inch (M1)", "apple-m1", 8, 4, 4, 2048, 2732, 120),
        ipad("iPad13,10", "iPad Pro 12.9-inch (M1)", "apple-m1", 8, 4, 4, 2048, 2732, 120),
        ipad("iPad13,11", "iPad Pro 12.9-inch (M1)", "apple-m1", 8, 4, 4, 2048, 2732, 120),
        ipad("iPad14,3", "iPad Pro 11-inch (M2)", "apple-m2", 8, 4, 4, 1668, 2388, 120),
        ipad("iPad14,4", "iPad Pro 11-inch (M2)", "apple-m2", 8, 4, 4, 1668, 2388, 120),
        ipad("iPad14,5", "iPad Pro 12.9-inch (M2)", "apple-m2", 8, 4, 4, 2048, 2732, 120),
        ipad("iPad14,6", "iPad Pro 12.9-inch (M2)", "apple-m2", 8, 4, 4, 2048, 2732, 120),
        ipad("iPad16,3", "iPad Pro 11-inch (M4)", "apple-m4", 8, 4, 6, 1668, 2420, 120),
        ipad("iPad16,4", "iPad Pro 11-inch (M4)", "apple-m4", 8, 4, 6, 1668, 2420, 120),
        ipad("iPad16,5", "iPad Pro 13-inch (M4)", "apple-m4", 8, 4, 6, 2064, 2752, 120),
        ipad("iPad16,6", "iPad Pro 13-inch (M4)", "apple-m4", 8, 4, 6, 2064, 2752, 120)
    ]

    private static let byIdentifier: [String: DeviceProfile] =
        Dictionary(uniqueKeysWithValues: all.map { ($0.identifier, $0) })

    /// Map a model identifier to a profile. Unknown identifiers never
    /// fail: they fall back to a conservative profile (chip unknown, so
    /// generated packs omit the chip match) whose thermal class follows
    /// the identifier family. Probe overrides always win over the table.
    public static func detect(identifier: String,
                              probe: ProbeOverrides = ProbeOverrides())
        -> DeviceProfile {
        let ident = identifier.trimmingCharacters(in: .whitespaces)
        var device: DeviceProfile
        if let known = byIdentifier[ident] {
            device = known
        } else if ident.lowercased().hasPrefix("ipad") {
            device = DeviceProfile(
                identifier: ident.isEmpty ? "iPad-unknown" : ident,
                marketingName: "Unknown iPad", chip: nil, ramMB: 4096,
                perfCores: 2, efficiencyCores: 4, displayWidthPx: 1640,
                displayHeightPx: 2360, displayRefreshHz: 60,
                thermalClass: "tablet", known: false)
        } else {
            device = DeviceProfile(
                identifier: ident.isEmpty ? "iPhone-unknown" : ident,
                marketingName: "Unknown iPhone-class device", chip: nil,
                ramMB: 4096, perfCores: 2, efficiencyCores: 4,
                displayWidthPx: 1170, displayHeightPx: 2532,
                displayRefreshHz: 60, thermalClass: "phone", known: false)
        }
        if let v = probe.ramMB { device.ramMB = v }
        if let v = probe.perfCores { device.perfCores = v }
        if let v = probe.efficiencyCores { device.efficiencyCores = v }
        if let v = probe.displayWidthPx { device.displayWidthPx = v }
        if let v = probe.displayHeightPx { device.displayHeightPx = v }
        if let v = probe.displayRefreshHz { device.displayRefreshHz = v }
        return device
    }
}
