"""Online fleet dispatch. All decisions use only the current observation and config."""

from heapq import heappop, heappush
from math import ceil, cos, hypot, pi, sin

from skyfleet.helpers import DRONE_SPECS, segment_intersects_circle

PRIORITY = {"STANDARD": 1, "URGENT": 2, "CRITICAL": 4}
MAX_BATCH = 4
ROUTE_WIDTH = 10
MATCH_WIDTH = 24
RELAY_DISTANCE = 470
# Cost of three scouts, four runners and two heavy carriers.
MIXED_FLEET_COST = 3 * 80 + 4 * 110 + 2 * 150


def dist(a, b):
    return hypot(a["x"] - b["x"], a["y"] - b["y"])


def crosses(a, b, z, margin=0):
    return segment_intersects_circle(
        a["x"], a["y"], b["x"], b["y"], z["x"], z["y"], z["radius"] + margin
    )


def value(o):
    return o["base_reward"] * PRIORITY[o["priority"]]


def one_sided(config):
    """Detect large peripheral service gaps from the hub centroid alone."""
    hubs = config["hubs"]
    size = config["map_size"]
    return any(
        abs(sum(h[k] for h in hubs) / len(hubs) - size / 2) > size * 0.15
        for k in ("x", "y")
    )


def isolated_hubs(config):
    # Sparse charging network: changing depots costs a full delivery trip.
    hubs = config["hubs"]
    return len(hubs) >= 4 and all(
        dist(a, b) > 0.45 * config["map_size"]
        for i, a in enumerate(hubs)
        for b in hubs[i + 1 :]
    )


class SkyFleetController:
    def select_fleet(self, config):
        hubs = config["hubs"]
        remote = one_sided(config)
        limit = config["max_fleet_size"]
        budget = config["fleet_budget"]
        scout_target = 3 if budget < MIXED_FLEET_COST else 4
        # Enumerate class counts, with diminishing returns for specialists.
        options = []
        for s in range(limit + 1):
            for r in range(limit - s + 1):
                for h in range(limit - s - r + 1):
                    if 0 < 80 * s + 110 * r + 150 * h <= budget:
                        score = (
                            min(s, scout_target) * 1.2
                            + s * 0.4
                            + min(h, 2 if remote else 1) * 1.9
                            + h * 0.3
                            + r
                        )
                        options.append((score, s, r, h))
        if not options:
            return None
        _, s, r, h = max(options)
        fleet = ["SCOUT"] * s + ["RUNNER"] * r + ["HEAVY"] * h
        if remote:
            # Start light couriers centrally and place the first heavy carrier
            # at the depot with the most charging capacity.
            center = {"x": config["map_size"] / 2, "y": config["map_size"] / 2}
            inner = min(range(len(hubs)), key=lambda i: dist(hubs[i], center))
            outer = max(range(len(hubs)), key=lambda i: hubs[i]["charge_pads"])
            starts = (
                [inner + i for i in range(s)]
                + [inner + i for i in range(r)]
                + [outer + i for i in range(h)]
            )
        elif isolated_hubs(config):
            depot = max(range(len(hubs)), key=lambda i: hubs[i]["charge_pads"])
            starts = (
                [i + 1 for i in range(s)]
                + [i + 1 for i in range(r)]
                + [depot + i for i in range(h)]
            )
        else:
            starts = range(1, len(fleet) + 1)
        return [
            {"drone_class": kind, "home_hub": hubs[i % len(hubs)]["id"]}
            for kind, i in zip(fleet, starts)
        ]

    def __init__(self, config):
        # Classify the network using only the draft-time supply geometry.
        remote = one_sided(config)
        isolated = not remote and isolated_hubs(config)
        scarce = sum(h["charge_pads"] for h in config["hubs"]) < 2 * len(config["hubs"])
        self.reserve = 9 if remote or isolated else 7
        self.storm_factor = 0.9 if remote else 1
        self.heavy_rate = 4
        self.lightwait = 15 if isolated else 0
        self.hold = 10 if remote else 20 if isolated else 15
        self.ready = 0.8
        self.transfer_ready = 0.98 if remote else 0.83
        self.extra = 5 if isolated else 3
        self.urgency = 0.3 if isolated else 0
        self.discount = 0.7 if isolated else 1
        self.light_load_factor = 0.6 if isolated else 1
        self.window = 7 if remote or isolated else 0
        self.relay_gain = 1 if remote else 0.6
        self.reposition_value = isolated or scarce
        self.demand_bias = 1
        self.min_rate = 6
        self.rebalance = 4
        self.time_power = 0.75
        self.batch_bonus = 0.25
        self.protect = 3
        if remote:
            # Long empty flights: pool multiple deliveries and favor busy depots.
            self.demand_bias = 2
            self.batch_bonus = 0.5
            self.rebalance = 4
            self.time_power = 0.65
        elif isolated:
            self.min_rate = 5
            self.protect = 9
        elif scarce:
            # With few pads, prefer greater total value per departure.
            self.time_power = 0.5
            self.batch_bonus = 0.1
        else:
            self.ready = 0.7
            self.protect = 0
            self.min_rate = 3
            self.rebalance = 3
            self.demand_bias = 0
            self.relay_gain = 1.5
        if config["fleet_budget"] < MIXED_FLEET_COST:
            # With fewer couriers, shorten grouping waits and rebalance
            # according to the value still reachable after the empty flight.
            self.hold = 6
            self.lightwait = 0
            self.protect = 3
            self.reposition_value = True
            self.batch_bonus = 0.2
            self.min_rate = 6
            self.time_power = 0.65
            self.ready = 0.8
            self.demand_bias = 1
            self.rebalance = 3
            self.urgency = 0.2
        # Count each new order once even after a transfer changes its hub.
        self.remote=remote
        self.stop_gain=.9
        self.stops={}
        self.priority_boost=1.2
        self.saturation=1
        self.owner_bias=1
        self.fast_slack=0
        self.relay_boost=1
        self.min_tier=2
        if remote:
            self.stop_gain=1.5
            self.priority_boost=1.2
            self.saturation=1.5
            self.owner_bias=2
            self.fast_slack=3
            self.relay_boost=1
            self.min_tier=4
            self.donor_min=0.85
            self.max_arriving=2
            self.rebalance=5
            self.demand_bias=3
            self.relay_gain=1
            self.lightwait=5
            self.hold=6
        self.request={}
        self.donor_min=.85
        self.send_level=4
        self.leeway=9
        self.send_after=30
        self.max_arriving=2
        self.fast_pick=True
        self.traffic = {}
        self.seen = set()
        self.dest = {}
        self.scan = {}
        self.refuel = {}
        self.relay = {}
        self.size = config["map_size"]

    def waypoint(self, a, b):
        # A* on a visibility graph. Include forecast storm edges only if both
        # endpoints are outside and a detour can save flight energy.
        obstacles = list(self.zones)
        for z in self.storms:
            if min(dist(a, z), dist(b, z)) > z["radius"] + 10 and crosses(a, b, z):
                obstacles.append(z)
        if not any(crosses(a, b, z, 3) for z in obstacles):
            return b
        for z in self.zones:
            # Exit a newly announced zone even if the destination is blocked.
            radius = dist(a, z)
            if radius <= z["radius"] + 2:
                ux, uy = (
                    ((a["x"] - z["x"]) / radius, (a["y"] - z["y"]) / radius)
                    if radius
                    else (1, 0)
                )
                return {
                    "x": z["x"] + ux * (z["radius"] + 12),
                    "y": z["y"] + uy * (z["radius"] + 12),
                }
            if dist(b, z) < z["radius"] + 3:
                return None
        points = [a, b]
        for z in obstacles:
            radius = z["radius"] + 12
            for i in range(16):
                p = {
                    "x": z["x"] + radius * cos(i * pi / 8),
                    "y": z["y"] + radius * sin(i * pi / 8),
                }
                if 0 <= p["x"] <= self.size and 0 <= p["y"] <= self.size:
                    points.append(p)
        frontier = [(dist(a, b), 0, 0, 0)]
        best = {0: 0}
        while frontier:
            _, cost, i, first = heappop(frontier)
            if cost > best[i]:
                continue
            if i == 1:
                return points[first]
            for j, q in enumerate(points):
                cand = cost + dist(points[i], q)
                if cand >= best.get(j, 1e9):
                    continue
                if any(crosses(points[i], q, z, 2) for z in obstacles):
                    continue
                best[j] = cand
                heappush(frontier, (cand + dist(q, b), cand, j, first or j))
        return None if any(crosses(a, b, z) for z in self.zones) else b

    def leg(self, d, a, b, weight, radius):
        length = max(0, dist(a, b) - radius)
        if not length:
            return 0, 0
        for z in self.zones:
            if (
                self.window
                and z["start_tick"]
                > self.tick + ceil(length / d["max_speed"]) + self.window
            ):
                continue
            if crosses(a, b, z, 4):
                if dist(b, z) < z["radius"] + 3:
                    return 999, 999
                length += 0.8 * z["radius"]
        speed = d["max_speed"]
        drift = ((b["x"] - a["x"]) * self.wx + (b["y"] - a["y"]) * self.wy) / dist(a, b)
        # Estimate the path length in each moving storm using a projected chord.
        slow = 0
        for z in self.storms:
            if not crosses(a, b, z, 20):
                continue
            dx, dy = b["x"] - a["x"], b["y"] - a["y"]
            norm = hypot(dx, dy)
            x, y = z["x"] - a["x"], z["y"] - a["y"]
            along = (x * dx + y * dy) / norm
            lateral = abs(x * dy - y * dx) / norm
            half = max(0, (z["radius"] + 12) ** 2 - lateral**2) ** 0.5
            slow += (
                max(0, min(length, along + half) - max(0, along - half))
                * self.storm_factor
            )
        ticks = ceil((length + 0.82 * slow) / max(1, speed + drift))
        drain = DRONE_SPECS[d["drone_class"]]["base_drain"] + 0.12 * weight
        energy = (ticks * drain + 0.035 * length) * (
            1 + 1.4 * min(1, 1.6 * slow / length)
        )
        return ticks, energy

    def storm_risk(self, d, route, home):
        """Simulate long loaded trips against moving storms and visible wind changes.
        Past the forecast horizon, keep the last reported wind."""
        position = d
        speed = d["max_speed"]
        base = DRONE_SPECS[d["drone_class"]]["base_drain"]
        weight = sum(o["weight"] for o in route)
        energy = 0
        offset = 0
        storm_crossing = False
        storms = self.storms
        wx, wy = self.wx, self.wy
        changes = {w["tick"]: (0.35 * w["vx"], 0.35 * w["vy"]) for w in self.forecast}
        for stop in route + [home]:
            radius = 25 if stop is home else 20
            while True:
                offset += 1
                if self.tick + offset > self.end or offset > 65:
                    return False
                storms = [
                    dict(
                        z,
                        x=z["x"] + z["vx"] + 0.15 * wx / 0.35,
                        y=z["y"] + z["vy"] + 0.15 * wy / 0.35,
                    )
                    for z in storms
                ]
                wx, wy = changes.get(self.tick + offset, (wx, wy))
                length = dist(position, stop)
                if length <= radius:
                    break
                limit = speed * (
                    0.55 if any(dist(position, z) <= z["radius"] for z in storms) else 1
                )
                dx = stop["x"] - position["x"]
                dy = stop["y"] - position["y"]
                along = (wx * dx + wy * dy) / length
                reach = along + max(0, limit**2 - wx**2 - wy**2 + along**2) ** 0.5
                fraction = min(length - radius + 1, max(0.1, reach)) / length
                nxt = {
                    "x": position["x"] + dx * fraction,
                    "y": position["y"] + dy * fraction,
                }
                hit = any(crosses(position, nxt, z) for z in storms)
                storm_crossing = storm_crossing or hit
                energy += (base + 0.12 * weight + 0.035 * length * fraction) * (
                    2.4 if hit else 1
                )
                if (
                    energy + (5 if d["cargo"] and not storm_crossing else self.reserve) + (20 if speed < 25 and offset > 20 and not d["cargo"] else 0)
                    > d["battery"]
                ):
                    return True
                position = nxt
            if stop is not home:
                weight -= stop["weight"]
                energy += 0.4
        return False

    def bid(self, d, route, weight):
        """Estimate freshness-adjusted reward per trip, including charging time.

        Normalize the 450 value and 250 SLA points to one unit. A grace
        delivery retains only 225 and an early order can add up to 60.
        """
        elapsed, energy, gain = 0, 0, 0
        a = d
        for o in route:
            t, cost = self.leg(d, a, o, weight, 19)
            elapsed += t + 1
            arrival = self.tick + elapsed
            if arrival > min(self.end, o["expire_tick"]):
                return 0
            energy += cost + 0.4
            slack = o["deadline_tick"] - arrival
            bonus = 0
            if slack >= 0 and o["priority"] != "STANDARD":
                bonus = 0.086 * slack / max(1, o["deadline_tick"] - o["spawn_tick"])
            first = o["first_loaded_tick"]
            age = arrival - first if first is not None else elapsed
            fresh = max(0.35, 1 - o["decay_rate"] * age) if o["perishable"] else 1
            premium = (
                1 + self.urgency * max(0, 1 - abs(slack) / 15) if slack >= 0 else 1
            )
            gain += (
                premium * value(o) * fresh * (1 + bonus if slack >= 0 else 225 / 700)
            )
            weight -= o["weight"]
            a = o
        back, fuel = min(
            (self.leg(d, a, h, 0, 24) for h in self.hubs), key=lambda pair: pair[1]
        )
        remaining = self.end - arrival
        if remaining < back and not any(crosses(a, a, z, 5) for z in self.zones):
            back, fuel = remaining, 1.44 * remaining
        margin = self.reserve + self.extra * max(0, len(route) - 2)
        # A long batch can outlast the 20-tick wind forecast. If the return
        # hub may be under a moving storm, budget a slower final approach.
        if (
            len(route) > 1
            and elapsed + back > 20
            and hypot(self.wx, self.wy) > 5
            and remaining >= back
        ):
            home = min(self.hubs, key=lambda h: self.leg(d, a, h, 0, 24)[1])
            for z in self.storms:
                t = elapsed + back
                ahead = dict(
                    z,
                    x=z["x"] + t * (z["vx"] + 0.15 * self.wx / 0.35),
                    y=z["y"] + t * (z["vy"] + 0.15 * self.wy / 0.35),
                )
                if crosses(a, home, ahead, 25):
                    margin += 5
                    break
        if d["drone_class"] == "HEAVY":
            for z in self.storms:
                ahead = dict(
                    z,
                    x=z["x"] + elapsed * (z["vx"] + 0.15 * self.wx / 0.35),
                    y=z["y"] + elapsed * (z["vy"] + 0.15 * self.wy / 0.35),
                )
                if any(crosses(d, o, ahead, 30) or crosses(d, o, z, 25) for o in route):
                    # Headwinds can nearly stall a loaded Heavy in a storm.
                    gust = max(
                        [hypot(self.wx, self.wy)]
                        + [
                            0.35 * hypot(w["vx"], w["vy"])
                            for w in self.forecast
                            if w["tick"] <= arrival + back
                        ]
                    )
                    if gust > 5 and any(crosses(o, o, ahead, 24) for o in route):
                        return 0
                    margin += 24 + max(0, gust - 4) * 12
        if energy + fuel + margin > d["battery"]:
            return 0
        if self.end - self.tick > 35 and gain < (
            self.heavy_rate if d["drone_class"] == "HEAVY" else self.min_rate
        ) * (elapsed + back):
            return 0
        if elapsed+back>=12 and (not self.remote or (len(route)>1 and hypot(self.wx,self.wy)>5.5)):
            home = min(self.hubs, key=lambda h: self.leg(d, a, h, 0, 24)[1])
            if self.storm_risk(d, route, home):
                return 0
        return gain / (1 + elapsed + back + (energy + fuel) / 9) ** self.time_power

    def move(self, d, b, label, radius=24):
        p = self.waypoint(d, b)
        if p is None:
            return {"type": "IDLE", "debug_label": "wait_zone"}
        length = dist(d, p)
        trim = min(radius, max(0, length - 1)) if p is b else 0
        if self.zones and length > 1:
            # Cancel crosswind even when the command exceeds one tick of travel.
            speed = d["max_speed"] * (
                0.55 if any(dist(d, z) <= z["radius"] for z in self.storms) else 1
            )
            along = ((p["x"] - d["x"]) * self.wx + (p["y"] - d["y"]) * self.wy) / length
            reach = along + max(0, speed**2 - self.wx**2 - self.wy**2 + along**2) ** 0.5
            trim = max(trim, length - max(0, reach - 0.01))

        def target(axis, wind):
            x = p[axis] + (d[axis] - p[axis]) * trim / max(1, length) - wind
            return min(self.size, max(0, x))

        return {
            "type": "MOVE",
            "x": target("x", self.wx),
            "y": target("y", self.wy),
            "debug_label": label if p is b else "detour",
        }

    def carry(self, d, h, orders):
        did = d["id"]
        o = orders[d["cargo"][0]]
        # Re-evaluate the next loaded leg after weather changes.
        # A drone may recharge at a hub without dropping its cargo.
        target = self.refuel.get(did)
        if target and dist(d, target) <= 25:
            self.refuel.pop(did, None)
            target = None
        if not target and dist(d,h)<=25 and dist(d,o)>20:
            left=self.end-self.tick
            if left<15 and self.leg(d,d,o,d["payload_weight"],19)[0]>left:
                return {"type":"IDLE","debug_label":"no_time"}
            if d["battery"]<d["max_battery"] and h["power_status"]!="OUTAGE" and o["first_loaded_tick"]<self.tick-1:
                home=min(self.hubs,key=lambda p:self.leg(d,o,p,0,24)[1])
                if self.storm_risk(d,[o],home):
                    return {"type":"CHARGE","hub_id":h["id"],"debug_label":"storm_reserve"}
        if not target and dist(d, o) > 20 and d["battery"] < 0.8 * d["max_battery"]:
            _, outbound = self.leg(d, d, o, d["payload_weight"], 19)
            back = min(self.leg(d, o, p, 0, 24)[1] for p in self.hubs)
            if outbound + back + 4 > d["battery"] and self.end - self.tick > 12:
                if dist(d, h) <= 25 and h["power_status"] != "OUTAGE":
                    return {
                        "type": "CHARGE",
                        "hub_id": h["id"],
                        "debug_label": "refuel",
                    }
                if (
                    dist(d, h) > 25
                    and dist(d, h) < dist(d, o)
                    and self.leg(d, d, h, d["payload_weight"], 24)[1] < d["battery"]
                ):
                    self.refuel[did] = h
                    target = h
        if target:
            return self.move(d, target, "divert")
        if dist(d, o) <= 20:
            return {"type": "DELIVER", "order_id": o["id"]}
        else:
            return self.move(d, o, "drop", 19)

    def return_to_hub(self, d, h):
        did = d["id"]
        # Avoid paying for an empty flight if no further delivery fits.
        left = self.end - self.tick
        home_ticks, home_energy = self.leg(d, d, h, 0, 24)
        if (
            left * 1.44 < d["battery"]
            and left < home_ticks + 4
            and home_energy > left * 0.6
            and not any(crosses(d, d, z, 3) for z in self.zones)
        ):
            return {"type": "IDLE"}
        target = self.dest.get(did)
        if not target:

            def return_cost(p):
                t, fuel = self.leg(d, d, p, 0, 24)
                if self.remote and d["drone_class"]=="HEAVY" and d["battery"]<.6*d["max_battery"] and dist(d,p)>1.5*dist(d,h):
                    for z in self.storms:
                        future=dict(z,x=z["x"]+t*(z["vx"]+.15*self.wx/.35),y=z["y"]+t*(z["vy"]+.15*self.wy/.35))
                        if crosses(d,p,future,25):
                            return 2000+fuel
                if fuel + self.reserve > d["battery"]:
                    return 1000 + dist(d, p) / d["max_speed"]
                wait = max(0, (p["blackout_end"] or 0) - self.tick - t)
                demand = self.traffic.get(p["id"], 0) / max(
                    1, max(self.traffic.values(), default=0)
                )
                return fuel + min(18, wait) - self.demand_bias * 15 * demand

            target = min(self.hubs, key=return_cost)
            self.dest[did] = target
        return self.move(d, target, "return")

    def pickup_delays(self):
        """Estimate when the smallest eligible courier at each hub can depart."""
        backup = {}
        for h in self.hubs:
            for r in self.drones:
                if (
                    r["crashed"]
                    or r["cargo"]
                    or r["max_payload"] > 7.5
                    or dist(r, h) > 25
                ):
                    continue
                delay = max(0, ceil((r["max_battery"] * self.ready - r["battery"]) / 9))
                if delay and h["power_status"] == "OUTAGE":
                    delay += max(0, h["blackout_end"] - self.tick + 1)
                key = (h["id"], r["max_payload"])
                backup[key] = min(delay, backup.get(key, 999))
        return backup

    def decide(self, state):
        self.tick = state["tick"]
        self.forecast = state["wind_forecast"]
        self.end = state["max_ticks"] - 1
        self.hubs = state["hubs"]
        self.storms = [
            dict(z, radius=max(z["radius"], z["target_radius"]))
            for z in state["storms"]
        ]
        self.zones = state["no_fly_zones"]
        self.wx = 0.35 * state["wind"]["vx"]
        self.wy = 0.35 * state["wind"]["vy"]
        orders = {o["id"]: o for o in state["orders"]}
        self.drones = state["drones"]
        self.stop_options={}
        self.orders = orders
        self.backup = self.pickup_delays()
        available = [o for o in orders.values() if o["status"] == "AVAILABLE"]
        for o in available:
            if o["id"] not in self.seen:
                self.seen.add(o["id"])
                self.traffic[o["hub_id"]] = self.traffic.get(o["hub_id"], 0) + 1
        actions, bids, docked = {}, [], {}
        for d in state["drones"]:
            if d["crashed"]:
                continue
            did = d["id"]
            h = min(self.hubs, key=lambda p: dist(d, p))
            scan = self.scan.get(did)
            if scan and scan in state["recon_zones"]:
                actions[did] = self.move(d, scan, "scan", d["sensor_radius"] - 3)
                continue
            self.scan.pop(did, None)
            if d["cargo"] and did in self.stops:
                target,required=self.stops[did]
                if dist(d,target)>25:
                    actions[did]=self.move(d,target,"via_charger")
                    continue
                if d["battery"]<required:
                    actions[did]={"type":"CHARGE","hub_id":target["id"],"debug_label":"en_route"}
                    continue
            self.stops.pop(did,None)
            if d["cargo"] and did in self.relay:
                hub = self.relay[did]
                if dist(d, hub) <= 25:
                    actions[did] = {
                        "type": "UNLOAD",
                        "hub_id": hub["id"],
                        "order_ids": d["cargo"],
                        "debug_label": "transfer",
                    }
                    self.relay.pop(did)
                    # A later drone can pick up this order during this very tick.
                    for oid in d["cargo"]:
                        o = dict(orders[oid], hub_id=hub["id"], status="AVAILABLE")
                        orders[oid] = o
                        available.append(o)
                else:
                    actions[did] = self.move(d, hub, "feeder")
                continue
            self.relay.pop(did, None)
            if d["cargo"]:
                actions[did] = self.carry(d, h, orders)
                continue
            self.refuel.pop(did, None)
            if dist(d, h) > 25:
                actions[did] = self.return_to_hub(d, h)
                continue
            self.dest.pop(did, None)
            order=orders.get(self.request.pop(did,None))
            expedite=self.fast_pick and order and order["status"]=="AVAILABLE" and order["hub_id"]==h["id"]
            docked[did] = (d, h)
            actions[did] = {"type": "CHARGE", "hub_id": h["id"]}
            if (
                not expedite and self.end - self.tick > 30
                and d["battery"] < self.ready * d["max_battery"]
                and h["power_status"] == "ONLINE"
                and d["status"] != "WAITING_PAD"
            ):
                continue
            if d["battery"] < self.reserve:
                continue
            local = [
                o
                for o in available
                if o["hub_id"] == h["id"]
                and o["weight"] <= d["max_payload"]
                and o["expire_tick"] > self.tick
            ]
            local.sort(key=lambda o: value(o) / (100 + dist(d, o)), reverse=True)
            direct=list(self.routes(d, local[:12]))
            bids.extend(direct)
            if self.remote and self.stop_gain:
                covered={ids[0] for _,_,ids,_ in direct if len(ids)==1}
                for o in local[:10]:
                    if o["id"] in covered or PRIORITY[o["priority"]]<self.min_tier or dist(d,o)<RELAY_DISTANCE: continue
                    for via in self.hubs:
                        if via==h or via["power_status"]!="ONLINE" or dist(via,o)>.65*dist(d,o):continue
                        t,e=self.leg(d,d,via,o["weight"],24)
                        if e+self.reserve>d["battery"]:continue
                        flight=self.leg(d,via,o,o["weight"],19)
                        ret=min((self.leg(d,o,p,0,24) for p in self.hubs),key=lambda pair:pair[1])
                        required=flight[1]+ret[1]+self.reserve+5
                        if required>d["max_battery"]:continue
                        wait=max(0,ceil((required+e-d["battery"])/9))
                        eta=t+flight[0]+wait+1
                        if self.tick+eta>min(self.end,o["deadline_tick"]+self.fast_slack):continue
                        score=value(o)*self.stop_gain/(eta+ret[0]+e/9)**self.time_power
                        key=(d["id"],o["id"],via["id"])
                        self.stop_options[key]=required
                        bids.append((score,d["id"],(o["id"],),dict(via,charge_only=True)))
            bids.extend(self.transfers(d, h, local))
        return self.assign(state, bids, docked, actions, available)

    def transfers(self, d, h, local):
        """Propose a common first leg for distant drops near a staffed hub.
        Recheck receiver availability at handoff instead of locking a drone."""
        if not local or self.end - self.tick < 12:
            return
        for hub in self.hubs:
            if hub == h or hub["power_status"] == "OUTAGE":
                continue
            candidates = [
                o
                for o in local
                if o["origin_hub_id"] == h["id"]
                and dist(d, o) > RELAY_DISTANCE
                and dist(hub, o) < 0.65 * dist(d, o)
                and dist(d, hub) + dist(hub, o) < 1.24 * dist(d, o)
            ]
            if not candidates:
                continue
            receivers = [
                r
                for r in self.drones
                if r["id"] != d["id"]
                and not r["crashed"]
                and (
                    dist(r, hub) <= 25
                    or self.dest.get(r["id"], {}).get("id") == hub["id"]
                )
            ]
            if not receivers:
                continue
            valid = []
            for o in candidates[:10]:
                choices = []
                for r in receivers:
                    if r["max_payload"] < o["weight"]:
                        continue
                    t, e = self.leg(r, hub, o, o["weight"], 19)
                    back, fuel = min(
                        (self.leg(r, o, p, 0, 24) for p in self.hubs),
                        key=lambda pair: pair[1],
                    )
                    if e + fuel + self.reserve <= r["max_battery"]:
                        choices.append((t + 2, t + back + (e + fuel) / 9))
                if choices:
                    valid.append((o, min(choices)))
            beam = [(0, (), 0, 0, 0)]
            for o, (eta, duration) in valid:
                additions = []
                for _, ids, w, gain, work in beam:
                    w += o["weight"]
                    if w > d["max_payload"] or len(ids) >= MAX_BATCH:
                        continue
                    t, e = self.leg(d, d, hub, w, 24)
                    arrival = self.tick + t + eta + 1
                    if e + self.reserve > d["battery"] or arrival > min(
                        self.end, o["deadline_tick"]
                    ):
                        continue
                    gain += value(o) * (
                        max(0.35, 1 - o["decay_rate"] * (arrival - self.tick))
                        if o["perishable"]
                        else 1
                    )
                    work += duration
                    score = gain / (t + 2 + e / 9 + work) ** self.time_power
                    path = ids + (o["id"],)
                    additions.append((score, path, w, gain, work))
                    if gain >= self.min_rate * (t + work):
                        yield score * self.relay_gain, d["id"], path, hub
                beam = sorted(beam + additions, reverse=True)[:ROUTE_WIDTH]

    def routes(self, d, local):
        """Expand promising drop sequences. Retain one best ordering per set."""
        beam = [(0, (), 0)]
        for _ in range(min(len(local), MAX_BATCH)):
            unique = {}
            for _, ids, weight in beam:
                for o in local:
                    oid = o["id"]
                    w = weight + o["weight"]
                    if oid in ids or w > d["max_payload"] + 1e-6:
                        continue
                    path = ids + (oid,)
                    score = self.bid(d, [self.orders[k] for k in path], w)
                    key = tuple(sorted(path))
                    if score > 0 and (key not in unique or score > unique[key][0]):
                        unique[key] = (score, path, w)
            beam = sorted(unique.values(), reverse=True)[:ROUTE_WIDTH]
            for score, ids, w in beam:
                # Delay single pickups only after beam expansion: a deferred
                # order can still ride along on a more profitable route.
                if (
                    d["drone_class"] == "HEAVY"
                    and self.end - self.tick > 25
                    and len(ids) == 1
                    and self.orders[ids[0]]["priority"] != "CRITICAL"
                ):
                    o = self.orders[ids[0]]
                    if w <= 7.5 and self.tick - o["spawn_tick"] < self.lightwait:
                        continue
                if len(ids) == 1 and self.end - self.tick > 20:
                    order = self.orders[ids[0]]
                    slack = (
                        order["deadline_tick"]
                        - self.tick
                        - 1
                        - ceil(dist(d, order) / d["max_speed"])
                    )
                    if (
                        order["priority"] == "STANDARD"
                        and slack > 3
                        and self.tick - order["spawn_tick"] < self.hold
                    ):
                        continue
                    if d["max_payload"] > 4 and slack > 2:
                        substitutes = [
                            self.backup.get((order["hub_id"], cap), 999)
                            for cap in (4, 7.5)
                            if w <= cap < d["max_payload"]
                        ]
                        if substitutes and min(substitutes) < min(slack, self.protect):
                            continue
                score *= 1 + self.batch_bonus * (len(ids) - 1)
                if w <= 4 and d["drone_class"] == "RUNNER":
                    score *= self.discount
                if d["drone_class"] == "HEAVY" and w <= 7.5:
                    score *= self.light_load_factor
                yield score, d["id"], ids, None
            if not beam:
                break

    def match(self, bids, docked):
        """Weighted set packing by hub. Keep alternative assignments alive
        so a scarce heavy drone can serve a second job only it can carry."""
        # All pickups in a bid share a hub. Different hubs cannot compete
        # for the same order, so their assignment searches are independent.
        by_hub = {}
        for score, did, ids, relay in bids:
            if self.remote:
                if any(self.orders[oid]["priority"]=="CRITICAL" for oid in ids):
                    score*=self.priority_boost
                if relay and len(ids)>1:
                    score*=self.relay_boost
            hub = docked[did][1]["id"]
            by_hub.setdefault(hub, {}).setdefault(did, []).append(
                (score, ids, (1 if relay.get("charge_only") else 2,relay["id"]) if relay else (0,""))
            )
        for choices in by_hub.values():
            # Each state stores total utility, drone assignments, and used orders.
            # For equal used sets, only the highest scoring partial plan matters.
            plans = [(0, (), frozenset())]
            for did in sorted(choices, key=lambda k: (len(choices[k]), k)):
                expanded = {}
                for total, plan, used in plans:
                    for gain, ids, via in choices[did] + [(0, (), (0,""))]:
                        if not used.isdisjoint(ids):
                            continue
                        key = used.union(ids)
                        candidate = (
                            total + gain,
                            plan + ((did, ids, via),) if ids else plan,
                            key,
                        )
                        if key not in expanded or candidate[:2] > expanded[key][:2]:
                            expanded[key] = candidate
                plans = sorted(expanded.values(), reverse=True)[:MATCH_WIDTH]
            yield from plans[0][1]

    def rescue(self,available,taken,docked,actions):
        # Unserved high-priority jobs need not wait for the backlog threshold.
        # Match idle couriers to a pickup only if the deadline is still plausible.
        busy=set(self.request.values())
        for o in sorted(available,key=value,reverse=True):
            if o["id"] in taken or o["id"] in busy or PRIORITY[o["priority"]]<self.send_level:
                continue
            limit=min(o["deadline_tick"],self.end)-self.tick
            if limit<4:continue
            h=next(p for p in self.hubs if p["id"]==o["hub_id"])
            if any(p["id"]==h["id"] and d["max_payload"]>=o["weight"] for d,p in docked.values()):
                continue
            outbound=[r for r in self.drones if r["max_payload"]>=o["weight"] and
                self.dest.get(r["id"],{}).get("id")==h["id"]]
            if len(outbound)>=self.max_arriving:continue
            offers=[]
            for did,(d,at) in docked.items():
                if d["max_payload"]<o["weight"] or d["battery"] < self.donor_min*d["max_battery"]:continue
                t,e=self.leg(d,d,h,0,24)
                if t>=limit or e+self.reserve+5>d["battery"]:continue
                t2,e2=self.leg(d,h,o,o["weight"],19)
                fuel=min(self.leg(d,o,p,0,24)[1] for p in self.hubs)
                need=min(d["max_battery"],self.reserve+e2+fuel)
                charge=max(0,ceil((need+e-d["battery"])/9))
                eta=t+charge+1+t2
                if eta<=limit+self.leeway:
                    offers.append((eta,e,did))
            if offers:
                _,_,did=min(offers)
                d,_=docked.pop(did)
                self.dest[did]=h
                self.request[did]=o["id"]
                actions[did]=self.move(d,h,"priority_pickup")

    def assign(self, state, bids, docked, actions, available):
        taken = set()
        for did, ids, via in self.match(bids, docked):
            kind,via=via
            if kind==1:
                self.stops[did]=(next(h for h in self.hubs if h["id"]==via),self.stop_options[did,ids[0],via])
            elif kind==2:
                self.relay[did]=next(h for h in self.hubs if h["id"]==via)
            d, h = docked.pop(did)
            actions[did] = {
                "type": "LOAD",
                "hub_id": h["id"],
                "order_ids": list(ids),
                "debug_label": "charge_trip" if kind==1 else "relay_load"
                if via
                else "batch"
                if len(ids) > 1
                else "single",
            }
            taken.update(ids)
        # Dispatch a spare scout to a visible unclaimed recon zone.
        for zone in state["recon_zones"]:
            if self.end - self.tick < 8:
                break
            if zone in self.scan.values():
                continue
            for did in sorted(docked, key=lambda k: dist(docked[k][0], zone)):
                d, h = docked[did]
                if d["drone_class"] != "SCOUT":
                    continue
                t, fuel = self.leg(d, d, zone, 0, d["sensor_radius"] - 3)
                if (
                    2 * fuel + self.reserve < d["battery"]
                    and self.tick + t <= zone["expire_tick"]
                ):
                    self.scan[did] = zone
                    actions[did] = self.move(d, zone, "scan", d["sensor_radius"] - 3)
                    docked.pop(did)
                    break

        if self.remote and self.tick>=self.send_after:
            self.rescue(available,taken,docked,actions)
        # Send idle drones where there is more work than local capacity.
        counts = {h["id"]: 0 for h in self.hubs}
        for target in self.dest.values():
            counts[target["id"]] += 1
        for d, h in docked.values():
            counts[h["id"]] += 1
        for did, (d, h) in docked.items():
            if d["battery"] >= d["max_battery"] - 0.01:
                actions[did] = {"type": "IDLE"}
            if (
                d["battery"] < self.transfer_ready * d["max_battery"]
                or self.end - self.tick < 20
            ):
                continue
            best = 0
            for target in self.hubs:
                if self.remote and self.owner_bias>1 and counts[h["id"]]<self.owner_bias and self.traffic.get(h["id"],0)>=self.traffic.get(target["id"],0):continue
                if h == target or target["power_status"] == "OUTAGE":
                    continue
                t, fuel = self.leg(d, d, target, 0, 24)
                if fuel + self.reserve > d["battery"] or t + self.tick >= self.end:
                    continue
                demand = 0
                for o in available:
                    if (
                        o["id"] in taken
                        or o["hub_id"] != target["id"]
                        or o["weight"] > d["max_payload"]
                    ):
                        continue
                    if not self.reposition_value:
                        demand += int(o["expire_tick"] > self.tick + t)
                        continue
                    eta = t + ceil(dist(target, o) / d["max_speed"]) + 2
                    if self.tick + eta > min(self.end, o["expire_tick"]):
                        continue
                    premium = 1 if self.tick + eta <= o["deadline_tick"] else 0.32
                    demand += min(5, value(o) / 140) * premium
                congestion=self.saturation if self.remote else 1
                rank = demand / (self.rebalance + congestion*counts[target["id"]])
                if self.tick > 30 and self.end - self.tick > t + 20:
                    pressure = self.traffic.get(target["id"], 0) / max(
                        1, self.traffic.get(h["id"], 0)
                    )
                    if pressure > 2 and counts[h["id"]] > 1:
                        rank += self.demand_bias * pressure / (1 + counts[target["id"]])
                if rank > best and rank >= 1:
                    best = rank
                    self.dest[did] = target
            if best:
                counts[h["id"]] -= 1
                counts[self.dest[did]["id"]] += 1
                actions[did] = self.move(d, self.dest[did], "reposition")
        return [dict(a, drone_id=k) for k, a in actions.items()]
