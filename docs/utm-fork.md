# UTM Fork Plan — `.qtp` Pack Import for UTM on iOS

Status: **plan only.** No UTM code is vendored into this repository by this
document, no fork has been created yet, and no build has been run. Every
UTM file/field named below was read as text from upstream
`utmapp/UTM` at commit `3d4b8d8cb1ce93a8b1a9610695c12487685f0c15`
(`MARKETING_VERSION = 5.0.9`, `CURRENT_PROJECT_VERSION = 132` in
`Build.xcconfig`, read 2026-12-30). Upstream moves fast; re-verify each
hook point against the exact commit the fork is cut from before writing
code. Nothing here is legal advice; §8 is an engineering checklist, not a
license opinion.

QTP side of the contract is already fixed and is not reopened here:

- Pack format `qtp-pack/1` (`docs/PACK-FORMAT.md`,
  `schema/qtp-pack.schema.json`): `match` / `config` / `modes` /
  `rationale` / `evidence`, declarative JSON, data not code.
- Resolver semantics (`docs/RESOLVER.md`, `qtp/resolver.py`): validate,
  match/score, merge `defaults < pack < mode < user`, clamp with an
  explanation for every clamp/downgrade, render argv + explanation.
- Thermal governor (`docs/THERMAL-GOVERNOR.md`, `qtp/thermal.py`):
  step ladder + heat curve in the pack, user mode
  performance/balanced/battery, per-device calibration learned on the
  device and never shipped in a pack.
- Drivers are **declared only, never bundled or fetched**
  (`config.drivers.required` + `fallback_device`); validation rejects
  blobs, URLs, and paths.
- Evidence is `measured` under `docs/BENCHMARKS.md` or explicitly
  `unmeasured`. The example pack `packs/utm-se-iphone13/pack.json`
  (`debian-arm64__iphone13-utmse`) is a skeleton and claims nothing.

## 1. Decision summary

1. **Fork UTM as its own repository; do not vendor UTM into QTP.**
   QTP stays the small portable artifact (spec, schema, resolver,
   governor logic, packs). The fork (working name `UTM-QTP`, final name
   is an open decision, §10) is a GitHub fork of `utmapp/UTM` carrying a
   small, reviewable QTP patch set on top of upstream. Reasons in §2.
2. **A `.qtp` file is one `qtp-pack/1` JSON document with a `.qtp`
   extension** for v1 — not a zip, not a `.utm` bundle. It contains no
   disk image, no driver, no snapshot, no host path. If a future pack
   needs attachments, that is a `qtp-pack/2` decision, not a silent
   container change.
3. **Import means "preview, then apply to a VM", not "create a bootable
   VM from nothing."** A pack alone has no guest disk, so it cannot
   conjure a bootable machine. The import flow (§5) offers: apply to an
   existing QEMU VM (default), or create a drive-less template VM the
   user then attaches a disk/ISO to. Anything else would fake a guest.
4. **Apply through UTM's native configuration fields first**
   (`UTMQemuConfiguration` in the VM bundle's `config.plist`), never by
   pasting resolver argv into `qemu.additionalArguments` wholesale.
   §6 maps every pack field to a native field, a small fork patch, or
   an honest "not supported in UTM v1" downgrade. Additional arguments
   are an allowlisted escape hatch for at most a few named options,
   because UTM itself warns that custom QEMU arguments from an
   untrusted VM are dangerous (`UTMData.warnIfCustomArguments`).
5. **Build both iOS variants from the same patch set**: UTM (JIT) and
   UTM SE (TCI, no JIT). They are build configurations of one codebase
   upstream, not two forks (§7). The pack's `match.host.jit_available`
   is probed at runtime, not assumed from the build flag.
6. **Keep the upstream diff minimal and upstreamable in shape**: new
   QTP files in new folders, plus small, isolated edits at the hook
   points in §5.3. Every upstream file touched is a future merge
   conflict; the budget is deliberate.

## 2. Fork strategy

### 2.1 Options considered

| Option | Verdict | Why |
| --- | --- | --- |
| Vendor UTM source into this QTP repo (e.g. `utm/`) | **Rejected** | UTM is a large Xcode project with recursive submodules, a custom dependency build (`scripts/build_dependencies.sh`, `patches/`), and prebuilt sysroot artifacts. Vendoring buries the pack spec, makes upstream merges a manual copy exercise, mixes (L)GPL-linked components into an Apache-2.0 spec repo (§8), and forces every pack contributor to clone an iOS app. |
| Git submodule of UTM inside QTP | **Rejected for now** | Same coupling, plus submodule pins rot silently. Revisit only if a single-repo release artifact is ever required. |
| Patch series only (`.patch` files in QTP, applied to a stock UTM checkout at build time) | **Fallback** | Keeps QTP small and the diff explicit, but patches against a fast-moving SwiftUI codebase break without a tree to test in, and CI still needs a full UTM checkout. Useful as the *export format* of the fork's diff, not as the primary home. |
| **Separate GitHub fork of `utmapp/UTM` + QTP patch branch** | **Chosen** | Normal upstream tracking (merge/rebase release tags), normal Xcode/CI, license notices stay where they belong, and QTP remains frontend-agnostic — which is the project's stated goal (`docs/BLUEPRINT.md`: one format, many frontends). |

### 2.2 Fork mechanics

- Create the fork under the same account as QTP. Keep upstream as the
  `upstream` remote; never force-push over upstream-tracking branches.
- Branch model: `main` tracks upstream `main`/release tags untouched;
  `qtp` carries the QTP patch set and is the branch releases are cut
  from. Merge upstream into `qtp` per upstream release (not per commit)
  and record the upstream commit in each release note, so a `.qtp`
  import bug can be bisected against a known UTM base.
- QTP code inside the fork lives in new folders only, e.g.
  `Configuration/QTP/` (pack model, validator, resolver port, mapper)
  and `Platform/Shared/QTP/` (import preview/apply UI, governor UI).
  New files must be added to `UTM.xcodeproj` for every target that
  needs them (iOS, iOS-SE, and later macOS/visionOS if in scope) —
  a file present on disk but absent from a target is the classic
  "works in one variant, missing in the other" failure.
- The Swift resolver is a **port** of `qtp/resolver.py` +
  `qtp/thermal.py`, not a second design. Port rule: same inputs, same
  clamps, same explanation strings where practical; the Python tests
  (`tests/test_resolver.py`, `tests/test_thermal.py`) are translated
  into Swift unit tests in the fork's `Tests/` so the two
  implementations cannot drift silently. If they disagree, the spec
  (`docs/PACK-FORMAT.md`, `docs/RESOLVER.md`) wins and both are fixed.
- Bundled packs: the fork may bundle a small set of packs from this
  repo's `packs/` as app resources, copied at release time with their
  `evidence.status` intact. An `unmeasured` pack must be labelled
  unmeasured in the UI. Bundling is a copy, not a submodule, so the
  fork release records which QTP commit the packs came from.
- CI: upstream builds via GitHub Actions with prebuilt `Sysroot-*`
  artifacts (downloading them requires a GitHub login, per
  `Documentation/iOSDevelopment.md`) or a from-scratch
  `scripts/build_dependencies.sh` run, which upstream recommends doing
  in a fresh macOS VM. The fork's CI must prove an **unmodified**
  upstream build first (§9, phase 1) before any QTP patch is judged.
  Note the dependency table in `Documentation/iOSDevelopment.md`:
  iOS device sysroots are Apple-Silicon-only (`ios-arm64`,
  `ios-tci-arm64`); Intel Macs get simulator sysroots only. Plan on
  Apple-Silicon CI runners for device IPAs; do not promise a local
  device build on an Intel Mac. Public-repo standard runners only;
  if a build needs a paid/larger runner, that is a reported blocker,
  not a silent upgrade.

### 2.3 What the fork is not

- Not a QEMU fork. UTM already carries its own QEMU fork
  (`utmapp/qemu`, per `Documentation/Architecture.md` and
  `Documentation/Dependencies.md`); QTP configures stock UTM/QEMU
  options and patches neither TCG nor TCTI.
- Not a rebrand that implies upstream endorsement (§8, trademark).
- Not a new VM format. VMs remain `.utm` bundles with `config.plist`;
  a VM tuned by a pack must still open in stock UTM (fields stock UTM
  ignores are additive only, §4.3).


## 3. How UTM stores VM configuration (upstream, as read)

- A VM is a **package directory** (`Name.utm/`) containing
  `config.plist` plus a `Data/` directory with disk images, EFI
  variables, icon, and debug log. `Configuration/UTMConfiguration.swift`
  defines the `UTMConfiguration` protocol (`Codable`), the bundle
  config filename (`config.plist`), and `load(from:)` / `save(to:)`.
  Saving encodes with `PropertyListEncoder` (XML plist) and — critical
  for sidecar files — `cleanupAllFiles` **deletes any file in `Data/`
  that the configuration did not declare** in `saveData(to:)`.
- `config.plist` carries `Backend` (`QEMU` / `Apple` / legacy-unknown)
  and `ConfigurationVersion` (currently `4`; oldest supported also
  `4`). QEMU VMs decode as `UTMQemuConfiguration`
  (`Configuration/UTMQemuConfiguration.swift`) with sections
  `Information`, `System`, `QEMU`, `Input`, `Sharing`, `Display[]`,
  `Drive[]`, `Network[]`, `Serial[]`, `Sound[]`. Apple-backend VMs
  (`UTMAppleConfiguration`, Virtualization.framework, macOS only) are
  **out of scope for QTP v1**: packs describe QEMU configuration, and
  `UTMConfiguration.load` already rejects the Apple backend off macOS.
- The sections that matter for pack mapping, with their plist keys:
  - `System` (`UTMQemuConfigurationSystem.swift`): `Architecture`,
    `Target`, `CPU`, `CPUFlagsAdd`, `CPUFlagsRemove`, `CPUCount`
    (0 = host-derived), `ForceMulticore`, `MemorySize` (MiB),
    `JITCacheSize` (MiB; 0 = default of `MemorySize / 4` via
    `effectiveJitCacheSizeMib`). It also owns the memory estimate:
    guest RAM + JIT cache (counted **twice** without JIT entitlements,
    the mirrored mapping) + 128 MiB base, warned above 90% of device
    RAM (`estimatedMemoryUsageMib`, `isMemoryOverallocated`).
  - `QEMU` (`UTMQemuConfigurationQEMU.swift`): `UEFIBoot`,
    `RNGDevice`, `BalloonDevice`, `TPMDevice`, `Hypervisor`, `TSO`,
    `PS2Controller`, `MachinePropertyOverride`, and
    `AdditionalArguments` (free-form user QEMU args — the dangerous
    escape hatch, §6.3).
  - `Display[]` (`UTMQemuConfigurationDisplay.swift`): `Hardware`
    (device model string), `VgaRamMib`, `DynamicResolution` (SPICE
    agent resizes guest to window), `UpscalingFilter`,
    `DownscalingFilter`, `NativeResolution`. **No width/height cap
    field exists.**
  - `Drive[]` (`UTMQemuConfigurationDrive.swift`): `ImageName`,
    `ImageType` (disk/CD/BIOS/kernel/initrd/DTB), `Interface`
    (ide/scsi/virtio/nvme/usb/sd/mtd/floppy/pflash/none),
    `InterfaceVersion`, `ReadOnly`, `Identifier`. **No cache, aio,
    discard, queues, or format fields** — format is a creation-time
    choice (`isRawImage`, not saved) and runtime drive options are
    hard-coded in the argument builder (§6).
  - `Network[]` (`UTMQemuConfigurationNetwork.swift`): `Mode`
    (emulated/shared/host/bridged; vmnet modes are macOS-only),
    `Hardware`, `MacAddress`, `IsolateFromHost`, `PortForward[]`, and
    VLAN addressing fields. **No MTU or queue-count field.**
  - `Input` (`UTMQemuConfigurationInput.swift`): `UsbBusSupport`
    (disabled/2.0/3.0), `UsbSharing`, `MaximumUsbShare`. Pointer
    device choice is not a field; USB tablet/mouse/keyboard are added
    unconditionally by the argument builder when USB is enabled.
  - `Information` (`UTMConfigurationInfo.swift`): name, UUID, icon,
    notes. The UUID is the stable key for per-VM QTP state (§4.3).
- QEMU argv is generated, not stored:
  `Configuration/UTMQemuConfiguration+Arguments.swift` builds
  `allArguments = generatedArguments + userArguments`, where
  `generatedArguments` composes SPICE, network, display, serial, CPU
  (`-cpu`, `-smp`), machine/accel (`-machine`, `-accel tcg,tb-size=…`
  or `-accel hvf`), architecture (`-m`), sound, USB/input, drives
  (`-device` + `-drive`), sharing, and misc (`-name`, `-uuid`,
  `-snapshot` if disposable, virtio-rng/balloon/TPM devices).
  `userArguments` is `AdditionalArguments` split by a quote-aware
  regex and appended last. QTP's mapper therefore targets the
  configuration structs; the argument builder is touched only where a
  pack field has no struct home (§6, "fork patch" column).
- Device-model strings (CPU, display, network, sound, targets) are
  generated constants (`Configuration/QEMUConstant.swift`,
  `QEMUConstantGenerated.swift`, produced by `scripts/const-gen.py`
  from a built QEMU). A pack naming a device the target architecture
  does not offer must be rejected/clamped against
  `architecture.<kind>DeviceType.allRawValues`, exactly as the wizard
  constrains its pickers — never passed through to QEMU to fail at
  launch.
- Runtime control after launch is QMP via `Services/UTMQemuManager`
  (described in `Documentation/Architecture.md`): stop/pause/resume,
  snapshots, removable-media mount, mouse/tablet switch. That is the
  channel for any live governor action (e.g. balloon target); vCPU
  count and machine type are launch-time only.

## 4. Architecture of the QTP patch set

```
.qtp file ─► import hook (§5) ─► QTPack decode + validate (schema rules)
                                      │
guest profile (from target VM) ───────┤
host profile (probed on device) ──────┤
                                      ▼
                              Swift resolver port
                        match → merge → clamp → explain
                                      │
                                      ▼
                         preview UI (diff + rationale
                          + evidence + downgrades)
                                      │ user confirms
                                      ▼
                    mapper: resolved config ─► UTMQemuConfiguration
                                      │ save(to:) → config.plist
                                      ▼
                    provenance sidecar + governor registration
```

### 4.1 Host/guest probing (frontend's job, per `docs/RESOLVER.md`)

- Host: platform `ios`, chip identifier (from `hw.machine` /
  sysctl, mapped to pack vocabulary such as `apple-a15`; unknown chips
  match family/generic packs, never a guessed exact match), perf/eff
  core counts (`hw.perflevel0/1.physicalcpu`, already used by the
  argument builder's `requestedCpuCount`), physical RAM,
  `jit_available` (build variant **and** runtime `Main.jitAvailable`
  in `Platform/Main.swift`, which is set by the jailbreak/entitlement/
  ptrace checks under `WITH_JIT`), thermal class (`phone` vs `tablet`
  from device idiom), and a `capabilities` set the mapper honestly
  reports (e.g. `hugepages: false`, `io_uring: false`,
  `snapshot_resume: <per §6>`, `iothreads: false` in v1). Capabilities
  the fork does not implement are reported false so the resolver
  downgrades with an explanation instead of the pack silently doing
  nothing.
- Guest: architecture and target from the VM's `System` section;
  `os_family` / `workload` / `drivers_available` are **not** knowable
  from `config.plist`. The import preview asks the user (defaulting
  from the pack's own `match.guest` as a claim to confirm, not a fact),
  because driver fallback decisions (§6) depend on it. Guessing the
  guest OS from a disk image is out of scope.

### 4.2 Apply semantics

- Merge order is the resolver's: UTM defaults < pack < mode < user.
  "User" here means values the user already set explicitly in this VM
  **and** edits made in the preview. The preview shows, per field:
  current value → pack value → applied value, origin, rationale, and
  every clamp/downgrade. Nothing applies without confirmation; cancel
  leaves the VM byte-identical.
- Applying writes through the normal save path (`UTMData.save(vm:)`)
  so registry, bookmarks, and `Data/` cleanup stay consistent. The VM
  must be stopped; applying to a running VM is refused (launch-time
  fields cannot change under a running QEMU, and on iOS QEMU runs
  in-process in a pthread and cannot be relaunched in the same app
  session — `Documentation/Architecture.md`).
- Re-importing the same pack is idempotent: same resolved values, no
  duplicate additional arguments, provenance updated to the new pack
  version. Importing a different pack replaces pack-origin values but
  still loses to user-origin values, per merge order.
- A "remove pack" action restores pre-pack values from the provenance
  record (§4.3). Without that, import is a one-way door and users will
  not trust it.

### 4.3 Where QTP state lives

Three kinds of state, three homes — do not mix them:

1. **Applied configuration** → native `config.plist` fields (§6).
   This is what makes the VM work in stock UTM and survive export.
   Do **not** bump `ConfigurationVersion` for QTP: version 4 is
   upstream's contract, and a fork-only bump would make stock UTM
   reject the VM as "saved with a newer version". Any new persisted
   field added to a section struct must decode with
   `decodeIfPresent` + a default (the pattern already used for `TSO`,
   `InterruptRemapping`, `MachinePropertyOverride`) so old configs
   load and, where the field is additive, stock UTM ignores it.
2. **Provenance** (pack id/version, applied-at, per-field origin and
   pre-pack values, mode, evidence status) → a sidecar JSON. It cannot
   live unregistered in `Data/` (save cleanup deletes it, §3). Options,
   in preference order: (a) bundle root next to `config.plist`
   (e.g. `qtp.json`) — survives export/clone, untouched by `Data/`
   cleanup, ignored by stock UTM; verify upstream's bundle validation
   (`ConcreteVirtualMachine.isVirtualMachine`) tolerates extra root
   files before committing to this; (b) register it in
   `UTMQemuConfiguration.saveData(to:)` so cleanup keeps it — a small
   fork patch, but then stock UTM's next save deletes it (acceptable:
   provenance loss, not VM loss); (c) app-container store keyed by VM
   UUID — simplest, but provenance does not travel with an exported
   VM. Pick (a) if validation allows, else (b); record the decision in
   the fork. The sidecar contains no host paths and no calibration.
3. **Per-device thermal calibration** (`heat_rate`, `cool_rate`,
   `seconds_to_serious`, `observations`) → app container only, keyed
   by VM UUID + pack id, per `docs/THERMAL-GOVERNOR.md`: learned on
   this unit, never shipped in a pack, never exported with the VM.
   Deleting the VM deletes its calibration; exporting the VM does not
   export it.

### 4.4 Thermal governor integration

- Sample source: `ProcessInfo.processInfo.thermalState` (maps 1:1 to
  nominal/fair/serious/critical) plus elapsed time against the pack
  curve; battery level/charging for the low-battery step. This is the
  "frontend sample source" still open in `docs/ROADMAP.md` v0.1.1.
- Live-applicable step actions in UTM: display refresh cap / frame
  pacing (frontend-side, §6), balloon target via QMP if implemented.
  **Not live**: vCPU cap and resolution scale as guest-visible mode —
  `-smp` is fixed at launch and guest resolution is negotiated with
  the SPICE agent; those apply at next boot and the UI must say so,
  per the honesty rule in `docs/THERMAL-GOVERNOR.md`. A step is a cap,
  never a performance promise.
- The governor never overrides the user's mode upward, critical state
  forces the bottom step, hysteresis windows are the reference logic's
  (30/60/120 s by mode). All of that is `qtp/thermal.py` ported, not
  redesigned in Swift.


## 5. `.qtp` import: document type and hook points

### 5.1 Declaring the type (iOS)

Upstream declares exactly one document type today
(`Platform/iOS/Info.plist`): `CFBundleDocumentTypes` → "UTM virtual
machine", `LSHandlerRank: Owner`, `LSItemContentTypes:
[com.utmapp.utm]`, `LSTypeIsPackage: true`, with a matching
`UTExportedTypeDeclarations` entry (`com.utmapp.utm` conforming to
`com.apple.package`, filename extension `utm`). The fork adds a second
pair of entries for packs; it does not modify the `.utm` entries:

- `UTExportedTypeDeclarations` += one dict:
  - `UTTypeIdentifier`: a reverse-DNS identifier the project controls.
    **Decision required before first release** (§10): it must not be
    under `com.utmapp.*` (upstream's namespace and trademark, §8) and
    must never change afterwards, or already-shared `.qtp` files stop
    opening. Working placeholder: `io.github.a-user-of-python.qtp`.
  - `UTTypeConformsTo`: `public.data` and `public.content` (a flat
    JSON file; **not** `com.apple.package`, and no
    `LSTypeIsPackage`). Conforming to `public.json` as well is
    optional; decide deliberately, since it affects which other apps
    offer to open packs and vice versa.
  - `UTTypeDescription`: "QTP translation pack".
  - `UTTypeTagSpecification` → `public.filename-extension: [qtp]`,
    optionally `public.mime-type:
    application/vnd.qtp-pack+json` (placeholder; register or drop).
  - `UTTypeIconFiles`: pack icon assets (new; do not reuse UTM's VM
    icon).
- `CFBundleDocumentTypes` += one dict: `CFBundleTypeName: "QTP
  translation pack"`, `LSHandlerRank: Owner` (the fork defines the
  format; if the type is ever submitted upstream, rank is upstream's
  call), `CFBundleTypeRole: Editor` or `Viewer` (Viewer if the app
  never writes `.qtp`; Editor only once pack export exists — do not
  claim a capability that is not built), `LSItemContentTypes: [<the
  identifier above>]`.
- Already present upstream and required for this to work:
  `LSSupportsOpeningDocumentsInPlace: true` and
  `UIFileSharingEnabled: true`. No new entitlement is needed for
  document-type import. A **share extension is not required** for
  "Open in / Copy to" from Files, Mail, or AirDrop — document types
  provide that. Add a share extension only if appearing in the share
  sheet for arbitrary content becomes a requirement; it is a separate
  target with its own signing and is out of scope for v1.
- Mirror the same declarations in `Platform/macOS/Info.plist` and the
  visionOS target only when those platforms enter scope; each target
  has its own Info.plist and the iOS edit does not propagate.

### 5.2 Delivery paths into the app

> **Hard requirement (device verdict, 2026-12-30): no file picker.**
> The signing profile used on device has no file-picker permission, so
> `.fileImporter` must not be the (or a required) import path. The
> primary path is the app **Documents folder**: the fork keeps
> `UIFileSharingEnabled` + `LSSupportsOpeningDocumentsInPlace` on, so
> Documents is visible in Files (On My iPhone \u2192 <fork app>), the user
> copies `.qtp` files there (e.g. from QTP Generator's Documents folder,
> which saves packs the same way for the same reason), and the app
> lists `.qtp` files found in Documents (scan on launch/foreground +
> manual refresh) for preview/apply. Same rule for OS images: scan
> Documents for ISO/disk images (.iso/.img/.qcow2/.vhd/.vhdx/.vmdk)
> and list them as OS/VM choices \u2014 no picker. QTP Generator does
> the same scan in its own Documents folder and guesses the guest
> preset from the filename. Open-in/AirDrop (path 1) may stay
> as a bonus; the in-app picker (path 2) is optional/deferred and must
> never gate import.

All four paths converge on one function, `UTMData.importQTP(from:)`
(new), mirroring how `.utm` import converges on
`UTMData.importUTM(from:asShortcut:)`:

1. **Open-in / AirDrop / Files tap**: iOS delivers a file URL to the
   SwiftUI app; upstream receives it in
   `Platform/Shared/ContentView.swift` via
   `.onOpenURL(perform: handleURL)` (+ `.handlesExternalEvents`).
   `handleURL` today branches on the `utm://downloadVM` URL scheme and
   otherwise treats file URLs as `.utm` imports. Fork patch: branch on
   path extension / UTType first — `.qtp` → `importQTP`, `.utm` →
   existing path, `utm://` → existing path. Files delivered this way
   may land in the app's `Documents/Inbox/`; the importer copies the
   pack content out (or reads it fully) and removes the Inbox copy
   after processing, and must handle security-scoped access
   (`startAccessingSecurityScopedResource`) the way `importUTM` does,
   including taking a persistent bookmark before scope is dropped if
   the file is referenced beyond the import.
2. **In-app file picker (optional, never required \u2014 see hard requirement above)**: `ContentView` already has a
   `.fileImporter` for `[.UTM, .UTMextension]` (the `UTType` statics
   live in `Services/UTMExtensions.swift`). Fork patch: add
   `UTType.QTP` there (`UTType(exportedAs: "<identifier>")`, plus an
   extension-based fallback static if the exported type misbehaves on
   older iOS, as upstream needed for `.utm`), add it to the importer's
   allowed types, and route by extension in the completion handler.
   Note `Platform/Shared/GlobalFileImporter.swift`: on iOS, multiple
   `.fileImporter`s in one view are buggy upstream and go through the
   `GlobalFileImporterShim`; reuse that mechanism instead of adding a
   second raw importer.
3. **Drag and drop**: `ContentView`'s `DropDelegate` currently accepts
   only `pathExtension == "utm"`. Fork patch: accept `qtp` alongside,
   route identically. (Primarily iPad/macOS; harmless on iPhone.)
4. **Bundled / library packs**: packs shipped in the app bundle or
   previously imported into an in-app pack library are applied through
   the same preview flow with no file URL. Library storage is app
   container, keyed by pack `id`+`version`; importing a file whose
   id+version already exists replaces or coexists by explicit user
   choice, never silently.

Explicitly **not** a delivery path in v1: the `utm://` URL scheme
(`CFBundleURLTypes` in Info.plist, `utm://downloadVM?url=…`). A
`qtp://` scheme that fetches packs from the network would contradict
the pack safety model (packs do not fetch; frontends may stream from a
trusted index as a roadmap item with integrity checks). No network
fetch on import, ever, in v1.

### 5.3 File-level hook points (the whole upstream diff budget)

New files (no merge-conflict surface):

- `Configuration/QTP/QTPack.swift` — `qtp-pack/1` Codable model +
  structural validation mirroring `schema/qtp-pack.schema.json`
  (unknown format rejected, driver blobs/URLs/paths rejected, ranges
  checked). Swift has no JSON-Schema validator in-tree; hand-rolled
  checks must be test-covered against the schema's constraints.
- `Configuration/QTP/QTResolver.swift` — port of `qtp/resolver.py`
  (match/score/merge/clamp/explain) + `QTThermalGovernor.swift` port
  of `qtp/thermal.py`.
- `Configuration/QTP/QTMapper.swift` — resolved config →
  `UTMQemuConfiguration` mutations + preview diff model (§6).
- `Configuration/QTP/QTHostProfile.swift` — device probing (§4.1).
- `Platform/Shared/QTP/QTPImportView.swift` — preview/confirm UI
  (diff, rationale, evidence label, guest-profile questions, target VM
  picker, mode picker). High contrast, low clutter, natural text
  sizes; the explanation list is the product, not decoration.
- `Platform/Shared/QTP/QTPackLibraryView.swift` — bundled/imported
  packs, applied-pack provenance, remove-pack action.
- `Tests/QTP*Tests.swift` — translated Python tests + mapper tests +
  golden `config.plist` fixtures.

Edited upstream files (keep each edit small and isolated):

| File | Edit |
| --- | --- |
| `Platform/iOS/Info.plist` | Add `.qtp` document type + exported UTI (§5.1). |
| `Services/UTMExtensions.swift` | Add `UTType.QTP` static. |
| `Platform/Shared/ContentView.swift` | Route `.qtp` in `handleURL`, file importer types + completion, drop delegate (§5.2). |
| `Platform/UTMData.swift` | Add `importQTP(from:)`, apply/remove-pack operations next to `importUTM`/`create`/`save`; reuse `busyWorkAsync` and alert plumbing. |
| `Configuration/UTMQemuConfigurationSystem.swift` / `UTMQemuConfigurationQEMU.swift` / `…Display.swift` / `…Drive.swift` / `…Network.swift` | Only if §6 requires a new persisted field; each addition is `decodeIfPresent`-with-default (§4.3). Prefer zero edits here in v1. |
| `Configuration/UTMQemuConfiguration+Arguments.swift` | Only for §6 "fork patch" rows (e.g. emitting an allowlisted option the structs cannot express). Each such edit needs a golden-argv test, because this file is upstream's most churn-prone. |
| `Platform/Shared/VMConfigQEMUView.swift` / `VMConfigSystemView.swift` (and iOS settings views) | Show applied-pack provenance + mode + governor state; read-only in v1. |
| `UTM.xcodeproj/project.pbxproj` | Add new files/resources to iOS + iOS-SE targets (and test target). Expect merge noise here; keep additions grouped. |
| `Build.xcconfig` / `CodeSigning.xcconfig.sample` | Fork bundle-ID prefix and versioning (§7, §8); do not change upstream marketing version semantics without a stated scheme. |

Not touched: `Platform/iOS/UTMApp.swift` (scene setup needs no change;
`onOpenURL` already lands in `ContentView`), `Platform/Main.swift`
(JIT probing already exists), QEMU/SPICE dependency build, legacy
configuration migration.

### 5.4 Import flow (user-visible)

1. User opens a `.qtp` (any §5.2 path). App validates: parse JSON,
   `format == "qtp-pack/1"`, schema rules, size cap (packs are small;
   reject absurd files before parsing), no driver blobs/URLs/paths.
   Invalid → error naming the failed rule; nothing is stored.
2. App probes host, reads target VM (or asks which VM / template),
   asks unknowable guest facts (§4.1), resolves, and shows the
   preview: pack title/id/version, evidence status in plain language
   ("unmeasured — values are hypotheses" when applicable), per-field
   diff with rationale, clamps/downgrades, driver fallback warnings,
   mode choice (performance/balanced/battery mapping to pack `modes`
   + governor mode).
3. Confirm → mapper writes config, save, provenance sidecar, governor
   registration. Cancel → no writes. The pack file itself is copied
   into the library only if the user chooses "keep in library".
4. Later: VM settings show "Tuned by <pack> v<version> (<mode>)" with
   view-explanation and remove-pack actions.


## 6. Pack field → UTM mapping

Legend: **Native** = existing `config.plist` field, no upstream edit.
**Patch** = needs a small fork change (new persisted field and/or
argument-builder emission). **Frontend** = applied by the fork's
runtime/UI, not argv. **Downgrade** = v1 reports it unsupported via the
resolver's capability mechanism and explains, rather than faking it.
QEMU argv shown is what UTM's builder emits today (or would emit after
the named patch); the mapper never emits argv directly.

### 6.1 Mapping table

| Pack field | UTM home | Kind | Notes |
| --- | --- | --- | --- |
| `match.*` | Resolver only | Frontend | Scored against probed host + confirmed guest (§4.1). A pack whose `match` excludes this host/guest is shown as not applicable, with the veto reason; user may still force-apply only through an explicit override that is recorded in provenance. |
| `cpu.vcpus` | `System.CPUCount` | Native | `-smp cpus=N,sockets=1,cores=N,threads=1` as built today. 0 in UTM means host-derived; a pack value is always explicit. Clamp to host cores (resolver) and to board maxima the builder already enforces. |
| `cpu.topology` | — | Downgrade (partial) | Builder hard-codes `sockets=1` and derives cores/threads from the count. Pack topology beyond total vCPUs is reported as not expressible in v1; a patch to honour sockets/cores/threads is possible but must keep `cpus = sockets×cores×threads` validation. Do not silently pretend topology applied. |
| `cpu.model` | `System.CPU` | Native, validated | Must exist in `architecture.cpuType` constants. **`max`/`host` caveat:** UTM's builder special-cases the *default* CPU (aarch64 → `cortex-a72`, arm → `cortex-a15`, hypervisor → `host`, x86_64 → highest host model) and only emits `-cpu <model>,+flag,-flag` for a non-default model. The example pack's `model: "max"` is therefore not automatically valid or equivalent in UTM; the mapper validates it against generated constants for the architecture and explains any substitution. This is a pack-authoring constraint the fork must surface, not paper over. |
| `cpu.features_enable/disable` | `System.CPUFlagsAdd/Remove` | Native, with builder caveat | Flags are emitted **only in the non-default-CPU branch** today; with the default CPU they are dropped by the builder. Mapper must either require/set a non-default model when flags are present or patch `cpuArguments` to emit flags in the default branch too. Golden-argv test either way. Flag names validated against generated constants. |
| `tcg.tb_size_mb` | `System.JITCacheSize` | Native | Emitted as `-accel tcg,tb-size=<MiB>`. This is the single most direct mapping in the format. Clamp/explain via `estimatedMemoryUsageMib`: without JIT entitlements the cache is mirrored (counted twice), so a large `tb_size_mb` on SE can push the VM into jetsam territory; the preview shows the estimate against device RAM using UTM's own 90% warning rule. |
| `tcg.threading` | `System.ForceMulticore` | Native, lossy | `multi` → `ForceMulticore: true` → `-accel tcg,thread=multi`. `single` → `false` → no `thread=` option emitted at all (QEMU default). Resolver already downgrades `multi`→`single` on iOS without JIT as host policy; on SE/TCI the meaning of TCG threading differs from JIT TCG and must be described as such in the preview, not as a promised speedup. |
| `tcg.icount_shift` | — | Patch or Downgrade | No struct field. Either an allowlisted additional argument (`-icount shift=N`, validated integer) managed by the mapper (§6.3), or a new `QEMU` section field + builder emission. Retro/timing guests only; default packs leave it null. |
| `memory.ram_mb` | `System.MemorySize` | Native | `-m <MiB>`. Resolver clamps to 60% of host RAM; UTM warns via its estimate. Both explanations shown; the stricter wins. Respect UTM's minimum (32 MiB editing clamp). |
| `memory.balloon` | `QEMU.BalloonDevice` | Native | Emits `-device virtio-balloon-pci`. Subject to driver declaration fallback (§6.2). |
| `memory.balloon_target_mb` | QMP at runtime | Frontend/Patch | No persisted field; balloon target is a runtime QMP `balloon` command value. v1: store in provenance/governor state and apply after launch if the QMP path is wired; otherwise downgrade with explanation. Must be < `ram_mb` (resolver enforces). |
| `memory.prealloc` | — | Downgrade on iOS | `-mem-prealloc` has no struct field and preallocating guest RAM on a phone fights the host memory budget. Report unsupported on iOS; revisit for macOS. |
| `memory.hugepages` | — | Downgrade on iOS | Capability `hugepages: false` on iOS; resolver downgrades `prefer`/`require`→`off` with explanation. Never emit mem-path objects from a pack. |
| `display.device` | `Display[0].Hardware` | Native, validated | Must be in `architecture.displayDeviceType.allRawValues` (e.g. aarch64 `virt` defaults to `virtio-ramfb`; the example pack's `virtio-gpu-pci` must be checked against the actual generated constants for the target, including `-gl` variants and their renderer implications). Multi-display VMs: pack applies to the primary display; others untouched, stated in preview. Driver fallback may substitute (§6.2). |
| `display.max_width/height` | — | Patch/Frontend | No cap field; guest resolution is negotiated via SPICE agent (`DynamicResolution`) and window size. Options: (a) frontend cap — fork clamps the resolution it requests from the guest agent / renders at capped size; (b) device properties (`xres`/`yres`) exist only on some devices and the builder does not emit them. v1 must pick (a) and label it a frontend cap, or downgrade. It must not claim a framebuffer size QEMU was never told. |
| `display.refresh_hz_cap` | Runtime frame pacing | Frontend | Builder already passes host refresh to virtio displays (`refresh_rate=<Hz×1000>`) from a non-persisted `hostRefreshRate`. A pack cap is `min(host, cap)` applied by the fork at launch/runtime and by governor steps; persisted in provenance, not `config.plist`, unless a new field is added. |
| `disk.interface` | `Drive[].Interface` | Native, translated | Pack vocabulary (`virtio`, `ide`, …) maps to UTM's interface enum; builder then emits the concrete device (`virtio-blk-pci`, `ide-hd`, `scsi-hd` + controller, `nvme`, `usb-storage`, …) per architecture. Applies to disk drives; CD/removable drives keep their interface unless the pack explicitly targets them (v1: it does not). Driver fallback may substitute (e.g. `ide-hd` declaration → interface `ide`). |
| `disk.cache` / `disk.aio` | — | Patch or Downgrade | Builder emits `-drive …,discard=unmap,detect-zeroes=unmap` (writable) with **no** `cache=`/`aio=`; QEMU defaults therefore rule. Honouring pack values needs builder emission (per-drive or global) — a contained patch with golden tests — or an honest downgrade. `aio: io_uring`/`native` are capability-gated off on iOS regardless (resolver). |
| `disk.discard` / `disk.detect_zeroes` | Builder hard-codes `unmap`/`unmap` | Patch or Downgrade | Same patch site as cache/aio. Note the example pack asks `detect_zeroes: "off"` while UTM forces `unmap`; the preview must show that conflict instead of claiming the pack value. |
| `disk.format` / `cluster_size_kb` / `preallocation` | Image creation only | Frontend | Creation-time `qemu-img` options (`UTMQemuImage`, iOS helper process on iOS 26+). Applying a pack to an existing VM cannot change an existing image's format/cluster size; these fields apply only when the fork creates a new drive (template flow) and are otherwise reported as creation-only. `format: raw` ↔ `isRawImage` at creation. |
| `disk.queues` | — | Downgrade v1 | No field; multiqueue needs iothreads (below). Resolver already forces queues→1 without iothreads. |
| `network.device` | `Network[0].Hardware` | Native, validated | Must be in `architecture.networkDeviceType.allRawValues` (aarch64 `virt` → `virtio-net-pci`; x86_64 `q35` → `e1000`). Mode stays user/UTM-controlled: a pack must never widen network exposure (no mode, bridge, port-forward, or isolation changes from pack data — safety model, `docs/BLUEPRINT.md`). Driver fallback may substitute. |
| `network.mtu` / `network.queues` | — | Patch or Downgrade | Builder emits `-device <hw>,mac=…,netdev=netN` and `-netdev user,id=netN,…` with no `mtu=`/`mq=`. Patch site is `networkArguments`; MTU range already resolver-validated (576–9000). Queues downgrade with iothreads in v1. |
| `input.pointer` | Builder default | Native-ish | USB enabled ⇒ `usb-tablet` + `usb-mouse` + `usb-kbd` are already emitted; `usb-tablet` pack value is satisfied by construction and the preview says so. Other pointer values (PS/2 via `QEMU.PS2Controller`, virtio-tablet on classic-Mac paths) map only where UTM already supports them; anything else downgrades. Pack cannot disable USB sharing or change `MaximumUsbShare`. |
| `io.iothreads` | — | Downgrade v1 | Capability `iothreads: false` until the fork wires `-object iothread` + per-device `iothread=` through the builder and proves it on device. Resolver clamps/downgrades accordingly. |
| `snapshot.resume/name/invalidate_on` | Snapshot backend | Patch/Frontend, careful | UTM has its own snapshot service (`Services/UTMSnapshotService.swift`, `UTMQemuSnapshotBackend.swift`) and a disposable mode (`-snapshot`, unrelated). QEMU internal `-loadvm <name>` (what the reference resolver renders) is not automatically the same mechanism. v1: capability `snapshot_resume: false` unless the fork maps pack intent onto UTM's snapshot API and handles invalidation on image/config change (applying a pack **is** a config change, so a pre-pack snapshot must not silently resume). Downgrading honestly beats resuming stale state. |
| `drivers.required[]` | Mapper check + fallback | Frontend | §6.2. Never bundled, never fetched, no URLs/paths. |
| `thermal.steps/curve` | Governor registration | Frontend | §4.4. Steps cap refresh/resolution live where possible; vCPU cap next-boot, labelled. |
| `modes.performance/sustained/battery` | Resolver merge + governor mode | Frontend | Mode variant merged over `config` at apply time; switching mode later re-resolves and re-applies through the same preview (launch-time fields next boot). Standard names only in v1 UI. |
| `rationale.*` / `evidence.*` | Preview + provenance | Frontend | Shown verbatim; `unmeasured` labelled. Rationale is required for non-default values in a published pack — the importer warns (does not silently accept) when rationale is missing. |

### 6.2 Declared drivers

For each `drivers.required` entry, compare against the guest profile's
confirmed `drivers_available` (§4.1): present → keep the pack device;
missing + `fallback_device` → substitute the fallback in the relevant
section (network/display hardware, disk interface, balloon off) and
explain; missing + no fallback → keep device, warn loudly in preview.
The fork must not download, bundle, mount, or link to a driver, and
must not treat `source: frontend-provided` as permission to fetch —
it means "the frontend already ships this through its own channels"
(e.g. UTM's guest-tools flow), which remains user-initiated and
outside pack import.

### 6.3 Additional arguments: the allowlist rule

`QEMU.AdditionalArguments` is appended after all generated arguments,
so a pack that could write arbitrary strings there could duplicate
`-accel`/`-cpu`/`-m`, add host devices, shared folders, or network
exposure — exactly what the pack safety model forbids, and why UTM
warns on imported VMs that carry custom arguments. Therefore:

- The mapper **never** copies resolver argv, pack strings, or rationale
  text into `AdditionalArguments`.
- At most, the fork may manage a small set of **named, validated**
  options it cannot yet express natively (candidate: `-icount
  shift=<int>`), each generated by fork code from a typed pack field,
  tagged in provenance so re-import/remove can find and replace exactly
  its own entries, and shown in the preview as additional arguments
  with the same warning UTM gives. Prefer a real struct field +
  builder emission over this escape hatch whenever the option is
  permanent.
- Pre-existing user additional arguments are user-origin values: pack
  apply/remove never edits or deletes them, and the preview warns if
  they conflict with pack-managed options (duplicate `-accel`, `-cpu`,
  `-m`, `-device` for a pack-managed device).


## 7. JIT (UTM) vs SE (UTM SE) variants

One codebase, two iOS build configurations upstream; the fork keeps
that shape and applies the identical QTP patch set to both.

| Aspect | UTM (JIT) | UTM SE |
| --- | --- | --- |
| Engine | QEMU TCG with dynamic code generation | QEMU TCTI threaded interpreter (no JIT), per upstream README |
| Compile flags | `WITH_JIT` (product name `UTM`) | `WITH_QEMU_TCI` (product name `UTM SE` in `ContentView.swift`) |
| Sysroot | `ios-arm64` | `ios-tci-arm64` (simulator: `ios_simulator-arm64` / `ios_simulator-tci-arm64`; Intel simulator x86_64 variants exist, device builds are Apple-Silicon-only) |
| Build | `scripts/build_utm.sh -k iphoneos -s iOS -a arm64` | Same with `-s iOS-SE` |
| Guest architectures | Full QEMU set (30+ upstream) | Reduced set for size/build time: ARM, PPC, RISC-V, x86 (32+64-bit), per upstream README |
| Signing / launch | Needs `get-task-allow` development signing; on stock iOS, JIT requires jailbreak, AltJIT-style attach, or tethered debugger launch (`Documentation/TetheredLaunch.md`); `Main.jitAvailable` is probed at startup and the app warns/attaches accordingly | Sideloads as a regular app; no JIT workaround; the App Store variant |
| Helper extension | `com.utmapp.UTM.iOSHelper` | `com.utmapp.UTM-SE.iOSHelper` (extension ID must start with host app ID; runs `qemu-img` out of process on iOS 26+) |
| Memory accounting | JIT cache counted once when JIT entitlements present; `split-wx=on` mirror mapping when absent (`machineArguments`) | No JIT entitlement: JIT-cache estimate counted twice (`estimatedMemoryUsageMib`); `tb-size` still emitted and still costs real RAM |
| Pack matching | `jit_available` = runtime probe, not just `WITH_JIT`: a JIT build launched without a debugger/entitlement reports `jitAvailable == false` and must match SE-class packs or warn | `jit_available: false` always |

Consequences for QTP:

- A pack is variant-agnostic data; `match.host.jit_available` and
  architecture availability do the routing. The importer checks the
  pack's guest architecture against what this build actually includes
  (SE's reduced set) and refuses with an explanation rather than
  creating a VM QEMU cannot start.
- `tcg.threading: multi` and large `tb_size_mb` mean different things
  under JIT TCG vs TCTI; previews and evidence records must name the
  variant, QEMU version, and device. A pack measured on JIT UTM is not
  evidence for SE, and vice versa.
- Entitlements differ by signing account (`Build.xcconfig`:
  increased-memory-limit entitlement only with a paid developer
  account flag; helper/launcher entitlements on macOS). The fork's
  bundle-ID prefix replaces `com.utmapp` via `CodeSigning.xcconfig`
  (`PRODUCT_BUNDLE_PREFIX`, `DEVELOPMENT_TEAM`); app group, helper,
  and URL/document types must move together or import/share plumbing
  breaks in ways that only appear on device.
- Free-account signing expires in 7 days (upstream docs). That is a
  distribution constraint to state plainly in release notes, not a
  problem QTP can code around.

## 8. Licensing and compliance checklist

Upstream facts as read: UTM's frontend is Apache-2.0 (`LICENSE` at
repo root; per-file headers, e.g. `Copyright © 2022 osy`, Apache-2.0
boilerplate). The README states UTM "uses several (L)GPL components.
Most are dynamically linked but the gstreamer plugins are statically
linked and parts of the code are taken from qemu", lists MIT/BSD
frontend dependencies (IQKeyboardManager, SwiftTerm, ZIP Foundation,
InAppSettingsKit), and credits Freepik/Flaticon icons. Dependencies
(QEMU fork, SPICE, glib, gstreamer, libslirp, etc.) are fetched and
patched by `scripts/build_dependencies.sh` from `patches/sources` +
`patches/*.patch`. No root `NOTICE` file was present in the tree as
read; re-check at fork time, because Apache-2.0 §4(d) obligations turn
on it.

Checklist for the fork (engineering actions, not legal advice):

- [ ] Keep upstream `LICENSE` and every per-file copyright/license
      header intact, including in files the QTP patch edits.
- [ ] Mark modified upstream files with a prominent change notice
      (Apache-2.0 §4(b)) — e.g. a short header comment block under the
      upstream header naming the QTP modification. New QTP files carry
      their own Apache-2.0 header with the project's copyright holder
      as the project decides (no personal name in file contents, per
      project rule; use the account/project identity).
- [ ] If upstream adds a `NOTICE` file, reproduce its attribution
      notices in the fork's `NOTICE`/docs/app credits as §4(d)
      requires; add QTP attribution alongside, never instead.
- [ ] **Trademark (§6):** Apache-2.0 grants no right to the UTM name,
      logo, or product names beyond describing origin. The fork ships
      under a distinct app name, icon, and bundle ID, describes itself
      as "based on UTM" (or similar factual wording), and does not
      imply upstream endorsement. Same rule for the `.qtp` UTI
      namespace (§5.1) and for QEMU/SPICE marks in UI text.
- [ ] **(L)GPL components:** before distributing any binary (IPA/DEB/
      DMG), inventory every linked component and its license from the
      actual sysroot used (QEMU and its fork patches, SPICE/spice-gtk,
      gstreamer plugins — statically linked per README, glib,
      libslirp, libusb, pixman, libtpms, openssl, gettext, etc.),
      and satisfy each license's source-availability, notice, and
      relink/replacement obligations for that distribution channel.
      Publishing the fork source alone does not automatically satisfy
      obligations for the QEMU fork and patched dependencies; point
      releases at the exact corresponding sources (upstream forks +
      `patches/`) and keep that mapping per release.
- [ ] Keep MIT/BSD dependency notices (IQKeyboardManager, SwiftTerm,
      ZIP Foundation, InAppSettingsKit, CocoaSpice and other Swift
      packages as resolved at build time) and icon credits (Freepik/
      Flaticon) in an in-app credits screen and repo notices file.
      Replace icons whose license terms the fork cannot meet.
- [ ] Packs and QTP code stay Apache-2.0; a pack's `evidence` and
      `rationale` are the pack author's to license, and bundled packs
      record their source commit (§2.2). Drivers remain declared-only
      (§6.2) — bundling or fetching a guest driver blob would import
      that driver's license into the distribution and break the pack
      safety model at the same time.
- [ ] App Store / sideloading rules are separate from copyright:
      JIT entitlement, increased-memory entitlement, helper extension,
      and document-type declarations must each pass the channel's
      review/signing requirements. SE (no JIT) is the App-Store-shaped
      variant upstream; do not promise a store listing for the fork.
- [ ] Before any public release: name-scan the fork tree, history,
      release assets, and CI logs for personal identifiers (project
      rule), verify credits/notices render in the built app, and
      archive the exact sysroot + source mapping used for that binary.

## 9. Phased plan and acceptance gates

Each phase ends with a device-visible result or a plain blocker
report; host/CI green is never presented as device proof.

1. **Baseline fork.** Create fork, `qtp` branch, bundle-ID rename,
   build **unmodified** UTM SE (then JIT) in CI from prebuilt
   sysroots, install on device, boot a known guest. Gate: stock
   behaviour, version/commit recorded. If sysroot/CI access blocks
   this, stop and report — every later phase depends on it.
2. **Pack core, no UI.** `QTPack` validation + resolver/governor Swift
   ports + mapper, with translated Python tests and golden
   `config.plist`/argv fixtures covering every §6 row (including the
   default-CPU flags caveat and `tb-size` memory estimate). Gate:
   tests green in CI; mapper output for the example pack reviewed
   field by field against §6.
3. **In-app import.** Library + file-picker import (§5.2 path 2),
   preview/apply/remove against an existing stopped VM, provenance
   sidecar. Gate: on-device apply → reboot guest → settings show pack
   values; remove-pack restores prior values; stock UTM opens the
   tuned VM.
4. **Document type.** Info.plist UTI/document type (§5.1), open-in /
   AirDrop / Files / drop routing (§5.2 paths 1, 3), Inbox cleanup,
   security-scoped handling. Gate: `.qtp` received via Files and via
   AirDrop both land in the same preview; malformed/hostile packs
   (bad format, driver URL, oversized, unknown device, RAM over
   budget) are rejected or clamped with explanations, on device.
5. **Governor runtime.** Thermal sampling, mode UI, live refresh cap,
   next-boot vCPU/resolution labelling, per-device calibration store.
   Gate: sustained-load run on device showing step transitions and
   hysteresis; no claim of speedup without `docs/BENCHMARKS.md` runs.
6. **Measured pack.** A/B benchmark the example pairing (or its
   successor) on real hardware, publish numbers whatever they show,
   flip `evidence.status` only then. Gate: `docs/BENCHMARKS.md`
   methodology, raw runs retained.

Upstreaming: keep the patch set shaped so pieces (document type,
resolver, mapper) could be proposed upstream as a feature. Whether to
propose, and when, is a project decision (§10), not an assumption.

## 10. Risks and open decisions

Risks:

- **Upstream churn.** Configuration structs, the argument builder, and
  `project.pbxproj` change frequently (the tree as read already
  contains iOS 26 helper-extension work). Mitigation: minimal edited
  surface (§5.3), per-release merges, golden tests that fail loudly.
- **Build access.** Prebuilt sysroots need GitHub login; from-scratch
  dependency builds are heavy and Intel-Mac-hostile for device
  targets. Mitigation: phase 1 gate before any feature work.
- **Memory jetsam.** `tb_size_mb` + guest RAM + mirrored cache on SE
  can exceed the app memory limit (worse without the paid-account
  increased-memory entitlement). Mitigation: UTM's own estimate in
  preview, resolver RAM clamp, conservative pack values until
  measured.
- **Hostile or sloppy packs.** Arbitrary additional arguments, unknown
  devices, topology that does not multiply out, snapshot names that
  resume stale state, network widening. Mitigation: §6.3 allowlist,
  generated-constant validation, capability downgrades, preview with
  explicit confirmation, remove-pack.
- **Silent no-ops.** Fields UTM cannot express (topology, display cap,
  cache/aio, MTU, queues, iothreads, snapshot) would make a pack look
  applied while doing nothing. Mitigation: every such field is a
  labelled downgrade in preview and provenance; "applied" means the
  builder emitted it or the frontend enforces it.
- **Config compatibility.** New persisted fields or a version bump can
  lock VMs out of stock UTM. Mitigation: §4.3 additive-only rule,
  stock-UTM open test in phase 3 gate.
- **License/trademark misstep.** Shipping a binary without (L)GPL
  corresponding-source handling, or under UTM branding. Mitigation:
  §8 checklist as a release gate, distinct name/icon/bundle ID.
- **Performance claims.** Interpreter tuning invites invented
  speedups. Mitigation: evidence rules already in the format; UI
  labels `unmeasured`; phase 6 before any number is quoted.

Open decisions (owner: project; defaults proposed above):

1. Fork name, app display name, icon, and bundle-ID prefix.
2. `.qtp` UTI identifier and MIME type (must be final before first
   public build, §5.1); `public.json` conformance yes/no.
3. Provenance sidecar location: bundle root vs registered `Data/`
   file (§4.3), pending bundle-validation check.
4. v1 scope: iOS only, or macOS/visionOS document types in the same
   release; template-VM creation in v1 or apply-to-existing only.
5. Which §6 "Patch" rows are in v1 (candidates: icount field,
   drive cache/aio/discard emission, network MTU) vs downgraded.
6. Pack library/bundling policy and whether upstream proposal is a
   goal.

## 11. Sources

- This repo: `README.md`, `docs/BLUEPRINT.md`, `docs/PACK-FORMAT.md`,
  `docs/RESOLVER.md`, `docs/THERMAL-GOVERNOR.md`, `docs/ROADMAP.md`,
  `schema/qtp-pack.schema.json`, `packs/utm-se-iphone13/pack.json`,
  `qtp/resolver.py`, `qtp/thermal.py`.
- Upstream UTM (`utmapp/UTM`, commit in the header of this document),
  read as text: `README.md`, `LICENSE`, `Build.xcconfig`,
  `Documentation/Architecture.md`, `Documentation/Dependencies.md`,
  `Documentation/iOSDevelopment.md`, `Configuration/UTMConfiguration.swift`,
  `Configuration/UTMQemuConfiguration.swift`,
  `Configuration/UTMQemuConfigurationSystem.swift`,
  `Configuration/UTMQemuConfigurationQEMU.swift`,
  `Configuration/UTMQemuConfigurationDisplay.swift`,
  `Configuration/UTMQemuConfigurationDrive.swift`,
  `Configuration/UTMQemuConfigurationNetwork.swift`,
  `Configuration/UTMQemuConfigurationInput.swift`,
  `Configuration/UTMQemuConfiguration+Arguments.swift`,
  `Platform/iOS/Info.plist`, `Platform/iOS/UTMApp.swift`,
  `Platform/Main.swift`, `Platform/UTMData.swift`,
  `Platform/Shared/ContentView.swift`,
  `Platform/Shared/GlobalFileImporter.swift`,
  `Services/UTMExtensions.swift`.
- Apple document-type mechanics (`UTExportedTypeDeclarations` +
  `CFBundleDocumentTypes` both required; delivery via open-URL):
  Apple Developer Documentation, "Building a document-based app with
  SwiftUI" — https://developer.apple.com/documentation/swiftui/building-a-document-based-app-with-swiftui
