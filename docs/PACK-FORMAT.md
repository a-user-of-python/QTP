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
  "network": { "device": "virtio-net-pci" },
  "input": { "pointer": "usb-tablet" },
  "translation_cache": {
    "tier": "persistent",
    "budget_mb": 512,
    "budget_fraction_of_host_ram": 0.125,
    "eviction": "lru",
    "persist": true,
    "prewarm": [{ "target": "boot", "source": "history", "priority": 1 }],
    "validate": "content-hash"
  }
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

### `config.translation_cache`

AOT / pre-translation cache intent. Full design, feasibility tiers, and
security constraints: [`AOT-CACHE.md`](AOT-CACHE.md). Summary:

- `tier` — `volatile` (stock QEMU TB cache; the only tier honoured
  today), `resident` (budgeted in-RAM cache with per-block eviction),
  `persistent` (+ on-disk across runs), `prewarm` (+ ahead-of-execution
  translation of the `prewarm` list). Higher tiers need QEMU patches;
  the resolver reports the achieved tier and never fakes a higher one.
- `budget_mb` / `budget_fraction_of_host_ram` — hard cap on resident
  translated code, so a guest image larger than host RAM (e.g. 8 GB ISO
  on a 4 GB laptop) keeps only a hot/recent working set. Resolver clamps
  cache + guest RAM against host RAM.
- `eviction` — `flush-all` (today), `lru`, `lfu`, `clock`.
- `persist` — allow on-disk translated blocks between runs. On iOS,
  W^X forbids a native-code cache; persistence there means interpreter
  bytecode only.
- `prewarm` — ordered targets (`boot`, `kernel`, `init`, `shell`) with
  `source` `guest-image` or `history` (hot set learned from a prior run)
  and `priority`.
- `validate` — `content-hash` is **required** for `persistent`/`prewarm`
  tiers (stale-block execution is guest corruption, not a slowdown);
  `none` only for `volatile`.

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
