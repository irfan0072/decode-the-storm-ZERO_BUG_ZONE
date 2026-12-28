# Video plan (about 4 minutes, 30% of the final score)

Use your own voice or written captions. AI voiceover is not allowed.
Run `python3 run.py --scenario pub_02_gale_corridor --view`, then press `V` for Presentation Mode.
All numbers below come from our own runs. Do not change them without running again.

## 1. Approach (1:00) - Strategy and trade-offs, 35%

- The problem is a vehicle routing problem where orders arrive over time and never all fit.
- **Rolling plan:** every tick we keep a plan of up to two loaded trips per drone, improve it with ruin-and-recreate search, and execute only the first step.
- **Price of time:** each drone tick costs 6 points of order value. A trip is flown only when its reward beats its time and battery cost. This is why some STANDARD orders are skipped on purpose.
- **Fleet:** about 40% of the budget on Scouts, 45% on Runners, 15% on Heavies. We tested Scout-only (much worse, about 504 average against 650) and 30-45% Heavy fleets (no better: extra heavy orders were won, but light and medium ones were lost).
- **Battery:** each trip is flown in a forward model first. The drone charges only what the trip needs plus a reserve of 8.

## 2. Replay walkthrough (1:30) - 30%

| Map | Tick | What to show |
| :--- | :---: | :--- |
| Gale Corridor | 28 | `D02_S` scans the recon zone and reveals 6 hidden orders |
| Gale Corridor | 38-44 | Heavy `D10_H` takes a detour before the no-fly zone goes active at tick 45 |
| Gale Corridor | 73-84 | `D04_S` flies a detour while storm S1 surges (surge starts at tick 70) |
| Frontier Relay | 38-48 | `D05_S` carries cargo through the relay hub H3 to charge, then continues |
| Cold Chain Surge | 90-135 | Hub H1 has no power; watch where drones go to charge |

Final public scores: Valley Ops 693.99, Gale Corridor 682.57, Cold Chain Surge 701.59, Frontier Relay 621.99.
All four: 0 crashes, 0 NFZ violations, 0 invalid actions.

## 3. Edge cases (1:00) - Generalization, 20%

- We wrote a generator for unseen maps: tight budgets, heavy cargo, few pads, rotating blackouts, relays, hub-and-spoke, 5 hubs.
- On 30 generated maps never used for tuning: **672.4 average, 0 crashes, 0 NFZ violations**. Our earlier rule-based bot scored 611.4 on the same maps.
- The earlier bot scores higher on the four public maps (689.5 against 675.0 average). We chose the new one because the old one was tuned to those maps.
- 24 extreme maps (one hub with one pad, double wind, every hub blacked out, 600 orders): 1 crash in total, on a map with storms 2.2 times larger.

## 4. Limits (0:30) - Honesty, 15%

- Orders above 7.5 kg are our largest loss. One Heavy cannot cover every hub before CRITICAL deadlines.
- Long-distance relay maps are our weakest type (about 597 on generated maps).
- Drones rarely hand cargo to each other; a Scout or Runner normally carries it all the way.
- Wind is only known 20 ticks ahead, so longer trips rely on the last known wind.
- AI use: ChatGPT wrote the first rule-based bot. Claude Code wrote the current planner, the map generator and the tests. Add what your team decided and checked.
