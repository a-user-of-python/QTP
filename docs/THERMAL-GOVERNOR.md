# QTP Thermal Governor

A phone running a VM does not have a thermal *state*, it has a thermal
*curve*: cool at launch, warming under sustained load, throttled by the
OS minutes later whether the VM cooperates or not. The same phone model
heats differently per unit — case, battery health, ambient temperature,
silicon variation. A static pack config cannot express any of that, and
"the software does everything flat-out until the OS slams the brakes" is
how you get a VM that is fast for four minutes and miserable for forty.

The thermal governor is QTP's runtime half: the pack declares a step
ladder and an expected heat curve for the guest×host pairing, the user
picks a mode, and the governor steps the VM down *before* the host does
it crudely — calibrated to the individual phone in hand.

Reference logic: [`../qtp/thermal.py`](../qtp/thermal.py) (pure logic,
stdlib only; frontends feed samples and apply steps).

## Concepts

### Thermal states

Four ordered states: `nominal`, `fair`, `serious`, `critical`.
Frontends map platform signals onto them:

- iOS `ProcessInfo.thermalState` maps 1:1.
- Android thermal status (0–6) collapses onto the same four.
- A temperature sensor can be bucketed with pack/frontend thresholds.
- No signal at all: the governor still runs on the pack heat curve and
  elapsed time alone (anticipation without reaction).

### Step ladder

Ordered caps, step 0 = full speed. A pack declares its own ladder in
`config.thermal.steps`; each step can cap vCPUs, display refresh, and
resolution scale:

```json
"thermal": {
  "steps": [
    { "name": "full",     "vcpus_cap": null, "refresh_hz_cap": 30, "resolution_scale": 1.0 },
    { "name": "warm",     "vcpus_cap": 2,    "refresh_hz_cap": 20, "resolution_scale": 0.85 },
    { "name": "hot",      "vcpus_cap": 1,    "refresh_hz_cap": 15, "resolution_scale": 0.7 },
    { "name": "critical", "vcpus_cap": 1,    "refresh_hz_cap": 10, "resolution_scale": 0.5 }
  ],
  "curve": [
    { "after_seconds": 300, "expected_state": "fair",    "step": 1 },
    { "after_seconds": 900, "expected_state": "serious", "step": 2 }
  ]
}
```

Applying a step is the frontend's job and is honest about what is live:
refresh/resolution caps and frame pacing apply immediately; vCPU caps
apply live only where guest CPU hotplug works, otherwise at next boot —
the frontend must say which. A step is a cap, never a promise about
guest-visible performance.

### Heat curve (anticipation)

`config.thermal.curve` is the pack's expectation of how this pairing
heats over time: "after ~5 minutes expect `fair`, be at step 1; after
~15 expect `serious`, be at step 2." The governor steps down in
anticipation instead of only reacting after the OS already throttled.
An unmeasured curve is a hypothesis and the pack's evidence section
must say so (see `BENCHMARKS.md`: sustained-load thermal runs are part
of the test set, burst numbers alone are not evidence).

### User modes

The user picks how much the software should do; the governor never
overrides that choice upward:

| Mode | Behaviour |
| --- | --- |
| `performance` | Holds full step through `fair`; steps down at `serious`; critical still forces the bottom step. Recovers after 30 s cool. |
| `balanced` | Steps down at `fair`, further at `serious`. Recovers after 60 s cool. |
| `battery` | Never runs fully flat-out (step floor 1 even when cool), steps down earlier, recovers after 120 s cool. Low battery (≤20%, not charging) adds a step in balanced/battery. |

Critical thermal state forces the bottom step in every mode — that is
the device protecting itself, not a preference.

### Hysteresis

Heating steps down immediately. Cooling steps back up one step at a
time, only after the device has stayed cooler for the mode's recover
window. Without this the VM flaps between steps every few seconds,
which is worse than either step.

### Per-device calibration (the phone learns itself)

A pack describes a phone *model*. Calibration describes *this unit*.
The governor observes thermal-state transitions on the device and keeps
exponential moving averages, persisted by the frontend per device —
never shipped in a pack, never shared as if it were model data:

- `heat_rate` — states gained per minute under VM load.
- `cool_rate` — states shed per minute after stepping down.
- `seconds_to_serious` — observed time from nominal under load to
  `serious`: the honest answer to "how long can this phone sustain
  this VM".
- `observations` — how many transitions back the averages. Zero =
  uncalibrated; the governor uses pack thresholds as written and the
  frontend should label it uncalibrated.

Calibration shifts the heat curve in time: a phone that learned it
heats faster than the pack assumed gets anticipation earlier; a phone
that runs cool gets it later (bounded scaling, so one odd observation
cannot make the governor paranoid or asleep). Two identical phones,
one in a thick case in summer and one bare in winter, end up with
different governors — correctly.

## What this does not claim

- No measured thermal curve ships yet; example curves are hypotheses.
- Stepping down trades peak speed for sustained speed and battery.
  Whether that trade wins on a given pairing is a benchmark question
  (sustained throughput over 15–30 min, not burst), per `BENCHMARKS.md`.
- The governor cannot create thermal headroom. It can only spend the
  headroom the device has more smoothly than the OS emergency brake.
