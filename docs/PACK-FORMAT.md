# QTP Pack Format Specification

Version: `qtp-pack/1` (draft)

A pack is a single JSON document. The normative schema is
[`../schema/qtp-pack.schema.json`](../schema/qtp-pack.schema.json); this
document explains the semantics.

## Top-level structure

```json
{
  "format": "qtp-pack/1",
  "id": "debian-arm64__iphone13-utmse",
  "version": "0.1.0",
  "title": "Debian arm64 desktop on iPhone 13 (UTM SE)",
  "match": { "...": "..." },
  "config": { "...": "..." },
  "modes": { "...": "..." },
  "rationale": { "...": "..." },
  "evidence": { "...": "..." }
}
```

### `format`, `id`, `version`, `title`

- `format` must be exactly `qtp-pack/1`.
- `id` is a stable, lowercase, hyphen/underscore identifier. Convention:
  `<guest>__<host>`.
- `version` is semver for the pack's own revisions.
- `title` is human-readable.

### `match`

Which guest×host pairs the pack applies to. All fields optional; an absent
field matches anything. More specific matches score higher in the resolver.

```json
"match": {
  "guest": {
    "arch": ["aarch64"],
    "os_family": ["linux"],
    "workload": ["desktop", "sbc-image"]
  },
  "host": {
    "platform": ["ios"],
    "chip": ["apple-a15"],
    "jit_available": false,
    "thermal_class": ["phone"]
  },
  "exclude": {
    "host": { "ram_mb_below": 2048 }
  }
}
```

Matching rules:

- A list field matches if the profile value is in the list.
- A scalar field matches on equality.
- `exclude` vetoes the pack if any exclusion matches.
- Specificity score: exact chip/arch matches outrank platform/family
  matches, which outrank an empty (generic) match.

### `config`

The recommended QEMU configuration. Every field optional; absent means
"leave the frontend/default value alone."

```json
"config": {
  "tcg": {
    "tb_size_mb": 128,
    "threading": "single",
    "icount_shift": null
  },
  "cpu": {
    "model": "max",
    "vcpus": 2,
    "topology": { "sockets": 1, "cores": 2, "threads": 1 },
    "features_disable": []
  },
  "memory": {
    "ram_mb": 1536,
    "balloon": true,
    "prealloc": false
  },
  "display": {
    "device": "virtio-gpu-pci",
    "max_width": 1280,
    "max_height": 800
  },
  "disk": {
    "interface": "virtio",
    "cache": "writeback",
    "aio": "threads"
  },
  "network": { "device": "virtio-net-pci", "mtu": null, "queues": 1 },
  "input": { "pointer": "usb-tablet" },
  "io": { "iothreads": 0 },
  "snapshot": { "resume": "prefer", "name": "qtp-boot",
                "invalidate_on": ["image-change", "config-change"] },
  "drivers": { "required": [
    { "name": "virtio_net", "kind": "virtio-net",
      "source": "guest-bundled", "fallback_device": "e1000" } ] },
  "thermal": { "steps": [ "..." ], "curve": [ "..." ] }
}
```

Field semantics:

- `tcg.tb_size_mb` — translation-block cache size. On JIT-less hosts this
  trades RAM for fewer re-translations; the right value is empirical and
  must be benchmarked, not guessed into a claim.
- `tcg.threading` — `"single"` or `"multi"` (multi-thread TCG where the
  host/QEMU build supports it; resolver downgrades gracefully).
- `tcg.icount_shift` — deterministic virtual time; mainly for retro/
  timing-sensitive guests. `null` = off.
- `cpu.model` — QEMU CPU model name (`max`, `host` where applicable, or a
  named model). Resolver validates against frontend policy.
- `cpu.vcpus` / `topology` — guest CPU count. On phones, fewer vCPUs than
  perf cores usually leaves headroom for host UI and I/O threads; again,
  benchmark, don't assert.
- `memory.ram_mb` — guest RAM. Resolver clamps to a frontend-defined
  fraction of host RAM.
- `display.device` — QEMU display device model. `max_width/height` cap
  the framebuffer the guest is offered.
- `disk.interface/cache/aio`, `network.device`, `input.pointer` — device
  model choices, cheapest-first where the guest has drivers.
- `cpu.features_enable` / `features_disable` — CPU feature masking:
  expose only what the host executes fast, hide features that fall into
  slow emulation paths for this pairing. Rendered as `-cpu model,+f,-g`.
- `memory.balloon_target_mb` — balloon floor the host may reclaim down
  to under pressure (must be below `ram_mb`; resolver drops it otherwise).
- `memory.hugepages` — `off` / `prefer` / `require` plus size. Rendered
  by the frontend (mem-path/memory-backend is host-specific) and gated
  on host capability: `prefer`/`require` on a host that cannot provide
  hugepages resolves to `off` with an explanation, never silently.
- `display.refresh_hz_cap` — frontend frame-pacing cap. Interpreted
  display paths often cannot usefully exceed a modest refresh; the cap
  is a hypothesis to measure, applied by the frontend, not argv.
- `disk.format/cluster_size_kb/preallocation` — image-creation options
  (qemu-img), declared so a frontend creating the image uses the pack's
  values; `discard`/`detect_zeroes`/`queues` are runtime drive options.
- `network.mtu/queues` — MTU (576–9000, resolver-validated) and
  multiqueue count. Multiqueue without iothreads resolves to 1 queue:
  queues nobody services only add contention.
- `io.iothreads` — dedicated I/O threads, clamped to host cores, zeroed
  where the frontend does not support them.
- `snapshot.resume` — `off` / `prefer` / `require` plus snapshot name
  and `invalidate_on` conditions. Resume-instead-of-cold-boot only
  where the frontend supports it; otherwise resolves to `off` with an
  explanation. A snapshot is guest state, not pack data: packs name
  one, they never carry one.
- `drivers.required` — **declared, never bundled.** Each entry names a
  guest driver, its kind, its legitimate source (`guest-bundled`,
  `user-supplied`, `frontend-provided`), and a `fallback_device`. Packs
  carry no driver blobs, URLs, or paths — validation rejects them
  (licensing and safety: a pack is data, not a download). The resolver
  compares declarations against the guest profile's
  `drivers_available`: missing driver + fallback → fallback device,
  explained; missing + no fallback → loud warning, device kept.
- `thermal.steps/curve` — step ladder and expected heat curve for the
  runtime thermal governor. See `THERMAL-GOVERNOR.md`.

### Which ideas made it in, and why

Evaluated for pack-expressibility and resolver-enforceability:

| Idea | In pack? | Form |
| --- | --- | --- |
| Guest drivers | Declare only | `drivers.required` + fallbacks; blobs rejected |
| Disk image opts | Yes | creation opts declared, runtime opts in argv |
| Display caps/throttle | Yes | resolution cap in argv, refresh cap frontend-applied |
| CPU feature masking | Yes | `features_enable/disable` in `-cpu` |
| Hugepages/balloon | Yes, gated | capability-checked, honest downgrade |
| I/O threading/queues | Yes | `io.iothreads`, per-device queues, clamped |
| Snapshot resume | Yes, gated | named snapshot + invalidation, capability-checked |
| Network model/MTU | Yes | device + MTU + queues |
| Thermal governor | Yes | `thermal` ladder/curve + `qtp/thermal.py` |
| AOT translation cache | No | removed: per-engine work, breaks portability |

### `modes`

Named variants merged over `config` when the frontend/user selects them,
e.g. under thermal pressure or on battery:

```json
"modes": {
  "sustained": {
    "cpu": { "vcpus": 1 },
    "display": { "max_width": 1024, "max_height": 640 }
  },
  "performance": {
    "cpu": { "vcpus": 3 }
  }
}
```

Standard mode names: `performance`, `sustained`, `battery`. Frontends may
switch modes at runtime where QEMU allows (vCPU hotplug is guest-dependent;
display caps apply at next boot — the resolver reports which changes are
live-applicable).

### `rationale`

Map from dotted config path to a short explanation. Required for every
non-default value in a published pack.

```json
"rationale": {
  "tcg.tb_size_mb": "Interpreter re-translation dominated profiles on this host class; larger cache to be A/B measured (see evidence).",
  "cpu.vcpus": "Leaves perf cores for host UI/I/O threads on a 2-perf-core phone."
}
```

### `evidence`

Either an explicit unmeasured marker or benchmark records:

```json
"evidence": {
  "status": "unmeasured",
  "notes": "Skeleton pack. No numbers claimed until BENCHMARKS.md runs exist."
}
```

or

```json
"evidence": {
  "status": "measured",
  "records": [
    {
      "date": "2026-01-01",
      "host": "iPhone 13, iOS (version), UTM SE (version), QEMU (version)",
      "guest": "Debian 12 arm64, kernel (version)",
      "method": "docs/BENCHMARKS.md#boot-time, 5 runs, median",
      "baseline": { "boot_seconds_median": 0.0 },
      "pack": { "boot_seconds_median": 0.0 }
    }
  ]
}
```

Rules:

- Numbers come from the methodology in `BENCHMARKS.md`: A/B against QEMU
  defaults on the same hardware, same guest image, repeated runs, median
  reported, raw runs retained.
- Placeholder zeros are forbidden in a `measured` record; if it wasn't
  measured, status stays `unmeasured`.
- Negative results are published, not buried: if a pack is slower, its
  evidence says so and the pack is fixed or withdrawn.

## Versioning

`qtp-pack/1` is the first draft. Breaking changes bump the format string;
the resolver rejects unknown formats rather than guessing.
