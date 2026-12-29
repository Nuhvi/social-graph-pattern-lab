#!/usr/bin/env python3
"""Reference generator for synthetic directed social follow/trust graphs.

Implements the "pattern" from docs/social-graph-pattern.md: a population
mixture (isolates, lurkers/sinks, organic accounts, optional utility hubs,
optional sybil layer) wired by a link mechanism (preferential attachment with
fitness, homophily/communities, triadic closure, reciprocity). Parameters map
1:1 onto the invariants profiled by scripts/profile_graph.py, so you can
generate a graph, profile it, and tune the knobs until the profile matches the
target network.

Example
-------
    python3 scripts/generate_graph.py --nodes 3000 --seed 42 \\
        --out /tmp/synth.csv --nodes-out /tmp/synth-nodes.txt
    python3 scripts/profile_graph.py /tmp/synth.csv --nodes /tmp/synth-nodes.txt

Then compare with, e.g.:

    python3 scripts/profile_graph.py data/no-moderation-bot/follows.csv \\
        --nodes data/no-moderation-bot/users.csv --node-col id

Standard library only. Deterministic for a fixed --seed.
"""

from __future__ import annotations

import argparse
import csv
import math
import random
from collections import defaultdict
from pathlib import Path

BASE_DEFAULTS = {
    "nodes": 3000,
    "seed": 42,
    "out": None,
    "nodes_out": None,
    "truth_out": None,
    "isolate_frac": 0.10,
    "p_out_zero": 0.05,
    "p_out_one": 0.07,
    "out_median": 60.0,
    "out_sigma": 0.9,
    "out_mode_degree": 0,
    "out_mode_frac": 0.0,
    "in_alpha": 2.5,
    "fitness_cap": 0.0,
    "pa_prior": 1.0,
    "pa_exponent": 1.0,
    "p_unfollowed": 0.0,
    "template_frac": 0.0,
    "template_size": 0,
    "template_pool_k": 20,
    "template_jitter_frac": 0.0,
    "symmetric_frac": 0.0,
    "local_closure_frac": 0.0,
    "local_closure_max_degree": 6,
    "communities": 12,
    "community_alpha": 1.5,
    "homophily": 0.70,
    "closure": 0.30,
    "reciprocity": 0.25,
    "mutualize_frac": 0.0,
    "utility_hubs": 0,
    "utility_leaf_frac": 0.0,
    "utility_hub_boost": 1.0,
    "utility_hub_out_degree": 0,
    "sybil_frac": 1.5,
    "sybil_strategy": "clique",
    "sybil_targets": 2,
    "sybil_cell_size": 25,
    "sybil_inflow_frac": 0.20,
    "age_attachment": 0.0,
    "edge_burst_frac": 0.0,
    "burst_days": 5,
    "negative_oneway_frac": 0.0,
    "negative_mutual_pair_frac": 0.0,
    "negative_mutual_mixed_frac": 0.0,
    "timestamps": False,
    "span_days": 730.0,
    "edge_delay_days": 30.0,
    "start_epoch": 1704067200,
}

# Presets fitted against the measured reference profiles (see
# docs/social-graph-pattern.md). Each preset sets the source graph's scale too;
# override --nodes / --seed / any knob on the command line.
PRESETS = {
    # Cross-dataset median pattern (Epinions/FediData/Bluesky/Slashdot
    # medians) with realistic sybil layer on by default.
    "typical-social": {
        "nodes": 2000,
        "isolate_frac": 0.02,
        "p_out_zero": 0.148,
        "p_out_one": 0.224,
        "out_median": 13.0,
        "out_sigma": 1.2,
        "in_alpha": 3.5,
        "fitness_cap": 8.0,
        "communities": 30,
        "community_alpha": 0.6,
        "homophily": 0.80,
        "closure": 0.0,
        "reciprocity": 0.55,
        "mutualize_frac": 0.18,
        "p_unfollowed": 0.13,
    },
    # Directed "who trusts whom" graph (SNAP soc-Epinions1).
    "epinions-trust": {
        "nodes": 75879,
        "isolate_frac": 0.0,
        "p_out_zero": 0.205,
        "p_out_one": 0.385,
        "out_median": 7.8,
        "out_sigma": 1.1,
        "in_alpha": 4.0,
        "fitness_cap": 5.0,
        "communities": 30,
        "community_alpha": 0.5,
        "homophily": 0.48,
        "closure": 0.02,
        "reciprocity": 0.90,
        "mutualize_frac": 0.42,
        "p_unfollowed": 0.27,
        "utility_hubs": 0,
        "utility_leaf_frac": 0.0,
        "sybil_frac": 0.0,
    },
    # Symmetric "friend" graph (SNAP soc-Slashdot0902).
    "slashdot-symmetric": {
        "nodes": 82168,
        "isolate_frac": 0.0,
        "p_out_zero": 0.125,
        "p_out_one": 0.301,
        "out_median": 6.95,
        "out_sigma": 1.0,
        "in_alpha": 6.0,
        "fitness_cap": 4.0,
        "communities": 24,
        "community_alpha": 0.8,
        "homophily": 0.45,
        "closure": 0.05,
        "reciprocity": 0.20,
        "mutualize_frac": 0.0,
        "symmetric_frac": 0.95,
        "utility_hubs": 0,
        "utility_leaf_frac": 0.0,
        "sybil_frac": 0.0,
    },
    # Federated Mastodon follow graph (FediData CIKM 2025).
    "fedi-mastodon": {
        "nodes": 64345,
        "isolate_frac": 0.085,
        "p_out_zero": 0.338,
        "p_out_one": 0.048,
        "out_median": 23.0,
        "out_sigma": 1.1,
        "in_alpha": 4.5,
        "fitness_cap": 8.0,
        "communities": 60,
        "community_alpha": 0.6,
        "homophily": 0.92,
        "closure": 0.02,
        "reciprocity": 0.28,
        "mutualize_frac": 0.0,
        "p_unfollowed": 0.06,
        "sybil_frac": 0.0,
    },
    # Modern Bluesky follow graph (full degree stats + induced sample for
    # closure/community/SCP estimates; see docs).
    "bluesky-modern": {
        "nodes": 4099699,
        "isolate_frac": 0.0,
        "p_out_zero": 0.035,
        "p_out_one": 0.141,
        "out_median": 17.5,
        "out_sigma": 1.35,
        "in_alpha": 4.0,
        "fitness_cap": 8.0,
        "communities": 40,
        "community_alpha": 0.6,
        "homophily": 0.75,
        "closure": 0.05,
        "reciprocity": 0.40,
        "mutualize_frac": 0.05,
        "p_unfollowed": 0.21,
        "sybil_frac": 0.0,
    },
    # Generic moderately dense modern follow graph (generator defaults).
    "modern-follow": {"sybil_frac": 0.0},
}


class Fenwick:
    def __init__(self, n):
        self.n = n
        self.tree = [0.0] * (n + 1)

    def add(self, i, delta):
        i += 1
        n = self.n
        tree = self.tree
        while i <= n:
            tree[i] += delta
            i += i & -i

    def prefix(self, end):
        """sum over [0, end)"""
        s = 0.0
        tree = self.tree
        i = end
        while i > 0:
            s += tree[i]
            i -= i & -i
        return s

    def total(self):
        return self.prefix(self.n)

    def sample(self, rng, r=None):
        """return index whose cumulative interval contains r in [0, total)"""
        total = self.total()
        if total <= 0:
            return None
        if r is None:
            r = rng.random() * total
        idx = 0
        bit = 1 << (self.n.bit_length() - 1)
        tree = self.tree
        n = self.n
        while bit:
            nxt = idx + bit
            if nxt <= n and tree[nxt] <= r:
                idx = nxt
                r -= tree[nxt]
            bit >>= 1
        if idx >= n:
            return None
        return idx


def draw_out_degree(rng, p_out_zero, p_out_one, median, sigma, cap):
    r = rng.random()
    if r < p_out_zero:
        return 0
    if r < p_out_zero + p_out_one:
        return 1
    mu = math.log(max(median, 2.0))
    d = int(round(math.exp(rng.gauss(mu, sigma))))
    # lognormal is < 2 sometimes; clamp to 2 for the non-special tail
    d = max(2, min(d, cap))
    return d


def community_sizes(rng, k, alpha):
    """Dirichlet(alpha) community sizes summing to 1 (smaller alpha = skewed)."""
    if k <= 1:
        return [1.0]
    raw = [rng.gammavariate(max(alpha, 0.05), 1.0) for _ in range(k)]
    s = sum(raw)
    return [x / s for x in raw]


def validate_params(p):
    """Raise ValueError on invalid generator parameter combinations."""
    if int(p.get("nodes", 0)) < 2:
        raise ValueError("nodes must be >= 2")
    iz = float(p["isolate_frac"])
    if not (0.0 <= iz <= 1.0):
        raise ValueError("isolate_frac must be in [0, 1]")
    p0 = float(p["p_out_zero"]); p1 = float(p["p_out_one"])
    if p0 < 0 or p1 < 0 or p0 + p1 >= 1.0:
        raise ValueError("p_out_zero and p_out_one must be >= 0 and sum < 1")
    if float(p["out_median"]) < 1.0:
        raise ValueError("out_median must be >= 1")
    if float(p["out_sigma"]) < 0:
        raise ValueError("out_sigma must be >= 0")
    if float(p["in_alpha"]) <= 1.0:
        raise ValueError("in_alpha must be > 1")
    if float(p["fitness_cap"]) < 0:
        raise ValueError("fitness_cap must be >= 0")
    if int(p["out_mode_degree"]) < 0:
        raise ValueError("out_mode_degree must be >= 0")
    if not (0.0 <= float(p["out_mode_frac"]) <= 1.0):
        raise ValueError("out_mode_frac must be in [0, 1]")
    if float(p["pa_prior"]) < 0:
        raise ValueError("pa_prior must be >= 0")
    if float(p["pa_exponent"]) <= 0:
        raise ValueError("pa_exponent must be > 0")
    if not (0.0 <= float(p["p_unfollowed"]) <= 1.0):
        raise ValueError("p_unfollowed must be in [0, 1]")
    if not (0.0 <= float(p["template_frac"]) <= 1.0):
        raise ValueError("template_frac must be in [0, 1]")
    if int(p["template_size"]) < 0 or int(p["template_pool_k"]) < 1:
        raise ValueError("template_size >= 0 and template_pool_k >= 1 required")
    if not (0.0 <= float(p["template_jitter_frac"]) <= 1.0):
        raise ValueError("template_jitter_frac must be in [0, 1]")
    if not (0.0 <= float(p["symmetric_frac"]) <= 1.0):
        raise ValueError("symmetric_frac must be in [0, 1]")
    if not (0.0 <= float(p["local_closure_frac"]) <= 1.0):
        raise ValueError("local_closure_frac must be in [0, 1]")
    if int(p["local_closure_max_degree"]) < 2:
        raise ValueError("local_closure_max_degree must be >= 2")
    if not (0.0 <= float(p["age_attachment"]) <= 5.0):
        raise ValueError("age_attachment must be in [0, 5]")
    if not (0.0 <= float(p["edge_burst_frac"]) <= 1.0) or int(p["burst_days"]) < 1:
        raise ValueError("edge_burst_frac in [0,1] and burst_days >= 1 required")
    for k in ("negative_oneway_frac", "negative_mutual_pair_frac",
              "negative_mutual_mixed_frac"):
        if not (0.0 <= float(p[k]) <= 1.0):
            raise ValueError(f"{k} must be in [0, 1]")
    if float(p["negative_mutual_pair_frac"]) + float(p["negative_mutual_mixed_frac"]) > 1.0:
        raise ValueError("negative mutual pair + mixed fractions must sum <= 1")
    if int(p["communities"]) < 0:
        raise ValueError("communities must be >= 0")
    if float(p["community_alpha"]) <= 0:
        raise ValueError("community_alpha must be > 0")
    if not (0.0 <= float(p["homophily"]) <= 1.0):
        raise ValueError("homophily must be in [0, 1]")
    cl = float(p["closure"]); rc = float(p["reciprocity"])
    if cl < 0 or rc < 0 or cl + rc > 1.0:
        raise ValueError("closure/reciprocity must be >= 0 and sum <= 1")
    mf = float(p["mutualize_frac"])
    if not (0.0 <= mf <= 1.0):
        raise ValueError("mutualize_frac must be in [0, 1]")
    if int(p["utility_hubs"]) < 0 or int(p["utility_hub_out_degree"]) < 0:
        raise ValueError("utility_hubs / utility_hub_out_degree must be >= 0")
    if not (0.0 <= float(p["utility_leaf_frac"]) <= 1.0):
        raise ValueError("utility_leaf_frac must be in [0, 1]")
    if float(p["utility_hub_boost"]) < 0:
        raise ValueError("utility_hub_boost must be >= 0")
    if not (0.0 <= float(p["sybil_frac"]) <= 5.0):
        raise ValueError("sybil_frac must be in [0, 5]")
    if not (0.0 <= float(p["sybil_inflow_frac"]) <= 1.0):
        raise ValueError("sybil_inflow_frac must be in [0, 1]")
    if p.get("sybil_strategy") not in ("mixed", "clique", "star"):
        raise ValueError("sybil_strategy must be mixed/clique/star")
    if int(p["sybil_targets"]) < 1 or int(p["sybil_cell_size"]) < 0:
        raise ValueError("sybil_targets must be >= 1 and sybil_cell_size >= 0")


def generate(args):
    validate_params(vars(args))
    rng = random.Random(args.seed)
    n = args.nodes
    ids = [f"u{i:06d}" for i in range(n)]
    is_isolate = [False] * n
    n_iso = int(round(args.isolate_frac * n))
    if n_iso > 0:
        for i in rng.sample(range(n), min(n_iso, n)):
            is_isolate[i] = True
    active = [i for i in range(n) if not is_isolate[i]]

    # --- utility hubs + default-follow leaves ---
    hubs = []
    hub_only = {}  # node -> hub
    if args.utility_hubs > 0 and active:
        h = min(args.utility_hubs, len(active))
        hubs = active[:h]
        hub_set = set(hubs)
        remaining = [u for u in active if u not in hub_set]
        n_leaf = int(round(args.utility_leaf_frac * len(active)))
        n_leaf = min(n_leaf, len(remaining))
        for u in rng.sample(remaining, n_leaf):
            hub_only[u] = rng.choice(hubs)

    # --- communities ---
    k = max(0, args.communities)
    comm = [-1] * n
    comm_members = []
    if k > 0 and active:
        sizes = community_sizes(rng, k, args.community_alpha)
        counts = [int(round(s * len(active))) for s in sizes]
        # fix rounding so counts sum to len(active)
        diff = len(active) - sum(counts)
        idx = 0
        while diff != 0:
            if diff > 0:
                counts[idx % k] += 1
                diff -= 1
            elif counts[idx % k] > 1:
                counts[idx % k] -= 1
                diff += 1
            idx += 1
        pool = list(active)
        rng.shuffle(pool)
        pos = 0
        for c, cnt in enumerate(counts):
            for u in pool[pos:pos + cnt]:
                comm[u] = c
            comm_members.append(pool[pos:pos + cnt])
            pos += cnt
        k = len(comm_members)
    else:
        k = 0
        comm_members = [[]]

    # --- popularity fitness ---
    fitness = [0.0] * n
    hub_set = set(hubs)
    for u in active:
        if args.in_alpha > 1.0:
            q = (1.0 - rng.random()) ** (-1.0 / (args.in_alpha - 1.0))
            fitness[u] = min(q, args.fitness_cap) if args.fitness_cap > 0 else min(q, 1e9)
        else:
            fitness[u] = 1.0
    # utility hubs are visible; their default-follow leaves are passive
    for u in hub_only:
        fitness[u] = 0.0
    for u in hubs:
        fitness[u] *= args.utility_hub_boost

    # --- template hub-overlap account set ---
    template_set = set()
    if args.template_frac > 0 and active:
        t_eligible = [u for u in active if u not in hub_set and u not in hub_only]
        n_t = min(len(t_eligible), int(round(args.template_frac * len(active))))
        if n_t > 0:
            template_set = set(rng.sample(t_eligible, n_t))

    indeg = [0] * n
    outdeg_target = {}
    cap_degree = max(1, len(active) - 1)
    for u in active:
        if u in hubs:
            outdeg_target[u] = max(0, int(args.utility_hub_out_degree))
        elif u in hub_only:
            outdeg_target[u] = 1
        elif u in template_set and int(args.template_size) > 0:
            outdeg_target[u] = min(cap_degree, max(1, int(args.template_size)))
        else:
            if (int(args.out_mode_degree) > 0 and
                    rng.random() < float(args.out_mode_frac)):
                d = int(args.out_mode_degree)
            else:
                d = draw_out_degree(
                    rng, args.p_out_zero, args.p_out_one,
                    args.out_median, args.out_sigma, cap_degree,
                )
            outdeg_target[u] = d

    # --- unfollowed / source population ---
    unfollowable = set()
    if args.p_unfollowed > 0 and active:
        u_eligible = [u for u in active
                      if u not in hubs and u not in hub_only
                      and u not in template_set
                      and outdeg_target.get(u, 0) > 0]
        n_u = min(len(u_eligible), int(round(args.p_unfollowed * len(active))))
        if n_u > 0:
            # prefer low-activity accounts as unfollowed sources (like real
            # periphery accounts nobody follows) to limit one-way edge damage
            rng.shuffle(u_eligible)
            u_eligible.sort(key=lambda u: outdeg_target.get(u, 0))
            unfollowable = set(u_eligible[:n_u])
            for u in unfollowable:
                fitness[u] = 0.0
    positive_active = [u for u in active if fitness[u] > 0]

    # --- template hub pool (top fitness accounts, excluding passive/unfollowed) ---
    template_pool = []
    if template_set:
        pool_candidates = [u for u in active
                           if u not in hub_set and u not in hub_only
                           and u not in unfollowable
                           and outdeg_target.get(u, 0) > 0]
        template_pool = sorted(pool_candidates, key=lambda u: (-fitness[u], u))
        template_pool = template_pool[: max(1, int(args.template_pool_k))]

    prior = float(args.pa_prior)
    pexp = float(args.pa_exponent)
    age_attachment = float(args.age_attachment)
    age_factor = [1.0] * n
    if age_attachment > 0 and n > 1:
        for u in range(n):
            age_factor[u] = ((n - u) / n) ** age_attachment
    base_weight = [0.0] * n
    for u in active:
        base_weight[u] = (fitness[u] * age_factor[u] * (prior ** pexp)) if prior > 0 else 0.0

    def weight(u):
        val = prior + indeg[u]
        return fitness[u] * age_factor[u] * (val ** pexp) if val > 0 else 0.0

    # Fenwick structures for weighted sampling (global + per community)
    global_fw = Fenwick(n)
    comm_fw = [Fenwick(n) for _ in range(k)] if k else []
    for u in active:
        w = base_weight[u]
        if w <= 0:
            continue
        global_fw.add(u, w)
        if k:
            comm_fw[comm[u]].add(u, w)

    def update_weight(u, delta):
        if delta <= 0:
            return
        new_i = indeg[u]
        old_i = new_i - delta
        val_new = prior + new_i
        val_old = prior + old_i
        nw = fitness[u] * age_factor[u] * (val_new ** pexp) if val_new > 0 else 0.0
        ow = fitness[u] * age_factor[u] * (val_old ** pexp) if val_old > 0 else 0.0
        w = nw - ow
        if w != 0:
            global_fw.add(u, w)
            if k:
                comm_fw[comm[u]].add(u, w)

    following = [set() for _ in range(n)]
    followers = [[] for _ in range(n)]
    edges = []

    def add_edge(u, v):
        if u == v or v in following[u]:
            return False
        following[u].add(v)
        followers[v].append(u)
        edges.append((u, v))
        indeg[v] += 1
        update_weight(v, 1.0)
        return True

    def place(i, v):
        """Add i->v and optionally mirror it (symmetric pair)."""
        if not add_edge(i, v):
            return False
        tv = outdeg_target.get(v, 0)
        if (args.symmetric_frac > 0 and i not in unfollowable
                and v not in unfollowable and v not in hub_only
                and v not in template_set
                and tv > 0
                and (len(following[v]) < tv or tv >= 2)
                and rng.random() < float(args.symmetric_frac)
                and i not in following[v]):
            add_edge(v, i)
        return True

    cap_retries = 40
    for i in active:
        if i in hubs and outdeg_target[i] <= 0:
            continue
        if i in hub_only:
            add_edge(i, hub_only[i])
            continue
        already = len(following[i])
        d = max(0, outdeg_target[i] - already)
        if d <= 0:
            continue
        for _ in range(d):
            if len(following[i]) >= max(0, len(active) - 1):
                break
            placed = False

            # 0) template hub-overlap: follow template pool members
            if i in template_set and template_pool:
                if rng.random() >= float(args.template_jitter_frac):
                    cands_t = [p for p in template_pool
                               if p != i and p not in following[i]]
                    if cands_t:
                        placed = place(i, rng.choice(cands_t))

            # 1) reciprocity: follow back an existing follower
            if (not placed and args.reciprocity > 0 and followers[i]
                    and rng.random() < args.reciprocity):
                cands = [f for f in followers[i]
                         if f not in following[i] and f not in unfollowable]
                if cands:
                    placed = place(i, rng.choice(cands))

            # 2) triadic closure: follow a followee of a followee
            if (not placed and args.closure > 0 and following[i]
                    and rng.random() < args.closure):
                for _try in range(3):
                    j = next(iter(following[i])) if len(following[i]) == 1 else rng.choice(tuple(following[i]))
                    if followers_of_j := [x for x in following[j]
                                          if x != i and x not in following[i]
                                          and x not in unfollowable]:
                        placed = place(i, rng.choice(followers_of_j))
                        if placed:
                            break

            # 3) preferential attachment with fitness + homophily
            if not placed:
                for _try in range(cap_retries):
                    use_local = (
                        k > 0
                        and rng.random() < args.homophily
                        and comm_fw[comm[i]].total() > weight(i)
                    )
                    if use_local:
                        fw = comm_fw[comm[i]]
                    else:
                        fw = global_fw
                    v = fw.sample(rng)
                    if v is None or is_isolate[v] or v == i or v in following[i] or v in unfollowable:
                        continue
                    placed = place(i, v)
                    if placed:
                        break
            if not placed:
                # last resort: uniform over positive-weight accounts only
                # (never leak trust to zero-fitness utility leaves or sources)
                pool = positive_active if positive_active else active
                for _try in range(cap_retries):
                    v = rng.choice(pool)
                    if v != i and not is_isolate[v] and v not in following[i]:
                        place(i, v)
                        break

    # --- frame completion: edge-list datasets only contain accounts with at
    # least one incident edge, so non-isolated accounts must not end up alone ---
    for u in active:
        if indeg[u] == 0 and not following[u]:
            # prefer donors whose out-degree is >=2 so out=0/1 mass is preserved
            donors = [w for w in positive_active
                      if w != u and len(following[w]) >= 2]
            if not donors:
                donors = [w for w in positive_active
                          if w != u and len(following[w]) > 0]
            if donors:
                add_edge(rng.choice(donors), u)

    # --- reciprocity completion without changing out-degrees ---
    # For selected one-way edges u->v, replace one of v's existing outgoing
    # edges v->w with v->u. Every account keeps the same out-degree; u<->v
    # becomes mutual and v's trust is redirected from w to u.
    if args.mutualize_frac > 0 and edges:
        edge_pos = {(u, v): i for i, (u, v) in enumerate(edges)}
        one_way = [(u, v) for (u, v) in list(edges) if u not in following[v]]
        rng.shuffle(one_way)
        for u, v in one_way:
            if rng.random() >= args.mutualize_frac:
                continue
            if is_isolate[u] or is_isolate[v] or u in unfollowable:
                continue
            if v not in following[u] or u in following[v]:
                continue
            # candidates for redirecting v's outgoing edge: prefer non-mutual
            # do not isolate a sink whose only incident edge is v->w
            cands = [w for w in following[v]
                     if v not in following[w]
                     and not (not following[w] and indeg[w] <= 1)]
            if not cands:
                continue
            w = rng.choice(cands)
            idx = edge_pos.pop((v, w), None)
            if idx is None:
                continue
            following[v].remove(w)
            if v in followers[w]:
                followers[w].remove(v)
            indeg[w] -= 1
            following[v].add(u)
            followers[u].append(v)
            indeg[u] += 1
            edges[idx] = (v, u)
            edge_pos[(v, u)] = idx

    # --- local low-degree triangle closure (degree/edge-count preserving) ---
    # For selected low-degree accounts i, pick two followees a,b of i with no
    # undirected edge between them and redirect one of a's non-mutual outgoing
    # edges a->w to a->b. This closes triangle i-a-b for i's local clustering
    # while preserving every out-degree, total edges and mutual edge count.
    if args.local_closure_frac > 0 and edges:
        maxd = max(2, int(args.local_closure_max_degree))
        candidates = [u for u in active
                      if 2 <= len(following[u]) <= maxd
                      and len(followers[u]) <= maxd * 2
                      and u not in unfollowable and u not in hub_only]
        rng.shuffle(candidates)
        n_close = min(len(candidates),
                      int(round(float(args.local_closure_frac) * len(candidates))))
        edge_pos = {(u, v): i for i, (u, v) in enumerate(edges)}
        for i in candidates[:n_close]:
            targets = list(following[i])
            if len(targets) < 2:
                continue
            done = False
            for _try in range(6):
                a, b = rng.sample(targets, 2)
                if b in following[a] or a in following[b]:
                    continue
                for a0, b0 in ((a, b), (b, a)):
                    cand_w = [
                        w for w in following[a0]
                        if a0 not in following[w]
                        and not (not following[w] and indeg[w] <= 1)
                    ]
                    if not cand_w:
                        continue
                    w = rng.choice(cand_w)
                    idx = edge_pos.pop((a0, w), None)
                    if idx is None:
                        continue
                    following[a0].remove(w)
                    if a0 in followers[w]:
                        followers[w].remove(a0)
                    indeg[w] -= 1
                    following[a0].add(b0)
                    followers[b0].append(a0)
                    indeg[b0] += 1
                    edges[idx] = (a0, b0)
                    edge_pos[(a0, b0)] = idx
                    done = True
                    break
                if done:
                    break

    # --- sybil layer (extra accounts appended) ---
    sybil_ids = []
    if args.sybil_frac > 0 and active:
        s_count = max(1, int(round(args.sybil_frac * n)))
        start = len(ids)
        for j in range(s_count):
            ids.append(f"s{j:06d}")
            sybil_ids.append(start + j)
            following.append(set())
            followers.append([])
            indeg.append(0)
            comm.append(-1)
        # targets = most-followed organic accounts
        ranked = sorted((u for u in active if u not in hubs), key=lambda u: -indeg[u])
        targets = ranked[: max(1, args.sybil_targets)]
        if hubs and args.sybil_targets > len(targets):
            targets = hubs[:1] + targets
        cell = max(2, min(s_count, args.sybil_cell_size or s_count))

        def add_sybil_edge(u, v):
            if u != v and v not in following[u]:
                following[u].add(v)
                followers[v].append(u)
                edges.append((u, v))
                indeg[v] += 1

        for idx, u in enumerate(sybil_ids):
            mode = args.sybil_strategy
            if mode == "mixed":
                mode = "clique" if idx % 2 == 0 else "star"
            if mode == "clique":
                cell_id = idx // cell
                peers = sybil_ids[cell_id * cell:(cell_id + 1) * cell]
                for v in peers:
                    add_sybil_edge(u, v)
                if rng.random() < 0.3:
                    add_sybil_edge(u, rng.choice(targets))
            else:  # star
                add_sybil_edge(u, rng.choice(targets))
        # Sybil inflow: a fraction of organic accounts redirect one existing
        # outgoing follow to a sybil (fake-follower capture without changing
        # their out-degree). This is the channel by which sybils get trust.
        if args.sybil_inflow_frac > 0:
            edge_pos = {(u, v): i for i, (u, v) in enumerate(edges)}
            victims_pool = [u for u in active
                            if u not in hubs and u not in hub_only and following[u]]
            n_victims = min(len(victims_pool),
                            int(round(args.sybil_inflow_frac * len(active))))
            for vi in rng.sample(range(len(victims_pool)), n_victims):
                victim = victims_pool[vi]
                if not following[victim]:
                    continue
                syb = rng.choice(sybil_ids)
                if syb in following[victim]:
                    continue
                cand_w = [w for w in following[victim]
                          if following[w] or indeg[w] > 1]
                if not cand_w:
                    continue
                w = rng.choice(cand_w)
                idx = edge_pos.pop((victim, w), None)
                if idx is None:
                    continue
                following[victim].remove(w)
                if victim in followers[w]:
                    followers[w].remove(victim)
                indeg[w] -= 1
                following[victim].add(syb)
                followers[syb].append(victim)
                indeg[syb] += 1
                edges[idx] = (victim, syb)
                edge_pos[(victim, syb)] = idx

    # --- optional signed edges ---
    use_sign = (args.negative_oneway_frac > 0 or
                args.negative_mutual_pair_frac > 0 or
                args.negative_mutual_mixed_frac > 0)
    edge_signs = None
    if use_sign:
        edge_signs = [1] * len(edges)
        edge_lookup = {e: idx for idx, e in enumerate(edges)}
        processed = set()
        for idx, (u, v) in enumerate(edges):
            if idx in processed:
                continue
            rev = edge_lookup.get((v, u))
            if rev is not None and rev != idx and rev not in processed:
                processed.add(idx); processed.add(rev)
                r = rng.random()
                if r < float(args.negative_mutual_pair_frac):
                    edge_signs[idx] = -1; edge_signs[rev] = -1
                elif r < float(args.negative_mutual_pair_frac) + float(args.negative_mutual_mixed_frac):
                    if rng.random() < 0.5:
                        edge_signs[idx] = -1
                    else:
                        edge_signs[rev] = -1
            else:
                processed.add(idx)
                if rng.random() < float(args.negative_oneway_frac):
                    edge_signs[idx] = -1

    # --- timestamps ---
    all_nodes = len(ids)
    records = []
    if args.timestamps:
        span = max(1.0, args.span_days) * 86400.0
        join = [0.0] * all_nodes
        for u in range(all_nodes):
            if u in sybil_ids:
                join[u] = span * (0.85 + 0.15 * rng.random())
            else:
                join[u] = span * (u / max(1, n - 1)) * 0.85
        burst_times = []
        if float(args.edge_burst_frac) > 0:
            n_burst = max(1, int(args.burst_days))
            burst_times = [rng.uniform(0.55 * span, 0.95 * span) for _ in range(n_burst)]
        for idx, (u, v) in enumerate(edges):
            t0 = max(join[u], join[v])
            delay = rng.expovariate(1.0 / max(1.0, args.edge_delay_days * 86400.0))
            t = min(span, t0 + delay)
            if burst_times and rng.random() < float(args.edge_burst_frac):
                b = rng.choice(burst_times)
                t = min(span, max(t0, b + rng.uniform(0.0, 3600.0)))
            sg = edge_signs[idx] if edge_signs is not None else None
            records.append((ids[u], ids[v], int(args.start_epoch + t), sg))
    else:
        records = []
        for idx, (u, v) in enumerate(edges):
            sg = edge_signs[idx] if edge_signs is not None else None
            records.append((ids[u], ids[v], None, sg))

    rng.shuffle(records)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    header = ["source", "target"]
    if args.timestamps:
        header.append("timestamp")
    if use_sign:
        header.append("sign")
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for u, v, t, sg in records:
            row = [u, v]
            if args.timestamps:
                row.append(t)
            if use_sign:
                row.append(sg)
            w.writerow(row)

    if args.nodes_out:
        p = Path(args.nodes_out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(ids) + "\n", encoding="utf-8")

    if getattr(args, "truth_out", None):
        p = Path(args.truth_out)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["id", "community", "role"])
            isolate_set = {i for i in range(n) if is_isolate[i]}
            hub_set = set(hubs)
            syb_set = set(sybil_ids)
            for u, ident in enumerate(ids):
                if u in syb_set:
                    role = "sybil"
                elif u in isolate_set:
                    role = "isolate"
                elif u in hub_set:
                    role = "utility_hub"
                elif u in hub_only:
                    role = "utility_leaf"
                elif u < n and outdeg_target.get(u, 0) == 0:
                    role = "sink"
                else:
                    role = "organic"
                w.writerow([ident, comm[u] if u < len(comm) else -1, role])

    return len(ids), len(records)


def main():
    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        argument_default=argparse.SUPPRESS,
    )
    ap.add_argument("--preset", choices=["none", *PRESETS.keys()], default="none",
                    help="start from a calibrated preset (explicit flags override it)")
    ap.add_argument("--nodes", type=int, help="number of base accounts")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--out", required=True, help="output edge CSV")
    ap.add_argument("--nodes-out", help="write all node ids (incl. isolates) here")
    ap.add_argument("--truth-out", help="write node id, true community and role (optional)")

    # population mixture
    ap.add_argument("--isolate-frac", type=float,
                    help="fraction of accounts with no edges at all")
    ap.add_argument("--p-out-zero", type=float,
                    help="of non-isolates, fraction that follow nobody (lurkers)")
    ap.add_argument("--p-out-one", type=float,
                    help="of non-isolates, fraction that follow exactly one account")

    # out-degree body (lognormal)
    ap.add_argument("--out-median", type=float)
    ap.add_argument("--out-sigma", type=float)
    ap.add_argument("--out-mode-degree", type=int,
                    help="optional out-degree point mass (0 = off)")
    ap.add_argument("--out-mode-frac", type=float,
                    help="fraction of eligible accounts taking the point mass")

    # in-degree / attachment
    ap.add_argument("--in-alpha", type=float,
                    help="fitness Pareto exponent (>1; ~2-3 gives heavy in-degree)")
    ap.add_argument("--pa-prior", type=float,
                    help="preferential-attachment prior (default 1)")
    ap.add_argument("--pa-exponent", type=float,
                    help="preferential-attachment exponent (>0; default 1 = linear)")
    ap.add_argument("--p-unfollowed", type=float,
                    help="fraction of active accounts that are unfollowable sources (in=0)")
    ap.add_argument("--template-frac", type=float,
                    help="fraction of active accounts wired from a template hub pool")
    ap.add_argument("--template-size", type=int,
                    help="fixed out-degree for template accounts (0 = drawn)")
    ap.add_argument("--template-pool-k", type=int,
                    help="template hub-pool size (top fitness accounts)")
    ap.add_argument("--template-jitter-frac", type=float,
                    help="fraction of template slots sent to normal mechanisms")
    ap.add_argument("--symmetric-frac", type=float,
                    help="probability an accepted edge is mirrored (symmetric pair)")
    ap.add_argument("--local-closure-frac", type=float,
                    help="fraction of low-degree accounts given one degree-preserving triangle closure")
    ap.add_argument("--local-closure-max-degree", type=int,
                    help="max outgoing degree for local-closure candidates (default 6)")
    ap.add_argument("--fitness-cap", type=float,
                    help="optional upper cap on node fitness (0 = none)")

    # communities / homophily
    ap.add_argument("--communities", type=int)
    ap.add_argument("--community-alpha", type=float,
                    help="Dirichlet concentration for community sizes (smaller = more skewed)")
    ap.add_argument("--homophily", type=float,
                    help="probability an attachment targets the same community")

    # link mechanisms
    ap.add_argument("--closure", type=float,
                    help="prob a slot uses triadic closure (2-hop follow)")
    ap.add_argument("--reciprocity", type=float,
                    help="prob a slot follows back an existing follower")
    ap.add_argument("--mutualize-frac", type=float,
                    help="fraction of remaining one-way edges that get their reverse edge added")

    # utility / default hub layer (e.g. an official or onboarding account)
    ap.add_argument("--utility-hubs", type=int)
    ap.add_argument("--utility-leaf-frac", type=float,
                    help="fraction of non-isolated accounts that ONLY follow a utility hub")
    ap.add_argument("--utility-hub-boost", type=float,
                    help="fitness multiplier for utility hubs (organic follows of the hub)")
    ap.add_argument("--utility-hub-out-degree", type=int,
                    help="out-degree of utility hubs (default 0 = passive official/default account)")

    # sybil / bot layer
    ap.add_argument("--sybil-frac", type=float,
                    help="extra accounts added as a multiple of --nodes")
    ap.add_argument("--sybil-strategy", choices=["clique", "star", "mixed"])
    ap.add_argument("--sybil-targets", type=int)
    ap.add_argument("--sybil-cell-size", type=int,
                    help="size of sybil cliques (0 = all sybils in one clique)")
    ap.add_argument("--sybil-inflow-frac", type=float,
                    help="fraction of organic accounts that follow a sybil (fake followers)")

    # timestamps
    ap.add_argument("--timestamps", action="store_true")
    ap.add_argument("--span-days", type=float)
    ap.add_argument("--edge-delay-days", type=float)
    ap.add_argument("--start-epoch", type=int)
    ap.add_argument("--age-attachment", type=float,
                    help="age factor exponent: older account IDs get weight ((n-u)/n)^e (0 = off)")
    ap.add_argument("--edge-burst-frac", type=float,
                    help="fraction of edges placed into burst event days (timestamps only)")
    ap.add_argument("--burst-days", type=int,
                    help="number of burst event days (default 5)")
    ap.add_argument("--negative-oneway-frac", type=float,
                    help="probability a one-way edge is negative/signed (-1)")
    ap.add_argument("--negative-mutual-pair-frac", type=float,
                    help="probability a mutual pair is both-negative")
    ap.add_argument("--negative-mutual-mixed-frac", type=float,
                    help="probability a mutual pair has one negative edge")

    explicit = vars(ap.parse_args())
    preset = explicit.pop("preset", "none")
    merged = dict(BASE_DEFAULTS)
    if preset != "none":
        merged.update(PRESETS[preset])
    merged.update(explicit)
    merged["preset"] = preset
    args = argparse.Namespace(**merged)

    try:
        validate_params(vars(args))
    except ValueError as exc:
        raise SystemExit(str(exc))
    n_total, n_edges = generate(args)
    print(f"wrote {n_edges:,} edges across {n_total:,} accounts -> {args.out}")


if __name__ == "__main__":
    main()
