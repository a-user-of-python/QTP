// swift-tools-version: 5.9
import PackageDescription

// QTP generator core: device detection, guest profiles, qtp-pack/1 pack
// generation, thermal-governor profiles, per-device calibration sidecar.
// Foundation only, no dependencies, so a frontend (generator app, UTM-class
// importer) can embed it without dragging anything else in.
let package = Package(
    name: "QTPGeneratorCore",
    platforms: [.iOS(.v15), .macOS(.v12)],
    products: [
        .library(name: "QTPGeneratorCore", targets: ["QTPGeneratorCore"])
    ],
    targets: [
        .target(name: "QTPGeneratorCore"),
        .testTarget(name: "QTPGeneratorCoreTests",
                    dependencies: ["QTPGeneratorCore"])
    ]
)
