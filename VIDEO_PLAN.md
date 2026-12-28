# Video plan (about 4 minutes, 30% of the final score)

Use your own voice or written captions. AI voiceover is not allowed.
Run `python3 run.py --scenario pub_02_gale_corridor --view`, then press `V` for Presentation Mode.
All numbers below come from our own runs. Do not change them without running again.

## 1. Approach (1:00) - Strategy and trade-offs, 35%

- The problem is a vehicle routing problem where orders arrive over time and never all fit.
- **Rolling plan:** every tick we keep a plan of up to two loaded trips per drone, improve it with ruin-and-recreate search, and execute only the first step.
- **Price of time:** each drone tick costs 6 points of order value. A trip is flown only when its reward beats its time and battery cost. This is why some STANDARD orders are skipped on purpose.
- **Fleet:** the exact counts matter. At 1000 credits we use 5 Scouts, 4 Runners, 1 Heavy. At 1050 we found our rule left 60 credits unspent; 5/3/2 scored about 15 points more on 12 test maps. Scout-only was far worse.
- **Battery:** each trip is flown in a forward model first. The drone charges only what the trip needs plus a reserve of 8.

## 2. Replay walkthrough (1:30) - 30%

| Map | Tick | What to show |
| :--- | :---: | :--- |
| Gale Corridor | 29 | `D01_S` scans the recon zone and reveals 6 hidden orders |
| Gale Corridor | 54-58 | `D05_S` takes a detour while NFZ-1 is active (ticks 45-110) |
| Gale Corridor | 73-83 | `D04_S` and `D07_R` detour while storm S1 surges (surge starts at tick 70) |
| Frontier Relay | 38-47 | `D05_S` carries cargo to relay hub H3 to charge, then continues |
| Cold Chain Surge | 90-135 | Hub H1 has no power; watch where drones go to charge |

Final public scores: Valley Ops 719.91, Gale Corridor 699.88, Cold Chain Surge 702.31, Frontier Relay 612.76.
All four: 0 crashes, 0 NFZ violations, 0 invalid actions.

## 3. Edge cases (1:00) - Generalization, 20%

- We built two independent sets of guessed hidden maps: one from the guide's description, one by resampling and rotating the real public maps. They cover tight budgets, heavy cargo, few pads, rotating blackouts, big recon zones and dense orders.
- On 76 maps not used for tuning: **670.2 average** against 604.9 for our first rule-based bot. The new bot won on 74 of 76.
- **Tests that failed, and what we fixed** (strong material for this section):
  - The storm forecast was wrong by up to 34 units in the last 5 ticks of every surge. A crash trace exposed it.
  - A drone parked at exactly 25.0 units from a hub sent 20 invalid actions because of rounding.
  - A loaded Heavy left its charger before its battery reserve was full.
- **An idea we tested and rejected:** moving idle drones to busy hubs. It lost about 6 points, so we removed it.
- We also measured the value of perfect information: seeing every order 20 ticks early would add only about 23 points.

## 4. Limits (0:30) - Honesty, 15%

- Orders above 7.5 kg are our largest loss. One Heavy cannot cover every hub before CRITICAL deadlines.
- Long-distance relay maps are our weakest type (612.76 on Frontier Relay, our lowest public score).
- Drones rarely hand cargo to each other; a Scout or Runner normally carries it all the way.
- Wind is only known 20 ticks ahead, so longer trips rely on the last known wind.
- Crashes are rare but not impossible, mostly when wind or a storm changes beyond the forecast.
- AI use: ChatGPT wrote the first rule-based bot. Claude Code wrote the current planner, the map generator and the tests. Add what your team decided and checked.
