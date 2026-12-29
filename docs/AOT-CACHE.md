# AOT / Pre-Translation Cache — Design

Status: **design only.** Nothing in this document is implemented in stock
QEMU today, and no performance claim is made. Every number that would
justify building it must come from the benchmark plan at the end, run
under [`BENCHMARKS.md`](BENCHMARKS.md).

## The idea

Today QEMU's TCG translates guest code to host code **lazily**: a guest
basic block is translated the first time execution reaches it, cached in
RAM, and thrown away when the process exits. Every boot pays the same
translation cost again, and a workload that touches more code than the
translation-block (TB) cache holds pays it repeatedly as blocks are
flushed and re-translated.

The proposal, in QTP terms: a pack may declare a **translation cache
policy** —

1. **Pre-translate (AOT / prewarm).** While the VM boots — or before it
   starts — translate the guest code that is predictably hot (bootloader,
   kernel, init, the desktop shell) ahead of execution, so first
   execution does not stall on translation.
2. **Persist.** Keep translated blocks across runs, keyed to the exact
   guest binary and host, so the second boot reuses the first boot's
   work instead of redoing it.
3. **Budget and evict.** The cache has a configurable memory budget. When
   the guest image is far larger than host RAM — the motivating example
   is an 8 GB live ISO on a 4 GB laptop — only the hot/recent subset of
   translated blocks is kept resident, with LRU-style eviction, like a
   much larger, persistent version of today's JIT cache. Cold code is
   simply translated on demand again if it is ever reached.

Think of it as three concentric things: today's volatile TB cache (small,
per-process), a budgeted resident cache (bigger, policy-driven), and an
on-disk persistent cache (survives reboot, prewarmable). A pack selects
which tiers are wanted and how much memory they may use; the frontend /
QEMU build decides what it can actually honour, and reports the tier it
achieved. **A pack never silently gets a weaker tier than it asked for
without the resolver saying so.**

## How TCG translation blocks work today

Background needed to judge feasibility honestly:

- QEMU's TCG (Tiny Code Generator) translates guest instructions in
  **translation blocks**: straight-line runs ending at a branch, capped
  in size. Each TB becomes host machine code (on JIT-capable hosts) or
  bytecode for the TCG interpreter (on hosts where JIT is forbidden,
  e.g. iOS without special entitlements — the UTM SE case).
- TBs are cached in a code-generation buffer whose size is the
  `tb-size` accelerator option (the `tcg.tb_size_mb` pack field).
  When the buffer fills, QEMU flushes — historically **all** TBs at
  once — and translation starts over. There is no per-block eviction
  policy exposed to configure; sizing the buffer is the only knob.
- TBs are **chained**: a TB can jump directly to its successor, patching
  the jump target in generated code. Chaining is a large part of why
  warm TCG is much faster than cold TCG.
- A TB is valid only for an exact context: guest PC, CPU state flags
  (privilege level, FPU/SIMD enable, endianness, …), and the guest
  memory contents it was translated from. QEMU tracks this with
  `cflags` and by watching for writes to pages containing translated
  code.
- All of this state lives in process memory, in data structures full of
  host pointers. Nothing is designed to be written to disk or reloaded.

Consequences: the cache is volatile by construction, sized by one blunt
knob, and evicted wholesale. That is the gap this design addresses — and
also why it is not a config change.

## What a persistent / AOT cache requires

### 1. TB serialization

A TB on disk must be relocatable. Generated host code contains absolute
addresses: jump targets to other TBs, calls to QEMU helper functions,
references to CPU state. Serializing it means either

- emitting position-independent code with a relocation table (every
  embedded address becomes a fixup applied at load), or
- serializing an intermediate form (TCG IR / ops) and re-running the
  host code generator at load — cheaper than full guest decode, but not
  free, and the savings must be measured, not assumed.

Either way this is invasive QEMU work: the code generator was not built
to record relocations.

### 2. Invalidation: self-modifying code and memory reuse

Cached translation is a bet that guest bytes at an address still mean
what they meant when translated. The bet breaks when:

- the guest writes to code pages (self-modifying code, JITs inside the
  guest, kernel module loading, decompression into RAM);
- a page is unmapped and remapped with different contents at the same
  guest physical address (a live ISO streaming files through a small
  page cache does exactly this, constantly);
- the guest image itself changes between runs (updated kernel, different
  ISO).

QEMU handles the in-process case by invalidating TBs when their pages
are written. A persistent cache needs the equivalent across runs: every
cached block must be keyed by a **hash of the guest bytes it was
translated from** (plus context flags), and validated against current
guest memory before use — or keyed by guest-physical address *and*
content hash, so a remapped page simply misses the cache instead of
executing stale code. Hashing on every lookup costs time; the design
must measure whether validation eats the win. Executing a stale TB is
not a performance bug, it is silent guest corruption — correctness
outranks speed here, unconditionally.

### 3. Address dependence and ASLR

Host code addresses differ per process (ASLR), per QEMU build, and per
helper-function layout. A cache written by one QEMU binary is garbage to
another unless keyed and relocated as above. Guest-side, KASLR means the
kernel lands at a different address each boot; blocks keyed by absolute
guest PC miss, blocks keyed by content hash + offset-within-image can
still hit. The keying scheme (below) has to decide which it is, per
prewarm target.

### 4. Security: W^X, iOS, and cache poisoning

- **W^X.** Executing cached host code requires memory that is writable
  (to load into) then executable. Desktop OSes allow this with the right
  calls; **iOS forbids it** for ordinary apps — which is precisely why
  UTM SE uses the TCG interpreter. On iOS the persistent cache could
  only store interpreter bytecode / TCG IR, never native code, unless
  the app holds a JIT entitlement. Any QTP pack targeting iOS must
  declare the interpreter tier, and the resolver must not pretend
  otherwise.
- **Cache poisoning.** A persistent cache is executable code loaded from
  storage. If an attacker can write the cache file, they get code
  execution in the QEMU process. The cache directory must be
  app-private, files integrity-checked (hash/HMAC with a per-install
  key, or at minimum strict ownership + validation), and a cache whose
  provenance cannot be verified must be discarded, not executed.
- **Cross-VM leakage.** Blocks translated from one guest image must not
  be served to another; the guest-binary hash in the key is also a
  security boundary, not just a correctness one.

### 5. Cache keying

A cache entry is valid only under the full tuple:

```
key = hash(
  guest_binary_hash,      # content hash of the image/file the code came from
  guest_offset_or_pc,     # where in that image / at what guest PC
  guest_context_flags,    # privilege, FPU/SIMD state, endianness, CPU model features
  host_isa,               # e.g. arm64, x86_64 (+ relevant host feature bits)
  qemu_version_and_build, # translator changes invalidate everything
  tcg_options             # anything that changes generated code
)
```

Any element changing = cache miss = translate fresh. There is no
"probably still fine" path.

## Pack format extension

Packs declare intent under `config.translation_cache` (see
[`PACK-FORMAT.md`](PACK-FORMAT.md#configtranslation_cache)):

```json
"translation_cache": {
  "tier": "persistent",
  "budget_mb": 512,
  "budget_fraction_of_host_ram": 0.125,
  "eviction": "lru",
  "persist": true,
  "prewarm": [
    { "target": "boot", "source": "guest-image", "priority": 1 },
    { "target": "kernel", "source": "guest-image", "priority": 2 }
  ],
  "validate": "content-hash"
}
```

- `tier` — `volatile` (today's TB cache only), `resident` (budgeted,
  evicting, in-RAM), `persistent` (resident + on-disk across runs),
  `prewarm` (persistent + ahead-of-execution translation of the prewarm
  list). Each tier includes the ones below it.
- `budget_mb` / `budget_fraction_of_host_ram` — hard cap on resident
  translated code. The resolver clamps this against host RAM and guest
  RAM together: cache + guest + host OS must fit, or the budget shrinks
  and the explanation says by how much. On the 8 GB ISO / 4 GB laptop
  example, the budget is what makes the cache a sliding hot-set window
  instead of an OOM.
- `eviction` — `flush-all` (today's behaviour), `lru`, `lfu`, or
  `clock`. LRU is the default proposal; whether it beats flush-all at
  equal budget is a benchmark question, not an assumption.
- `persist` — allow on-disk storage of translated blocks between runs.
  Frontends on platforms that forbid executable cache files (iOS)
  downgrade this to interpreter-bytecode persistence or off, and say so.
- `prewarm` — ordered list of guest regions to translate ahead of
  execution (`boot`, `kernel`, `init`, `shell`, or explicit
  image-relative ranges). Prewarm is background work: it must yield to
  guest execution and stop under thermal/memory pressure.
- `validate` — `content-hash` (required for persistent tiers) or `none`
  (only meaningful for volatile, where QEMU's own invalidation applies).

The resolver reports the **achieved tier** for the host: e.g. a
`persistent` pack on stock QEMU resolves to `volatile` with a diagnostic,
because stock QEMU cannot honour it yet. Intent is recorded; capability
is not faked.

## Honest feasibility tiers

| Tier | What it is | Available today? |
| --- | --- | --- |
| 0. Config only | Size `tb-size`, pick threading/CPU model via existing pack fields | **Yes** — stock QEMU, already in QTP |
| 1. Budgeted resident cache | Per-block LRU/LFU eviction instead of flush-all, budget enforced in RAM | **No** — needs QEMU TCG patches (eviction + unchaining evicted TBs safely) |
| 2. Persistent cache (IR/bytecode) | Serialize TCG IR or interpreter bytecode to disk, reload + regenerate host code | **No** — needs QEMU patches; plausible on iOS since no native code is stored |
| 3. Persistent native cache | Serialize relocatable host code, mmap + fix up at load | **No** — needs QEMU patches incl. relocation recording; **impossible on stock iOS** (W^X / no JIT entitlement) |
| 4. AOT prewarm | Translate boot/kernel/shell ahead of execution, from image or persistent cache | **No** — needs tier 2 or 3 plus a prewarm scheduler; identifying "the kernel" inside an arbitrary ISO is its own problem |

Realistic path: tier 0 now (packs already do this), tier 1 as the first
patch experiment (bounded scope, measurable against flush-all), tier 2
next (helps every platform including iOS), tiers 3–4 only if 1–2 show
measured wins worth the complexity. Each tier is gated on the previous
tier's numbers, per the roadmap.

Known hard problems, stated plainly:

- **Unchaining on eviction.** Evicting a TB that other TBs jump directly
  into requires finding and patching those jumps, or accepting dangling
  targets. This is the crux of tier 1.
- **Validation cost.** Content-hash checks on the hot path could erase
  the benefit; needs measurement, possibly page-granularity hashing.
- **Prewarm target discovery.** "Translate the kernel first" requires
  knowing where the kernel is in an arbitrary guest image — bootloader
  configs, filesystem parsing, or learning from a previous run's hot
  set (the persistent cache recording *which* blocks were hot is the
  most general answer: run once, prewarm from history).
- **Interpreter tier value.** On iOS, is cached bytecode meaningfully
  faster than re-translating to bytecode? Unknown until measured.

## Benchmark plan

All under [`BENCHMARKS.md`](BENCHMARKS.md) rules: A/B vs stock defaults,
same hardware/image/build, 5+ runs, median + range, thermal honesty,
negative results published. Cache-specific additions:

| Test | Question it answers |
| --- | --- |
| Cold boot, empty cache vs warm boot, populated cache | Does persistence actually shorten boot, and by how much? |
| Second-run app launch | Does the cache help steady-state, or only boot? |
| Oversized guest (8 GB ISO, 4 GB host, small budget) | Does LRU eviction beat flush-all at equal budget? What budget is the knee? |
| Budget sweep (64/128/256/512 MB) | Where do returns diminish; when does cache RAM starve the guest? |
| Self-modifying / JIT-in-guest workload | Invalidation correctness first, then cost. Any stale-block execution = design failure, stop. |
| Validation overhead | Content-hash checking cost as % of runtime |
| Prewarm interference | Does background pre-translation slow the boot it is meant to speed up? |
| Cache size on disk vs guest size | Storage cost of persistence; is it proportionate? |

Correctness gates before any speed number is quoted: guest checksum /
test-suite pass with cache on vs off, self-modifying-code test, image
changed between runs (must miss, not corrupt), cache file tampered
(must discard, not execute).

Until those exist, packs using `translation_cache` carry
`evidence.status: "unmeasured"` like everything else, and the field is
intent documentation — a statement of what the pack *would* use if the
host could honour it.
