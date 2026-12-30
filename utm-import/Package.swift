// swift-tools-version:5.9
import PackageDescription

// QTPUTMImport is Foundation-only so the Sources/ tree can also be
// copied straight into a UTM-class iOS app target without SPM.
let package = Package(
    name: "QTPUTMImport",
    products: [
        .library(name: "QTPUTMImport", targets: ["QTPUTMImport"])
    ],
    targets: [
        .target(name: "QTPUTMImport"),
        .testTarget(name: "QTPUTMImportTests",
                    dependencies: ["QTPUTMImport"]),
    ]
)
