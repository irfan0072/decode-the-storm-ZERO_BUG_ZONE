"""Decode the Storm controller: rolling-horizon fleet planning.

Every tick the controller keeps a multi-trip plan for the whole fleet and improves it
with a seeded ruin-and-recreate search. Trips are priced with a forward flight model
(wind schedule, drifting storms, no-fly windows, blackouts, charging). Only the first
step of each plan is executed, so the plan always adapts to newly visible information.
All decisions use only the current observation and config.
"""

from __future__ import annotations

import math
import random
from math import ceil, hypot, sqrt

from skyfleet.helpers import DRONE_SPECS

PRIORITY = {"STANDARD": 1.0, "URGENT": 2.0, "CRITICAL": 4.0}
BAD = -1e9

P = {
    "mu_S": 6.0,       # value of one free drone tick, per class
    "mu_R": 6.0,
    "mu_H": 6.0,
    "gamma": 0.995,    # discount per tick for later deliveries in a plan
    "energy": 0.3,     # score cost of one battery unit, in order-value units
    "work": 0.0154,    # score gain of one unit of useful work
    "recharge": 0.8,
    "reserve": 8.0,
    "budget": 800000,  # flight simulations per scenario (deterministic CPU guard)
    "iters": 16,
    "iters_idle": 6,
    "temp": 12.0,
    "blink": 0.1,
    "hub_pull": 30.0,
    "scan": 60.0,      # value of each hidden order behind a recon zone
    "max_batch": 5,
    "max_trips": 2,
    "spare": 1.0,
    "spare_min": 0.1,
    "by_class": 0,
    "counts": None,
    "storm_pad": 0.0,  # extra storm radius per tick of look-ahead
    "far": 0.2,       # extra battery per trip tick beyond the wind forecast
    "air": 1.0,        # margin that keeps a loaded drone on course once airborne
    "fleet": (0.40, 0.45, 0.15),
}


def one_sided(config):
    """Find peripheral coverage gaps using only the depot centroid."""
    hubs = config["hubs"]
    size = config["map_size"]
    return any(
        abs(sum(h[k] for h in hubs) / len(hubs) - size / 2) > size * 0.15
        for k in ("x", "y")
    )


class SkyFleetController:
    # ------------------------------------------------------------------ draft
    def select_fleet(self, config):
        budget = config["fleet_budget"]
        limit = config["max_fleet_size"]
        best = None
        hubs = config["hubs"]
        center = config["map_size"] / 2
        remote = one_sided(config)
        inner = min(range(len(hubs)), key=lambda i: hypot(hubs[i]["x"] - center, hubs[i]["y"] - center))
        depot = max(range(len(hubs)), key=lambda i: hubs[i]["charge_pads"])
        compact = (
            not remote and sum(h["charge_pads"] for h in hubs) < 2 * len(hubs)
            and hypot(hubs[inner]["x"] - center, hubs[inner]["y"] - center) < 0.15 * config["map_size"]
        )
        # An off-centre network leaves long stretches without a charging stop.
        # Buy more carrying capacity for pooled trips across that gap.
        want = (0.30, 0.30, 0.40) if remote else P["fleet"]
        if compact:
            # Short spokes reward trip rate, but runners are still needed for
            # the heavier parcels that a scout cannot lift.
            want = (0.55, 0.45, 0.0)
        for s in range(limit + 1):
            for r in range(limit - s + 1):
                for h in range(limit - s - r + 1):
                    cost = 80 * s + 110 * r + 150 * h
                    if not 0 < cost <= budget:
                        continue
                    off = (
                        abs(80 * s / budget - want[0])
                        + abs(110 * r / budget - want[1])
                        + abs(150 * h / budget - want[2])
                    )
                    key = (off, -cost)
                    if best is None or key < best[0]:
                        best = (key, s, r, h)
        if best is None:
            return None
        _, s, r, h = best
        # Measured improvements where the nearest mix leaves credits unspent.
        if not (remote or compact) and 1030 <= budget < 1100 and limit >= 10:
            s, r, h = 5, 3, 2
        elif not (remote or compact) and 1100 <= budget < 1180 and limit >= 11:
            s, r, h = 5, 5, 1
        if P["counts"]:
            s, r, h = P["counts"]
        fleet = []
        for kind, count in (("SCOUT", s), ("RUNNER", r), ("HEAVY", h)):
            start = len(fleet)
            if remote or compact:
                # Start the light fleet on a spoke when the central pads are scarce.
                start = depot if kind == "HEAVY" else (inner + 1 if compact else inner)
            for i in range(count):
                fleet.append({"drone_class": kind, "home_hub": hubs[(start + i) % len(hubs)]["id"]})
        return fleet

    # ------------------------------------------------------------------- init
    def __init__(self, config):
        self.rng = random.Random(12)
        self.size = config["map_size"]
        self.maxt = config["max_ticks"]
        # With long empty returns, keep pricing flight time until the last
        # few ticks so low-value trips do not displace urgent late arrivals.
        self.tend = self.maxt - (5 if one_sided(config) else 28)
        self.hub = {h["id"]: (h["x"], h["y"]) for h in config["hubs"]}
        self.pads = {h["id"]: h["charge_pads"] for h in config["hubs"]}
        self.hids = list(self.hub)
        self.cls = {}
        for d in config["drones"]:
            k = d["drone_class"]
            spec = DRONE_SPECS[k]
            self.cls[d["id"]] = (
                k, spec["max_speed"], spec["base_drain"], spec["max_battery"],
                spec["max_payload"], P["mu_" + k[0]], spec["sensor_radius"],
            )
        self.blackouts = {b["id"]: b for b in config["initial_hub_blackouts"]}
        self.plan = {d["id"]: () for d in config["drones"]}
        self.zones = {}
        self.surge = {}
        self.work = 0
        self.sig = None
        self.depth = 1
        self.memo = {}
        self.homes = {}
        self.traffic = {h: 1.0 for h in self.hub}
        self.seen = set()

    # ---------------------------------------------------------------- weather
    def forecast(self, state):
        """Predict wind and storm circles per tick; keep caches while unchanged."""
        t0 = state["tick"]
        for z in state["no_fly_zones"]:
            self.zones[z["id"]] = z
        for b in state["hub_blackouts"]:
            self.blackouts[b["id"]] = b
        wind = [(state["wind"]["vx"], state["wind"]["vy"])]
        sched = {w["tick"]: (w["vx"], w["vy"]) for w in state["wind_forecast"]}
        for t in range(t0 + 1, self.maxt + 80):
            wind.append(sched.get(t, wind[-1]))
        flags = []
        for s in state["storms"]:
            old = self.surge.get(s["id"])
            status = s["surge_status"]
            if status == "CALM":
                self.surge[s["id"]] = None
            elif status == "WARNING" and not (old and old[0] == "W"):
                self.surge[s["id"]] = ("W", t0 + 10, s["target_radius"])
            elif status == "SURGE":
                if not old:
                    self.surge[s["id"]] = ("S", t0, s["target_radius"])
                if old and old[0] != "D" and t0 > old[1] + 5 and s["radius"] < s["target_radius"] - 0.1:
                    # Final five-tick ramp: remember when the radius returns to base.
                    span = max(0.1, s["target_radius"] - s["base_radius"])
                    end = t0 + round(5 * (s["radius"] - s["base_radius"]) / span)
                    self.surge[s["id"]] = ("D", end, s["target_radius"])
            flags.append(self.surge[s["id"]])
        sig = (tuple(wind[-1:]), tuple(sorted(sched.items())), wind[0], tuple(flags),
               tuple(sorted(self.zones)))
        if sig == self.sig:
            return
        self.sig = sig
        self.memo = {}
        self.wind = {t0 + i: (0.35 * w[0], 0.35 * w[1]) for i, w in enumerate(wind)}
        self.gust = max(hypot(*w) for w in self.wind.values())
        self.change = sorted(sched)
        self.storm = {}
        cur = [[s["x"], s["y"], s["vx"], s["vy"]] for s in state["storms"]]
        for i in range(self.maxt + 78 - t0):
            t = t0 + i
            row = []
            for c, s, f in zip(cur, state["storms"], flags):
                r = s["base_radius"]
                if f is not None:
                    kind, start, target = f
                    if kind == "D":
                        r = max(r, r + (target - r) * min(1.0, (start - t) / 5))
                    else:
                        r = max(r, r + (target - r) * min(1.0, max(0.0, (t - start) / 5)))
                row.append((c[0], c[1], r + 1.0 + P["storm_pad"] * min(i, 20)))
                wx, wy = wind[i + 1]
                nx = c[0] + c[2] + 0.15 * wx
                ny = c[1] + c[3] + 0.15 * wy
                if nx < 0:
                    nx, c[2] = -nx, abs(c[2])
                elif nx > self.size:
                    nx, c[2] = 2 * self.size - nx, -abs(c[2])
                if ny < 0:
                    ny, c[3] = -ny, abs(c[3])
                elif ny > self.size:
                    ny, c[3] = 2 * self.size - ny, -abs(c[3])
                c[0], c[1] = nx, ny
            self.storm[t] = row
        self.zlist = [
            (z["x"], z["y"], z["radius"] + 1.5, z["start_tick"], z["end_tick"])
            for z in self.zones.values()
        ]

    # ----------------------------------------------------------------- flight
    def straight(self, c, x, y, bx, by, rad, t, w):
        """Fly a straight ground track. Returns ticks, energy, end x/y, zone hits, hazards."""
        self.work += 1
        dx, dy = bx - x, by - y
        d = hypot(dx, dy)
        left = d - rad
        if left <= 0:
            return 0, 0.0, x, y, 0, ()
        ux, uy = dx / d, dy / d
        speed = c[1]
        guess = left / speed * 1.3 + 2
        mid = self.storm.get(int(t + guess / 2), ())
        hazards = []
        for i, (sx, sy, sr) in enumerate(mid):
            reach = sr + guess * 1.8 + 6
            a = (sx - x) * ux + (sy - y) * uy
            a = 0 if a < 0 else left if a > left else a
            if hypot(sx - x - a * ux, sy - y - a * uy) <= reach:
                hazards.append(i)
        zones = []
        for z in self.zlist:
            if z[3] <= t + guess * 2 and z[4] >= t:
                a = (z[0] - x) * ux + (z[1] - y) * uy
                a = 0 if a < 0 else left if a > left else a
                if hypot(z[0] - x - a * ux, z[1] - y - a * uy) <= z[2]:
                    zones.append(z)
        load = c[2] + 0.12 * w
        wx, wy = self.wind[min(t, self.maxt + 70)]
        along = wx * ux + wy * uy
        cross = wx * uy - wy * ux
        if not hazards and not zones:
            v = along + sqrt(max(1.0, speed * speed - cross * cross))
            n = ceil(left / v - 1e-9)
            if not any(t < k < t + n for k in self.change):
                return n, n * load + 0.035 * left, x + ux * left, y + uy * left, 0, ()
        n = 0
        energy = 0.0
        hits = 0
        touched = {}
        pos = 0.0
        cap = self.maxt + 70
        zspan = []
        for z in zones:
            a = (z[0] - x) * ux + (z[1] - y) * uy
            p = (z[0] - x) * uy - (z[1] - y) * ux
            h = sqrt(max(0.0, z[2] * z[2] - p * p))
            zspan.append((a - h, a + h, z))
        while left - pos > 1e-6:
            if n > 90:
                hits += 50
                break
            k = t + n
            if k > cap:
                k = cap
            wx, wy = self.wind[k]
            along = wx * ux + wy * uy
            cross = wx * uy - wy * ux
            v = speed
            row = self.storm[k]
            spans = []
            for i in hazards:
                sx, sy, sr = row[i]
                sx -= x
                sy -= y
                p = sx * uy - sy * ux
                if -sr <= p <= sr:
                    h = sqrt(sr * sr - p * p)
                    a = sx * ux + sy * uy
                    spans.append((a - h, a + h, i))
                    if a - h <= pos <= a + h:
                        v = speed * 0.55
            for lo, hi, z in zspan:
                if z[3] <= k <= z[4] and lo <= pos <= hi:
                    v *= 0.5
                    break
            step = along + sqrt(max(1.0, v * v - cross * cross))
            if step < 1.0:
                step = 1.0
            if step > left - pos:
                step = left - pos
            last = pos
            pos += step
            drain = load + 0.035 * step
            for lo, hi, i in spans:
                if last <= hi and pos >= lo:
                    drain *= 2.4
                    touched[i] = row[i]
                    break
            for lo, hi, z in zspan:
                if z[3] <= k <= z[4] and last <= hi and pos >= lo:
                    drain += 6
                    hits += 1
                    touched[z] = z[:3]
            energy += drain
            n += 1
        return n, energy, x + ux * left, y + uy * left, hits, tuple(touched.values())

    def fly(self, c, x, y, bx, by, rad, t, w):
        """Best of the direct track and one or two waypoint detours."""
        key = (c[0], x, y, bx, by, t, w, rad)
        got = self.memo.get(key)
        if got is None:
            got = self.memo[key] = self.route(c, x, y, bx, by, rad, t, w, self.depth)
        return got

    def route(self, c, x, y, bx, by, rad, t, w, depth):
        """Returns ticks, energy, end x, end y, zone hits, first waypoint (or None)."""
        n, e, ex, ey, hits, touched = self.straight(c, x, y, bx, by, rad, t, w)
        best = (n, e, ex, ey, hits, None)
        if not touched or not depth:
            return best
        cost = n + 0.25 * e + 1000 * hits
        dx, dy = bx - x, by - y
        d = hypot(dx, dy)
        gust = max(hypot(*self.wind[min(t + k, self.maxt + 70)]) for k in (0, 10, 20))
        rate = (1 + 0.25 * (c[2] + 0.12 * w)) / (c[1] + gust) + 0.25 * 0.035
        for sx, sy, sr in touched:
            for side in (1, -1):
                for pad in (1.06 * sr + 8, 1.3 * sr + 12):
                    qx = sx - side * dy / d * pad
                    qy = sy + side * dx / d * pad
                    if not (5 < qx < self.size - 5 and 5 < qy < self.size - 5):
                        continue
                    first = hypot(qx - x, qy - y)
                    if first < 8:
                        continue
                    # Even an undisturbed flight over this waypoint would cost more.
                    if (first + hypot(bx - qx, by - qy) - rad - 8) * rate >= cost:
                        continue
                    n1, e1, x1, y1, h1, _ = self.straight(c, x, y, qx, qy, 4, t, w)
                    if n1 + 0.25 * e1 + 1000 * h1 >= cost:
                        continue
                    n2, e2, x2, y2, h2, _ = self.route(c, x1, y1, bx, by, rad, t + n1, w, depth - 1)
                    total = n1 + n2 + 0.25 * (e1 + e2) + 1000 * (h1 + h2)
                    if total < cost - 1e-9:
                        cost = total
                        best = (n1 + n2, e1 + e2, x2, y2, h1 + h2, (qx, qy))
        return best

    # ------------------------------------------------------------- evaluation
    def charge_until(self, hid, t, need):
        """Tick at which `need` battery units have been restored at a hub."""
        if need <= 0:
            return t
        n = ceil(need / self.rate[hid] - 1e-9)
        for b in self.blackouts.values():
            if b["hub_id"] == hid and t + n > b["start_tick"] and t <= b["end_tick"]:
                done = max(0, b["start_tick"] - t)
                return b["end_tick"] + 1 + n - done
        return t + n

    def gain(self, o, at, loaded):
        """Order value if delivered at tick `at` (1.0 = 700 score points per total value)."""
        if at > o["expire_tick"] or at >= self.maxt:
            return BAD
        v = o["value"]
        if o["perishable"]:
            v *= max(0.35, 1 - o["decay_rate"] * (at - loaded))
        slack = o["deadline_tick"] - at
        if slack < 0:
            return 0.3214 * v + o["work"]
        if o["value"] > o["base_reward"]:
            v *= 1 + 0.0857 * slack / max(1, o["deadline_tick"] - o["spawn_tick"])
        return v + o["work"]

    def home(self, c, x, y, t):
        """Cheapest hub to finish at: flight, waiting power, expected demand."""
        key = (c[0], x, y, t)
        got = self.homes.get(key)
        if got is None:
            best = None
            top = c[1] + self.gust
            bounds = []
            for hid in self.hids:
                hx, hy = self.hub[hid]
                gap = max(0.0, hypot(hx - x, hy - y) - 24)
                n = ceil(gap / top - 1e-9)
                e = n * c[2] + 0.035 * gap
                bounds.append(((n + e / 9 * 0.8) * c[5] + 0.6 * e - self.pull[hid], hid, hx, hy))
            bounds.sort()
            for low, hid, hx, hy in bounds:
                # Even an undisturbed flight to this hub would cost more.
                if best is not None and low > best[0]:
                    break
                n, e, _, _, hits, _ = self.fly(c, x, y, hx, hy, 24, t, 0.0)
                cost = (n + e / 9 * 0.8) * c[5] + 0.6 * e + 500 * hits - self.pull[hid]
                if self.charge_until(hid, t + n, 9) > t + n + 1:
                    cost += 8 * c[5]
                if best is None or cost < best[0]:
                    best = (cost, n, e, hid)
            got = self.homes[key] = best
        return got

    def legs(self, c, x, y, t, orders, nxt):
        """Simulate drops from (x, y), then the hop to the next hub."""
        w = 0.0
        for o in orders:
            w += o["weight"]
        used = 0.0
        start = t
        times = []
        for o in orders:
            n, e, x, y, hits, _ = self.fly(c, x, y, o["x"], o["y"], o["rad"] or c[6] - 5, t, round(w, 2))
            if hits:
                return None
            t += n
            if t > o["expire_tick"]:
                return None
            for z in self.zlist:
                if z[3] <= t <= z[4] and hypot(x - z[0], y - z[1]) <= z[2]:
                    return None
            used += e + 0.4
            times.append(t)
            t += 1
            w -= o["weight"]
        if nxt is None:
            cost, n, e, hid = self.home(c, x, y, t)
            if cost > 499:
                return None
        else:
            n, e, _, _, hits, _ = self.fly(c, x, y, self.hub[nxt][0], self.hub[nxt][1], 24, t, 0.0)
            if hits:
                return None
        if t + n > self.maxt:
            e *= max(0.0, (self.maxt - t) / max(1, n))
        blind = max(0, t + n - max(self.tick, start) - 16)
        return times, used, used + e + min(9.0, P["far"] * blind), x, y, t

    def via(self, c, x, y, t, b, group, nxt, skip):
        """Loaded trip with a charging stop: best (finish cost, run, battery left, energy, hub)."""
        w = round(sum(o["weight"] for o in group), 2)
        best = None
        for hid, (hx, hy) in self.hub.items():
            if hid == skip:
                continue
            n, e, vx, vy, hits, _ = self.fly(c, x, y, hx, hy, 24, t, w)
            if hits or 1.12 * e + 4 > b:
                continue
            go = t + n
            run = self.legs(c, vx, vy, go, group, nxt)
            for _ in range(2):
                if run is None:
                    break
                need = run[2] + P["reserve"] - (b - e)
                if run[2] + P["reserve"] > c[3]:
                    run = None
                    break
                go2 = self.charge_until(hid, t + n, need)
                if go2 <= go:
                    break
                go = go2
                run = self.legs(c, vx, vy, go, group, nxt)
            if run is None:
                continue
            left = max(b - e, min(c[3], run[2] + P["reserve"]))
            cost = run[5] + 0.3 * (e + run[2])
            if best is None or cost < best[0]:
                best = (cost, run, left - run[1], e + run[1], hid)
        return best

    def evaluate(self, did, trips):
        """Total discounted value of a drone's trip sequence (BAD when infeasible)."""
        key = (did, trips)
        got = self.cache.get(key)
        if got is None:
            got = self.cache[key] = self._evaluate(did, trips)
        return got

    def _evaluate(self, did, trips):
        c = self.cls[did]
        x, y, t, b, _ = self.start[did]
        mu = c[5] * self.scarce[did]
        gamma = P["gamma"]
        now = self.tick
        total = 0.0
        bmax = c[3]
        orders = self.orders
        reserve = P["reserve"]
        for i, (hid, ids) in enumerate(trips):
            nxt = trips[i + 1][0] if i + 1 < len(trips) else None
            if nxt == "":
                nxt = None
            pkey = (did, trips[: i + 1], nxt)
            state = self.prefix.get(pkey)
            if state is not None:
                if state is False:
                    return BAD
                x, y, t, b, total = state
                continue
            self.prefix[pkey] = False
            group = [orders[k] for k in ids]
            # Cheap bound: even a tailwind dash cannot make the deadline window.
            px, py, pt = x, y, t
            if hid:
                hx, hy = self.hub[hid]
                pt += max(0.0, hypot(hx - x, hy - y) - 25) / (c[1] + 8) + 1
                px, py = hx, hy
            for o in group:
                if pt + (hypot(o["x"] - px, o["y"] - py) - 45) / (c[1] + 8) > o["expire_tick"]:
                    return BAD
            if hid:
                hx, hy = self.hub[hid]
                if hypot(x - hx, y - hy) > 24.995:
                    n, e, x, y, hits, _ = self.fly(c, x, y, hx, hy, 24, t, 0.0)
                    if hits:
                        return BAD
                    here = self.docked.get(did)
                    if here and i == 0 and e + reserve * 0.6 > b:
                        t1 = self.charge_until(here, t, e + reserve - b)
                        b += e + reserve - b
                        t = t1
                    if e + 2 > b:
                        return BAD
                    b -= e
                    total -= P["energy"] * e
                    t += n
                go = t + 1
                run = self.legs(c, x, y, go, group, nxt)
                if run is None:
                    return BAD
                for _ in range(2):
                    need = run[2] + reserve - b
                    if need <= 0 or run[2] + reserve > bmax:
                        break
                    go2 = self.charge_until(hid, t, need) + 1
                    if go2 <= go:
                        break
                    go = go2
                    run = self.legs(c, x, y, go, group, nxt)
                    if run is None:
                        return BAD
                need = run[2] + reserve - b
                loaded = go - 1
                after = None
                if need > 0:
                    if run[2] + reserve > bmax:
                        full = self.charge_until(hid, t, 0.9 * bmax - b)
                        loaded = full
                        after = self.via(c, x, y, full + 1, max(b, 0.9 * bmax), group, nxt, hid)
                        if after is None:
                            return BAD
                    else:
                        b += need
            else:
                run = self.legs(c, x, y, t, group, nxt)
                after = None
                if run is None:
                    return BAD
                if run[2] + (P["air"] if self.carrying[did] and i == 0 else reserve) > b:
                    after = self.via(c, x, y, t, b, group, nxt, None)
                    if after is None:
                        return BAD
                loaded = t
            if after:
                run = after[1]
            for o, at in zip(group, run[0]):
                first = o["first_loaded_tick"]
                g = self.gain(o, at, loaded if first is None else first)
                if g < -1e8:
                    return BAD
                total += g * gamma ** (at - now)
            if after:
                b = after[2]
                total -= P["energy"] * after[3]
            else:
                b -= run[1]
                total -= P["energy"] * run[1]
            x, y, t = run[3], run[4], run[5]
            self.prefix[pkey] = (x, y, t, b, total)
        if self.docked.get(did) and not trips:
            hid = self.docked[did]
            f = t + (bmax - b) / 9 * P["recharge"]
            return mu * max(0.0, self.tend - f) + self.pull[hid]
        _, n, e, hid = self.home(c, x, y, t)
        if t + n > self.maxt:
            e *= max(0.0, (self.maxt - t) / max(1, n))
        f = t + n + (bmax - b + e) / 9 * P["recharge"]
        return total + mu * max(0.0, self.tend - f) + self.pull[hid] - P["energy"] * e

    # ----------------------------------------------------------------- search
    def insertions(self, did, o):
        """Yield every way to add order `o` to a drone's plan."""
        trips = self.plan[did]
        oid = o["id"]
        hid = o["hub_id"]
        first = 1 if trips and self.carrying[did] else 0
        if len(trips) - first < P["max_trips"]:
            for i in range(first, len(trips) + 1):
                yield trips[:i] + ((hid, (oid,)),) + trips[i:]
        if not hid:
            return
        cap = self.cls[did][4] + 1e-6 - o["weight"]
        for i in range(first, len(trips)):
            h, ids = trips[i]
            if h != hid or len(ids) >= P["max_batch"]:
                continue
            if sum(self.orders[k]["weight"] for k in ids) > cap:
                continue
            for j in range(len(ids) + 1):
                yield trips[:i] + ((h, ids[:j] + (oid,) + ids[j:]),) + trips[i + 1:]

    def insert(self, oid, blink):
        o = self.orders[oid]
        best, where = 0.5, None
        rnd = self.rng.random
        for did in self.active:
            if o["weight"] > self.cls[did][4]:
                continue
            base = self.evaluate(did, self.plan[did])
            for cand in self.insertions(did, o):
                if blink and rnd() < blink:
                    continue
                delta = self.evaluate(did, cand) - base
                if delta > best:
                    best, where = delta, (did, cand)
        if where:
            self.plan[where[0]] = where[1]
            self.owner[oid] = where[0]
            return True
        return False

    def drop(self, oid):
        did = self.owner.pop(oid, None)
        if did is None:
            return
        out = []
        for h, ids in self.plan[did]:
            if oid in ids:
                ids = tuple(k for k in ids if k != oid)
                if not ids:
                    continue
            out.append((h, ids))
        self.plan[did] = tuple(out)

    def total(self):
        return sum(self.evaluate(d, self.plan[d]) for d in self.active)

    def search(self, iters):
        rng = self.rng
        pool = [k for k in self.orders if not self.orders[k]["held"]]
        if not pool:
            return
        pool.sort()
        loose = sorted((k for k in pool if k not in self.owner),
                       key=lambda k: -self.orders[k]["value"])
        left = P["budget"] - self.work
        stop = self.work + 3 * left / max(20, self.maxt - self.tick)
        hard = self.work + max(2500, 5 * left / max(20, self.maxt - self.tick))
        for k in loose:
            if self.work > hard:
                break
            self.insert(k, 0)
        value = self.total()
        best = value
        keep = (dict(self.plan), dict(self.owner))
        for it in range(iters):
            if self.work > stop:
                break
            temp = P["temp"] * (1 - it / iters) + 0.01
            old = (dict(self.plan), dict(self.owner))
            seed = pool[rng.randrange(len(pool))]
            s = self.orders[seed]
            near = sorted(
                (k for k in pool if k in self.owner and k != seed),
                key=lambda k: hypot(self.orders[k]["x"] - s["x"], self.orders[k]["y"] - s["y"])
                + (0 if self.orders[k]["hub_id"] == s["hub_id"] else 250)
                + rng.random() * 150,
            )
            gone = [seed] + near[: rng.randrange(1, 5)]
            if rng.random() < 0.3:
                did = self.active[rng.randrange(len(self.active))]
                for h, ids in self.plan[did]:
                    gone.extend(k for k in ids if not self.orders[k]["held"] and k not in gone)
            for k in gone:
                self.drop(k)
            free = [k for k in pool if k not in self.owner]
            mode = rng.random()
            if mode < 0.4:
                free.sort(key=lambda k: -self.orders[k]["value"])
            elif mode < 0.6:
                free.sort(key=lambda k: self.orders[k]["deadline_tick"])
            elif mode < 0.75:
                free.sort(key=lambda k: -self.orders[k]["weight"])
            else:
                rng.shuffle(free)
            for k in free:
                self.insert(k, P["blink"])
            now = self.total()
            if now > value - temp * -math.log(rng.random() + 1e-12):
                value = now
                if now > best + 1e-6:
                    best = now
                    keep = (dict(self.plan), dict(self.owner))
            else:
                self.plan, self.owner = old
        self.plan, self.owner = keep

    # --------------------------------------------------------------- execution
    def command(self, d, bx, by, rad, w, label):
        """MOVE that cancels wind drift along the chosen ground track."""
        c = self.cls[d["id"]]
        x, y = d["x"], d["y"]
        t = self.tick
        way = self.fly(c, x, y, bx, by, rad, t, round(w, 2))[5]
        if way:
            bx, by, rad = way[0], way[1], 4
            label = "detour"
        dx, dy = bx - x, by - y
        dist = hypot(dx, dy) or 1.0
        ux, uy = dx / dist, dy / dist
        wx, wy = self.wind[t]
        v = c[1]
        if any(hypot(x - s[0], y - s[1]) <= s[2] - 0.99 for s in self.storm[t]):
            v *= 0.55
        if any(z[3] <= t <= z[4] and hypot(x - z[0], y - z[1]) <= z[2] - 1.49 for z in self.zlist):
            v *= 0.5
        along = wx * ux + wy * uy
        cross = wx * uy - wy * ux
        step = min(max(0.0, dist - rad + 0.02), along + sqrt(max(0.0, v * v - cross * cross)))
        tx = min(self.size, max(0.0, x + ux * step - wx))
        ty = min(self.size, max(0.0, y + uy * step - wy))
        return {"type": "MOVE", "x": tx, "y": ty, "debug_label": label}

    def act(self, d):
        did = d["id"]
        c = self.cls[did]
        trips = self.plan[did]
        here = self.docked.get(did)
        x, y, t = d["x"], d["y"], self.tick
        if d["cargo"]:
            ids = trips[0][1] if trips and self.carrying[did] else ()
            if ids:
                o = self.orders[ids[0]]
                if hypot(x - o["x"], y - o["y"]) <= 19.995:
                    return {"type": "DELIVER", "order_id": ids[0], "debug_label": "drop"}
                run = self.legs(c, x, y, t, [self.orders[k] for k in ids], None)
                short = run is None or run[2] + (P["reserve"] - 0.5 if here else P["air"]) > d["battery"]
                if short and run and here and self.power(here) and d["battery"] < c[3] - 0.1:
                    return self.rest(d, here)
                if short and run:
                    stop = self.via(c, x, y, t, d["battery"], [self.orders[k] for k in ids], None, None)
                    if stop and stop[4] == here:
                        return self.rest(d, here)
                    if stop:
                        hx, hy = self.hub[stop[4]]
                        return self.command(d, hx, hy, 24, d["payload_weight"], "charge stop " + stop[4])
                return self.command(d, o["x"], o["y"], 19, d["payload_weight"], "deliver " + ids[0])
            # Cargo that no longer pays: bring it back to a hub.
            if here:
                return {"type": "UNLOAD", "hub_id": here, "order_ids": list(d["cargo"]), "debug_label": "abort"}
            return self.go_home(d, d["payload_weight"], "abort")
        if not trips:
            if here:
                return self.rest(d, here)
            return self.go_home(d, 0.0, "return")
        hid, ids = trips[0]
        if not hid:
            o = self.orders[ids[0]]
            run = self.legs(c, x, y, t, [o], None)
            short = run is None or run[2] + P["reserve"] - 0.5 > d["battery"]
            if short:
                return self.rest(d, here) if here else self.go_home(d, 0.0, "return")
            return self.command(d, o["x"], o["y"], c[6] - 5, 0.0, "scan")
        hx, hy = self.hub[hid]
        if hypot(x - hx, y - hy) > 24.995:
            if here:
                e = self.fly(c, x, y, hx, hy, 24, t, 0.0)[1]
                if e + P["reserve"] * 0.6 > d["battery"]:
                    return self.rest(d, here)
            return self.command(d, hx, hy, 24, 0.0, "to " + hid)
        nxt = trips[1][0] if len(trips) > 1 and trips[1][0] else None
        run = self.legs(c, x, y, t + 1, [self.orders[k] for k in ids], nxt)
        if run is None:
            return self.rest(d, hid)
        if run[2] + P["reserve"] > c[3]:
            if d["battery"] < 0.9 * c[3] - 0.5:
                return self.rest(d, hid)
        elif run[2] + P["reserve"] - 0.5 > d["battery"] or t >= self.maxt - 2:
            return self.rest(d, hid)
        return {"type": "LOAD", "hub_id": hid, "order_ids": list(ids), "debug_label": "load %d" % len(ids)}

    def power(self, hid):
        return not any(
            b["hub_id"] == hid and b["start_tick"] <= self.tick <= b["end_tick"]
            for b in self.blackouts.values()
        )

    def rest(self, d, hid):
        if d["battery"] >= d["max_battery"] - 0.01:
            return {"type": "IDLE", "debug_label": "ready"}
        return {"type": "CHARGE", "hub_id": hid, "debug_label": "charge"}

    def go_home(self, d, w, label):
        c = self.cls[d["id"]]
        x, y, t = d["x"], d["y"], self.tick
        left = self.maxt - t
        options = []
        for hid, (hx, hy) in self.hub.items():
            n, e, _, _, hits, _ = self.fly(c, x, y, hx, hy, 24, t, round(w, 2))
            cost = (n + e / 9 * 0.8) * c[5] + 0.6 * e + 500 * hits - self.pull[hid]
            if self.charge_until(hid, t + n, 9) > t + n + 1:
                cost += 8 * c[5]
            if e + 1 > d["battery"]:
                cost += 5000 + 100 * e
            options.append((cost, n, e, hid))
        _, n, e, hid = min(options)
        in_zone = any(z[3] <= k <= z[4] and hypot(x - z[0], y - z[1]) <= z[2] + 2
                      for z in self.zlist for k in (t, min(t + left, z[4]) if z[3] <= t + left else -1))
        storm = any(hypot(x - s[0], y - s[1]) <= s[2] + 60 for s in self.storm[t])
        hover = left * 0.6 * (2.4 if storm else 1)
        if not in_zone and left < n + 14 and hover + 1 < d["battery"] and hover < e * min(1, left / max(1, n)):
            return {"type": "IDLE", "debug_label": "finish"}
        hx, hy = self.hub[hid]
        return self.command(d, hx, hy, 24, w, label)

    def decide(self, state):
        """Plan and act. An unexpected planner error degrades one tick, not the scenario."""
        try:
            return self.think(state)
        except Exception:
            self.sig = None
            self.depth = 1
            self.plan = {k: () for k in self.plan}
            return self.fallback(state)

    def fallback(self, state):
        """Simple safe behaviour: drop when in range, otherwise reach a hub and charge."""
        orders = {o["id"]: o for o in state["orders"]}
        out = []
        for d in state["drones"]:
            if d["crashed"]:
                continue
            x, y = d["x"], d["y"]
            hub = min(state["hubs"], key=lambda h: hypot(x - h["x"], y - h["y"]))
            near = [k for k in d["cargo"] if k in orders
                    and hypot(x - orders[k]["x"], y - orders[k]["y"]) <= 19.9]
            if near:
                act = {"type": "DELIVER", "order_id": near[0]}
            elif hypot(x - hub["x"], y - hub["y"]) <= 24.9:
                act = {"type": "CHARGE", "hub_id": hub["id"]}
            else:
                act = {"type": "MOVE", "x": hub["x"], "y": hub["y"]}
            out.append(dict(act, drone_id=d["id"], debug_label="fallback"))
        return out

    def think(self, state):
        self.tick = t = state["tick"]
        self.forecast(state)
        if len(self.memo) > 400000:
            self.memo = {}
        # Orders, plus one pseudo-order per open recon zone.
        orders = {}
        for o in state["orders"]:
            o = dict(o)
            o["value"] = o["base_reward"] * PRIORITY[o["priority"]]
            hx, hy = self.hub[o["origin_hub_id"]]
            o["work"] = P["work"] * (o["weight"] + 2) * hypot(o["x"] - hx, o["y"] - hy)
            o["rad"] = 19
            o["held"] = o["status"] == "LOADED"
            orders[o["id"]] = o
            if o["id"] not in self.seen:
                self.seen.add(o["id"])
                self.traffic[o["hub_id"]] += 1
        if t < self.maxt - 45:
            for z in state["recon_zones"]:
                orders["scan:" + z["id"]] = {
                    "id": "scan:" + z["id"], "x": z["x"], "y": z["y"], "hub_id": "", "weight": 0.0,
                    "value": P["scan"] * z["hidden_order_count"], "base_reward": 1e9, "perishable": False,
                    "work": 0.0, "rad": 0, "held": False, "spawn_tick": z["active_tick"],
                    "deadline_tick": z["expire_tick"], "expire_tick": z["expire_tick"],
                    "first_loaded_tick": None,
                }
        self.orders = orders
        self.docked, self.start, self.carrying = {}, {}, {}
        self.active = []
        crowd = {h: 0 for h in self.hub}
        demand = {h: 0 for h in self.hub}
        for d in state["drones"]:
            did = d["id"]
            if d["crashed"]:
                self.plan[did] = ()
                continue
            self.active.append(did)
            self.start[did] = (d["x"], d["y"], t, d["battery"], 0)
            near = min(self.hub, key=lambda h: hypot(d["x"] - self.hub[h][0], d["y"] - self.hub[h][1]))
            if hypot(d["x"] - self.hub[near][0], d["y"] - self.hub[near][1]) <= 24.995:
                self.docked[did] = near
                if d["battery"] < 0.8 * d["max_battery"]:
                    demand[near] += 1
            crowd[near] += 1
            self.carrying[did] = bool(d["cargo"])
        self.rate = {h: 9.0 * min(1.0, self.pads[h] / max(1, demand[h])) for h in self.hub}
        mass = sum(self.traffic.values())
        fleet = max(1, len(self.active))
        self.pull = {
            h: P["hub_pull"] * (self.traffic[h] / mass - crowd[h] / fleet) * 2 for h in self.hub
        }
        self.cache = {}
        self.prefix = {}
        # Hub pull changes each tick, so homeward choices are never carried over.
        if t % 8 == 0:
            self.memo = {k: v for k, v in self.memo.items() if k[5] >= t}
        self.homes = {}
        # The k-th ready spare drone at a hub has less option value than the first.
        self.scarce = {}
        rank = {}
        for d in sorted(state["drones"], key=lambda d: (-d["battery"] / d["max_battery"], d["id"])):
            did = d["id"]
            self.scarce[did] = 1.0
            hid = self.docked.get(did)
            if hid and not d["cargo"] and d["battery"] > 0.6 * d["max_battery"]:
                key = (hid, d["drone_class"]) if P["by_class"] else hid
                k = rank.get(key, 0)
                rank[key] = k + 1
                self.scarce[did] = max(P["spare_min"], P["spare"] ** k)
        # Repair yesterday's plan against the new observation.
        self.owner = {}
        by_id = {d["id"]: d for d in state["drones"]}
        for did in self.active:
            trips = []
            cargo = by_id[did]["cargo"]
            if cargo:
                old = self.plan[did][0][1] if self.plan[did] else ()
                ids = [k for k in old if k in cargo]
                ids += [k for k in cargo if k not in ids]
                trips.append(("", self.sequence(did, tuple(ids))))
                if not trips[0][1]:
                    trips = []
                    self.carrying[did] = False
            for h, ids in self.plan[did]:
                ids = tuple(k for k in ids if k in orders and not orders[k]["held"]
                            and orders[k]["hub_id"] == h and k not in self.owner)
                if ids:
                    trips.append((h, ids))
                    for k in ids:
                        self.owner[k] = did
            trips = tuple(trips)
            while trips and self.evaluate(did, trips) <= BAD / 2:
                if len(trips) == 1 and self.carrying[did]:
                    break
                for k in trips[-1][1]:
                    self.owner.pop(k, None)
                trips = trips[:-1]
            self.plan[did] = trips
        self.search(P["iters"] if self.docked else P["iters_idle"])
        self.depth = 2
        saved, self.memo = self.memo, {}
        out = [dict(self.act(by_id[did]), drone_id=did) for did in self.active]
        self.depth = 1
        self.memo = saved
        return out

    def sequence(self, did, ids):
        """Best feasible drop order for cargo already on board; sheds hopeless drops."""
        while ids:
            best = (BAD / 2, None)
            frontier = [()]
            for _ in ids:
                frontier = [p + (k,) for p in frontier for k in ids if k not in p]
            for p in frontier:
                v = self.evaluate(did, (("", p),))
                if v > best[0] + (1e-6 if best[1] else 0):
                    best = (v, p)
            if best[1]:
                return best[1]
            worst = min(ids, key=lambda k: self.orders[k]["value"])
            ids = tuple(k for k in ids if k != worst)
        return ()
