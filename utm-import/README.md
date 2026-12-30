# utm-import — .qtp pack import for UTM-class frontends

Prototype importer: takes a `.qtp` pack (`qtp-pack/1` JSON, see
[`../docs/PACK-FORMAT.md`](../docs/PACK-FORMAT.md)), validates it,
and maps it to UTM configuration values plus a QEMU argument list.
No performance claim is made here; the example pack is unmeasured
and says so in its own metadata.

## Layout

| Path | What |
| --- | --- |
| `Sources/QTPUTMImport/QTPPack.swift` | Typed pack model. No field can carry a driver blob/URL/path. |
| `Sources/QTPUTMImport/QTPPackParser.swift` | Parser + validator. Foundation-only. |
| `Sources/QTPUTMImport/QTPUTMImporter.swift` | Mapping to `UTMConfigValues`, QEMU argv, thermal profile, diagnostics. Foundation-only. |
| `Tests/QTPUTMImportTests/` | Swift tests (`swift test` in this directory, Apple toolchain). |
| `python_mirror/qtp_utm_import.py` | Same validation/mapping rules in Python, for hosts without a Swift toolchain. |
| `python_mirror/test_qtp_utm_import.py` | Host-runnable test suite for the mirror (40 tests). |
| `examples/import_example.py` | Imports `../packs/utm-se-iphone13/pack.json`, prints the concrete result. |
| `examples/example-output.txt` | Checked-in output of the example (a test keeps it current). |
| `tools/check_swift.py` | Swift sanity check (delimiter balance, Foundation-only imports, promised symbols). **Not a compiler.** |
| `run-tests.sh` | Runs everything the current host can run, and says what it could not. |

The Swift sources import only Foundation, so `Sources/QTPUTMImport/`
can be copied into a UTM iOS app target as-is, or consumed via the
included `Package.swift`.

## Usage (Swift)

```swift
import QTPUTMImport

let options = QTPImportOptions(
    mode: "sustained",                 // optional pack mode
    hostRAMMB: 4096,
    hostCoreCount: 6,
    platform: "ios",
    jitAvailable: false,
    guestDriversAvailable: ["virtio_net", "virtio_blk",
                            "virtio_gpu", "virtio_balloon"])
let result = try QTPUTMImporter.importPack(packData, options: options)
result.utmConfig       // values to write into the VM configuration
result.qemuArguments   // QEMU argument fragment, resolver order
result.thermalProfile  // step ladder + heat curve, if declared
result.diagnostics     // every clamp/downgrade/fallback, in words
```

Invalid packs throw `QTPImportError.invalid([String])` listing
*every* problem with its dotted path, e.g.
`pack.config.cpu.vcpus: must be >= 1 (got 0)`.

## Mapping

Merge order: safe defaults (identical to `qtp/resolver.py`) <
pack config < selected mode. Explicit user settings in the frontend
win over the import result afterwards.

| Pack field | UTM config value | QEMU argv |
| --- | --- | --- |
| `tcg.tb_size_mb`, `tcg.threading` | `tcgTBSizeMB`, `tcgThreading` | `-accel tcg,tb-size=N,thread=single\|multi` |
| `tcg.icount_shift` | `icountShift` | `-icount shift=N` when set |
| `cpu.model`, `features_enable/disable` | `cpuModel`, `cpuFeatures*` | `-cpu model,+f,-g` |
| `cpu.vcpus`, `cpu.topology` | `cpuCount`, `cpuTopology*` | `-smp N,sockets=,cores=,threads=` |
| `memory.ram_mb` | `memoryMB` | `-m N` |
| `memory.balloon`, `balloon_target_mb` | `balloonEnabled`, `balloonTargetMB` | `-device virtio-balloon-pci` when on |
| `memory.prealloc` | `memoryPrealloc` | `-mem-prealloc` when on |
| `memory.hugepages` | `hugepagesMode/SizeMB` (frontend-applied) | — |
| `display.device`, `max_width/height` | `displayDevice/Width/Height` | `-device DEV,xres=W,yres=H` |
| `display.refresh_hz_cap` | `displayRefreshHzCap` (frame pacing) | — |
| `disk.interface/format/cache/aio/discard/detect_zeroes/queues` | `disk*` | `-drive file=<disk>,format=,cache=,aio=[,discard=][,detect-zeroes=]` (+ `virtio-blk-pci,num-queues=` when queues > 1) |
| `disk.cluster_size_kb`, `preallocation` | `diskClusterSizeKB`, `diskPreallocation` (image-creation options) | — |
| `network.device/mtu/queues` | `network*` | `-netdev user,id=net0[,mtu=]` + `-device DEV,netdev=net0[,mq=on]` |
| `input.pointer` | `pointerDevice` | `-device DEV` |
| `io.iothreads` | `ioThreads` | `-object iothread,id=iothreadN` each |
| `snapshot.resume/name/invalidate_on` | `snapshot*` | `-loadvm NAME` only when the frontend supports resume |
| `drivers.required` | `driverDeclarations` (declare-only) | fallback device substituted only when the guest is known to lack the driver |
| `thermal.steps/curve` | `thermalProfile` for the runtime governor | — |

`UTMConfigValues` field names are this module's semantic names.
Wiring them onto a specific UTM fork's configuration types is the
integration step and must be checked against that fork's source;
this prototype does not claim UTM-internal property names.

## Safety rules

- **Declare-only drivers.** A pack entry with `blob`, `url`, `path`,
  `download`, `data`, `checksum`, or `sha256` is rejected with a
  specific error. Import never bundles, fetches, or executes pack
  content; it only reports declarations and, when the guest is known
  to lack a driver, substitutes the declared fallback *device*.
  Unknown guest-driver availability (`guestDriversAvailable: nil`)
  substitutes nothing and says so.
- **No argv injection.** CPU model, device, interface, pointer,
  feature, driver, and snapshot names must be plain tokens
  (`[A-Za-z0-9._+-]`); commas/`=`/spaces are rejected, so a pack
  cannot smuggle extra QEMU options through a name.
- **Schema-strict.** Unknown keys anywhere, out-of-range values,
  bad enums, topology that does not multiply to the vCPU count,
  a feature both enabled and disabled, thermal curve steps beyond
  the ladder, and `measured` evidence without records are all
  rejected, with all errors collected in one pass.
- **Honest downgrades.** Capability flags default off. Snapshot
  resume, iothreads, hugepages, and io_uring requests the frontend
  cannot honour are downgraded with a diagnostic, never silently.
  RAM is clamped to 60% of host RAM and vCPUs to the host core
  count when the host profile is provided; multi-thread TCG is
  downgraded on iOS without JIT. Multiqueue without iothreads
  resolves to one queue.

## Example

`examples/import_example.py` imports the repo example pack for its
target host class (iOS, 4 GB RAM, 6 cores, no JIT, guest has the
virtio drivers). Concrete QEMU arguments produced:

```
-accel tcg,tb-size=128,thread=single -cpu max -smp 2,sockets=1,cores=2,threads=1 -m 1536 -device virtio-balloon-pci -device virtio-gpu-pci,xres=1280,yres=800 -drive file=<disk>,format=qcow2,cache=writeback,aio=threads,discard=unmap -netdev user,id=net0 -device virtio-net-pci,netdev=net0 -device usb-tablet
```

Full output (UTM values, thermal profile, driver declarations,
diagnostics, rationale): `examples/example-output.txt`. Note the
one diagnostic: the pack asks for snapshot resume (`prefer`) and
the conservative default capability set declines it, in words.
A test asserts this argv is identical to the reference resolver's
argv for the same pack and host/guest profiles.

## Testing, honestly

- `run-tests.sh` runs the Python mirror suite (40 tests: example
  import, resolver argv parity, modes, validation, declare-only
  drivers, clamps/capabilities, Swift source checks) and the Swift
  sanity check. If a Swift toolchain is present it also runs
  `swift test`; if not, it says so instead of implying coverage.
- The Swift code has **not** been compiled on a host without a
  toolchain. `tools/check_swift.py` is delimiter/import/symbol
  sanity only. First `swift test` on an Apple host is the real
  Swift gate; the mirror suite is what executes the rules today.
- Nothing here has run inside UTM or on a device. This is the
  import/mapping layer only.


## Import path requirement (no file picker)

Device verdict (2026-12-30): the signing profile has no file-picker
permission. Modded UTM must read `.qtp` packs from its own app
**Documents folder** (`UIFileSharingEnabled` +
`LSSupportsOpeningDocumentsInPlace`, visible in Files), listing packs
found there for preview/apply \u2014 no `.fileImporter`/share sheet
required. QTP Generator saves packs to its Documents folder the same
way. See `docs/utm-fork.md` \u00a75.2.
