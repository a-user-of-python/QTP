"""Python mirror of the Swift QTP -> UTM importer in ../Sources/QTPUTMImport.

Why this exists: the Swift code is Foundation-only so it can drop into a
UTM-class iOS app, but not every development host has a Swift toolchain.
This module implements the *same* validation and mapping rules, function
for function, so the rules are host-runnable and testable anywhere.
Where the two disagree, that is a bug in one of them; the test suite
pins the shared behaviour (including argv parity with qtp/resolver.py
for the example pack).

A .qtp file is a qtp-pack/1 JSON document (docs/PACK-FORMAT.md).
Drivers are declared only: a pack naming a driver blob, URL, or path
is rejected. Nothing here fetches, bundles, or executes pack content.
"""

from __future__ import annotations

import copy
import json

FORMAT = "qtp-pack/1"

# Safe defaults: identical to qtp/resolver.py SAFE_DEFAULTS.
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
    "snapshot": {"resume": "off", "name": None, "invalidate_on": []},
    "drivers": {"required": []},
    "thermal": {"steps": [], "curve": []},
}

TOP_KEYS = {"format", "id", "version", "title", "match", "config",
            "modes", "rationale", "evidence"}
CONFIG_KEYS = {
    "tcg": {"tb_size_mb", "threading", "icount_shift"},
    "cpu": {"model", "vcpus", "topology", "features_enable",
            "features_disable"},
    "memory": {"ram_mb", "balloon", "balloon_target_mb", "prealloc",
               "hugepages"},
    "display": {"device", "max_width", "max_height", "refresh_hz_cap"},
    "disk": {"interface", "cache", "aio", "format", "cluster_size_kb",
             "preallocation", "discard", "detect_zeroes", "queues"},
    "network": {"device", "mtu", "queues"},
    "input": {"pointer"},
    "io": {"iothreads"},
    "snapshot": {"resume", "name", "invalidate_on"},
    "drivers": {"required"},
    "thermal": {"steps", "curve"},
}
DRIVER_FORBIDDEN_KEYS = {"blob", "url", "path", "download", "data",
                         "checksum", "sha256"}


class QTPImportError(Exception):
    """Import failed. `errors` lists every problem found, with paths."""

    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


# ---------------------------------------------------------------- helpers

def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v):
    return (isinstance(v, (int, float)) and not isinstance(v, bool))


def _is_safe_token(v):
    """Device/model/feature names that are safe inside a QEMU argv token.

    Rejects commas, '=', whitespace and shell metacharacters so a pack
    cannot smuggle extra QEMU options through a device name.
    """
    if not isinstance(v, str) or not v:
        return False
    if not v[0].isalnum():
        return False
    return all(c.isalnum() or c in "._+-" for c in v)


def _unknown_keys(obj, allowed, path, errors):
    for key in sorted(set(obj) - allowed):
        errors.append(f"{path}.{key}: unknown key")


# -------------------------------------------------------------- validation

def _check_int(obj, key, path, errors, lo=None, hi=None, nullable=False):
    if key not in obj:
        return
    v = obj[key]
    if v is None and nullable:
        return
    if not _is_int(v):
        errors.append(f"{path}.{key}: must be an integer")
        return
    if lo is not None and v < lo:
        errors.append(f"{path}.{key}: must be >= {lo} (got {v})")
    if hi is not None and v > hi:
        errors.append(f"{path}.{key}: must be <= {hi} (got {v})")


def _check_bool(obj, key, path, errors):
    if key in obj and not isinstance(obj[key], bool):
        errors.append(f"{path}.{key}: must be a boolean")


def _check_enum(obj, key, path, errors, allowed):
    if key in obj and obj[key] not in allowed:
        errors.append(
            f"{path}.{key}: must be one of {sorted(allowed)} "
            f"(got {obj[key]!r})")


def _check_token(obj, key, path, errors):
    if key in obj and not _is_safe_token(obj[key]):
        errors.append(
            f"{path}.{key}: must be a plain name "
            f"([A-Za-z0-9._+-], no commas/equals/spaces); "
            f"got {obj[key]!r}")


def _check_string_list(obj, key, path, errors, tokens=False, allowed=None):
    if key not in obj:
        return
    v = obj[key]
    if not isinstance(v, list) or not all(isinstance(x, str) and x
                                          for x in v):
        errors.append(f"{path}.{key}: must be a list of non-empty strings")
        return
    if tokens:
        for x in v:
            if not _is_safe_token(x):
                errors.append(f"{path}.{key}: unsafe name {x!r}")
    if allowed is not None:
        for x in v:
            if x not in allowed:
                errors.append(
                    f"{path}.{key}: {x!r} not in {sorted(allowed)}")


def _validate_config(config, path, errors):
    if not isinstance(config, dict):
        errors.append(f"{path}: must be an object")
        return
    _unknown_keys(config, set(CONFIG_KEYS), path, errors)
    for section, allowed in CONFIG_KEYS.items():
        if section not in config:
            continue
        sec = config[section]
        spath = f"{path}.{section}"
        if not isinstance(sec, dict):
            errors.append(f"{spath}: must be an object")
            continue
        _unknown_keys(sec, allowed, spath, errors)

    tcg = config.get("tcg") or {}
    if isinstance(tcg, dict):
        _check_int(tcg, "tb_size_mb", f"{path}.tcg", errors, 1, 4096)
        _check_enum(tcg, "threading", f"{path}.tcg", errors,
                    {"single", "multi"})
        _check_int(tcg, "icount_shift", f"{path}.tcg", errors, 0, 20,
                   nullable=True)

    cpu = config.get("cpu") or {}
    if isinstance(cpu, dict):
        _check_token(cpu, "model", f"{path}.cpu", errors)
        _check_int(cpu, "vcpus", f"{path}.cpu", errors, 1, 256)
        _check_string_list(cpu, "features_enable", f"{path}.cpu", errors,
                           tokens=True)
        _check_string_list(cpu, "features_disable", f"{path}.cpu", errors,
                           tokens=True)
        enable = cpu.get("features_enable") or []
        disable = cpu.get("features_disable") or []
        if isinstance(enable, list) and isinstance(disable, list):
            both = sorted(set(enable) & set(disable))
            if both:
                errors.append(
                    f"{path}.cpu: feature(s) both enabled and disabled: "
                    f"{', '.join(both)}")
        topo = cpu.get("topology")
        if topo is not None:
            tpath = f"{path}.cpu.topology"
            if not isinstance(topo, dict):
                errors.append(f"{tpath}: must be an object")
            else:
                _unknown_keys(topo, {"sockets", "cores", "threads"},
                              tpath, errors)
                for key in ("sockets", "cores", "threads"):
                    _check_int(topo, key, tpath, errors, 1)
                vals = [topo.get(k) for k in ("sockets", "cores",
                                              "threads")]
                if _is_int(cpu.get("vcpus")) and all(
                        _is_int(x) for x in vals):
                    product = vals[0] * vals[1] * vals[2]
                    if product != cpu["vcpus"]:
                        errors.append(
                            f"{tpath}: sockets*cores*threads ({product}) "
                            f"!= cpu.vcpus ({cpu['vcpus']})")

    mem = config.get("memory") or {}
    if isinstance(mem, dict):
        _check_int(mem, "ram_mb", f"{path}.memory", errors, 16)
        _check_bool(mem, "balloon", f"{path}.memory", errors)
        _check_bool(mem, "prealloc", f"{path}.memory", errors)
        _check_int(mem, "balloon_target_mb", f"{path}.memory", errors,
                   16, nullable=True)
        huge = mem.get("hugepages")
        if huge is not None:
            hpath = f"{path}.memory.hugepages"
            if not isinstance(huge, dict):
                errors.append(f"{hpath}: must be an object")
            else:
                _unknown_keys(huge, {"mode", "size_mb"}, hpath, errors)
                _check_enum(huge, "mode", hpath, errors,
                            {"off", "prefer", "require"})
                _check_int(huge, "size_mb", hpath, errors, 1,
                           nullable=True)

    disp = config.get("display") or {}
    if isinstance(disp, dict):
        _check_token(disp, "device", f"{path}.display", errors)
        _check_int(disp, "max_width", f"{path}.display", errors, 320)
        _check_int(disp, "max_height", f"{path}.display", errors, 200)
        _check_int(disp, "refresh_hz_cap", f"{path}.display", errors,
                   1, 240, nullable=True)

    disk = config.get("disk") or {}
    if isinstance(disk, dict):
        _check_token(disk, "interface", f"{path}.disk", errors)
        _check_enum(disk, "cache", f"{path}.disk", errors,
                    {"none", "writeback", "writethrough", "directsync",
                     "unsafe"})
        _check_enum(disk, "aio", f"{path}.disk", errors,
                    {"native", "threads", "io_uring"})
        _check_enum(disk, "format", f"{path}.disk", errors,
                    {"qcow2", "raw"})
        _check_int(disk, "cluster_size_kb", f"{path}.disk", errors,
                   4, 2048, nullable=True)
        _check_enum(disk, "preallocation", f"{path}.disk", errors,
                    {"off", "metadata", "falloc", "full"})
        _check_enum(disk, "discard", f"{path}.disk", errors,
                    {"ignore", "unmap"})
        _check_enum(disk, "detect_zeroes", f"{path}.disk", errors,
                    {"off", "on", "unmap"})
        _check_int(disk, "queues", f"{path}.disk", errors, 1, 64)

    net = config.get("network") or {}
    if isinstance(net, dict):
        _check_token(net, "device", f"{path}.network", errors)
        _check_int(net, "mtu", f"{path}.network", errors, 576, 9000,
                   nullable=True)
        _check_int(net, "queues", f"{path}.network", errors, 1, 64)

    inp = config.get("input") or {}
    if isinstance(inp, dict):
        _check_token(inp, "pointer", f"{path}.input", errors)

    io_cfg = config.get("io") or {}
    if isinstance(io_cfg, dict):
        _check_int(io_cfg, "iothreads", f"{path}.io", errors, 0, 64)

    snap = config.get("snapshot") or {}
    if isinstance(snap, dict):
        _check_enum(snap, "resume", f"{path}.snapshot", errors,
                    {"off", "prefer", "require"})
        if snap.get("name") is not None:
            _check_token(snap, "name", f"{path}.snapshot", errors)
        _check_string_list(snap, "invalidate_on", f"{path}.snapshot",
                           errors,
                           allowed={"image-change", "config-change",
                                    "host-change"})

    drivers = config.get("drivers") or {}
    if isinstance(drivers, dict) and "required" in drivers:
        reqs = drivers["required"]
        dpath = f"{path}.drivers.required"
        if not isinstance(reqs, list):
            errors.append(f"{dpath}: must be a list")
        else:
            for i, req in enumerate(reqs):
                rpath = f"{dpath}[{i}]"
                if not isinstance(req, dict):
                    errors.append(f"{rpath}: must be an object")
                    continue
                for key in sorted(set(req) & DRIVER_FORBIDDEN_KEYS):
                    errors.append(
                        f"{rpath}.{key}: packs declare drivers, they "
                        f"never bundle or fetch them (declare-only)")
                _unknown_keys(req, {"name", "kind", "source",
                                    "fallback_device"} |
                              DRIVER_FORBIDDEN_KEYS, rpath, errors)
                if not req.get("name"):
                    errors.append(f"{rpath}.name: required")
                else:
                    _check_token(req, "name", rpath, errors)
                _check_enum(req, "kind", rpath, errors,
                            {"virtio-net", "virtio-blk", "virtio-gpu",
                             "balloon", "other"})
                _check_enum(req, "source", rpath, errors,
                            {"guest-bundled", "user-supplied",
                             "frontend-provided"})
                if "fallback_device" in req:
                    _check_token(req, "fallback_device", rpath, errors)

    thermal = config.get("thermal") or {}
    if isinstance(thermal, dict):
        steps = thermal.get("steps")
        if steps is not None:
            spath = f"{path}.thermal.steps"
            if not isinstance(steps, list) or not steps:
                errors.append(f"{spath}: must be a non-empty list")
                steps = []
            else:
                for i, step in enumerate(steps):
                    stpath = f"{spath}[{i}]"
                    if not isinstance(step, dict):
                        errors.append(f"{stpath}: must be an object")
                        continue
                    _unknown_keys(step, {"name", "vcpus_cap",
                                         "refresh_hz_cap",
                                         "resolution_scale"},
                                  stpath, errors)
                    if not (isinstance(step.get("name"), str)
                            and step["name"]):
                        errors.append(f"{stpath}.name: required")
                    _check_int(step, "vcpus_cap", stpath, errors, 1,
                               nullable=True)
                    _check_int(step, "refresh_hz_cap", stpath, errors, 1,
                               nullable=True)
                    scale = step.get("resolution_scale")
                    if scale is not None and (
                            not _is_num(scale)
                            or not 0.1 <= scale <= 1.0):
                        errors.append(
                            f"{stpath}.resolution_scale: must be "
                            f"0.1..1.0")
        curve = thermal.get("curve")
        if curve is not None:
            cpath = f"{path}.thermal.curve"
            if not isinstance(curve, list):
                errors.append(f"{cpath}: must be a list")
            else:
                if curve and not steps:
                    errors.append(
                        f"{cpath}: curve declared without thermal.steps")
                for i, entry in enumerate(curve):
                    epath = f"{cpath}[{i}]"
                    if not isinstance(entry, dict):
                        errors.append(f"{epath}: must be an object")
                        continue
                    _unknown_keys(entry, {"after_seconds",
                                          "expected_state", "step"},
                                  epath, errors)
                    if "after_seconds" not in entry:
                        errors.append(f"{epath}.after_seconds: required")
                    elif (not _is_num(entry["after_seconds"])
                          or entry["after_seconds"] < 0):
                        errors.append(
                            f"{epath}.after_seconds: must be >= 0")
                    if "step" not in entry:
                        errors.append(f"{epath}.step: required")
                    else:
                        _check_int(entry, "step", epath, errors, 0)
                        if (_is_int(entry.get("step")) and steps
                                and entry["step"] >= len(steps)):
                            errors.append(
                                f"{epath}.step: {entry['step']} beyond "
                                f"thermal.steps ({len(steps)} steps)")
                    _check_enum(entry, "expected_state", epath, errors,
                                {"nominal", "fair", "serious",
                                 "critical"})


def validate_pack(pack):
    """Return a list of error strings (empty = valid). Collects all."""
    errors = []
    if not isinstance(pack, dict):
        return ["pack: must be a JSON object"]
    _unknown_keys(pack, TOP_KEYS, "pack", errors)
    for key in ("format", "id", "version", "title", "match", "config",
                "evidence"):
        if key not in pack:
            errors.append(f"pack.{key}: required")
    if "format" in pack and pack["format"] != FORMAT:
        errors.append(f"pack.format: must be {FORMAT!r} "
                      f"(got {pack['format']!r})")
    pid = pack.get("id")
    if pid is not None and not (
            isinstance(pid, str) and pid
            and (pid[0].islower() or pid[0].isdigit())
            and all(c.islower() or c.isdigit() or c in "_-"
                    for c in pid)):
        errors.append("pack.id: must match ^[a-z0-9][a-z0-9_-]*$")
    version = pack.get("version")
    if version is not None:
        parts = version.split(".") if isinstance(version, str) else []
        if len(parts) != 3 or not all(p.isdigit() for p in parts):
            errors.append("pack.version: must be semver X.Y.Z")
    if "title" in pack and not (isinstance(pack["title"], str)
                                and pack["title"]):
        errors.append("pack.title: must be a non-empty string")

    match = pack.get("match")
    if match is not None:
        if not isinstance(match, dict):
            errors.append("pack.match: must be an object")
        else:
            _unknown_keys(match, {"guest", "host", "exclude"},
                          "pack.match", errors)
            guest = match.get("guest") or {}
            if isinstance(guest, dict):
                _unknown_keys(guest, {"arch", "os_family", "workload"},
                              "pack.match.guest", errors)
                for key in ("arch", "os_family", "workload"):
                    _check_string_list(guest, key, "pack.match.guest",
                                       errors)
            elif "guest" in match:
                errors.append("pack.match.guest: must be an object")
            host = match.get("host") or {}
            if isinstance(host, dict):
                _unknown_keys(host, {"chip", "platform", "jit_available",
                                     "thermal_class"},
                              "pack.match.host", errors)
                for key in ("chip", "platform", "thermal_class"):
                    _check_string_list(host, key, "pack.match.host",
                                       errors)
                _check_bool(host, "jit_available", "pack.match.host",
                            errors)
            elif "host" in match:
                errors.append("pack.match.host: must be an object")
            exclude = match.get("exclude") or {}
            if isinstance(exclude, dict):
                _unknown_keys(exclude, {"host"}, "pack.match.exclude",
                              errors)
                ehost = exclude.get("host") or {}
                if isinstance(ehost, dict):
                    _unknown_keys(ehost, {"ram_mb_below"},
                                  "pack.match.exclude.host", errors)
                    _check_int(ehost, "ram_mb_below",
                               "pack.match.exclude.host", errors, 0)
                elif "host" in exclude:
                    errors.append(
                        "pack.match.exclude.host: must be an object")
            elif "exclude" in match:
                errors.append("pack.match.exclude: must be an object")

    if "config" in pack:
        _validate_config(pack["config"], "pack.config", errors)

    modes = pack.get("modes")
    if modes is not None:
        if not isinstance(modes, dict):
            errors.append("pack.modes: must be an object")
        else:
            for name in sorted(modes):
                if not _is_safe_token(name):
                    errors.append(f"pack.modes: unsafe mode name "
                                  f"{name!r}")
                _validate_config(modes[name], f"pack.modes.{name}",
                                 errors)

    rationale = pack.get("rationale")
    if rationale is not None:
        if not isinstance(rationale, dict) or not all(
                isinstance(k, str) and isinstance(v, str)
                for k, v in rationale.items()):
            errors.append(
                "pack.rationale: must map dotted paths to strings")

    evidence = pack.get("evidence")
    if evidence is not None:
        if not isinstance(evidence, dict):
            errors.append("pack.evidence: must be an object")
        else:
            _unknown_keys(evidence, {"status", "notes", "records"},
                          "pack.evidence", errors)
            _check_enum(evidence, "status", "pack.evidence", errors,
                        {"unmeasured", "measured"})
            if "status" not in evidence:
                errors.append("pack.evidence.status: required")
            if "notes" in evidence and not isinstance(
                    evidence["notes"], str):
                errors.append("pack.evidence.notes: must be a string")
            records = evidence.get("records")
            if evidence.get("status") == "measured" and not records:
                errors.append("pack.evidence.records: measured evidence "
                              "requires records")
            if records is not None:
                if not isinstance(records, list):
                    errors.append("pack.evidence.records: must be a list")
                else:
                    for i, rec in enumerate(records):
                        rpath = f"pack.evidence.records[{i}]"
                        if not isinstance(rec, dict):
                            errors.append(f"{rpath}: must be an object")
                            continue
                        _unknown_keys(rec, {"date", "host", "guest",
                                            "method", "baseline",
                                            "pack"}, rpath, errors)
                        for key in ("date", "host", "guest", "method",
                                    "baseline", "pack"):
                            if key not in rec:
                                errors.append(f"{rpath}.{key}: required")
                        for key in ("date", "host", "guest", "method"):
                            if key in rec and not isinstance(rec[key],
                                                             str):
                                errors.append(
                                    f"{rpath}.{key}: must be a string")
                        for key in ("baseline", "pack"):
                            if key in rec and not isinstance(rec[key],
                                                             dict):
                                errors.append(
                                    f"{rpath}.{key}: must be an object")
    return errors


def parse_pack(data):
    """Parse .qtp bytes/str/dict into a validated pack dict.

    Raises QTPImportError listing every problem found.
    """
    if isinstance(data, (bytes, bytearray)):
        try:
            data = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise QTPImportError([f"pack: not valid UTF-8 ({exc})"])
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError as exc:
            raise QTPImportError([f"pack: invalid JSON ({exc})"])
    errors = validate_pack(data)
    if errors:
        raise QTPImportError(errors)
    return data


# ----------------------------------------------------------------- mapping

def _deep_merge(base, overlay):
    out = copy.deepcopy(base)
    for key, value in (overlay or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def import_pack(data, mode=None, host_ram_mb=None, host_core_count=None,
                platform="ios", jit_available=False,
                guest_drivers_available=None,
                capabilities=None, disk_image_path="<disk>"):
    """Import a .qtp pack into UTM config values + a QEMU argument list.

    capabilities: dict with optional bools snapshot_resume, iothreads,
    hugepages, io_uring. Defaults are conservative (all False): the
    caller enables only what the frontend actually supports, and every
    downgrade is reported in diagnostics, never silent.

    guest_drivers_available: list of driver names the guest has, or
    None when unknown (declared drivers are then reported, and no
    fallback device is substituted on a guess).

    Returns a dict: pack_id, pack_version, title, evidence_status,
    mode, utm_config, qemu_arguments, thermal_profile,
    driver_declarations, diagnostics, explanation.
    Raises QTPImportError on an invalid pack or unknown mode.
    """
    pack = parse_pack(data)
    caps = {"snapshot_resume": False, "iothreads": False,
            "hugepages": False, "io_uring": False}
    caps.update(capabilities or {})
    diagnostics = []

    if "," in disk_image_path or "\n" in disk_image_path:
        raise QTPImportError(
            ["options.disk_image_path: must not contain commas or "
             "newlines (QEMU -drive syntax)"])

    config = _deep_merge(SAFE_DEFAULTS, pack.get("config"))
    if mode is not None:
        variant = (pack.get("modes") or {}).get(mode)
        if variant is None:
            available = ", ".join(sorted(pack.get("modes") or {})) \
                or "(none)"
            raise QTPImportError(
                [f"mode {mode!r} not in pack; available: {available}"])
        config = _deep_merge(config, variant)

    # --- clamps / capability gating (mirrors qtp/resolver.py clamp) ---
    mem = config["memory"]
    if host_ram_mb:
        cap = max(256, int(host_ram_mb * 0.6))
        if mem["ram_mb"] > cap:
            diagnostics.append(
                f"memory.ram_mb clamped {mem['ram_mb']} -> {cap} "
                f"(60% of host RAM)")
            mem["ram_mb"] = cap
    cpu = config["cpu"]
    if host_core_count and cpu["vcpus"] > host_core_count:
        diagnostics.append(
            f"cpu.vcpus clamped {cpu['vcpus']} -> {host_core_count} "
            f"(host core count)")
        cpu["vcpus"] = host_core_count
    topo = cpu["topology"]
    if topo["sockets"] * topo["cores"] * topo["threads"] != cpu["vcpus"]:
        diagnostics.append(
            f"cpu.topology reset to 1x{cpu['vcpus']}x1 (topology did "
            f"not multiply to cpu.vcpus after merge/clamp)")
        cpu["topology"] = {"sockets": 1, "cores": cpu["vcpus"],
                           "threads": 1}
    if (config["tcg"]["threading"] == "multi" and not jit_available
            and platform == "ios"):
        diagnostics.append(
            "tcg.threading downgraded multi -> single (host policy)")
        config["tcg"]["threading"] = "single"

    disk = config["disk"]
    if disk["aio"] == "io_uring" and not caps["io_uring"]:
        diagnostics.append("disk.aio downgraded io_uring -> threads "
                           "(host has no io_uring)")
        disk["aio"] = "threads"
    if disk["aio"] == "native" and disk["cache"] != "none":
        diagnostics.append("disk.aio native requires cache=none; "
                           "downgraded to threads")
        disk["aio"] = "threads"

    huge = mem["hugepages"]
    if huge["mode"] in ("prefer", "require") and not caps["hugepages"]:
        diagnostics.append(
            f"memory.hugepages {huge['mode']} -> off (host/frontend "
            f"cannot provide hugepages)")
        huge["mode"] = "off"
    if mem["balloon_target_mb"] and \
            mem["balloon_target_mb"] >= mem["ram_mb"]:
        diagnostics.append("memory.balloon_target_mb dropped "
                           "(must be below ram_mb)")
        mem["balloon_target_mb"] = None

    io_cfg = config["io"]
    if io_cfg["iothreads"] and not caps["iothreads"]:
        diagnostics.append("io.iothreads -> 0 (frontend does not "
                           "support iothreads)")
        io_cfg["iothreads"] = 0
    if host_core_count and io_cfg["iothreads"] > host_core_count:
        diagnostics.append(
            f"io.iothreads clamped {io_cfg['iothreads']} -> "
            f"{host_core_count} (host core count)")
        io_cfg["iothreads"] = host_core_count
    for section in ("disk", "network"):
        if config[section]["queues"] > 1 and io_cfg["iothreads"] == 0:
            diagnostics.append(
                f"{section}.queues {config[section]['queues']} -> 1 "
                f"(multiqueue without iothreads only adds contention "
                f"here)")
            config[section]["queues"] = 1

    snap = config["snapshot"]
    if snap["resume"] in ("prefer", "require"):
        if not caps["snapshot_resume"]:
            diagnostics.append(
                f"snapshot.resume {snap['resume']} -> off (frontend "
                f"cannot resume snapshots)")
            snap["resume"] = "off"
        elif not snap["name"]:
            diagnostics.append("snapshot.resume -> off (no snapshot "
                               "named)")
            snap["resume"] = "off"

    # --- declared drivers (declare-only; never bundled or fetched) ---
    declarations = []
    section_for_kind = {"virtio-net": "network", "virtio-blk": "disk",
                        "virtio-gpu": "display", "balloon": "memory"}
    for req in config["drivers"]["required"]:
        entry = {"name": req["name"], "kind": req.get("kind"),
                 "source": req.get("source"),
                 "fallbackDevice": req.get("fallback_device"),
                 "satisfied": None}
        if guest_drivers_available is None:
            diagnostics.append(
                f"driver {req['name']} declared "
                f"({req.get('source') or 'source undeclared'}); guest "
                f"driver availability unknown, no fallback applied")
        elif req["name"] in guest_drivers_available:
            entry["satisfied"] = True
        else:
            entry["satisfied"] = False
            fallback = req.get("fallback_device")
            section = section_for_kind.get(req.get("kind"))
            if fallback and section and section != "memory":
                key = "interface" if section == "disk" else "device"
                diagnostics.append(
                    f"driver {req['name']} not in guest; "
                    f"{section}.{key} {config[section][key]} -> "
                    f"{fallback} (declared fallback)")
                config[section][key] = fallback
            elif fallback and section == "memory":
                diagnostics.append(
                    f"driver {req['name']} not in guest; balloon "
                    f"disabled (declared fallback)")
                mem["balloon"] = False
            else:
                diagnostics.append(
                    f"WARNING driver {req['name']} declared required "
                    f"but not in guest and no fallback declared; "
                    f"device may not work")
        declarations.append(entry)

    # --- QEMU argv (mirrors qtp/resolver.py render_argv order) ---
    argv = []
    tcg = config["tcg"]
    opts = [f"tb-size={tcg['tb_size_mb']}",
            "thread=" + tcg["threading"]]
    argv += ["-accel", "tcg," + ",".join(opts)]
    if tcg["icount_shift"] is not None:
        argv += ["-icount", f"shift={tcg['icount_shift']}"]
    model = cpu["model"]
    for feat in cpu["features_enable"]:
        model += f",+{feat}"
    for feat in cpu["features_disable"]:
        model += f",-{feat}"
    argv += ["-cpu", model]
    topo = cpu["topology"]
    argv += ["-smp", f"{cpu['vcpus']},sockets={topo['sockets']},"
                     f"cores={topo['cores']},threads={topo['threads']}"]
    argv += ["-m", str(mem["ram_mb"])]
    if mem["prealloc"]:
        argv += ["-mem-prealloc"]
    if mem["balloon"]:
        argv += ["-device", "virtio-balloon-pci"]
    disp = config["display"]
    argv += ["-device", f"{disp['device']},xres={disp['max_width']},"
                        f"yres={disp['max_height']}"]
    for i in range(io_cfg["iothreads"]):
        argv += ["-object", f"iothread,id=iothread{i}"]
    drive = (f"file={disk_image_path},format={disk['format']},"
             f"cache={disk['cache']},aio={disk['aio']}")
    if disk["discard"] != "ignore":
        drive += f",discard={disk['discard']}"
    if disk["detect_zeroes"] != "off":
        drive += f",detect-zeroes={disk['detect_zeroes']}"
    if io_cfg["iothreads"]:
        drive += ",iothread=iothread0"
    argv += ["-drive", drive]
    if disk["interface"] == "virtio" and disk["queues"] > 1:
        argv += ["-device", f"virtio-blk-pci,num-queues={disk['queues']}"]
    net = config["network"]
    netdev = "user,id=net0"
    if net["mtu"]:
        netdev += f",mtu={net['mtu']}"
    argv += ["-netdev", netdev]
    device = net["device"] + ",netdev=net0"
    if net["queues"] > 1 and "virtio" in net["device"]:
        device += ",mq=on"
    argv += ["-device", device]
    argv += ["-device", config["input"]["pointer"]]
    if snap["resume"] in ("prefer", "require") and snap["name"]:
        argv += ["-loadvm", snap["name"]]

    # --- UTM config values (semantic; see README mapping table) ---
    utm = {
        "cpuModel": cpu["model"],
        "cpuFeaturesEnable": list(cpu["features_enable"]),
        "cpuFeaturesDisable": list(cpu["features_disable"]),
        "cpuCount": cpu["vcpus"],
        "cpuTopology": dict(cpu["topology"]),
        "tcgTBSizeMB": tcg["tb_size_mb"],
        "tcgThreading": tcg["threading"],
        "icountShift": tcg["icount_shift"],
        "memoryMB": mem["ram_mb"],
        "balloonEnabled": mem["balloon"],
        "balloonTargetMB": mem["balloon_target_mb"],
        "memoryPrealloc": mem["prealloc"],
        "hugepagesMode": huge["mode"],
        "hugepagesSizeMB": huge["size_mb"],
        "displayDevice": disp["device"],
        "displayWidth": disp["max_width"],
        "displayHeight": disp["max_height"],
        "displayRefreshHzCap": disp["refresh_hz_cap"],
        "diskInterface": disk["interface"],
        "diskFormat": disk["format"],
        "diskCache": disk["cache"],
        "diskAIO": disk["aio"],
        "diskDiscard": disk["discard"],
        "diskDetectZeroes": disk["detect_zeroes"],
        "diskQueues": disk["queues"],
        "diskClusterSizeKB": disk["cluster_size_kb"],
        "diskPreallocation": disk["preallocation"],
        "networkDevice": net["device"],
        "networkMTU": net["mtu"],
        "networkQueues": net["queues"],
        "pointerDevice": config["input"]["pointer"],
        "ioThreads": io_cfg["iothreads"],
        "snapshotResume": snap["resume"],
        "snapshotName": snap["name"],
        "snapshotInvalidateOn": list(snap["invalidate_on"]),
    }

    thermal = config["thermal"]
    thermal_profile = None
    if thermal["steps"]:
        thermal_profile = {
            "steps": [
                {"name": s["name"],
                 "vcpusCap": s.get("vcpus_cap"),
                 "refreshHzCap": s.get("refresh_hz_cap"),
                 "resolutionScale": s.get("resolution_scale", 1.0)}
                for s in thermal["steps"]],
            "curve": [
                {"afterSeconds": e["after_seconds"],
                 "expectedState": e.get("expected_state"),
                 "step": e["step"]}
                for e in thermal["curve"]],
        }
    else:
        diagnostics.append("thermal: pack declares no step ladder; "
                           "frontend default governor behaviour applies")

    explanation = [
        f"pack {pack['id']} v{pack['version']} imported"
        + (f"; mode: {mode}" if mode else "")
        + f"; evidence: {pack['evidence']['status']}"]
    for path in sorted(pack.get("rationale") or {}):
        explanation.append(f"{path}: {pack['rationale'][path]}")

    return {
        "pack_id": pack["id"],
        "pack_version": pack["version"],
        "title": pack["title"],
        "evidence_status": pack["evidence"]["status"],
        "mode": mode,
        "utm_config": utm,
        "qemu_arguments": argv,
        "thermal_profile": thermal_profile,
        "driver_declarations": declarations,
        "diagnostics": diagnostics,
        "explanation": explanation,
    }
