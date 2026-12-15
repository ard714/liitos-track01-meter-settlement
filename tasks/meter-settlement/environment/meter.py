"""Allocate each pair of readings using constant-offset, constant-band spans."""
import json
from math import lcm
import sys
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import date, timedelta


def allocate(start, stop, energy, offsets, bands):
    changes, shifts = offsets
    boundaries, names = bands
    counts = Counter()
    t = start
    while t < stop:
        i = bisect_right(changes, t)
        day, minute = divmod(t + shifts[i - 1], 1440)
        j = bisect_right(boundaries, minute)
        boundary = boundaries[j] if j < len(names) else 1440
        end = min(stop, t + boundary - minute)
        if i < len(changes):
            end = min(end, changes[i])
        counts[day, names[j - 1]] += end - t
        t = end
    shares = {}
    fractions = {}
    for key, minutes in counts.items():
        shares[key], residue = divmod(energy * minutes, stop - start)
        if residue:
            fractions[key] = (residue, stop - start)

    return shares, fractions, energy - sum(shares.values())


def reconcile(totals, pending, controls):
    # The free node collects all uncontrolled demand. Saturating every
    # sink edge then forces equality on each named bucket.
    need = {(day, name): target for day, name, target in controls}
    for (_, day, name), n in totals.items():
        if (day, name) in need:
            need[day, name] -= n
    units = sum(row[2] for row in pending)
    need[None] = units - sum(need.values())
    if min(need.values()) < 0:
        raise ValueError("controls violate lower bounds")

    graph = defaultdict(list)

    def connect(a, b, capacity, cost):
        forward = [b, capacity, cost, len(graph[b])]
        reverse = [a, 0, -cost, len(graph[a])]
        graph[a].append(forward)
        graph[b].append(reverse)
        return forward

    for key, n in need.items():
        connect(key, "sink", n, 0)
    cells = [(i, (meter, *key), pair)
             for i, (meter, fractions, _) in enumerate(pending)
             for key, pair in sorted(fractions.items())]
    scale = lcm(*(pair[1] for _, _, pair in cells))
    for i, (_, _, n) in enumerate(pending):
        connect("source", i, n, 0)
    selected = []
    # With fixed unit count, minimum L1 error maximizes the sum of
    # selected fractions. Lower bits encode the complete tie vector.
    for pos, (i, cell, (r, d)) in enumerate(cells):
        bucket = cell[1:] if cell[1:] in need else None
        value = (r * (scale // d) << len(cells)) + (1 << (len(cells)-1-pos))
        selected.append((cell, connect(i, bucket, 1, -value)))

    for _ in range(units):
        dist = {"source": 0}
        parent = {}
        for _ in range(len(graph)-1):
            changed = False
            for u, edges in graph.items():
                if u not in dist:
                    continue
                for edge in edges:
                    v, capacity, cost, _ = edge
                    alt = dist[u] + cost
                    if capacity and (v not in dist or alt < dist[v]):
                        dist[v] = alt
                        parent[v] = u, edge
                        changed = True
            if not changed:
                break
        v = "sink"
        if v not in parent:
            raise ValueError("unreachable building total")
        while v != "source":
            u, edge = parent[v]
            edge[1] -= 1
            graph[v][edge[3]][1] += 1
            v = u
    for cell, edge in selected:
        totals[cell] += 1 - edge[1]


def close(feed):
    offsets = tuple(zip(*sorted(feed["offsets"])))
    bands = tuple(zip(*sorted(feed["bands"])))
    readings = defaultdict(lambda: defaultdict(set))
    for meter, t, rev, wh in feed["readings"]:
        readings[meter, t][rev].add(wh)
    resets = set(map(tuple, feed["resets"]))
    if not resets.issubset(readings):
        raise ValueError("unknown reset")
    totals = Counter()
    pending = []
    controls = [(date.fromisoformat(day).toordinal() - date(1970,1,1).toordinal(), name, n)
                for day, name, n in feed.get("controls", [])]
    last = {}
    for key, revisions in sorted(readings.items()):
        meter, t = key
        values = revisions[max(revisions)]
        if len(values) != 1:
            raise ValueError("conflicting reading")
        wh, = values
        if meter in last and key not in resets:
            start, old = last[meter]
            if wh < old:
                raise ValueError("unmarked decrease")
            shares, fractions, units = allocate(start, t, wh - old, offsets, bands)
            if controls and units:
                pending.append((meter, fractions, units))
            elif units:
                for bucket in sorted(fractions, key=lambda k: (-fractions[k][0], k))[:units]:
                    shares[bucket] += 1
            for bucket, share in shares.items():
                totals[(meter, *bucket)] += share
        last[meter] = t, wh
    if controls:
        reconcile(totals, pending, controls)
    return [[m, str(date(1970, 1, 1) + timedelta(days=d)), b, n]
            for (m, d, b), n in sorted(totals.items()) if n]


