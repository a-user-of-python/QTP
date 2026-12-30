# QTP generator-core

Generator logic for QTP packs: given a host device and a guest, produce a
valid `qtp-pack/1` pack (see `../docs/PACK-FORMAT.md`) plus a per-device
thermal-calibration sidecar template. This directory is the shared core a
generator app or importer embeds; it contains no UI and no frontend code.

## What it does

1. **Device detection** — model identifier (e.g. `iPhone17,1`) → chip slug,
   nominal RAM, performance/efficiency cores, display size/refresh, and
   thermal class (`phone`/`tablet`). Table covers recent iPhone (13–16
   family) and iPad (mini 6, Air M1–M3, Pro M1/M2/M4) identifiers.
   Unknown identifiers never fail: they fall back to a conservative
   profile with `chip == nil` (generated packs then omit the chip match)
   and thermal class from the identifier family. The table is *nominal* —
   a frontend probe (physical RAM, processor count, display) overrides it
   (`ProbeOverrides` / `probe_overrides`), which matters for RAM/core
   tiers within one model.
2. **Guest profiles** — `windows-11-arm64`, `linux-arm64-desktop`,
   `linux-arm64-server`, `linux-arm64-sbc`, `linux-x86_64-desktop`
   (emulated). Each declares arch/OS/workload, RAM and vCPU bounds,
   display caps, and its drivers **declare-only** (name/kind/source/
   fallback; Windows virtio drivers are `user-supplied`, Linux ones
   `guest-bundled`). No blobs, URLs, or paths ever enter a pack.
3. **Pack generation** — deterministic sizing hypotheses:
   guest RAM = guest-preferred capped at 50% of host RAM (phone) / 60%
   (tablet); vCPUs balanced = perf cores + 1, performance = total − 2,
   battery = perf cores (≤2), ordered and clamped; display caps
   1280×800 (phone) / 1600×1200 (tablet) further capped by the guest;
   TB cache scaled by host RAM on JIT-less hosts; single-thread TCG
   unless the host permits JIT. Pairings whose RAM cap is below the
   guest minimum are **refused** rather than generating a pack that
   cannot boot the guest. Every pack carries rationale per choice and
   `evidence.status == "unmeasured"` — values are starting hypotheses
   for `../docs/BENCHMARKS.md` A/B runs, not performance claims.
4. **Thermal governor profiles** — pack `modes` are the governor user
   modes `performance` / `balanced` / `battery`, merged over `config` by
   the resolver, alongside the `config.thermal` step ladder
   (full/warm/hot/critical) and a hypothesised heat curve shifted by
   guest load and thermal class. Governor policy constants
   (`GovernorProfiles`) mirror `../qtp/thermal.py`: critical forces the
   bottom step in every mode, battery has a step floor of 1, cooling
   recovery is hysteresis-gated (30/60/120 s).
5. **Per-device calibration fields** — a separate `qtp-calibration/1`
   sidecar (`heat_rate`, `cool_rate`, `seconds_to_serious`,
   `observations`, `governor_mode`, device/chip), **never embedded in a
   pack**: the pack schema is closed and calibration describes one unit,
   not the model. `observations == 0` is the uncalibrated template the
   generator emits; the frontend persists learned values locally and the
   governor shifts the pack heat curve in time within [0.4, 2.5]×.

Validation (`PackValidation` / `validate_pack`) mirrors the reference
resolver's `validate_pack` rules plus the closed-schema constraints
(allowed keys, enums, ranges, id/version patterns, topology product,
driver provenance), and `matchScore` mirrors resolver specificity
weights. Generated packs are self-validated before being returned.

## Layout

| Path | Contents |
| --- | --- |
| `Package.swift` | SwiftPM package, Foundation-only, no dependencies |
| `Sources/QTPGeneratorCore/DeviceCatalog.swift` | Device table + detection + probe overrides |
| `Sources/QTPGeneratorCore/GuestProfiles.swift` | Guest profiles, driver declarations |
| `Sources/QTPGeneratorCore/Governor.swift` | Governor profiles + calibration sidecar |
| `Sources/QTPGeneratorCore/PackGenerator.swift` | Sizing rules + pack generation |
| `Sources/QTPGeneratorCore/PackValidation.swift` | Validation + match scoring mirror |
| `Tests/QTPGeneratorCoreTests/` | Swift tests (`swift test`) |
| `python/qtp_generator.py` | Python mirror of the Swift core (stdlib only) + CLI |
| `python/test_qtp_generator.py` | Host tests for the mirror, incl. Swift table parity and JSON-Schema validation of generated packs |
| `examples/iphone16pro-windows11-arm64.qtp.json` | Generated example pack, unmeasured |
| `examples/iphone16pro-windows11-arm64.calibration.json` | Its calibration sidecar template (uncalibrated) |
| `run_tests.sh` | Host test entry point |

The Swift core and the Python mirror implement the same tables and rules;
the Python suite checks that the Swift sources contain every device,
chip, guest, and mode in the mirror, and that Swift imports nothing but
Foundation. Keep the two in sync when editing either.

## Example

iPhone 16 Pro (`iPhone17,1`, A18 Pro, 8 GB) × Windows 11 ARM64 generates
`examples/iphone16pro-windows11-arm64.qtp.json`: 4096 MB guest RAM (50%
phone cap; also the Windows minimum), 3 balanced vCPUs (4 performance /
2 battery), 1280×800 @ 30 Hz cap, 256 MB TB cache, single-thread TCG,
thermal curve fair@240 s / serious@720 s, drivers declared
`user-supplied` with emulated fallbacks, evidence `unmeasured`.

Regenerate or generate another pairing with the mirror CLI:

```sh
python3 generator-core/python/qtp_generator.py \
  --device 'iPhone17,1' --guest windows-11-arm64 \
  --out pack.qtp.json --calibration-out calibration.json
```

## Tests

```sh
./generator-core/run_tests.sh        # Python mirror host tests
swift test --package-path generator-core   # where a Swift toolchain exists
```

## Honest limits

- No pack generated here has been measured on hardware; sizing and heat
  curves are hypotheses until `docs/BENCHMARKS.md` runs exist.
- The device table is nominal and recent-devices only; probe values win,
  and unknown devices get conservative assumptions, not guesses dressed
  as facts.
- CPU feature masking is emitted empty: which features fall into slow
  emulation paths is a per-pairing measurement, not a table lookup.
- The generator decides configuration data only. Applying thermal steps,
  persisting calibration, and rendering QEMU argv are frontend/resolver
  jobs.

License: Apache-2.0, same as the repository.
