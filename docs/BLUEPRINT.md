# QTP Blueprint

## Problem

QEMU is one engine with an enormous configuration surface. The right point
in that surface depends on the guest being run and the host running it.
Frontends each solve this privately:

- hard-coded presets tuned for the developer's hardware,
- settings screens exposing raw QEMU flags to users who cannot evaluate
  them,
- defaults chosen for compatibility, not for any particular device.

The gap is worst where QEMU is most constrained: **iOS (UTM SE)**, where JIT
is forbidden, TCG runs interpreted, RAM is shared with the host OS, and
thermal limits arrive in minutes. There, configuration is not a nicety —
it is most of the performance there is.

## Idea

Separate the tuning knowledge from the frontend:

- **Packs** encode tuning knowledge as versioned, reviewable data:
  guest profile × host profile → QEMU configuration, with rationale and
  benchmark evidence.
- **Resolver** is a small, embeddable component frontends call at VM-start
  time (or ship packs bundled/streamed ahead of time) to turn a guest+host
  description into concrete QEMU arguments.
- **Benchmarks** are part of the format, not marketing: a pack's evidence
  section records A/B measurements against QEMU defaults on named hardware.

## Goals

1. One pack format usable by any QEMU frontend on any host OS.
2. Packs that can be authored, reviewed, and improved like code — diffs,
   rationale, evidence — without forking QEMU or the frontend.
3. Safe by construction: declarative data only; a pack selects among
   options the frontend already allows.
4. Honest performance story: measured numbers or explicit `unmeasured`.
5. Graceful degradation: exact pack → family pack → generic pack → safe
   defaults. A missing pack never breaks a VM.

## Non-goals

- Not a QEMU fork. QTP configures stock QEMU; it does not patch TCG.
- Not a JIT. QTP cannot grant capabilities the host OS forbids (e.g. JIT
  on iOS); it makes the interpreter path as well-configured as possible.
- Not a VM manager. Frontends keep owning lifecycle, disks, and UI.
- Not telemetry. Host probing happens locally; packs are static data.

## Architecture

```
┌────────────┐   guest profile   ┌────────────┐
│  Frontend  │ ────────────────► │  Resolver  │
│ (UTM, ...) │   host profile    │            │
└────────────┘                   └─────┬──────┘
      ▲                                │ match + merge
      │ QEMU argv + explanation        ▼
      │                          ┌────────────┐
      └──────────────────────────│ Pack store │
                                 │ (bundled / │
                                 │  streamed) │
                                 └────────────┘
```

### Profiles

**Guest profile** — what is being run:
`arch` (aarch64, x86_64, riscv64, ...), `os_family` (linux, windows,
bsd, bare-metal, ...), `workload` (desktop, server, retro, sbc-image,
installer), optional `min_ram_mb`, `needs_gpu`, `needs_network`.

**Host profile** — what it runs on:
`platform` (ios, macos, linux, windows), `chip` (free-form identifier,
e.g. `apple-a15`), `perf_cores`, `efficiency_cores`, `ram_mb`,
`jit_available` (bool), `thermal_class` (phone, tablet, laptop, desktop),
optional `gpu_stack`.

Profiles are deliberately coarse. A pack matches a *class* of hosts, not a
serial number, so packs stay useful across device generations.

### Packs

See `PACK-FORMAT.md`. Key structure: `match`, `config`, `rationale`,
`evidence`, plus `modes` (performance / sustained / battery variants).

### Resolver

See `RESOLVER.md`. Scoring: exact guest+host match beats family match
beats generic. Merge order: safe defaults < pack < mode variant < user
overrides. Output: structured config, QEMU argv rendering, explanation.

### Distribution

Packs are small JSON files. They can be:

- bundled with a frontend release,
- shipped in a pack repository and fetched/streamed before VM start
  (integrity-checked, cached for offline use),
- authored locally by a user for their own device.

Streaming is optional; offline bundled packs must always suffice to boot.

## Configuration surface (v1)

| Area | Knobs | Why it matters |
| --- | --- | --- |
| TCG | `tb-size`, threading mode, `icount` shift | Interpreter throughput and memory on JIT-less hosts |
| CPU | model, vCPU count, topology, feature flags | Oversubscribing perf cores / starving the host UI |
| Memory | guest RAM, balloon, prealloc | Host OOM kills vs guest swapping |
| Display | device model, max resolution, refresh | Framebuffer cost dominates perceived speed |
| Disk | interface, cache mode, aio | Boot and I/O latency |
| Network | device model | virtio vs emulated NIC cost |
| Input | usb-tablet vs ps/2 etc. | Pointer latency, host CPU wakeups |
| Power | mode variants (perf/sustained/battery) | Thermal throttling on phones |

Each knob in a pack may carry rationale and must be within frontend-allowed
ranges; the resolver clamps or rejects out-of-range values rather than
passing them through blindly.

## Safety model

- Packs are data. No code execution, no network access, no file paths
  outside what the frontend itself supplies.
- The resolver validates packs against the JSON schema and against
  frontend policy (allowed devices, max RAM fraction, etc.).
- A malformed or hostile pack can at worst produce a slow VM, never a
  privileged one: it cannot add host devices, shared folders, or network
  exposure the frontend did not already offer.
- Signed pack repositories are a roadmap item; v1 relies on the same trust
  as the frontend's own bundled data.

## Success criteria

1. A frontend can integrate the resolver in an afternoon.
2. A pack author can go from benchmark to published pack with the tooling
   in this repo.
3. At least one real guest×host pair (UTM SE on a phone) has a pack whose
   evidence section contains real A/B numbers — whatever they show,
   including "no improvement" if that is the truth.
