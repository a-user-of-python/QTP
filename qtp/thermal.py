"""QTP thermal governor reference logic (Python standard library only).

Design: docs/THERMAL-GOVERNOR.md.

A phone does not have one thermal behaviour; it has a curve. Under a
sustained VM load it heats, the OS reports progressively worse thermal
states (nominal -> fair -> serious -> critical on iOS-class hosts, or a
temperature on hosts that expose one), and the host starts throttling
whether the VM cooperates or not. The governor's job is to step the VM
down *before* the host does it crudely, along a ladder the pack declares,
at a pace the user chose (performance / balanced / battery), calibrated
to the individual device in hand -- two phones of the same model heat
differently (case, battery health, ambient temperature, silicon bin).

This module is pure logic: the frontend feeds timestamped samples, the
governor returns the step that should be active. No platform calls, no
timers, no threads. Applying a step (vCPU hotplug where the guest allows
it, display/refresh caps, frontend frame pacing) is the frontend's job;
the governor only decides.

Nothing here claims a measured speedup or a measured thermal curve.
Step ladders and thresholds in packs are hypotheses until benchmarked
under docs/BENCHMARKS.md; calibration learns from the device itself.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Ordered thermal states, coolest first. Frontends map platform signals
# onto these (iOS ProcessInfo.thermalState maps 1:1; Android thermal
# status 0..6 collapses onto the same four; a temperature sensor can be
# bucketed by pack-declared thresholds).
THERMAL_STATES = ("nominal", "fair", "serious", "critical")
STATE_INDEX = {name: i for i, name in enumerate(THERMAL_STATES)}

MODES = ("performance", "balanced", "battery")

# Default step ladder. A pack may declare its own (config.thermal.steps);
# step 0 is full speed, higher steps are progressively cooler/cheaper.
# Values are caps the frontend applies, not guarantees about the guest.
DEFAULT_STEPS = [
    {"name": "full", "vcpus_cap": None, "refresh_hz_cap": None,
     "resolution_scale": 1.0},
    {"name": "warm", "vcpus_cap": 2, "refresh_hz_cap": 30,
     "resolution_scale": 0.85},
    {"name": "hot", "vcpus_cap": 1, "refresh_hz_cap": 20,
     "resolution_scale": 0.7},
    {"name": "critical", "vcpus_cap": 1, "refresh_hz_cap": 10,
     "resolution_scale": 0.5},
]

# Per-mode policy. `step_at` maps thermal state -> minimum step index the
# governor will hold while in that state. `recover_after_s` is how long
# the device must stay cooler before stepping back up (hysteresis, so the
# VM does not flap between steps every few seconds). `max_step_floor` is
# a floor battery mode imposes even when cool: the user asked for battery,
# so the software does not run everything flat-out just because it can.
MODE_POLICY = {
    "performance": {
        "step_at": {"nominal": 0, "fair": 0, "serious": 1, "critical": 3},
        "recover_after_s": 30.0,
        "step_floor": 0,
    },
    "balanced": {
        "step_at": {"nominal": 0, "fair": 1, "serious": 2, "critical": 3},
        "recover_after_s": 60.0,
        "step_floor": 0,
    },
    "battery": {
        "step_at": {"nominal": 1, "fair": 2, "serious": 3, "critical": 3},
        "recover_after_s": 120.0,
        "step_floor": 1,
    },
}


@dataclass
class Calibration:
    """Per-device learned thermal behaviour.

    Persisted by the frontend per device (never shipped in a pack: a pack
    describes a model, calibration describes *this* unit). All values are
    exponential moving averages of observations from this device.

    - heat_rate: thermal-state index gained per minute under VM load.
      A phone in a thick case on a hot day learns a high heat_rate and
      the governor starts stepping down earlier.
    - cool_rate: state index shed per minute after stepping down/idle.
    - seconds_to_serious: observed time from nominal under load to the
      serious state; the headline number for "how long can this phone
      actually sustain this VM".
    - observations: how many transitions back the averages. Zero means
      uncalibrated: the governor uses pack thresholds as-is and says so.
    """

    heat_rate: float = 0.0
    cool_rate: float = 0.0
    seconds_to_serious: float = 0.0
    observations: int = 0

    def to_dict(self):
        return {
            "heat_rate": self.heat_rate,
            "cool_rate": self.cool_rate,
            "seconds_to_serious": self.seconds_to_serious,
            "observations": self.observations,
        }

    @classmethod
    def from_dict(cls, data):
        data = data or {}
        return cls(
            heat_rate=float(data.get("heat_rate", 0.0)),
            cool_rate=float(data.get("cool_rate", 0.0)),
            seconds_to_serious=float(data.get("seconds_to_serious", 0.0)),
            observations=int(data.get("observations", 0)),
        )

    def _ema(self, current, sample, alpha=0.3):
        if self.observations == 0 or current == 0.0:
            return sample
        return current + alpha * (sample - current)

    def observe_transition(self, from_state, to_state, elapsed_s):
        """Learn from one observed thermal-state change on this device."""
        if elapsed_s <= 0:
            return
        delta = STATE_INDEX[to_state] - STATE_INDEX[from_state]
        if delta == 0:
            return
        rate = abs(delta) / (elapsed_s / 60.0)  # states per minute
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

    @property
    def calibrated(self):
        return self.observations > 0


@dataclass
class Decision:
    step_index: int
    step: dict
    reason: str
    changed: bool = False


@dataclass
class ThermalGovernor:
    """Stateful step controller. Feed samples, apply returned steps.

    samples: update(now_s, thermal_state, battery_pct=None, charging=None)
    `now_s` is any monotonic clock in seconds (frontend's choice).
    """

    mode: str = "balanced"
    steps: list = field(default_factory=lambda: [dict(s) for s in DEFAULT_STEPS])
    calibration: Calibration = field(default_factory=Calibration)
    # Optional pack-declared heat curve: list of
    # {"after_seconds": t, "expected_state": "fair", "step": 1} entries
    # describing how this guest x host pairing is expected to heat over
    # time. The governor uses it to step down *in anticipation* instead
    # of only reacting. Unmeasured curves are hypotheses (see docs).
    curve: list = field(default_factory=list)

    _step: int = 0
    _last_state: str = "nominal"
    _last_state_since: float = 0.0
    _cooler_since: float | None = None
    _started_at: float | None = None
    _nominal_since: float | None = None

    def __post_init__(self):
        if self.mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        if not self.steps:
            raise ValueError("steps must be non-empty")
        self._step = min(MODE_POLICY[self.mode]["step_floor"],
                         len(self.steps) - 1)

    @property
    def step_index(self):
        return self._step

    def _clamp_step(self, index):
        return max(0, min(index, len(self.steps) - 1))

    def _anticipation_step(self, now_s):
        """Step the pack's heat curve predicts by elapsed run time.

        Calibration shifts the curve: a device that learned it heats
        faster than the pack assumed (heat_rate above the curve's implied
        rate) gets its curve times scaled down, so anticipation fires
        earlier on *this* phone. Uncalibrated devices use the curve as
        written.
        """
        if not self.curve or self._started_at is None:
            return 0
        elapsed = now_s - self._started_at
        scale = 1.0
        if self.calibration.calibrated and self.calibration.heat_rate > 0:
            # Curve entries imply a heating rate; compare against the
            # fastest implied rate and scale times by the ratio, bounded
            # so one odd observation cannot make the governor paranoid
            # or asleep.
            implied = 0.0
            for entry in self.curve:
                after = entry.get("after_seconds") or 0
                idx = STATE_INDEX.get(entry.get("expected_state"), 0)
                if after > 0 and idx > 0:
                    implied = max(implied, idx / (after / 60.0))
            if implied > 0:
                scale = max(0.4, min(2.5, implied / self.calibration.heat_rate))
        step = 0
        for entry in self.curve:
            if elapsed >= (entry.get("after_seconds") or 0) * scale:
                step = max(step, int(entry.get("step", 0)))
        return self._clamp_step(step)

    def update(self, now_s, thermal_state, battery_pct=None, charging=None):
        if thermal_state not in STATE_INDEX:
            raise ValueError(f"thermal_state must be one of {THERMAL_STATES}")
        if self._started_at is None:
            self._started_at = now_s
            self._last_state_since = now_s
            if thermal_state == "nominal":
                self._nominal_since = now_s

        # Learn from this device.
        if thermal_state != self._last_state:
            self.calibration.observe_transition(
                self._last_state, thermal_state, now_s - self._last_state_since)
            if thermal_state == "serious" and self._nominal_since is not None:
                self.calibration.observe_time_to_serious(
                    now_s - self._nominal_since)
            if thermal_state == "nominal":
                self._nominal_since = now_s
            self._last_state = thermal_state
            self._last_state_since = now_s

        policy = MODE_POLICY[self.mode]
        reasons = []

        # 1. Reactive floor from current thermal state + mode.
        target = policy["step_at"][thermal_state]
        reasons.append(f"{self.mode} mode holds step>={target} at {thermal_state}")

        # 2. Anticipation from the pack heat curve (calibration-shifted).
        anticipated = self._anticipation_step(now_s)
        if anticipated > target:
            target = anticipated
            reasons.append(f"heat curve anticipates step {anticipated}")

        # 3. Battery pressure: low battery and not charging steps down
        #    one extra notch in battery/balanced modes. Performance mode
        #    is the user explicitly overriding that concern.
        if (battery_pct is not None and battery_pct <= 20
                and not charging and self.mode != "performance"):
            target += 1
            reasons.append(f"battery {battery_pct}% not charging: +1 step")

        # 4. Mode floor (battery mode never runs fully flat-out).
        target = max(target, policy["step_floor"])
        target = self._clamp_step(target)

        changed = False
        if target > self._step:
            # Heating: step down immediately. Critical skips the ladder.
            self._step = target
            self._cooler_since = None
            changed = True
            reasons.append("stepped down immediately (heating)")
        elif target < self._step:
            # Cooling: hysteresis. Only step back up after the device has
            # stayed cooler for the mode's recover window, one step at a
            # time, so performance returns gradually and does not flap.
            if self._cooler_since is None:
                self._cooler_since = now_s
            if now_s - self._cooler_since >= policy["recover_after_s"]:
                self._step = max(target, self._step - 1)
                self._cooler_since = now_s if self._step > target else None
                changed = True
                reasons.append("recovered one step after cool window")
            else:
                reasons.append("holding step during cool-down hysteresis")
        else:
            self._cooler_since = None

        return Decision(step_index=self._step, step=self.steps[self._step],
                        reason="; ".join(reasons), changed=changed)
