# Prior Art

Checked before starting QTP: does a portable guest×host QEMU tuning-pack
format already exist? Short answer: **no.** Related pieces exist, each
solving a slice. This document records them so QTP builds on, rather than
duplicates, prior work. (Survey date: 2026-12-28; corrections welcome via
issues/PRs.)

## What exists

### Frontend host presets (e.g. venus-manager)

Some QEMU frontends/managers ship host presets — pre-chosen configurations
for classes of host hardware. venus-manager's presets are Linux-host
oriented and tied to that manager. They answer "configure QEMU for this
host" inside one tool; they are not a portable format keyed by
guest×host pairs, and they do not carry per-value rationale or benchmark
evidence as part of the artifact.

### TCG performance forks (e.g. FastQVM)

Forks of QEMU/TCG that improve translation performance directly in code.
Valuable, but orthogonal: QTP configures stock QEMU through data. A fork's
gains do not help users of unmodified QEMU in UTM SE, and a fork is not a
shareable tuning artifact. If a fork exposes new knobs, a pack could in
principle target them later via format extension.

### libvirt domain XML knobs (e.g. `tb-cache`)

libvirt exposes individual QEMU options, including TCG translation-block
cache sizing (`<tb-cache>` in the emulator tuning domain XML), CPU topology,
memory backing, and device models. This is a configuration *syntax* for one
management stack, not tuning *knowledge*: it tells you how to set a value,
not which value suits a given guest on a given host, and it does not travel
to iOS/UTM-class frontends.

### Per-app hard-coded tuning (UTM / UTM SE and others)

Frontends embed their own defaults and device choices. Necessary, but the
knowledge is locked in each app's source, tuned for the maintainer's
hardware, and invisible to users. QTP is designed to be consumed by such
frontends, not to replace them.

### Generic "optimized QEMU command line" guides

Blog posts and forum threads with copy-paste flags. Unversioned,
unbenchmarked, host-specific, and stale within a QEMU release or two.
QTP packs are the same knowledge made structured, matched, and evidenced.

## How QTP differs

| | Portable format | Guest×host keyed | Rationale per value | Benchmark evidence in artifact | Frontend-agnostic |
| --- | --- | --- | --- | --- | --- |
| venus-manager presets | No (Linux/manager-bound) | Host only | No | No | No |
| FastQVM (TCG fork) | N/A (code) | N/A | N/A | Fork's own | No |
| libvirt XML knobs | libvirt only | No (raw values) | No | No | No |
| Frontend hard-coding | No | Implicit | In source, if anywhere | Rarely | No |
| **QTP** | **Yes** | **Yes** | **Yes** | **Yes (or `unmeasured`)** | **Yes** |

## Conclusion

The pieces — knobs, presets, forks — exist. The portable, evidenced,
guest×host pack format does not. That is the gap QTP fills.
