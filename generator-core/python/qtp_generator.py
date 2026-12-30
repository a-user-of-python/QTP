"""QTP generator core -- Python mirror of the Swift QTPGeneratorCore.

Purpose: given a host device (model identifier such as "iPhone17,1") and a
guest profile (e.g. Windows 11 ARM64), generate a valid ``qtp-pack/1`` pack
plus a per-device thermal-calibration sidecar template.

This module is the host-testable mirror of the Swift core in
``../Sources/QTPGeneratorCore``. The two implementations share the device
table, guest profiles, sizing rules, and validation rules; the test suite
checks table parity between them. Keep them in sync.

Honesty rules (same as the rest of QTP):
- Every generated pack is ``evidence.status == "unmeasured"``. Sizing rules
  below are starting hypotheses for A/B measurement, not performance claims.
- Drivers are declared only (name/kind/source/fallback). No blobs, URLs,
  or paths ever enter a pack.
- Per-device calibration is NEVER embedded in a pack (the qtp-pack/1 schema
  is closed, and calibration describes one unit, not a model). It is a
  separate sidecar document the frontend persists locally.
- The device table is nominal. A frontend probe (physical RAM, processor
  count, display) always wins over the table; see ``DeviceProfile`` fields
  ``ram_mb`` / core counts being overridable via ``probe_overrides``.

Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field, replace

FORMAT = "qtp-pack/1"
GENERATOR_VERSION = "0.1.0"

# ---------------------------------------------------------------------------
# Device detection
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DeviceProfile:
    """Nominal host description derived from a model identifier."""

    identifier: str          # e.g. "iPhone17,1"
    marketing_name: str      # e.g. "iPhone 16 Pro"
    chip: str | None         # pack match slug, e.g. "apple-a18-pro"; None = unknown
    ram_mb: int
    perf_cores: int
    efficiency_cores: int
    display_width_px: int
    display_height_px: int
    display_refresh_hz: int
    thermal_class: str       # "phone" | "tablet"
    platform: str = "ios"
    known: bool = True       # False for the unknown-device fallback

    @property
    def total_cores(self) -> int:
        return self.perf_cores + self.efficiency_cores

    @property
    def slug(self) -> str:
        return re.sub(r"[^a-z0-9]+", "-", self.identifier.lower()).strip("-")


def _iphone(identifier, name, chip, ram_gb, w, h, hz):
    return DeviceProfile(identifier, name, chip, ram_gb * 1024, 2, 4, w, h, hz,
                         "phone")


def _ipad(identifier, name, chip, ram_gb, perf, eff, w, h, hz):
    return DeviceProfile(identifier, name, chip, ram_gb * 1024, perf, eff,
                         w, h, hz, "tablet")


# Nominal table for recent devices. RAM is the base configuration where a
# model ships in multiple RAM tiers (iPad Pro); a runtime probe overrides.
# M4 iPad Pro low-storage tiers are 9-core (3P+6E) and 8 GB; the table uses
# the 10-core/8 GB nominal and the probe is authoritative.
_DEVICES = [
    # iPhone 13 / SE (3rd gen) / 14 -- A15
    _iphone("iPhone14,2", "iPhone 13 Pro", "apple-a15", 6, 1170, 2532, 120),
    _iphone("iPhone14,3", "iPhone 13 Pro Max", "apple-a15", 6, 1284, 2778, 120),
    _iphone("iPhone14,4", "iPhone 13 mini", "apple-a15", 4, 1080, 2340, 60),
    _iphone("iPhone14,5", "iPhone 13", "apple-a15", 4, 1170, 2532, 60),
    _iphone("iPhone14,6", "iPhone SE (3rd generation)", "apple-a15", 4, 750, 1334, 60),
    _iphone("iPhone14,7", "iPhone 14", "apple-a15", 6, 1170, 2532, 60),
    _iphone("iPhone14,8", "iPhone 14 Plus", "apple-a15", 6, 1284, 2778, 60),
    # iPhone 14 Pro / 15 -- A16
    _iphone("iPhone15,2", "iPhone 14 Pro", "apple-a16", 6, 1179, 2556, 120),
    _iphone("iPhone15,3", "iPhone 14 Pro Max", "apple-a16", 6, 1290, 2796, 120),
    _iphone("iPhone15,4", "iPhone 15", "apple-a16", 6, 1179, 2556, 60),
    _iphone("iPhone15,5", "iPhone 15 Plus", "apple-a16", 6, 1290, 2796, 60),
    # iPhone 15 Pro -- A17 Pro
    _iphone("iPhone16,1", "iPhone 15 Pro", "apple-a17-pro", 8, 1179, 2556, 120),
    _iphone("iPhone16,2", "iPhone 15 Pro Max", "apple-a17-pro", 8, 1290, 2796, 120),
    # iPhone 16 family -- A18 / A18 Pro
    _iphone("iPhone17,1", "iPhone 16 Pro", "apple-a18-pro", 8, 1206, 2622, 120),
    _iphone("iPhone17,2", "iPhone 16 Pro Max", "apple-a18-pro", 8, 1320, 2868, 120),
    _iphone("iPhone17,3", "iPhone 16", "apple-a18", 8, 1179, 2556, 60),
    _iphone("iPhone17,4", "iPhone 16 Plus", "apple-a18", 8, 1290, 2796, 60),
    _iphone("iPhone17,5", "iPhone 16e", "apple-a18", 8, 1170, 2532, 60),
    # iPad mini / Air
    _ipad("iPad14,1", "iPad mini (6th generation)", "apple-a15", 4, 2, 4, 1488, 2266, 60),
    _ipad("iPad14,2", "iPad mini (6th generation)", "apple-a15", 4, 2, 4, 1488, 2266, 60),
    _ipad("iPad13,16", "iPad Air (5th generation)", "apple-m1", 8, 4, 4, 1640, 2360, 60),
    _ipad("iPad13,17", "iPad Air (5th generation)", "apple-m1", 8, 4, 4, 1640, 2360, 60),
    _ipad("iPad14,8", "iPad Air 11-inch (M2)", "apple-m2", 8, 4, 4, 1640, 2360, 60),
    _ipad("iPad14,9", "iPad Air 11-inch (M2)", "apple-m2", 8, 4, 4, 1640, 2360, 60),
    _ipad("iPad14,10", "iPad Air 13-inch (M2)", "apple-m2", 8, 4, 4, 2048, 2732, 60),
    _ipad("iPad14,11", "iPad Air 13-inch (M2)", "apple-m2", 8, 4, 4, 2048, 2732, 60),
    _ipad("iPad15,3", "iPad Air 11-inch (M3)", "apple-m3", 8, 4, 4, 1640, 2360, 60),
    _ipad("iPad15,4", "iPad Air 11-inch (M3)", "apple-m3", 8, 4, 4, 1640, 2360, 60),
    _ipad("iPad15,5", "iPad Air 13-inch (M3)", "apple-m3", 8, 4, 4, 2048, 2732, 60),
    _ipad("iPad15,6", "iPad Air 13-inch (M3)", "apple-m3", 8, 4, 4, 2048, 2732, 60),
    # iPad Pro
    _ipad("iPad13,4", "iPad Pro 11-inch (M1)", "apple-m1", 8, 4, 4, 1668, 2388, 120),
    _ipad("iPad13,5", "iPad Pro 11-inch (M1)", "apple-m1", 8, 4, 4, 1668, 2388, 120),
    _ipad("iPad13,6", "iPad Pro 11-inch (M1)", "apple-m1", 8, 4, 4, 1668, 2388, 120),
    _ipad("iPad13,7", "iPad Pro 11-inch (M1)", "apple-m1", 8, 4, 4, 1668, 2388, 120),
    _ipad("iPad13,8", "iPad Pro 12.9-inch (M1)", "apple-m1", 8, 4, 4, 2048, 2732, 120),
    _ipad("iPad13,9", "iPad Pro 12.9-inch (M1)", "apple-m1", 8, 4, 4, 2048, 2732, 120),
    _ipad("iPad13,10", "iPad Pro 12.9-inch (M1)", "apple-m1", 8, 4, 4, 2048, 2732, 120),
    _ipad("iPad13,11", "iPad Pro 12.9-inch (M1)", "apple-m1", 8, 4, 4, 2048, 2732, 120),
    _ipad("iPad14,3", "iPad Pro 11-inch (M2)", "apple-m2", 8, 4, 4, 1668, 2388, 120),
    _ipad("iPad14,4", "iPad Pro 11-inch (M2)", "apple-m2", 8, 4, 4, 1668, 2388, 120),
    _ipad("iPad14,5", "iPad Pro 12.9-inch (M2)", "apple-m2", 8, 4, 4, 2048, 2732, 120),
    _ipad("iPad14,6", "iPad Pro 12.9-inch (M2)", "apple-m2", 8, 4, 4, 2048, 2732, 120),
    _ipad("iPad16,3", "iPad Pro 11-inch (M4)", "apple-m4", 8, 4, 6, 1668, 2420, 120),
    _ipad("iPad16,4", "iPad Pro 11-inch (M4)", "apple-m4", 8, 4, 6, 1668, 2420, 120),
    _ipad("iPad16,5", "iPad Pro 13-inch (M4)", "apple-m4", 8, 4, 6, 2064, 2752, 120),
    _ipad("iPad16,6", "iPad Pro 13-inch (M4)", "apple-m4", 8, 4, 6, 2064, 2752, 120),
]

DEVICES_BY_IDENTIFIER = {d.identifier: d for d in _DEVICES}


def detect_device(identifier, probe_overrides=None):
    """Map a model identifier to a DeviceProfile.

    Unknown identifiers never raise: they fall back to a conservative
    profile (chip unknown, so generated packs omit the chip match) whose
    thermal class follows the identifier family. ``probe_overrides`` is a
    dict of DeviceProfile field names to measured values from the frontend
    (e.g. ``{"ram_mb": 12288, "perf_cores": 2}``); probe always wins over
    the nominal table.
    """
    ident = (identifier or "").strip()
    device = DEVICES_BY_IDENTIFIER.get(ident)
    if device is None:
        if ident.lower().startswith("ipad"):
            device = DeviceProfile(
                ident or "iPad-unknown", "Unknown iPad", None, 4096, 2, 4,
                1640, 2360, 60, "tablet", known=False)
        else:
            # iPhone and anything unrecognised: assume the tighter envelope.
            device = DeviceProfile(
                ident or "iPhone-unknown", "Unknown iPhone-class device",
                None, 4096, 2, 4, 1170, 2532, 60, "phone", known=False)
    if probe_overrides:
        allowed = {f for f in DeviceProfile.__dataclass_fields__}
        clean = {k: v for k, v in probe_overrides.items() if k in allowed}
        if clean:
            device = replace(device, **clean)
    return device


# ---------------------------------------------------------------------------
# Guest profiles
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DriverDeclaration:
    """Declared, never bundled: name/kind/source/fallback only."""

    name: str
    kind: str            # virtio-net | virtio-blk | virtio-gpu | balloon | other
    source: str          # guest-bundled | user-supplied | frontend-provided
    fallback_device: str

    def to_pack_dict(self):
        return {"name": self.name, "kind": self.kind, "source": self.source,
                "fallback_device": self.fallback_device}


def _virtio_drivers(source):
    return (
        DriverDeclaration("virtio_net", "virtio-net", source, "e1000"),
        DriverDeclaration("virtio_blk", "virtio-blk", source, "ide-hd"),
        DriverDeclaration("virtio_gpu", "virtio-gpu", source, "ramfb"),
        DriverDeclaration("virtio_balloon", "balloon", source, "none"),
    )


@dataclass(frozen=True)
class GuestProfile:
    id: str
    title: str
    arch: str                    # "aarch64" | "x86_64"
    os_family: str               # "windows" | "linux"
    workloads: tuple
    min_ram_mb: int
    preferred_ram_mb: int
    max_ram_mb: int
    preferred_vcpus: int
    max_vcpus: int
    display_max_width: int
    display_max_height: int
    drivers: tuple
    # Relative sustained-load factor used only to shift the hypothesised
    # heat curve earlier/later (1.0 = baseline). Not a measured quantity.
    thermal_load: float = 1.0
    notes: str = ""


GUEST_PROFILES = {
    g.id: g for g in [
        GuestProfile(
            id="windows-11-arm64", title="Windows 11 ARM64",
            arch="aarch64", os_family="windows", workloads=("desktop",),
            min_ram_mb=4096, preferred_ram_mb=6144, max_ram_mb=8192,
            preferred_vcpus=4, max_vcpus=6,
            display_max_width=1920, display_max_height=1200,
            # virtio-win drivers are user-supplied; the pack only declares
            # the need and the emulated fallback for each device.
            drivers=_virtio_drivers("user-supplied"),
            thermal_load=1.25,
            notes="Windows desktop workload; virtio drivers declared as "
                  "user-supplied, never bundled."),
        GuestProfile(
            id="linux-arm64-desktop", title="Linux ARM64 desktop",
            arch="aarch64", os_family="linux",
            workloads=("desktop", "sbc-image"),
            min_ram_mb=1024, preferred_ram_mb=3072, max_ram_mb=6144,
            preferred_vcpus=4, max_vcpus=6,
            display_max_width=1920, display_max_height=1200,
            drivers=_virtio_drivers("guest-bundled"),
            thermal_load=1.0,
            notes="Mainline Linux arm64 ships virtio drivers."),
        GuestProfile(
            id="linux-arm64-server", title="Linux ARM64 server (headless)",
            arch="aarch64", os_family="linux", workloads=("server",),
            min_ram_mb=512, preferred_ram_mb=2048, max_ram_mb=4096,
            preferred_vcpus=2, max_vcpus=4,
            display_max_width=1280, display_max_height=800,
            drivers=_virtio_drivers("guest-bundled")[:2] +
                    (_virtio_drivers("guest-bundled")[3],),
            thermal_load=0.8,
            notes="Headless: display cap is a console framebuffer only."),
        GuestProfile(
            id="linux-arm64-sbc", title="Linux ARM64 SBC image",
            arch="aarch64", os_family="linux", workloads=("sbc-image",),
            min_ram_mb=512, preferred_ram_mb=1536, max_ram_mb=4096,
            preferred_vcpus=2, max_vcpus=4,
            display_max_width=1280, display_max_height=800,
            drivers=_virtio_drivers("guest-bundled"),
            thermal_load=0.8,
            notes="Single-board-computer image run as a VM guest."),
        GuestProfile(
            id="linux-x86_64-desktop", title="Linux x86_64 desktop (emulated)",
            arch="x86_64", os_family="linux", workloads=("desktop",),
            min_ram_mb=2048, preferred_ram_mb=4096, max_ram_mb=6144,
            preferred_vcpus=2, max_vcpus=4,
            display_max_width=1280, display_max_height=800,
            drivers=_virtio_drivers("guest-bundled"),
            thermal_load=1.5,
            notes="Cross-architecture emulation on an ARM host; sizing is "
                  "deliberately conservative and unmeasured."),
    ]
}


def guest_profile(guest_id):
    try:
        return GUEST_PROFILES[guest_id]
    except KeyError:
        raise GeneratorError(
            f"unknown guest profile {guest_id!r}; known: "
            + ", ".join(sorted(GUEST_PROFILES))) from None


class GeneratorError(ValueError):
    """Raised when no honest pack can be generated for the pairing."""


# ---------------------------------------------------------------------------
# Thermal governor profiles + per-device calibration
# ---------------------------------------------------------------------------

THERMAL_STATES = ("nominal", "fair", "serious", "critical")


@dataclass(frozen=True)
class GovernorProfile:
    """One user-facing thermal mode (mirrors qtp/thermal.py MODE_POLICY)."""

    name: str                    # performance | balanced | battery
    step_at: dict                # thermal state -> minimum step index
    recover_after_s: float       # cool hysteresis window
    step_floor: int              # minimum step even when cool


GOVERNOR_PROFILES = {
    "performance": GovernorProfile(
        "performance",
        {"nominal": 0, "fair": 0, "serious": 1, "critical": 3}, 30.0, 0),
    "balanced": GovernorProfile(
        "balanced",
        {"nominal": 0, "fair": 1, "serious": 2, "critical": 3}, 60.0, 0),
    "battery": GovernorProfile(
        "battery",
        {"nominal": 1, "fair": 2, "serious": 3, "critical": 3}, 120.0, 1),
}


@dataclass
class Calibration:
    """Per-device learned thermal behaviour (sidecar, never in a pack).

    Field names match qtp/thermal.py ``Calibration`` so a frontend can hand
    this document straight to the governor. ``observations == 0`` means
    uncalibrated: pack thresholds apply as written and must be labelled so.
    """

    device_identifier: str
    chip: str | None = None
    heat_rate: float = 0.0        # thermal states gained / minute under load
    cool_rate: float = 0.0        # thermal states shed / minute after step-down
    seconds_to_serious: float = 0.0
    observations: int = 0
    governor_mode: str = "balanced"

    @property
    def calibrated(self) -> bool:
        return self.observations > 0

    def _ema(self, current, sample, alpha=0.3):
        if self.observations == 0 or current == 0.0:
            return sample
        return current + alpha * (sample - current)

    def observe_transition(self, from_state, to_state, elapsed_s):
        if elapsed_s <= 0 or from_state == to_state:
            return
        delta = THERMAL_STATES.index(to_state) - THERMAL_STATES.index(from_state)
        rate = abs(delta) / (elapsed_s / 60.0)
        if delta > 0:
            self.heat_rate = self._ema(self.heat_rate, rate)
        else:
            self.cool_rate = self._ema(self.cool_rate, rate)
        self.observations += 1

    def observe_time_to_serious(self, seconds):
        if seconds > 0:
            self.seconds_to_serious = self._ema(
                self.seconds_to_serious, float(seconds))
            self.observations += 1

    def curve_time_scale(self, implied_heat_rate):
        """Bounded heat-curve time scaling, mirroring qtp/thermal.py.

        A unit that heats faster than the pack curve implies gets
        anticipation earlier (scale < 1); a cool unit later (scale > 1).
        Bounded to [0.4, 2.5] so one odd observation cannot make the
        governor paranoid or asleep. Uncalibrated -> 1.0 (curve as written).
        """
        if not self.calibrated or self.heat_rate <= 0 or implied_heat_rate <= 0:
            return 1.0
        return max(0.4, min(2.5, implied_heat_rate / self.heat_rate))

    def to_sidecar_dict(self):
        return {
            "format": "qtp-calibration/1",
            "device_identifier": self.device_identifier,
            "chip": self.chip,
            "governor_mode": self.governor_mode,
            "calibrated": self.calibrated,
            "heat_rate": self.heat_rate,
            "cool_rate": self.cool_rate,
            "seconds_to_serious": self.seconds_to_serious,
            "observations": self.observations,
            "notes": "Per-device calibration. Persisted by the frontend for "
                     "this unit only; never shipped inside a pack. "
                     "observations=0 means uncalibrated.",
        }

    @classmethod
    def template_for(cls, device, governor_mode="balanced"):
        if governor_mode not in GOVERNOR_PROFILES:
            raise GeneratorError(f"unknown governor mode {governor_mode!r}")
        return cls(device_identifier=device.identifier, chip=device.chip,
                   governor_mode=governor_mode)


# ---------------------------------------------------------------------------
# Pack generation
# ---------------------------------------------------------------------------


def _floor_to(value, step):
    return max(step, (value // step) * step)


def _sizing(device, guest, jit_available):
    """Deterministic starting-hypothesis sizing. Returns a dict.

    Rules (all hypotheses to A/B measure, none are claims):
    - Guest RAM: guest-preferred, capped at 50% of host RAM on phones /
      60% on tablets (resolver clamps at 60%), floored to 512 MB, never
      above the guest maximum. Refuse if the cap is below the guest
      minimum instead of generating a pack that cannot boot the guest.
    - vCPUs: balanced = perf cores + 1 (host UI/I/O headroom), performance
      = total cores - 2, battery = perf cores; each clamped to
      [1, guest max] and to the host core count.
    - Display: phone cap 1280x800, tablet cap 1600x1200, further capped by
      the guest profile. Refresh cap 30 Hz base on a JIT-less host.
    - TB cache: larger where RAM allows on JIT-less hosts (re-translation
      trade-off); 128 MB where JIT exists.
    """
    ram_fraction = 0.6 if device.thermal_class == "tablet" else 0.5
    ram_cap = int(device.ram_mb * ram_fraction)
    if ram_cap < guest.min_ram_mb:
        raise GeneratorError(
            f"{guest.title} needs at least {guest.min_ram_mb} MB guest RAM; "
            f"{device.marketing_name} ({device.ram_mb} MB host) caps guest "
            f"RAM at {ram_cap} MB under the {int(ram_fraction * 100)}% rule. "
            "Refusing to generate a pack that cannot boot the guest.")
    ram_mb = _floor_to(min(guest.preferred_ram_mb, guest.max_ram_mb, ram_cap), 512)
    ram_mb = max(ram_mb, guest.min_ram_mb)
    battery_ram_mb = max(guest.min_ram_mb, _floor_to(ram_mb * 3 // 4, 512))

    def clamp_vcpus(n):
        return max(1, min(n, guest.max_vcpus, device.total_cores))

    vcpus = {
        "balanced": clamp_vcpus(min(guest.preferred_vcpus,
                                    device.perf_cores + 1)),
        "performance": clamp_vcpus(device.total_cores - 2),
        "battery": clamp_vcpus(min(2, device.perf_cores)),
    }
    # Modes must be ordered: battery <= balanced <= performance.
    vcpus["battery"] = min(vcpus["battery"], vcpus["balanced"])
    vcpus["performance"] = max(vcpus["performance"], vcpus["balanced"])

    if device.thermal_class == "tablet":
        disp_w, disp_h = 1600, 1200
    else:
        disp_w, disp_h = 1280, 800
    disp_w = min(disp_w, guest.display_max_width)
    disp_h = min(disp_h, guest.display_max_height)

    if jit_available:
        tb_size_mb = 128
    elif device.ram_mb >= 8192:
        tb_size_mb = 256
    elif device.ram_mb >= 6144:
        tb_size_mb = 128
    else:
        tb_size_mb = 64

    return {
        "ram_mb": ram_mb,
        "battery_ram_mb": battery_ram_mb,
        "balloon_target_mb": max(256, _floor_to(ram_mb // 2, 256))
        if ram_mb >= 1024 else None,
        "vcpus": vcpus,
        "display_width": disp_w,
        "display_height": disp_h,
        "tb_size_mb": tb_size_mb,
        "refresh_hz_cap": 30,
        # Smallest host RAM (MB) that passes the fraction rule for this
        # guest; packs exclude hosts below it.
        "exclude_ram_below_mb": int(guest.min_ram_mb / ram_fraction),
    }


def _thermal_section(device, guest, sizing):
    """Step ladder + hypothesised heat curve for config.thermal."""
    base_refresh = sizing["refresh_hz_cap"]
    steps = [
        {"name": "full", "vcpus_cap": None,
         "refresh_hz_cap": base_refresh, "resolution_scale": 1.0},
        {"name": "warm", "vcpus_cap": sizing["vcpus"]["balanced"],
         "refresh_hz_cap": 20, "resolution_scale": 0.85},
        {"name": "hot", "vcpus_cap": sizing["vcpus"]["battery"],
         "refresh_hz_cap": 15, "resolution_scale": 0.7},
        {"name": "critical", "vcpus_cap": 1,
         "refresh_hz_cap": 10, "resolution_scale": 0.5},
    ]
    # Heavier guests / tighter envelopes heat sooner. Hypothesis only;
    # per-device calibration shifts these times on the real unit.
    if device.thermal_class == "tablet":
        fair_s, serious_s = 600, 1500
    else:
        fair_s, serious_s = 300, 900
    fair_s = int(fair_s / guest.thermal_load)
    serious_s = int(serious_s / guest.thermal_load)
    curve = [
        {"after_seconds": fair_s, "expected_state": "fair", "step": 1},
        {"after_seconds": serious_s, "expected_state": "serious", "step": 2},
    ]
    return {"steps": steps, "curve": curve}


def generate_pack(device, guest, jit_available=False, version=GENERATOR_VERSION):
    """Generate a qtp-pack/1 dict for a DeviceProfile x GuestProfile.

    ``jit_available`` defaults to False (iOS-class hosts). Raises
    GeneratorError if the pairing cannot honestly boot the guest.
    """
    if isinstance(guest, str):
        guest = guest_profile(guest)
    s = _sizing(device, guest, jit_available)
    v = s["vcpus"]

    def cpu_block(n):
        return {"model": "max", "vcpus": n,
                "topology": {"sockets": 1, "cores": n, "threads": 1},
                "features_enable": [], "features_disable": []}

    host_match = {"platform": [device.platform],
                  "jit_available": bool(jit_available),
                  "thermal_class": [device.thermal_class]}
    if device.chip:
        host_match["chip"] = [device.chip]

    pack = {
        "format": FORMAT,
        "id": f"{guest.id}__{device.slug}",
        "version": version,
        "title": (f"{guest.title} on {device.marketing_name} "
                  f"({device.identifier}) — generated, unmeasured"),
        "match": {
            "guest": {"arch": [guest.arch], "os_family": [guest.os_family],
                      "workload": list(guest.workloads)},
            "host": host_match,
            "exclude": {"host": {"ram_mb_below": s["exclude_ram_below_mb"]}},
        },
        "config": {
            "tcg": {"tb_size_mb": s["tb_size_mb"],
                    "threading": "multi" if jit_available else "single",
                    "icount_shift": None},
            "cpu": cpu_block(v["balanced"]),
            "memory": {"ram_mb": s["ram_mb"], "balloon": True,
                       "balloon_target_mb": s["balloon_target_mb"],
                       "prealloc": False,
                       "hugepages": {"mode": "off", "size_mb": None}},
            "display": {"device": "virtio-gpu-pci",
                        "max_width": s["display_width"],
                        "max_height": s["display_height"],
                        "refresh_hz_cap": s["refresh_hz_cap"]},
            "disk": {"interface": "virtio", "cache": "writeback",
                     "aio": "threads", "format": "qcow2",
                     "cluster_size_kb": 64, "preallocation": "off",
                     "discard": "unmap", "detect_zeroes": "off",
                     "queues": 1},
            "network": {"device": "virtio-net-pci", "mtu": None, "queues": 1},
            "input": {"pointer": "usb-tablet"},
            "io": {"iothreads": 0},
            "snapshot": {"resume": "prefer", "name": "qtp-boot",
                         "invalidate_on": ["image-change", "config-change"]},
            "drivers": {"required": [d.to_pack_dict() for d in guest.drivers]},
            "thermal": _thermal_section(device, guest, s),
        },
        # Governor mode variants, merged over config by the resolver.
        # Names are the thermal-governor modes: performance/balanced/battery.
        "modes": {
            "performance": {
                "cpu": cpu_block(v["performance"]),
                "display": {"refresh_hz_cap": min(60, device.display_refresh_hz)},
            },
            "balanced": {
                "cpu": cpu_block(v["balanced"]),
                "display": {"max_width": s["display_width"],
                            "max_height": s["display_height"],
                            "refresh_hz_cap": s["refresh_hz_cap"]},
            },
            "battery": {
                "cpu": cpu_block(v["battery"]),
                "display": {"max_width": max(640, s["display_width"] * 4 // 5),
                            "max_height": max(480, s["display_height"] * 4 // 5),
                            "refresh_hz_cap": 15},
                "memory": {"ram_mb": s["battery_ram_mb"]},
            },
        },
        "rationale": {
            "tcg.tb_size_mb": "Starting hypothesis for A/B measurement: "
                              "interpreter re-translation cost vs RAM on a "
                              "JIT-less host. Not a claim — see evidence.",
            "tcg.threading": ("Multi-thread TCG where the host permits JIT."
                              if jit_available else
                              "Single-thread TCG is the safe baseline on "
                              "JIT-less iOS-class hosts."),
            "cpu.vcpus": (f"Balanced hypothesis: perf cores + 1 "
                          f"({device.perf_cores}+1) leaves host UI/I/O "
                          "headroom. Performance/battery modes bracket it. "
                          "To be A/B measured."),
            "memory.ram_mb": (f"Guest-preferred RAM capped at "
                              f"{'60' if device.thermal_class == 'tablet' else '50'}% "
                              f"of {device.ram_mb} MB host RAM to avoid host "
                              "memory-pressure kills; resolver also clamps."),
            "display.max_width": "Framebuffer-cost hypothesis: capping guest "
                                 "resolution reduces redraw cost on an "
                                 "interpreted GPU path. To be measured.",
            "display.refresh_hz_cap": "Hypothesis: interpreted display path "
                                      "cannot usefully exceed this in "
                                      "balanced mode. To be measured.",
            "disk.interface": "virtio where guest drivers exist; cheaper "
                              "than emulated IDE/SATA.",
            "disk.discard": "Guest trim passed to qcow2 keeps the image "
                            "small on device storage; correctness check "
                            "required in benchmarks.",
            "network.device": "virtio-net where guest drivers exist; "
                              "cheaper than emulated e1000-class NICs.",
            "input.pointer": "usb-tablet gives absolute pointer positioning, "
                             "avoiding pointer-grab weirdness on touch hosts.",
            "snapshot.resume": "Resume from saved boot state instead of cold "
                               "boot where the frontend supports it; "
                               "invalidated on image/config change. "
                               "Unmeasured.",
            "drivers.required": "Declared only, never bundled: "
                                + ("virtio drivers are user-supplied for "
                                   "this guest; emulated fallbacks named."
                                   if guest.os_family == "windows" else
                                   "this guest ships virtio drivers; "
                                   "fallbacks named for guests that do not."),
            "thermal.curve": "Hypothesis heat curve for this pairing, "
                             "unmeasured. Per-device calibration (sidecar, "
                             "never in the pack) shifts it in time for the "
                             "individual unit.",
            "modes": "performance/balanced/battery are the thermal-governor "
                     "user modes; the governor steps the ladder in "
                     "config.thermal and never overrides the user's mode "
                     "upward. Critical state forces the bottom step.",
        },
        "evidence": {
            "status": "unmeasured",
            "notes": ("Generated by QTP generator-core "
                      f"v{GENERATOR_VERSION} from the nominal device table "
                      f"({device.identifier}, known="
                      f"{str(device.known).lower()}) and the "
                      f"{guest.id} guest profile. Every value is a starting "
                      "hypothesis for docs/BENCHMARKS.md A/B runs on real "
                      "hardware. No performance claim is made."),
        },
    }
    errors = validate_pack(pack)
    if errors:
        raise GeneratorError("generated pack failed validation: "
                             + "; ".join(errors))
    return pack


def generate(identifier, guest_id, jit_available=False, probe_overrides=None,
             governor_mode="balanced"):
    """Convenience: identifier + guest id -> (pack, calibration sidecar)."""
    device = detect_device(identifier, probe_overrides)
    guest = guest_profile(guest_id)
    pack = generate_pack(device, guest, jit_available=jit_available)
    calibration = Calibration.template_for(device, governor_mode)
    return pack, calibration.to_sidecar_dict()


# ---------------------------------------------------------------------------
# Validation (mirror of qtp/resolver.py validate_pack + schema constraints)
# ---------------------------------------------------------------------------
#
# The reference resolver's validate_pack checks: format, required keys,
# evidence status/records, driver provenance + no blob/url/path, thermal
# curve step bounds + expected_state. This mirror additionally enforces the
# closed-schema rules from schema/qtp-pack.schema.json (allowed keys,
# enums, numeric ranges, id/version patterns) so a generated pack that
# passes here also passes the schema. It does not import the resolver.

_TOP_KEYS = {"format", "id", "version", "title", "match", "config", "modes",
             "rationale", "evidence"}
_CONFIG_KEYS = {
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
_ENUMS = {
    ("tcg", "threading"): {"single", "multi"},
    ("disk", "cache"): {"none", "writeback", "writethrough", "directsync",
                        "unsafe"},
    ("disk", "aio"): {"native", "threads", "io_uring"},
    ("disk", "format"): {"qcow2", "raw"},
    ("disk", "preallocation"): {"off", "metadata", "falloc", "full"},
    ("disk", "discard"): {"ignore", "unmap"},
    ("disk", "detect_zeroes"): {"off", "on", "unmap"},
    ("snapshot", "resume"): {"off", "prefer", "require"},
}
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")


def _check_config(config, prefix, errors):
    if not isinstance(config, dict):
        errors.append(f"{prefix} is not an object")
        return
    for section, values in config.items():
        if section not in _CONFIG_KEYS:
            errors.append(f"{prefix}.{section}: unknown config section")
            continue
        if not isinstance(values, dict):
            errors.append(f"{prefix}.{section} is not an object")
            continue
        for key in values:
            if key not in _CONFIG_KEYS[section]:
                errors.append(f"{prefix}.{section}.{key}: unknown key")
        for (sec, key), allowed in _ENUMS.items():
            if sec == section and key in values and values[key] not in allowed:
                errors.append(f"{prefix}.{section}.{key}={values[key]!r} "
                              f"not in {sorted(allowed)}")
    cpu = config.get("cpu") or {}
    if "vcpus" in cpu and not (1 <= cpu["vcpus"] <= 256):
        errors.append(f"{prefix}.cpu.vcpus out of range 1..256")
    topo = cpu.get("topology") or {}
    if topo and cpu.get("vcpus"):
        product = (topo.get("sockets", 1) * topo.get("cores", 1)
                   * topo.get("threads", 1))
        if product != cpu["vcpus"]:
            errors.append(f"{prefix}.cpu.topology product {product} != "
                          f"vcpus {cpu['vcpus']}")
    mem = config.get("memory") or {}
    if "ram_mb" in mem and mem["ram_mb"] < 16:
        errors.append(f"{prefix}.memory.ram_mb below 16")
    target = mem.get("balloon_target_mb")
    if target is not None and mem.get("ram_mb") and target >= mem["ram_mb"]:
        errors.append(f"{prefix}.memory.balloon_target_mb must be below ram_mb")
    tcg = config.get("tcg") or {}
    if "tb_size_mb" in tcg and not (1 <= tcg["tb_size_mb"] <= 4096):
        errors.append(f"{prefix}.tcg.tb_size_mb out of range 1..4096")
    disp = config.get("display") or {}
    if "max_width" in disp and disp["max_width"] < 320:
        errors.append(f"{prefix}.display.max_width below 320")
    if "max_height" in disp and disp["max_height"] < 200:
        errors.append(f"{prefix}.display.max_height below 200")
    refresh = disp.get("refresh_hz_cap")
    if refresh is not None and not (1 <= refresh <= 240):
        errors.append(f"{prefix}.display.refresh_hz_cap out of range 1..240")
    net = config.get("network") or {}
    if net.get("mtu") is not None and not (576 <= net["mtu"] <= 9000):
        errors.append(f"{prefix}.network.mtu out of range 576..9000")
    for req in (config.get("drivers") or {}).get("required") or []:
        if not isinstance(req, dict) or not req.get("name"):
            errors.append("drivers.required entries need a name")
            continue
        if set(req) - {"name", "kind", "source", "fallback_device"}:
            errors.append(f"driver {req['name']}: unknown keys "
                          f"{sorted(set(req) - {'name', 'kind', 'source', 'fallback_device'})}")
        if req.get("source") not in (None, "guest-bundled", "user-supplied",
                                      "frontend-provided"):
            errors.append(f"driver {req['name']}: source must declare "
                          "provenance; packs never bundle driver blobs")
        if req.get("kind") not in (None, "virtio-net", "virtio-blk",
                                    "virtio-gpu", "balloon", "other"):
            errors.append(f"driver {req['name']}: unknown kind")
        for banned in ("blob", "url", "path"):
            if banned in req:
                errors.append(f"driver {req['name']}: packs declare drivers, "
                              "they do not carry or fetch them")
    thermal = config.get("thermal") or {}
    steps = thermal.get("steps") or []
    for step in steps:
        if not step.get("name"):
            errors.append("thermal.steps entries need a name")
        scale = step.get("resolution_scale")
        if scale is not None and not (0.1 <= scale <= 1.0):
            errors.append("thermal step resolution_scale out of 0.1..1.0")
    for entry in thermal.get("curve") or []:
        if steps and int(entry.get("step", 0)) >= len(steps):
            errors.append("thermal.curve step index beyond thermal.steps")
        if entry.get("expected_state") not in (None,) + THERMAL_STATES:
            errors.append("thermal.curve expected_state is not a state")


def validate_pack(pack):
    """Structural validation. Returns list of error strings (empty = ok)."""
    errors = []
    if not isinstance(pack, dict):
        return ["pack is not an object"]
    for key in pack:
        if key not in _TOP_KEYS:
            errors.append(f"unknown top-level key: {key}")
    if pack.get("format") != FORMAT:
        errors.append(f"format must be {FORMAT!r}")
    for key in ("id", "version", "title", "match", "config", "evidence"):
        if key not in pack:
            errors.append(f"missing required key: {key}")
    if pack.get("id") and not _ID_RE.match(str(pack["id"])):
        errors.append("id must match ^[a-z0-9][a-z0-9_-]*$")
    if pack.get("version") and not _VERSION_RE.match(str(pack["version"])):
        errors.append("version must be semver X.Y.Z")
    ev = pack.get("evidence") or {}
    if set(ev) - {"status", "notes", "records"}:
        errors.append("evidence has unknown keys")
    if ev.get("status") not in ("unmeasured", "measured"):
        errors.append("evidence.status must be 'unmeasured' or 'measured'")
    if ev.get("status") == "measured" and not ev.get("records"):
        errors.append("measured evidence requires records")
    match = pack.get("match") or {}
    if set(match) - {"guest", "host", "exclude"}:
        errors.append("match has unknown keys")
    if set(match.get("guest") or {}) - {"arch", "os_family", "workload"}:
        errors.append("match.guest has unknown keys")
    if set(match.get("host") or {}) - {"platform", "chip", "jit_available",
                                        "thermal_class"}:
        errors.append("match.host has unknown keys")
    _check_config(pack.get("config") or {}, "config", errors)
    for mode_name, variant in (pack.get("modes") or {}).items():
        _check_config(variant, f"modes.{mode_name}", errors)
    for path, text in (pack.get("rationale") or {}).items():
        if not isinstance(text, str):
            errors.append(f"rationale.{path} is not a string")
    return errors


def match_score(pack, guest, host):
    """Mirror of resolver match scoring (weights from docs/RESOLVER.md).

    ``guest``/``host`` are plain dicts as in the resolver API. Returns the
    specificity score, or None if the pack does not match / is excluded.
    """
    weights = {("host", "chip"): 8, ("host", "platform"): 4,
               ("host", "jit_available"): 4, ("host", "thermal_class"): 2,
               ("guest", "arch"): 8, ("guest", "os_family"): 4,
               ("guest", "workload"): 2}
    match = pack.get("match") or {}
    profiles = {"guest": guest, "host": host}
    score = 0
    for side in ("guest", "host"):
        for key, want in (match.get(side) or {}).items():
            have = profiles[side].get(key)
            if isinstance(want, list):
                if have not in want:
                    return None
            elif want != have:
                return None
            score += weights.get((side, key), 1)
    exclude = (match.get("exclude") or {}).get("host") or {}
    if "ram_mb_below" in exclude and (host.get("ram_mb") or 0) < exclude["ram_mb_below"]:
        return None
    return score


def host_profile_dict(device, jit_available=False):
    """Resolver-shaped host dict for a DeviceProfile."""
    return {"platform": device.platform, "chip": device.chip,
            "perf_cores": device.perf_cores,
            "efficiency_cores": device.efficiency_cores,
            "ram_mb": device.ram_mb, "jit_available": bool(jit_available),
            "thermal_class": device.thermal_class}


def guest_profile_dict(guest):
    if isinstance(guest, str):
        guest = guest_profile(guest)
    return {"arch": guest.arch, "os_family": guest.os_family,
            "workload": guest.workloads[0],
            "drivers_available": [d.name for d in guest.drivers]}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Generate a qtp-pack/1 pack + calibration sidecar.")
    parser.add_argument("--device", required=True,
                        help='model identifier, e.g. "iPhone17,1"')
    parser.add_argument("--guest", required=True,
                        choices=sorted(GUEST_PROFILES))
    parser.add_argument("--jit", action="store_true",
                        help="host permits JIT (default: JIT-less iOS-class)")
    parser.add_argument("--mode", default="balanced",
                        choices=sorted(GOVERNOR_PROFILES),
                        help="default governor mode in the sidecar")
    parser.add_argument("--out", help="pack output path (default: stdout)")
    parser.add_argument("--calibration-out",
                        help="calibration sidecar output path")
    args = parser.parse_args(argv)
    try:
        pack, sidecar = generate(args.device, args.guest,
                                 jit_available=args.jit,
                                 governor_mode=args.mode)
    except GeneratorError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(pack, indent=2, sort_keys=True) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)
    if args.calibration_out:
        with open(args.calibration_out, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(sidecar, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
