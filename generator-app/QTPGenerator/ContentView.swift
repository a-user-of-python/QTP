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

    @State private var shareURL: URL?
    @State private var showingShare = false
    @State private var errorMessage: String?

    private var guest: GuestPreset {
        GuestPreset.all.first { $0.id == guestID } ?? GuestPreset.all[0]
    }

    private var input: GeneratorInput {
        GeneratorInput(guest: guest, workload: workload, profile: profile,
                       ramMB: Int(ramMB), vcpus: Int(vcpus),
                       displayWidth: Int(displayWidth),
                       refreshHzCap: Int(refreshHzCap),
                       jitAvailable: jitAvailable, host: host)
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
                hostSection
                profileSection
                slidersSection
                if !warnings.isEmpty { warningsSection }
                generateSection
                previewSection
            }
            .navigationTitle("QTP Generator")
            .onAppear { applyDefaults() }
            .onChange(of: guestID) { _ in
                workload = guest.defaultWorkload
                applyDefaults()
            }
            .onChange(of: profile) { _ in applyDefaults() }
            .sheet(isPresented: $showingShare) {
                if let shareURL {
                    ActivityShareSheet(items: [shareURL])
                }
            }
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
                generateAndShare()
            } label: {
                Label("Generate .qtp pack", systemImage: "square.and.arrow.up")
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

    private func generateAndShare() {
        do {
            let data = try generator.encode(pack)
            let url = FileManager.default.temporaryDirectory
                .appendingPathComponent("\(pack.id).qtp")
            try data.write(to: url, options: .atomic)
            shareURL = url
            showingShare = true
        } catch {
            errorMessage = error.localizedDescription
        }
    }
}

private struct ActivityShareSheet: UIViewControllerRepresentable {
    let items: [Any]

    func makeUIViewController(context: Context) -> UIActivityViewController {
        UIActivityViewController(activityItems: items, applicationActivities: nil)
    }

    func updateUIViewController(_ controller: UIActivityViewController,
                                context: Context) {}
}
