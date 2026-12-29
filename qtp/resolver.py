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
            "features_enable": [], "features_disable": []},
    "memory": {"ram_mb": 512, "balloon": False, "balloon_target_mb": None,
               "prealloc": False,
               "hugepages": {"mode": "off", "size_mb": None}},
    "display": {"device": "virtio-gpu-pci", "max_width": 1280,
                "max_height": 800, "refresh_hz_cap": None},
    "disk": {"interface": "virtio", "cache": "writeback", "aio": "threads",
             "format": "qcow2", "cluster_size_kb": None,
             "preallocation": "off", "discard": "ignore",
             "detect_zeroes": "off", "queues": 1},
    "network": {"device": "virtio-net-pci", "mtu": None, "queues": 1},
    "input": {"pointer": "usb-tablet"},
    "io": {"iothreads": 0},
    "snapshot": {"resume": "off", "name": None},
    # Drivers are declared, never bundled: a pack names what the guest
    # needs and where it legitimately comes from (guest-bundled,
    # user-supplied, frontend-provided). See docs/PACK-FORMAT.md.
    "drivers": {"required": []},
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
    config = pack.get("config") or {}
    for req in (config.get("drivers") or {}).get("required") or []:
        if not isinstance(req, dict) or not req.get("name"):
            errors.append("drivers.required entries need a name")
            continue
        if req.get("source") not in (None, "guest-bundled",
                                      "user-supplied", "frontend-provided"):
            errors.append(
                f"driver {req['name']}: source must declare provenance; "
                "packs never bundle driver blobs")
        if "blob" in req or "url" in req or "path" in req:
            errors.append(
                f"driver {req['name']}: packs declare drivers, "
                "they do not carry or fetch them")
    thermal = config.get("thermal") or {}
    steps = thermal.get("steps") or []
    for entry in thermal.get("curve") or []:
        if steps and int(entry.get("step", 0)) >= len(steps):
            errors.append("thermal.curve step index beyond thermal.steps")
        if entry.get("expected_state") not in (
                None, "nominal", "fair", "serious", "critical"):
            errors.append("thermal.curve expected_state is not a state")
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


def clamp(config, host, explanation, guest=None):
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

    # Capability-gated fallbacks. A pack may *ask* for hugepages, io_uring,
    # snapshot resume, iothreads; if the host/frontend cannot do it, the
    # resolver downgrades and says so. Intent is never faked as capability.
    caps = host.get("capabilities") or {}

    disk = config.get("disk", {})
    if disk.get("aio") == "io_uring" and not caps.get("io_uring"):
        explanation.append("disk.aio downgraded io_uring -> threads "
                           "(host has no io_uring)")
        disk["aio"] = "threads"
    if disk.get("aio") == "native" and disk.get("cache") != "none":
        explanation.append("disk.aio native requires cache=none; "
                           "downgraded to threads")
        disk["aio"] = "threads"

    mem = config.get("memory", {})
    huge = mem.get("hugepages") or {}
    if huge.get("mode") in ("prefer", "require") and not caps.get("hugepages"):
        explanation.append(
            f"memory.hugepages {huge['mode']} -> off (host/frontend "
            "cannot provide hugepages)")
        huge["mode"] = "off"
    target = mem.get("balloon_target_mb")
    if target and mem.get("ram_mb") and target >= mem["ram_mb"]:
        explanation.append("memory.balloon_target_mb dropped "
                           "(must be below ram_mb)")
        mem["balloon_target_mb"] = None

    io_cfg = config.get("io", {})
    if io_cfg.get("iothreads") and not caps.get("iothreads", True):
        explanation.append("io.iothreads -> 0 (frontend does not "
                           "support iothreads)")
        io_cfg["iothreads"] = 0
    cores = (host.get("perf_cores") or 0) + (host.get("efficiency_cores") or 0)
    if cores and io_cfg.get("iothreads", 0) > cores:
        explanation.append(
            f"io.iothreads clamped {io_cfg['iothreads']} -> {cores} "
            "(host core count)")
        io_cfg["iothreads"] = cores
    for section in ("disk", "network"):
        queues = config.get(section, {}).get("queues")
        if queues and io_cfg.get("iothreads", 0) == 0 and queues > 1:
            explanation.append(
                f"{section}.queues {queues} -> 1 (multiqueue without "
                "iothreads only adds contention here)")
            config[section]["queues"] = 1

    snap = config.get("snapshot", {})
    if snap.get("resume") in ("prefer", "require"):
        if not caps.get("snapshot_resume"):
            explanation.append(
                f"snapshot.resume {snap['resume']} -> off (frontend "
                "cannot resume snapshots)")
            snap["resume"] = "off"
        elif not snap.get("name"):
            explanation.append("snapshot.resume -> off (no snapshot named)")
            snap["resume"] = "off"

    net = config.get("network", {})
    if net.get("mtu") and not (576 <= net["mtu"] <= 9000):
        explanation.append(f"network.mtu {net['mtu']} dropped "
                           "(outside 576..9000)")
        net["mtu"] = None

    # Declared drivers vs what the guest actually has. Missing driver +
    # declared fallback device -> use the fallback and say so. Missing
    # driver + no fallback -> keep the device, warn loudly; the guest
    # may still boot without that device working, and hiding that would
    # be worse than saying it.
    available = set((guest or {}).get("drivers_available") or [])
    section_for_kind = {"virtio-net": "network", "virtio-blk": "disk",
                        "virtio-gpu": "display", "balloon": "memory"}
    for req in (config.get("drivers") or {}).get("required") or []:
        name = req.get("name")
        if not name or name in available:
            continue
        fallback = req.get("fallback_device")
        section = section_for_kind.get(req.get("kind"))
        if fallback and section and section != "memory":
            key = "interface" if section == "disk" else "device"
            explanation.append(
                f"driver {name} not in guest; {section}.{key} "
                f"{config[section].get(key)} -> {fallback} (declared fallback)")
            config[section][key] = fallback
        elif fallback and section == "memory":
            explanation.append(
                f"driver {name} not in guest; balloon disabled "
                "(declared fallback)")
            config["memory"]["balloon"] = False
        else:
            explanation.append(
                f"WARNING driver {name} declared required but not in "
                "guest and no fallback declared; device may not work")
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
        for feat in cpu.get("features_enable") or []:
            model += f",+{feat}"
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
    if mem.get("prealloc"):
        argv += ["-mem-prealloc"]
    if mem.get("balloon"):
        argv += ["-device", "virtio-balloon-pci"]
    # memory.hugepages is rendered by the frontend (mem-path / memory
    # backend objects are host-specific); resolver already gated it on
    # host capability. Same for display.refresh_hz_cap and
    # disk.cluster_size_kb / preallocation (qemu-img create-time options):
    # declared in config, applied by the frontend, not argv here.
    disp = config.get("display", {})
    if disp.get("device"):
        dev = disp["device"]
        if disp.get("max_width") and disp.get("max_height"):
            dev += f",xres={disp['max_width']},yres={disp['max_height']}"
        argv += ["-device", dev]
    io_cfg = config.get("io", {})
    for i in range(io_cfg.get("iothreads") or 0):
        argv += ["-object", f"iothread,id=iothread{i}"]
    disk = config.get("disk", {})
    if disk.get("interface"):
        drive = "file=<disk>,format=" + str(disk.get("format", "qcow2"))
        drive += f",cache={disk.get('cache', 'writeback')}"
        drive += f",aio={disk.get('aio', 'threads')}"
        if disk.get("discard") and disk["discard"] != "ignore":
            drive += f",discard={disk['discard']}"
        if disk.get("detect_zeroes") and disk["detect_zeroes"] != "off":
            drive += f",detect-zeroes={disk['detect_zeroes']}"
        if io_cfg.get("iothreads"):
            drive += ",iothread=iothread0"
        argv += ["-drive", drive]
        if disk["interface"] == "virtio" and (disk.get("queues") or 1) > 1:
            argv += ["-device",
                     f"virtio-blk-pci,num-queues={disk['queues']}"]
    net = config.get("network", {})
    if net.get("device"):
        netdev = "user,id=net0"
        if net.get("mtu"):
            netdev += f",mtu={net['mtu']}"
        argv += ["-netdev", netdev]
        device = net["device"] + ",netdev=net0"
        if (net.get("queues") or 1) > 1 and "virtio" in net["device"]:
            device += ",mq=on"
        argv += ["-device", device]
    inp = config.get("input", {})
    if inp.get("pointer"):
        argv += ["-device", inp["pointer"]]
    snap = config.get("snapshot", {})
    if snap.get("resume") in ("prefer", "require") and snap.get("name"):
        argv += ["-loadvm", snap["name"]]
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
    config = clamp(config, host, explanation, guest)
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
