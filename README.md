<div align="center">

# Decode the Storm — `ZERO_BUG_ZONE`

**Decode December Final Round** · **Engine `2.1.0`** · **Python `3.9+`**

[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Engine v2.1.0](https://img.shields.io/badge/Engine-2.1.0-0F766E)](#)
[![Pre--Check Passing](https://img.shields.io/badge/Pre--Check-PASS-16A34A)](#benchmark-results)
[![Public Final 687.64](https://img.shields.io/badge/Public%20Final-687.64-2563EB)](#benchmark-results)

Online multi-drone routing and fleet-drafting controller for a `1000 × 1000` disaster zone over `240` deterministic ticks—handling shifting winds, drifting/surging storms, dynamic no-fly zones (NFZs), hub power blackouts, cold-chain perishables, hub-to-hub relays, and passive recon zones.

</div>

---

## Table of Contents

- [Architecture & Strategy](#architecture--strategy)
- [Benchmark Results](#benchmark-results)
- [Quickstart](#quickstart)
- [Repository Layout](#repository-layout)
- [Scoring & Evaluation](#scoring--evaluation)
- [Sandbox Rules & Submission Checklist](#sandbox-rules--submission-checklist)
- [Documentation](#documentation)

---

## Architecture & Strategy

Our submission lives in [`DD-2026-B41DDED6.py`](DD-2026-B41DDED6.py) (identical to [`bot.py`](bot.py), defining `class SkyFleetController`), designed to generalize across unseen layouts, budgets, and hazards:

- **Topology-Aware Fleet Drafting (`select_fleet`)**: Searches valid combinations within the scenario's budget and `max_fleet_size`, adapting the target mix based on hub geometry—shifting toward Heavy-capable capacity on off-center (`one_sided`) networks `(0.30, 0.30, 0.40)`, Scout/Runner speed on compact low-pad maps `(0.55, 0.45, 0.0)`, and `(0.40, 0.45, 0.15)` otherwise.
- **Rolling-Horizon Planning (`decide`)**: Maintains a multi-trip plan (`max_trips = 2`, `max_batch = 5`) per drone and improves it each tick using a seeded **ruin-and-recreate** search (`random.Random(20261228)`, `iters = 16`, `budget = 800000`), executing only the immediate next step so plans adapt immediately to newly spawned or revealed orders.
- **Forward Flight & Hazard Model**: Simulates trips against `wind_forecast`, drifting/surging storm circles, active/upcoming NFZ windows, hub blackouts, and pad availability—enforcing a battery safety reserve (`reserve = 8.0`) plus uncertainty margins (`far = 0.2`, `air = 1.0`) to prevent mid-air crashes.
- **Time & Value Pricing**: Prices candidate trips by priority-weighted reward (`CRITICAL 4×`, `URGENT 2×`, `STANDARD 1×`), perishable freshness decay, recon value, useful work, and tick/battery opportunity cost.
- **Replay Observability**: Emits descriptive `debug_label` tags (`load`, `drop`, `abort`, `charge`, `ready`, `finish`) for inspection in Viewer v2.

---

## Benchmark Results

Verified locally with `py run.py --bot DD-2026-B41DDED6.py --check --all` (`AST security`, `sandbox load`, `CPU/wall-clock limits`, and `100% determinism`):

| Scenario | Score | Value (`/450`) | SLA (`/250`) | Efficiency (`/175`) | Safety (`/125`) | Early (`/+60`) | Deliveries | Recon | Crashes / NFZ / Inv | CPU (`ms`) | Fleet |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `pub_01_valley_ops` | **714.06** | 302.7 | 165.3 | 102.9 | 125.0 | +18.1 | 94 / 145 | 0 / 0 | 0 / 0 / 0 | 2812.5 | `5S / 4R / 1H ($990)` |
| `pub_02_gale_corridor` | **719.03** | 307.0 | 168.0 | 102.1 | 125.0 | +16.9 | 109 / 155 | 1 / 1 | 0 / 0 / 0 | 5500.0 | `5S / 3R / 2H ($1030)` |
| `pub_03_cold_chain_surge` | **738.81** | 320.3 | 173.7 | 101.5 | 125.0 | +18.3 | 120 / 160 | 1 / 1 | 0 / 0 / 0 | 3500.0 | `7S / 4R / 0H ($1000)` |
| `pub_04_frontier_relay` | **647.49** | 258.4 | 141.4 | 108.4 | 125.0 | +14.3 | 74 / 145 | 1 / 1 | 0 / 0 / 0 | 8640.6 | `4S / 3R / 3H ($1100)` |

- **Public Average:** `704.85`
- **Public Minimum:** `647.49` (`pub_04_frontier_relay`)
- **Public Final (`0.70 × Avg + 0.30 × Min`):** **`687.64`**
- **Safety & Determinism:** `0` crashes, `0` NFZ violations, `0` invalid actions, `100%` deterministic across repeated sandboxed runs.

---

## Quickstart

**Requirements:** Python `3.9+` (`numpy` is optional and pre-installed on the judging machine). Use `py` on Windows or `python3` on macOS/Linux.

```bash
# Run on a single scenario and launch Viewer v2 in your browser
py run.py --scenario pub_01_valley_ops --view

# Evaluate across all four public scenarios
py run.py --all

# Run full pre-submission checks (AST security, sandbox, timing, determinism)
py run.py --check --all

# Test the final submission file
py run.py --bot DD-2026-B41DDED6.py --check --all

# Export a replay JSON without starting the viewer server (useful for Compare Mode)
py run.py --scenario pub_01_valley_ops --save-replay viewer/replay.json --no-snapshots
```

> [!TIP]
> In Viewer v2, press **`V`** to toggle **Video Presentation Mode**, **`Space`** to play/pause, **`←`/`→`** to step tick-by-tick, and **`F`** to follow a selected drone.

---

## Repository Layout

```text
.
├── DD-2026-B41DDED6.py                     # Final SkyFleetController submission file
├── bot.py                                  # Active SkyFleetController source
├── run.py                                  # Local runner, self-checker (--check), and Viewer v2 server
├── skyfleet/                               # Official deterministic engine (v2.1.0), helpers, scorer, sandbox
├── scenarios/                              # 4 public evaluation maps (pub_01 .. pub_04)
├── viewer/                                 # Offline Viewer v2 replay console & pixel assets
├── replays/                                # Saved replays for all 4 public scenarios
├── video/                                  # Explanatory video build assets, script, audio, and replays
├── backup/                                 # Earlier baseline & intermediate controllers
├── docs/                                   # API, physics/scoring, and tooling documentation
├── VIDEO_PLAN.md                           # 4-minute explanatory video script & replay cues
└── Decode_the_Storm_Final_Round_Guide.pdf  # Official Final Round guide
```

> [!CAUTION]
> Do **not** modify files inside `skyfleet/` or `scenarios/`. Official judging runs only your single submitted `.py` controller against the organizer's copy of the engine and scenario suite.

---

## Scoring & Evaluation

### Final Round Composite (Uncapped above `1000`)

```text
Private Final = 0.70 × Avg(7 private maps) + 0.30 × Min(7 private maps)
Public Final  = 0.70 × Avg(4 public maps)  + 0.30 × Min(4 public maps)
Video Score   = video_score_100 × 10.0

Composite     = 0.60 × Private Final + 0.10 × Public Final + 0.30 × Video Score
```

| Pillar | Weight | Details |
| :--- | :---: | :--- |
| **Private Hidden Scenarios (7 maps)** | `60%` | Unseen layouts, tighter budgets, heavy cargo, rotating blackouts, relays, recon zones |
| **Explanatory Video (3–5 min)** | `30%` | Strategy & trade-offs (`35%`), Replay walkthrough (`30%`), Generalization (`20%`), Clarity & honesty (`15%`) |
| **Public Scenarios (4 maps)** | `10%` | Local validation and debugging scenarios |

### Per-Scenario Components (`1000` Base + `+60` Early Bonus)

| Component | Max Points | Summary |
| :--- | :---: | :--- |
| `delivery_value` | `450` | Priority-weighted reward scaled by perishable freshness (`50%` on late grace-window deliveries) |
| `ontime_sla` | `250` | Priority-weighted freshness reward delivered on or before `deadline_tick` |
| `energy_efficiency` | `175` | Asymptotic curve `eff_raw / (eff_raw + 32.0)` scaled by delivery coverage |
| `fleet_safety` | `125` | Penalizes crashes (`-20%`), active NFZ violations (`-5%`), and invalid actions (`-0.4%`) |
| `early_bonus` | `+60` | Uncapped early-turnaround bonus for on-time `CRITICAL` and `URGENT` deliveries |

---

## Sandbox Rules & Submission Checklist

1. **Single UTF-8 file:** Keep all controller code in `<team_code>.py` defining `class SkyFleetController` (`__init__`, `decide`, optional `select_fleet`).
2. **Pre-submission check:** Confirm `py run.py --bot <team_code>.py --check --all` passes with zero errors and `100%` determinism.
3. **Runtime limits:**
   - `__init__` + `select_fleet`: `<= 5,000 ms` CPU time
   - Total `decide()` per scenario (`240` ticks): `<= 30,000 ms` CPU time (`125 ms/tick` avg)
   - Single-tick wall-clock cap: `<= 2,000 ms`
4. **Allowed imports only:** `__future__`, `math`, `heapq`, `collections`, `itertools`, `statistics`, `random`, `dataclasses`, `typing`, `functools`, `bisect`, `copy`, `enum`, `json`, `numpy` (excluding `ctypeslib`, `f2py`, `distutils`, `testing`, `npyio`), and `skyfleet.helpers`.
   - Avoid blocked builtins even as local variable names (e.g., use `frontier = []` instead of `open = []`), dynamic `getattr`, dunder/frame access, and file/network I/O.
5. **Explanatory video (3–5 min):** Record Viewer v2 walkthroughs using **your own voice or written captions** (**no AI-generated voiceovers**) and upload alongside `<team_code>.py` before the deadline.

---

## Documentation

- [API Reference](docs/API_REFERENCE.md) — `SkyFleetController` contract, `select_fleet()`, `config`, `state`, all 6 actions, helpers, and sandbox rules.
- [Rules & Scoring](docs/RULES_AND_SCORING.md) — Tick order, drone specs, physics & hazard formulas, perishable freshness, recon zones, and worked score example.
- [Debugging & Tooling](docs/DEBUGGING_AND_TOOLING.md) — `run.py` CLI options, Viewer v2 shortcuts, Compare Mode, `debug_label` tags, and troubleshooting FAQ.
- [Video Plan](VIDEO_PLAN.md) — Structured 4-minute presentation outline and timestamped replay walkthrough cues.
