import Foundation
#if canImport(UIKit)
import UIKit
#endif

/// Auto-detected host facts shown in the UI and used for sane defaults.
/// Only values the system actually reports are used; the chip is not guessed
/// from the model identifier, so `match.host.chip` is left out of packs.
struct HostInfo {
    var modelName: String          // e.g. "iPhone" / "iPad" (UIDevice.model)
    var machineIdentifier: String  // e.g. "iPhone16,1"
    var systemVersion: String
    var physicalMemoryMB: Int
    var processorCount: Int
    var screenPixelWidth: Int
    var screenPixelHeight: Int
    var screenScale: Double
    var maxRefreshHz: Int
    var thermalClass: String       // "phone" or "tablet"
    var thermalStateLabel: String

    static func detect() -> HostInfo {
        let info = ProcessInfo.processInfo
        var machine = "unknown"
        var systemInfo = utsname()
        if uname(&systemInfo) == 0 {
            machine = withUnsafePointer(to: &systemInfo.machine) { ptr in
                ptr.withMemoryRebound(to: CChar.self, capacity: 1) {
                    String(cString: $0)
                }
            }
        }
        #if canImport(UIKit)
        let device = UIDevice.current
        let screen = UIScreen.main
        let pixels = screen.nativeBounds
        let isPad = device.userInterfaceIdiom == .pad
        return HostInfo(
            modelName: device.model,
            machineIdentifier: machine,
            systemVersion: device.systemVersion,
            physicalMemoryMB: Int(info.physicalMemory / (1024 * 1024)),
            processorCount: info.processorCount,
            screenPixelWidth: Int(pixels.width),
            screenPixelHeight: Int(pixels.height),
            screenScale: Double(screen.nativeScale),
            maxRefreshHz: screen.maximumFramesPerSecond,
            thermalClass: isPad ? "tablet" : "phone",
            thermalStateLabel: label(for: info.thermalState))
        #else
        return HostInfo(
            modelName: "Unknown", machineIdentifier: machine,
            systemVersion: info.operatingSystemVersionString,
            physicalMemoryMB: Int(info.physicalMemory / (1024 * 1024)),
            processorCount: info.processorCount,
            screenPixelWidth: 0, screenPixelHeight: 0, screenScale: 1,
            maxRefreshHz: 60, thermalClass: "phone",
            thermalStateLabel: label(for: info.thermalState))
        #endif
    }

    private static func label(for state: ProcessInfo.ThermalState) -> String {
        switch state {
        case .nominal: return "Nominal"
        case .fair: return "Fair"
        case .serious: return "Serious"
        case .critical: return "Critical"
        @unknown default: return "Unknown"
        }
    }

    /// Sane slider ceiling: at most ~75% of host RAM, rounded to 256 MB,
    /// at least 1024 MB so the slider always has a usable range.
    var maxGuestRAMMB: Int {
        max(1024, (physicalMemoryMB * 3 / 4 / 256) * 256)
    }

    var maxGuestVCPUs: Int {
        max(1, min(8, processorCount))
    }
}
