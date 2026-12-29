# Roadmap

## v0.1 — Blueprint (this release)

- [x] Design blueprint, pack format spec, resolver design
- [x] JSON Schema for packs
- [x] Reference resolver (Python stdlib) + tests
- [x] Benchmark methodology
- [x] Prior-art survey
- [x] Example pack skeleton: UTM SE on iPhone 13 (unmeasured)

## v0.1.1 — Pack sections + thermal governor

- [x] Pack sections: declared drivers (no blobs), disk image opts,
      display refresh cap, CPU feature masking, hugepages/balloon
      target, I/O threads/queues, snapshot resume, network MTU/queues
      — all capability-gated with explained fallbacks
- [x] Thermal governor design + reference logic: heat curves,
      performance/balanced/battery modes, hysteresis, per-device
      calibration that learns each phone's thermal behaviour
- [ ] Frontend sample source for thermal states (iOS/Android probes)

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
- [ ] Runtime mode switching where QEMU supports it live (governor steps)
- [ ] Upstream conversations: QEMU, UTM, libvirt — pack format as a
      shared artifact rather than another private preset system
