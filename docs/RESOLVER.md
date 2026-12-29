# QTP Resolver / Loader Design

The resolver is the only code a frontend needs to embed. It is small,
deterministic, and dependency-free in the reference implementation
(Python standard library; ports to Swift/Kotlin/C should be mechanical).

## Inputs

1. **Guest profile** — arch, OS family, workload class, optional needs.
2. **Host profile** — platform, chip, core counts, RAM, JIT availability,
   thermal class. Probing is the frontend's job; the resolver takes the
   resulting struct.
3. **Pack store** — a directory (bundled) and/or a fetched index of pack
   JSON documents, cached locally. The resolver itself does no network I/O.
4. **User overrides** — any settings the user set explicitly.
5. **Mode** — optional: `performance` / `sustained` / `battery`.

## Algorithm

1. **Validate** each candidate pack against the schema. Invalid packs are
   skipped with a diagnostic, never partially applied.
2. **Match** packs against guest×host profiles (`PACK-FORMAT.md` rules).
   Exclusions veto. Compute a specificity score per pack:
   - exact chip match: +8; platform match: +4; thermal class: +2
   - exact arch match: +8; OS family: +4; workload: +2
   - JIT-availability match: +4 (this flips whole config areas)
3. **Select** the highest-scoring pack. Ties break by pack version
   (newer wins), then by id (lexicographic) for determinism.
4. **Merge** configuration in order, later wins:
   `safe defaults` → `pack config` → `mode variant` → `user overrides`.
   Merge is deep for objects, replace for scalars/lists.
5. **Clamp** against frontend policy: max RAM fraction of host, allowed
   device models, max vCPUs vs host cores, TCG threading support. Every
   clamp is recorded in the explanation. Capability-gated sections
   (hugepages, io_uring, iothreads, snapshot resume) downgrade honestly
   when the host profile's `capabilities` say no — intent is never
   reported as capability. Declared drivers are checked against the
   guest profile's `drivers_available`, with declared fallback devices
   substituted and explained.
6. **Render** outputs:
   - structured resolved config (for frontends with their own argv builder),
   - QEMU argv fragment (reference rendering),
   - explanation: per-value origin (default/pack/mode/user/clamp) plus the
     pack's rationale text.

## Failure behaviour

- No pack matches → safe defaults + user overrides; explanation says so.
- Pack store empty/corrupt → same. A VM must always boot.
- Unknown format version → pack skipped, diagnostic recorded.
- Out-of-policy values → clamped or dropped with explanation, never
  passed through silently.

## Reference implementation

`qtp/resolver.py` implements validate (structural checks; full JSON Schema
validation is optional), match/score, merge, clamp (RAM fraction, vCPU cap),
argv rendering, and explanation. Tests in `tests/test_resolver.py`.

## Frontend integration sketch

```python
from qtp.resolver import resolve, load_packs

packs = load_packs("packs/")
result = resolve(
    guest={"arch": "aarch64", "os_family": "linux", "workload": "desktop"},
    host={"platform": "ios", "chip": "apple-a15", "perf_cores": 2,
          "efficiency_cores": 4, "ram_mb": 4096, "jit_available": False,
          "thermal_class": "phone"},
    packs=packs,
    mode="sustained",
    user_overrides={},
)
print(result.argv)         # QEMU argument fragment
print(result.explanation)  # why each value was chosen
```

A Swift port for UTM-class frontends is a roadmap item; the format and
algorithm are language-neutral by design.
