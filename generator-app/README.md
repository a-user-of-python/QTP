# QTP Generator (iOS)

Native SwiftUI app that generates a `qtp-pack/1` translation pack for the
device it is running on. Bundle ID: `com.user.qtpgenerator`. iPhone + iPad,
iOS 17+.

## What it does

1. **Pick a guest OS** \u2014 or tap an ISO/disk image found in the app
   Documents folder (scanned automatically, no file picker; preset is
   guessed from the filename). Or pick manually: (Debian/Ubuntu/Fedora/Alpine arm64, Windows 11 ARM64,
   Debian/Windows x86_64) and workload.
2. **Host is auto-detected**: model identifier, iOS version, RAM, core count,
   display pixels and max refresh, current thermal state. The chip is not
   guessed from the model identifier, so packs omit `match.host.chip`.
   A JIT toggle (default off, for UTM SE/interpreter) records
   `match.host.jit_available`.
3. **Pick a thermal profile**: Performance / Balanced / Battery. Balanced
   maps to the standard pack mode name `sustained`. Every generated pack
   contains all three modes (`performance`, `sustained`, `battery`) so a
   frontend or governor can switch at runtime; the selected profile is the
   base `config`.
4. **Adjust sliders**: guest RAM (256 MB steps, capped at ~75% of host RAM),
   vCPUs (capped at host cores, max 8), display width (height is 16:10),
   refresh cap. Changing guest or profile resets sliders to that profile's
   defaults. Warnings appear for RAM over half the host, vCPUs using every
   core, display wider than the screen, and x86_64-on-ARM emulation.
5. **Preview** the exact pack JSON live, copy it, or tap
   **Generate .qtp pack** to write `<pack-id>.qtp` straight into the app
   Documents folder (visible in Files → On My iPhone → QTP Generator via
   `UIFileSharingEnabled`/`LSSupportsOpeningDocumentsInPlace`). No file
   picker or share sheet is used — the signing profile has no file-picker
   permission. Saved packs are listed in the app (swipe to delete).

Generated packs always carry `evidence.status: "unmeasured"` with a note
saying no benchmark was run. Values are hypotheses to measure under
`docs/BENCHMARKS.md`; the app makes no performance claim.

## Code layout

| File | Contents |
| --- | --- |
| `QTPGenerator/QTPGeneratorApp.swift` | App entry point |
| `QTPGenerator/ContentView.swift` | Form UI, sliders, preview, Documents save + saved-pack list |
| `QTPGenerator/PackSchema.swift` | Local copy of `qtp-pack/1` Codable types, guest presets, `PackGenerating` protocol + local stub generator |
| `QTPGenerator/HostProbe.swift` | Auto-detected host facts |
| `QTPGenerator/Info.plist` | Bundle info; declares the `.qtp` exported type (`com.user.qtp.pack`, conforms to `public.json`) |
| `QTPGenerator.xcodeproj` | Xcode project (shared scheme `QTPGenerator`) |
| `.github/workflows/build-ipa.yml` | Unsigned-IPA workflow (see below) |

The app does not depend on `generator-core/`. `PackGenerating` in
`PackSchema.swift` is the seam: a future core module can conform to it and
replace `LocalPackGenerator` without UI changes.

## Build

Open `QTPGenerator.xcodeproj` in Xcode and run, or build unsigned:

```sh
xcodebuild -project QTPGenerator.xcodeproj -scheme QTPGenerator \
  -sdk iphoneos -configuration Release \
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO build
```

## CI (unsigned IPA)

GitHub only runs workflows from `.github/workflows/` at the repository
root, so copy `.github/workflows/build-ipa.yml` from this directory to
`.github/workflows/generator-app.yml` at the root to enable it. It runs on
a standard `macos-15` runner, triggers only on `generator-app/**` changes
(or manually), verifies the built bundle ID is `com.user.qtpgenerator`,
and uploads `QTPGenerator-unsigned.ipa` as an artifact. The IPA is
unsigned; sign it with your usual method before installing.

## License

Apache-2.0, same as the repository. See `../LICENSE`.
