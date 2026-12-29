# Roadmap

## v0.1 — Blueprint (this release)

- [x] Design blueprint, pack format spec, resolver design
- [x] JSON Schema for packs
- [x] Reference resolver (Python stdlib) + tests
- [x] Benchmark methodology
- [x] Prior-art survey
- [x] Example pack skeleton: UTM SE on iPhone 13 (unmeasured)

## v0.2 — First measured pack

- [ ] Benchmark harness scripts implementing `BENCHMARKS.md` test set
- [ ] A/B runs on real hardware for the example pack; publish numbers
      whatever they show
- [ ] Pack validation CLI (`qtp validate pack.json`)
- [ ] Host-profile probe helpers (iOS/macOS/Linux) for frontends

## v0.3 — More pairs, more frontends

- [ ] Additional packs: Windows guest on Apple-silicon Mac, retro console
      guest (icount), SBC image on Android tablet
- [ ] Swift resolver port (UTM-class integration)
- [ ] Pack repository index format + integrity checks for streamed packs

## Later

- [ ] Signed pack repositories
- [ ] Community pack submission process with evidence review
- [ ] Runtime mode switching where QEMU supports it live
- [ ] Upstream conversations: QEMU, UTM, libvirt — pack format as a
      shared artifact rather than another private preset system
