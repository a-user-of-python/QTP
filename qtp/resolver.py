"""QTP reference resolver (Python standard library only).

Implements the design in docs/RESOLVER.md: validate, match/score,
merge (defaults < pack < mode < user), clamp to frontend policy,
render a QEMU argv fragment, and explain every value's origin.
"""

from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass, field

FORMAT = "qtp-pack/1"

SAFE_DEFAULTS = {
    "tcg": {"tb_size_mb": 32, "threading": "single", "icount_shift": None},
    "cpu": {"model": "max", "vcpus": 1,
            "topology": {"sockets": 1, "cores": 1, "threads": 1},
            "features_disable": []},
    "memory": {"ram_mb": 512, "balloon": False, "prealloc": False},
    "display": {"device": "virtio-gpu-pci", "max_width": 1280, "max_height": 800},
    "disk": {"interface": "virtio", "cache": "writeback", "aio": "threads"},
    "network": {"device": "virtio-net-pci"},
    "input": {"pointer": "usb-tablet"},
    # docs/AOT-CACHE.md: intent only on stock QEMU (tier "volatile").
    "translation_cache": {"tier": "volatile", "budget_mb": None,
                          "budget_fraction_of_host_ram": None,
                          "eviction": "flush-all", "persist": False,
                          "prewarm": [], "validate": "none"},
}

# Specificity weights (docs/RESOLVER.md).
WEIGHTS = {
    ("host", "chip"): 8,
    ("host", "platform"): 4,
    ("host", "jit_available"): 4,
    ("host", "thermal_class"): 2,
    ("guest", "arch"): 8,
    ("guest", "os_family"): 4,
    ("guest", "workload"): 2,
}


@dataclass
class Result:
    config: dict
    argv: list
    explanation: list
    pack_id: str | None = None
    diagnostics: list = field(default_factory=list)


def validate_pack(pack):
    """Structural validation. Returns list of error strings (empty = ok)."""
    errors = []
    if not isinstance(pack, dict):
        return ["pack is not an object"]
    if pack.get("format") != FORMAT:
        errors.append(f"format must be {FORMAT!r}")
    for key in ("id", "version", "title", "match", "config", "evidence"):
        if key not in pack:
            errors.append(f"missing required key: {key}")
    ev = pack.get("evidence") or {}
    if ev.get("status") not in ("unmeasured", "measured"):
        errors.append("evidence.status must be 'unmeasured' or 'measured'")
    if ev.get("status") == "measured" and not ev.get("records"):
        errors.append("measured evidence requires records")
    tc = (pack.get("config") or {}).get("translation_cache") or {}
    tier = tc.get("tier", "volatile")
    if tier not in ("volatile", "resident", "persistent", "prewarm"):
        errors.append(f"translation_cache.tier invalid: {tier!r}")
    if tier in ("persistent", "prewarm") and tc.get("validate") != "content-hash":
        errors.append("persistent/prewarm translation_cache requires "
                      "validate='content-hash' (docs/AOT-CACHE.md)")
    if tc.get("eviction", "flush-all") not in ("flush-all", "lru", "lfu", "clock"):
        errors.append("translation_cache.eviction invalid")
    return errors


def load_packs(directory):
    """Load every pack.json under directory (recursively)."""
    packs, diagnostics = [], []
    for root, _dirs, files in os.walk(directory):
        for name in sorted(files):
            if name == "pack.json" or name.endswith(".qtp.json"):
                path = os.path.join(root, name)
                try:
                    with open(path, encoding="utf-8") as fh:
                        pack = json.load(fh)
                except (OSError, json.JSONDecodeError) as exc:
                    diagnostics.append(f"{path}: {exc}")
                    continue
                errs = validate_pack(pack)
                if errs:
                    diagnostics.append(f"{path}: {'; '.join(errs)}")
                    continue
                packs.append(pack)
    return packs, diagnostics


def _field_matches(want, have):
    if isinstance(want, list):
        return have in want
    return want == have


def match_score(pack, guest, host):
    """Return specificity score, or None if the pack does not match."""
    match = pack.get("match") or {}
    profiles = {"guest": guest, "host": host}
    score = 0
    for side in ("guest", "host"):
        for key, want in (match.get(side) or {}).items():
            if not _field_matches(want, profiles[side].get(key)):
                return None
            score += WEIGHTS.get((side, key), 1)
    exclude = (match.get("exclude") or {}).get("host") or {}
    if "ram_mb_below" in exclude:
        if (host.get("ram_mb") or 0) < exclude["ram_mb_below"]:
            return None
    return score


def deep_merge(base, overlay, origin, origins, prefix=""):
    out = copy.deepcopy(base)
    for key, value in (overlay or {}).items():
        path = f"{prefix}{key}"
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value, origin, origins, path + ".")
        else:
            out[key] = copy.deepcopy(value)
            origins[path] = origin
    return out


def clamp(config, host, explanation):
    """Frontend-policy clamps. Records every change in explanation."""
    ram = config.get("memory", {}).get("ram_mb")
    host_ram = host.get("ram_mb")
    if ram and host_ram:
        cap = max(256, int(host_ram * 0.6))
        if ram > cap:
            explanation.append(
                f"memory.ram_mb clamped {ram} -> {cap} (60% of host RAM)")
            config["memory"]["ram_mb"] = cap
    vcpus = config.get("cpu", {}).get("vcpus")
    cores = (host.get("perf_cores") or 0) + (host.get("efficiency_cores") or 0)
    if vcpus and cores and vcpus > cores:
        explanation.append(
            f"cpu.vcpus clamped {vcpus} -> {cores} (host core count)")
        config["cpu"]["vcpus"] = cores
    if config.get("tcg", {}).get("threading") == "multi" and \
            host.get("jit_available") is False and host.get("platform") == "ios":
        explanation.append(
            "tcg.threading downgraded multi -> single (host policy)")
        config["tcg"]["threading"] = "single"
    tc = config.get("translation_cache") or {}
    if tc:
        budget = tc.get("budget_mb")
        frac = tc.get("budget_fraction_of_host_ram")
        if frac and host_ram:
            frac_budget = int(host_ram * frac)
            budget = frac_budget if budget is None else min(budget, frac_budget)
        if budget and host_ram:
            # Cache + guest RAM must leave host headroom (docs/AOT-CACHE.md).
            guest_ram = config.get("memory", {}).get("ram_mb") or 0
            cap = max(16, int(host_ram * 0.85) - guest_ram)
            if budget > cap:
                explanation.append(
                    f"translation_cache.budget_mb clamped {budget} -> {cap} "
                    "(cache + guest RAM vs host RAM)")
                budget = cap
        tc["budget_mb"] = budget
        tier = tc.get("tier", "volatile")
        if tier != "volatile":
            # Stock QEMU honours only the volatile tier; record intent,
            # report achieved tier honestly (docs/AOT-CACHE.md).
            explanation.append(
                f"translation_cache.tier {tier!r} requested; achieved "
                "'volatile' on stock QEMU (higher tiers need QEMU patches)")
            if host.get("platform") == "ios" and tc.get("persist"):
                explanation.append(
                    "translation_cache.persist on iOS: native-code cache "
                    "forbidden by W^X; interpreter-bytecode tier only")
    return config


def render_argv(config):
    argv = []
    tcg = config.get("tcg", {})
    accel = "tcg"
    opts = []
    if tcg.get("tb_size_mb"):
        opts.append(f"tb-size={tcg['tb_size_mb']}")
    if tcg.get("threading"):
        opts.append("thread=" + ("multi" if tcg["threading"] == "multi" else "single"))
    argv += ["-accel", accel + ("," + ",".join(opts) if opts else "")]
    if tcg.get("icount_shift") is not None:
        argv += ["-icount", f"shift={tcg['icount_shift']}"]
    cpu = config.get("cpu", {})
    if cpu.get("model"):
        model = cpu["model"]
        for feat in cpu.get("features_disable") or []:
            model += f",-{feat}"
        argv += ["-cpu", model]
    if cpu.get("vcpus"):
        smp = str(cpu["vcpus"])
        topo = cpu.get("topology") or {}
        if topo:
            smp += (f",sockets={topo.get('sockets', 1)}"
                    f",cores={topo.get('cores', cpu['vcpus'])}"
                    f",threads={topo.get('threads', 1)}")
        argv += ["-smp", smp]
    mem = config.get("memory", {})
    if mem.get("ram_mb"):
        argv += ["-m", str(mem["ram_mb"])]
    disp = config.get("display", {})
    if disp.get("device"):
        dev = disp["device"]
        if disp.get("max_width") and disp.get("max_height"):
            dev += f",xres={disp['max_width']},yres={disp['max_height']}"
        argv += ["-device", dev]
    net = config.get("network", {})
    if net.get("device"):
        argv += ["-device", net["device"]]
    inp = config.get("input", {})
    if inp.get("pointer"):
        argv += ["-device", inp["pointer"]]
    return argv


def resolve(guest, host, packs, mode=None, user_overrides=None):
    diagnostics, explanation, origins = [], [], {}
    scored = []
    for pack in packs:
        errs = validate_pack(pack)
        if errs:
            diagnostics.append(f"{pack.get('id', '?')}: {'; '.join(errs)}")
            continue
        score = match_score(pack, guest, host)
        if score is not None:
            scored.append((score, pack.get("version", ""), pack.get("id", ""), pack))
    # Highest score, then newest version, then id for determinism.
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    chosen = scored[0][3] if scored else None

    config = copy.deepcopy(SAFE_DEFAULTS)
    for section, values in SAFE_DEFAULTS.items():
        for key in values:
            origins[f"{section}.{key}"] = "default"
    if chosen:
        config = deep_merge(config, chosen.get("config"), "pack", origins)
        explanation.append(
            f"pack {chosen['id']} v{chosen['version']} matched "
            f"(score {scored[0][0]}); evidence: "
            f"{(chosen.get('evidence') or {}).get('status', 'unknown')}")
        if mode:
            variant = (chosen.get("modes") or {}).get(mode)
            if variant:
                config = deep_merge(config, variant, f"mode:{mode}", origins)
            else:
                diagnostics.append(f"pack has no mode {mode!r}; ignored")
    else:
        explanation.append("no pack matched; safe defaults used")
    if user_overrides:
        config = deep_merge(config, user_overrides, "user", origins)
    config = clamp(config, host, explanation)
    rationale = (chosen or {}).get("rationale") or {}
    for path in sorted(origins):
        line = f"{path}: from {origins[path]}"
        if origins[path] == "pack" and path in rationale:
            line += f" — {rationale[path]}"
        explanation.append(line)
    return Result(config=config, argv=render_argv(config),
                  explanation=explanation,
                  pack_id=chosen["id"] if chosen else None,
                  diagnostics=diagnostics)
