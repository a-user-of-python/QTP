# Benchmark Methodology

QTP's credibility rule: **measured or marked.** This document defines what
"measured" means. Anything not produced this way is labelled `unmeasured`
in pack evidence and must not be quoted as a speedup anywhere.

## Principles

1. **A/B against defaults.** Every claim compares the pack against stock
   QEMU defaults (same QEMU build, same guest image, same host, same day
   where possible). "Faster than last year's phone" is not a pack result.
2. **Same everything else.** One variable at a time where feasible; when a
   pack changes several knobs, report the pack as a whole *and* note that
   per-knob attribution was not isolated.
3. **Repeated runs, median reported.** Minimum 5 runs per configuration
   for timing tests; report median and range. Keep raw runs.
4. **Thermal honesty.** On phones, run order matters: alternate A/B/A/B,
   note starting thermal state, and report sustained (10+ minute) results
   separately from burst results. A pack that wins for 60 seconds and
   throttles into a loss is a loss for sustained mode.
5. **Real workloads plus microbenchmarks.** Microbenchmarks (e.g. a fixed
   CPU loop in the guest) isolate TCG effects; workload tests (boot time,
   desktop responsiveness script, package install) measure what users feel.
   Report both, labelled.
6. **Negative results publish.** If the pack is slower, evidence records
   it. Withdrawing a bad pack is a success of the process.

## Standard test set (v1)

| Test | Measures | Procedure sketch |
| --- | --- | --- |
| Boot time | End-to-end startup | Cold boot guest to login prompt / desktop ready; timestamp from frontend start |
| CPU loop | TCG throughput | Fixed guest binary loop, wall time, 5 runs |
| Memory pressure | RAM sizing | Guest workload with known footprint; host jetsam/OOM events counted |
| Display | Framebuffer cost | Scripted window drag / scroll, frame times if available, else timed redraw loop |
| Disk | I/O path | Guest `dd`/fio-style sequential + random read/write, fixed size |
| Sustained | Thermal behaviour | CPU loop repeated for 10 minutes; throughput at minute 1 vs minute 10 |

## Recording results

Each run set becomes an evidence record in the pack (see
`PACK-FORMAT.md#evidence`): date, exact host (device, OS version, frontend
version, QEMU version), guest (image, kernel), method reference, baseline
numbers, pack numbers. Raw logs should be attached in the pack's directory
or linked from the record.

## What is not a benchmark

- Simulator/emulator-host numbers presented as device numbers.
- Single runs.
- Comparing against a different QEMU version or guest image.
- Synthetic scores from a different architecture.
- "Feels faster." (Useful as a bug report; not evidence.)

## Translation-cache tests

Cache-specific A/B set (cold vs warm boot, oversized-guest eviction,
budget sweep, invalidation correctness gates) is defined in
[`AOT-CACHE.md`](AOT-CACHE.md#benchmark-plan). Correctness gates there
must pass before any cache speed number is quoted.
