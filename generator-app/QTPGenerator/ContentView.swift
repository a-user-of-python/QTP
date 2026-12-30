import SwiftUI
import UIKit

/// High-contrast, low-clutter generator form. System colours and Dynamic
/// Type at natural proportions; no custom tiny text.
struct ContentView: View {
    private let generator: PackGenerating = LocalPackGenerator()
    @State private var host = HostInfo.detect()

    @State private var guestID = GuestPreset.all[0].id
    @State private var workload = "desktop"
    @State private var profile: ThermalProfile = .balanced
    @State private var ramMB = 1536.0
    @State private var vcpus = 2.0
    @State private var displayWidth = 1280.0
    @State private var refreshHzCap = 30.0
    @State private var jitAvailable = false

    @State private var savedPacks: [SavedPack] = []
    @State private var images: [SavedPack] = []
    @State private var selectedImage: String?
    @State private var savedMessage: String?
    @State private var errorMessage: String?

    private var guest: GuestPreset {
        GuestPreset.all.first { $0.id == guestID } ?? GuestPreset.all[0]
    }

    private var input: GeneratorInput {
        GeneratorInput(guest: guest, workload: workload, profile: profile,
                       ramMB: Int(ramMB), vcpus: Int(vcpus),
                       displayWidth: Int(displayWidth),
                       refreshHzCap: Int(refreshHzCap),
                       jitAvailable: jitAvailable, host: host, imageName: selectedImage)
    }

    private var pack: QTPPack { generator.makePack(input) }

    private var previewJSON: String {
        guard let data = try? generator.encode(pack),
              let text = String(data: data, encoding: .utf8) else {
            return "Preview unavailable."
        }
        return text
    }

    private var warnings: [String] {
        var out: [String] = []
        if Int(ramMB) > host.physicalMemoryMB / 2 {
            out.append("Guest RAM is over half of this device's RAM. The host may kill the VM under memory pressure.")
        }
        if Int(vcpus) >= host.processorCount {
            out.append("vCPUs use every host core. The host UI and I/O get no headroom.")
        }
        if host.screenPixelWidth > 0 && Int(displayWidth) > host.screenPixelWidth {
            out.append("Display width is wider than this screen's \(host.screenPixelWidth) pixels.")
        }
        if guest.arch == "x86_64" {
            out.append("x86_64 guest on an ARM host is full emulation. Expect it to be slow; this pack makes no speed claim.")
        }
        return out
    }

    var body: some View {
        NavigationStack {
            Form {
                guestSection
                imagesSection
                hostSection
                profileSection
                slidersSection
                if !warnings.isEmpty { warningsSection }
                generateSection
                savedSection
                previewSection
            }
            .navigationTitle("QTP Generator")
            .onAppear { applyDefaults(); refreshSavedPacks(); refreshImages() }
            .onChange(of: guestID) { _ in
                workload = guest.defaultWorkload
                applyDefaults()
            }
            .onChange(of: profile) { _ in applyDefaults() }
            .alert("Could not generate pack",
                   isPresented: Binding(get: { errorMessage != nil },
                                        set: { if !$0 { errorMessage = nil } })) {
                Button("OK", role: .cancel) { errorMessage = nil }
            } message: {
                Text(errorMessage ?? "")
            }
        }
    }

    // MARK: - Sections

    private var guestSection: some View {
        Section("Guest") {
            Picker("Guest OS", selection: $guestID) {
                ForEach(GuestPreset.all) { preset in
                    Text(preset.label).tag(preset.id)
                }
            }
            Picker("Workload", selection: $workload) {
                Text("Desktop").tag("desktop")
                Text("Server").tag("server")
                Text("SBC image").tag("sbc-image")
                Text("Retro").tag("retro")
            }
        }
    }

    /// OS choices from image files already in Documents. No file picker:
    /// copy ISO/disk images into Files \u{2192} On My iPhone \u{2192} QTP Generator
    /// (modded UTM does the same scan in its own Documents folder; apps
    /// cannot read each other's folders).
    private var imagesSection: some View {
        Section("OS images in Documents") {
            if images.isEmpty {
                Text("No ISO/disk images found. Copy .iso/.img/.qcow2/.vhd/.vhdx/.vmdk files into Files \u{2192} On My iPhone \u{2192} QTP Generator, then Refresh.")
                    .foregroundStyle(.secondary)
            } else {
                ForEach(images) { item in
                    Button {
                        selectImage(item)
                    } label: {
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(item.name).fontWeight(.semibold)
                                Text("\(item.sizeText) \u{00B7} guessed: \(Self.guessPreset(for: item.name).label)")
                                    .foregroundStyle(.secondary)
                            }
                            Spacer()
                            if selectedImage == item.name {
                                Image(systemName: "checkmark.circle.fill")
                            }
                        }
                    }
                }
            }
            Button {
                refreshImages()
            } label: {
                Label("Refresh images", systemImage: "arrow.clockwise")
            }
        }
    }

    private var hostSection: some View {
        Section("This device (auto-detected)") {
            LabeledContent("Device", value: "\(host.modelName) (\(host.machineIdentifier))")
            LabeledContent("System", value: "iOS \(host.systemVersion)")
            LabeledContent("RAM", value: "\(host.physicalMemoryMB) MB")
            LabeledContent("CPU cores", value: "\(host.processorCount)")
            if host.screenPixelWidth > 0 {
                LabeledContent("Display",
                               value: "\(host.screenPixelWidth)×\(host.screenPixelHeight) px, up to \(host.maxRefreshHz) Hz")
            }
            LabeledContent("Thermal state now", value: host.thermalStateLabel)
            Toggle("JIT available (e.g. UTM full)", isOn: $jitAvailable)
            Text("Off for UTM SE / interpreter. Only turn this on if your frontend really has JIT on this device.")
                .foregroundStyle(.secondary)
        }
    }

    private var profileSection: some View {
        Section("Thermal profile") {
            Picker("Profile", selection: $profile) {
                ForEach(ThermalProfile.allCases) { item in
                    Text(item.label).tag(item)
                }
            }
            .pickerStyle(.segmented)
            Text(profile.summary)
                .foregroundStyle(.secondary)
            Text("Changing guest or profile resets the sliders below to that profile's defaults.")
                .foregroundStyle(.secondary)
        }
    }

    private var slidersSection: some View {
        Section("Guest resources") {
            sliderRow(title: "RAM", value: $ramMB,
                      range: 256...Double(host.maxGuestRAMMB), step: 256,
                      valueText: "\(Int(ramMB)) MB")
            sliderRow(title: "vCPUs", value: $vcpus,
                      range: 1...Double(host.maxGuestVCPUs), step: 1,
                      valueText: "\(Int(vcpus))")
            sliderRow(title: "Display width", value: $displayWidth,
                      range: 640...2560, step: 64,
                      valueText: "\(Int(displayWidth))×\(displayHeight) px")
            sliderRow(title: "Refresh cap", value: $refreshHzCap,
                      range: 10...60, step: 5,
                      valueText: "\(Int(refreshHzCap)) Hz")
        }
    }

    private var displayHeight: Int {
        max(400, (Int(displayWidth) * 5 / 8 / 8) * 8)
    }

    private func sliderRow(title: String, value: Binding<Double>,
                           range: ClosedRange<Double>, step: Double,
                           valueText: String) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(title)
                Spacer()
                Text(valueText)
                    .fontWeight(.semibold)
                    .monospacedDigit()
            }
            Slider(value: value, in: range, step: step)
                .accessibilityLabel(title)
                .accessibilityValue(valueText)
        }
        .padding(.vertical, 2)
    }

    private var warningsSection: some View {
        Section("Check these") {
            ForEach(warnings, id: \.self) { warning in
                Label(warning, systemImage: "exclamationmark.triangle.fill")
            }
        }
    }

    private var generateSection: some View {
        Section {
            Button {
                generateAndSave()
            } label: {
                Label("Generate .qtp pack", systemImage: "tray.and.arrow.down.fill")
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.large)

            Button {
                UIPasteboard.general.string = previewJSON
            } label: {
                Label("Copy pack JSON", systemImage: "doc.on.doc")
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.bordered)
            .controlSize(.large)

            Text("Packs are unmeasured hypotheses (evidence: unmeasured). No speed claim is made until benchmarked.")
                .foregroundStyle(.secondary)
        }
    }

    private var savedSection: some View {
        Section("Saved packs (Files \u{2192} On My iPhone \u{2192} QTP Generator)") {
            if let savedMessage {
                Label(savedMessage, systemImage: "checkmark.circle.fill")
            }
            if savedPacks.isEmpty {
                Text("No packs saved yet. Generate one above; it is written straight to this app's Documents folder \u{2014} no file picker or share sheet.")
                    .foregroundStyle(.secondary)
            } else {
                ForEach(savedPacks) { item in
                    VStack(alignment: .leading, spacing: 2) {
                        Text(item.name).fontWeight(.semibold)
                        Text("\(item.sizeText) \u{00B7} \(item.modifiedText)")
                            .foregroundStyle(.secondary)
                    }
                }
                .onDelete { offsets in
                    for index in offsets {
                        try? FileManager.default.removeItem(at: savedPacks[index].url)
                    }
                    refreshSavedPacks()
                }
            }
            Button {
                refreshSavedPacks()
            } label: {
                Label("Refresh list", systemImage: "arrow.clockwise")
            }
        }
    }

    private var previewSection: some View {
        Section("Pack preview (qtp-pack/1)") {
            Text(previewJSON)
                .font(.system(.footnote, design: .monospaced))
                .textSelection(.enabled)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    // MARK: - Logic

    private func applyDefaults() {
        host = HostInfo.detect()
        let baseRAM = min(guest.defaultRAMMB, host.maxGuestRAMMB)
        switch profile {
        case .performance:
            ramMB = Double(baseRAM)
            vcpus = Double(min(3, host.maxGuestVCPUs))
            displayWidth = 1600
            refreshHzCap = 60
        case .balanced:
            ramMB = Double(baseRAM)
            vcpus = Double(min(2, host.maxGuestVCPUs))
            displayWidth = 1280
            refreshHzCap = 30
        case .battery:
            ramMB = Double(max(512, baseRAM * 2 / 3 / 256 * 256))
            vcpus = 1
            displayWidth = 1024
            refreshHzCap = 15
        }
        if guest.defaultWorkload == "server" && profile != .performance {
            displayWidth = 1024
            refreshHzCap = min(refreshHzCap, 20)
        }
    }

    private func selectImage(_ item: SavedPack) {
        selectedImage = item.name
        guestID = Self.guessPreset(for: item.name).id
    }

    static func guessPreset(for filename: String) -> GuestPreset {
        let name = filename.lowercased()
        let x86 = name.contains("x86_64") || name.contains("amd64") || name.contains("x64")
        let arch = x86 ? "x86_64" : "arm64"
        let family: String
        if name.contains("win") { family = "windows" }
        else if name.contains("ubuntu") { family = "ubuntu" }
        else if name.contains("fedora") { family = "fedora" }
        else if name.contains("alpine") { family = "alpine" }
        else { family = "debian" }
        if let match = GuestPreset.all.first(where: { $0.id == "\(family)-\(arch)" }) {
            return match
        }
        if family == "windows" {
            return GuestPreset.all.first { $0.id == "windows11-arm64" } ?? GuestPreset.all[0]
        }
        return GuestPreset.all.first { $0.id == "debian-\(arch)" } ?? GuestPreset.all[0]
    }

    private func refreshImages() {
        let exts: Set<String> = ["iso", "img", "qcow2", "vhd", "vhdx", "vmdk", "dmg", "utm", "raw", "vdi"]
        guard let dir = try? Self.documentsDirectory(),
              let urls = try? FileManager.default.contentsOfDirectory(
                at: dir, includingPropertiesForKeys: [.fileSizeKey, .contentModificationDateKey],
                options: [.skipsHiddenFiles]) else {
            images = []
            return
        }
        images = urls
            .filter { exts.contains($0.pathExtension.lowercased()) }
            .map { url in
                let values = try? url.resourceValues(forKeys: [.fileSizeKey, .contentModificationDateKey])
                return SavedPack(url: url, size: values?.fileSize ?? 0,
                                 modified: values?.contentModificationDate ?? .distantPast)
            }
            .sorted { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
    }

    /// Save straight into the app Documents folder. The signing profile
    /// has no file-picker permission, so no picker/share sheet is used.
    /// UIFileSharingEnabled + LSSupportsOpeningDocumentsInPlace (Info.plist)
    /// make Documents visible in the Files app.
    private func generateAndSave() {
        do {
            let data = try generator.encode(pack)
            let dir = try Self.documentsDirectory()
            let url = dir.appendingPathComponent("\(pack.id).qtp")
            try data.write(to: url, options: .atomic)
            savedMessage = "Saved \(url.lastPathComponent) to Files \u{2192} On My iPhone \u{2192} QTP Generator"
            refreshSavedPacks()
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    static func documentsDirectory() throws -> URL {
        try FileManager.default.url(for: .documentDirectory, in: .userDomainMask,
                                    appropriateFor: nil, create: true)
    }

    private func refreshSavedPacks() {
        guard let dir = try? Self.documentsDirectory(),
              let urls = try? FileManager.default.contentsOfDirectory(
                at: dir, includingPropertiesForKeys: [.fileSizeKey, .contentModificationDateKey],
                options: [.skipsHiddenFiles]) else {
            savedPacks = []
            return
        }
        savedPacks = urls
            .filter { $0.pathExtension.lowercased() == "qtp" }
            .map { url in
                let values = try? url.resourceValues(forKeys: [.fileSizeKey, .contentModificationDateKey])
                return SavedPack(url: url,
                                 size: values?.fileSize ?? 0,
                                 modified: values?.contentModificationDate ?? .distantPast)
            }
            .sorted { $0.modified > $1.modified }
    }
}

private struct SavedPack: Identifiable {
    let url: URL
    let size: Int
    let modified: Date
    var id: URL { url }
    var name: String { url.lastPathComponent }
    var sizeText: String {
        ByteCountFormatter.string(fromByteCount: Int64(size), countStyle: .file)
    }
    var modifiedText: String {
        modified.formatted(date: .abbreviated, time: .shortened)
    }
}
