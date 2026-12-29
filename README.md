# QTP — QEMU Translation Packs

Host-aware tuning packs for QEMU virtual machines.

A **translation pack** is a small, portable, declarative file that answers one
question: *given this guest, on this host, what QEMU configuration should be
used?* Instead of every frontend (UTM, UTM SE, libvirt, custom launchers)
hard-coding its own guesses, a pack encodes a guest profile × host profile
pairing as data — precomputed, reviewable, benchmarked, and shareable.

> Example: you run UTM SE on an iPhone 13. There is no JIT (iOS forbids it),
> so QEMU runs its TCG interpreter. The right translation-block cache size,
> threading mode, CPU model, memory size, display path, and I/O settings for
> *that* phone running *that* guest are knowable in advance. A QTP pack for
> `guest=debian-arm64 × host=iphone13-utmse` carries those answers, streamed
> or bundled before the VM starts, so the VM boots already tuned instead of
> discovering limits by stuttering.

**Status: blueprint / spec-first.** This repository currently contains the
design, the pack format specification, a reference resolver design with a
working minimal implementation, a benchmark methodology, and one example
pack skeleton. **No performance claims are made anywhere in this project
until they are measured** under the methodology in
[`docs/BENCHMARKS.md`](docs/BENCHMARKS.md). A pack that has not been
benchmarked says so, in its own metadata.

## Why this exists

QEMU performance is dominated by configuration choices that depend on both
sides of the virtualization boundary:

- **Host side:** CPU cores and topology (performance vs efficiency cores),
  available RAM, thermal envelope, whether JIT is permitted (desktop) or
  forbidden (iOS), GPU/display stack, storage speed.
- **Guest side:** architecture, OS, workload class (desktop, server, retro
  console, single-board-computer image), memory appetite, graphics needs.

Today those choices live as folklore: forum posts, per-app hard-coded
presets, and settings screens full of toggles most users cannot evaluate.
QTP turns them into versioned data with provenance: who measured what, on
which hardware, against which default.

## What a pack contains

A pack is a JSON document (schema: [`schema/qtp-pack.schema.json`](schema/qtp-pack.schema.json))
with four sections:

1. **Match** — which guest profiles and host profiles this pack applies to,
   with explicit fallbacks and exclusions.
2. **Config** — the QEMU configuration it recommends:
   - TCG: translation-block cache size (`tb-size`), threading mode
     (single-thread vs multi-thread TCG where available), icount/shift for
     deterministic timing where relevant.
   - CPU: model, core count and topology (sockets/cores/threads), feature
     flags to enable/disable.
   - Memory: guest RAM, ballooning policy, preallocation.
   - Display/GPU: device model (e.g. virtio-gpu, ramfb, VGA), resolution
     caps, refresh behaviour.
   - I/O: disk interface and cache mode, network device model, input devices.
   - Drivers (declared, never bundled), disk image options, CPU feature
     masking, hugepages/balloon, I/O threads/queues, snapshot resume,
     network MTU — each capability-gated with honest fallbacks.
   - Power/thermal: mode variants plus a thermal step ladder and heat
     curve for the runtime governor ([`docs/THERMAL-GOVERNOR.md`](docs/THERMAL-GOVERNOR.md)),
     which maps heat over time, adjusts in real time under the user's
     performance/balanced/battery mode, and calibrates to the
     individual phone.
3. **Rationale** — a human-readable note per non-default choice: why this
   value, for this pairing. No magic numbers without a reason.
4. **Evidence** — benchmark records (or an explicit `unmeasured` marker):
   method, hardware, QEMU version, default-vs-pack numbers, date.

Packs are **data, not code**. A frontend never executes pack content; it
resolves a pack into command-line arguments / configuration through the
resolver rules in [`docs/RESOLVER.md`](docs/RESOLVER.md).

## How resolution works

```
guest profile ──┐
                ├─► resolver ─► matched pack ─► QEMU argv / config
host profile ───┘        │
                         └─► explanation (why each value was chosen)
```

1. The frontend describes the guest (arch, OS family, workload class) and
   probes the host (chip, cores, RAM, JIT availability, thermal state).
2. The resolver scores available packs against the pair, picks the best
   match (exact > family > generic), and merges pack config over safe
   defaults. User overrides always win over pack values.
3. The resolver emits QEMU arguments plus a plain-language explanation, so
   a user can see *why* their VM is configured the way it is.

Reference implementation: [`qtp/resolver.py`](qtp/resolver.py) (Python
standard library only). Design: [`docs/RESOLVER.md`](docs/RESOLVER.md).

## Repository layout

| Path | Contents |
| --- | --- |
| `README.md` | This blueprint |
| `docs/BLUEPRINT.md` | Full design: goals, non-goals, architecture |
| `docs/PACK-FORMAT.md` | Pack format specification |
| `docs/RESOLVER.md` | Resolver/loader design |
| `docs/THERMAL-GOVERNOR.md` | Runtime thermal governor: heat curves, modes, per-device calibration |
| `docs/BENCHMARKS.md` | Benchmark methodology (honest-numbers rules) |
| `docs/PRIOR-ART.md` | What already exists, and how QTP differs |
| `docs/ROADMAP.md` | Milestones |
| `schema/qtp-pack.schema.json` | JSON Schema for packs |
| `qtp/resolver.py` | Reference resolver (stdlib Python) |
| `qtp/thermal.py` | Thermal governor reference logic |
| `packs/utm-se-iphone13/` | Example pack skeleton (unmeasured) |
| `tests/` | Resolver tests |

## Principles

- **Measured or marked.** Every performance-relevant value is either backed
  by a benchmark record or labelled unmeasured. No invented speedups.
- **Portable.** One format across UTM/UTM SE, libvirt, and bare QEMU
  launchers; across iOS, macOS, Linux, Windows hosts.
- **Declarative and safe.** Packs cannot run code, fetch network resources,
  or widen a VM's privileges. A pack can only choose among configuration
  options the frontend already exposes.
- **Explainable.** Every value carries rationale; the resolver can print it.
- **User wins.** Explicit user settings always override pack values.

## Prior art (summary)

Host presets exist in individual frontends (e.g. venus-manager's Linux host
presets), TCG performance forks exist (e.g. FastQVM), and libvirt exposes
individual knobs such as `tb-cache`. None of these is a portable,
guest×host pack format with rationale and benchmark evidence. Details:
[`docs/PRIOR-ART.md`](docs/PRIOR-ART.md).

## License

Apache-2.0. See [`LICENSE`](LICENSE).
