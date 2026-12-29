#!/usr/bin/env python3
"""Run FBA/SCP cascade and EigenTrust on any directed follow/trust graph.

This generalises the model from scripts/analyze_fba.py to arbitrary edge lists
(including synthetic graphs from scripts/generate_graph.py) and adds an
EigenTrust power-iteration analysis.

SCP model
---------
* Validators: nodes surviving peer-pruning (repeatedly drop accounts with no
  outgoing follow to a remaining account).
* Quorum set Q(v) = {v} union (validators v follows); threshold
  T(v) = ceil(f * (|Q(v)|)), so v needs T(v)-1 agreeing followees (its own vote
  counts once it agrees).
* Genesis: the `genesis_size` most-followed validators.
* Synchronous federated-voting waves as in analyze_fba.py. First wave prefix in
  which every member is self-supporting is the Tier-1 quorum.
* `disjoint_quorum_witness`: True if the holdouts also form a quorum by
  themselves while a Tier-1 quorum exists (quorum intersection fails).

EigenTrust model
----------------
* Local trust: each follower splits its unit trust equally across its
  followees (row-stochastic C). Sinks (out-degree 0) teleport to the
  pre-trusted set.
* Pre-trusted peers: top `pretrust_size` accounts by in-degree that follow at
  least one account (same flavour as the repo's WoT seeds). Always derived from
  the explicit graph, never from implicit DHT edges.
* t^(k+1) = (1-alpha) C^T t^(k) + alpha p, starting from t^(0)=p.
* Optional weighted rows (out_weights) and an additive implicit DHT-trust
  overlay with a controlled per-row budget (--dht-share); reports explicit vs
  implicit ablation metrics and exact equilibrium mass-flow attribution.

CLI
---
    python3 scripts/analyze_metrics.py data/no-moderation-bot/follows.csv \
        --nodes data/no-moderation-bot/users.csv --scp-threshold 2/3

    python3 scripts/analyze_metrics.py synthetic.csv --truth synthetic-truth.csv
"""

from __future__ import annotations

import bisect
import random
from fractions import Fraction
from pathlib import Path

try:
    from profile_graph import gini, load_edges, load_nodes, load_truth_roles
except ImportError:  # when imported from another cwd
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from profile_graph import gini, load_edges, load_nodes, load_truth_roles


def intern_graph(edge_pairs, extra_nodes=()):
    """Return (n, out_sets, in_sets, ids, index) with duplicate/self edges removed."""
    idx = {}
    ids = []

    def nid(x):
        i = idx.get(x)
        if i is None:
            i = len(ids)
            idx[x] = i
            ids.append(x)
        return i

    for node in extra_nodes:
        nid(node)
    pairs = []
    for u, v in edge_pairs:
        if u == v:
            continue
        pairs.append((nid(u), nid(v)))
    n = len(ids)
    out_sets = [set() for _ in range(n)]
    in_sets = [set() for _ in range(n)]
    for u, v in pairs:
        if v not in out_sets[u]:
            out_sets[u].add(v)
            in_sets[v].add(u)
    return n, out_sets, in_sets, ids, idx


# --------------------------------------------------------------------------- #
# SCP / FBA
# --------------------------------------------------------------------------- #

def _need(d, frac: Fraction):
    total = (frac.numerator * (d + 1) + frac.denominator - 1) // frac.denominator
    return max(0, min(d, total - 1))


def analyze_scp(out_sets, in_sets, threshold="2/3", genesis_size=20, ids=None, exclude_nodes=None):
    n_all = len(out_sets)
    excluded = set(exclude_nodes or ())
    frac = Fraction(threshold) if not isinstance(threshold, Fraction) else threshold
    if excluded:
        # Exclude sybil/foreign nodes and every edge incident to them from SCP.
        out_l = [[v for v in out_sets[u] if v not in excluded] if u not in excluded else []
                 for u in range(n_all)]
        in_l = [[u for u in in_sets[v] if u not in excluded] if v not in excluded else []
                for v in range(n_all)]
        # use lightweight sets wrapper via lists -> keep membership O(n) by wrapping
        out_sets = [set(x) for x in out_l]
        in_sets = [set(x) for x in in_l]
    n_honest = n_all - sum(1 for u in excluded if 0 <= u < n_all)
    n = n_all
    # peer-pruning: keep accounts following at least one remaining account
    out_rem = [len(s) for s in out_sets]
    alive = bytearray([1]) * n
    queue = [u for u in range(n) if out_rem[u] == 0]
    for u in queue:
        alive[u] = 0
    head = 0
    while head < len(queue):
        v = queue[head]
        head += 1
        for p in in_sets[v]:
            if alive[p] and out_rem[p] > 0:
                out_rem[p] -= 1
                if out_rem[p] == 0:
                    alive[p] = 0
                    queue.append(p)
    validators = [u for u in range(n) if alive[u]]
    vset = set(validators)
    out_v = {u: out_sets[u] & vset for u in validators}
    in_v = {u: set() for u in validators}
    for u in validators:
        for v in out_v[u]:
            in_v[v].add(u)
    validator_edges = sum(len(out_v[u]) for u in validators)

    followers = {u: len(in_v[u]) for u in validators}
    def _tie(u):
        return ids[u] if ids is not None else u
    genesis = sorted(
        validators, key=lambda u: (-followers[u], _tie(u))
    )[: max(0, min(genesis_size, len(validators)))]
    need = {u: _need(len(out_v[u]), frac) for u in validators}

    yes = set(genesis)
    rounds = {u: 0 for u in genesis}
    waves = []
    wave_no = 0
    while True:
        wave_no += 1
        new = [
            u for u in validators
            if u not in yes and len(out_v[u] & yes) >= need[u]
        ]
        if not new:
            break
        new.sort(key=lambda u: (-followers[u], _tie(u)))
        for u in new:
            rounds[u] = wave_no
        waves.append(new)
        yes |= set(new)

    def violations(q):
        return [u for u in q if len(out_v[u] & q) < need[u]]

    qset = set(genesis)
    quorum_index = None
    quorum_size = None
    if qset and not violations(qset):
        quorum_index = 0
        quorum_size = len(qset)
    if quorum_index is None:
        for wi, wave in enumerate(waves, start=1):
            qset |= set(wave)
            if not violations(qset):
                quorum_index = wi
                quorum_size = len(qset)
                break
    holdouts = [u for u in validators if u not in yes]
    holdout_set = set(holdouts)
    holdout_is_quorum = bool(holdouts) and not violations(holdout_set)
    disjoint_witness = bool(
        quorum_index is not None and holdout_is_quorum and holdout_set.isdisjoint(
            set(genesis).union(*waves[:quorum_index]) if quorum_index else set(genesis)
        )
    )
    closed_dyads = 0
    for u in validators:
        if len(out_v[u]) == 1:
            v = next(iter(out_v[u]))
            if v in vset and v > u and len(out_v[v]) == 1 and next(iter(out_v[v])) == u:
                closed_dyads += 1
    nv = len(validators)
    return {
        "threshold": str(frac),
        "genesis_size": len(genesis),
        "validators": nv,
        "validator_fraction": nv / n_honest if n_honest else 0.0,
        "excluded_nodes": n_all - n_honest,
        "validator_edges": validator_edges,
        "validator_mean_out": (validator_edges / nv) if nv else 0.0,
        "validator_frac_out_1": (
            sum(1 for u in validators if len(out_v[u]) == 1) / nv if nv else 0.0
        ),
        "validator_frac_out_le_2": (
            sum(1 for u in validators if len(out_v[u]) <= 2) / nv if nv else 0.0
        ),
        "closed_dyads": closed_dyads,
        "waves": [len(w) for w in waves],
        "num_waves": len(waves),
        "final_yes": len(yes),
        "final_no": len(holdouts),
        "agreed_fraction": len(yes) / nv if nv else 0.0,
        "quorum_found": quorum_index is not None,
        "tier1_wave": quorum_index,
        "tier1_size": quorum_size,
        "tier2_size": (len(yes) - quorum_size) if quorum_index is not None else None,
        "holdouts": len(holdouts),
        "disjoint_quorum_witness": disjoint_witness,
        "wave_of_node": rounds,
    }


# --------------------------------------------------------------------------- #
# EigenTrust
# --------------------------------------------------------------------------- #

def _normalized_rows(out_sets, out_weights=None):
    """Row-stochastic trust shares: binary follows or explicit weights.

    Returns a list where row i is either None (dangling/out-degree 0) or a list
    of (target, share) pairs summing to 1. With ``out_weights`` None every
    original follow edge has weight 1 (the existing unweighted model).
    """
    n = len(out_sets)
    rows = [None] * n
    if out_weights is None:
        for i in range(n):
            outs = out_sets[i]
            if outs:
                share = 1.0 / len(outs)
                rows[i] = [(j, share) for j in outs]
        return rows
    for i in range(n):
        row = out_weights[i]
        total = sum(float(w) for w in row.values() if w > 0)
        if total > 0:
            rows[i] = [(j, float(w) / total) for j, w in row.items() if w > 0]
    return rows


def analyze_eigentrust(out_sets, in_sets, alpha=0.15, pretrust_size=20,
                       pretrust_nodes=None, sybil_nodes=None, tol=1e-10, max_iter=500,
                       ids=None, out_weights=None, implicit_weights=None):
    n = len(out_sets)
    if n == 0:
        return {"error": "empty graph"}
    sybil_set = set(sybil_nodes) if sybil_nodes else None
    if pretrust_nodes is None:
        cand = [u for u in range(n) if out_sets[u] and not (sybil_set and u in sybil_set)]
        if not cand:
            cand = list(range(n))
        # Rank pretrust by popularity among non-sybil accounts only, so sybil
        # follows cannot promote an honest account into the pretrust set.
        # Pre-trust always comes from the explicit graph, never from implicit
        # DHT-type edges (out_weights).
        def popularity(u):
            if sybil_set:
                return sum(1 for v in in_sets[u] if v not in sybil_set)
            return len(in_sets[u])
        pretrust = sorted(
            cand,
            key=lambda u: (-popularity(u), ids[u] if ids is not None else u),
        )[: max(1, pretrust_size)]
    else:
        pretrust = list(pretrust_nodes)
    p = [0.0] * n
    for u in pretrust:
        p[u] = 1.0 / len(pretrust)
    rows = _normalized_rows(out_sets, out_weights)
    t = list(p)
    alpha = float(alpha)
    iterations = 0
    delta = 1.0
    deltas = []
    for it in range(1, max_iter + 1):
        acc = [0.0] * n
        for i in range(n):
            ti = t[i]
            if ti == 0.0:
                continue
            row = rows[i]
            if row is not None:
                for j, share in row:
                    acc[j] += ti * share
            else:
                for j in pretrust:
                    acc[j] += ti * p[j]
        t_new = [(1.0 - alpha) * acc[j] + alpha * p[j] for j in range(n)]
        delta = sum(abs(a - b) for a, b in zip(t_new, t))
        t = t_new
        iterations = it
        deltas.append(delta)
        if delta <= tol:
            break
    order = sorted(range(n), key=lambda u: (-t[u], u))
    top10 = sum(t[u] for u in order[:10])
    out = {
        "alpha": alpha,
        "pretrust_size": len(pretrust),
        "pretrust_nodes": list(pretrust),
        "iterations": iterations,
        "converged": delta <= tol,
        "final_delta": delta,
        "top1_share": t[order[0]] if order else 0.0,
        "top10_share": top10,
        "gini": gini(t),
        "top_node": order[0] if order else None,
        "top_nodes": order[:10],
        "deltas": deltas,
        "scores": t,
    }
    if implicit_weights is not None and out_weights is not None:
        # Exact one-step equilibrium flow decomposition:
        #   t_j = anchor_j + explicit_j + implicit_j
        # where anchor is the teleport/dangling mass (alpha*p plus dangling
        # redistribution), and explicit/implicit are the mass delivered into j
        # over explicit follow edges vs implicit DHT edges.
        anchor = [alpha * p[j] for j in range(n)]
        explicit_mass = [0.0] * n
        implicit_mass = [0.0] * n
        dangling_total = 0.0
        for i in range(n):
            if t[i] == 0.0:
                continue
            row = rows[i]
            if row is None:
                dangling_total += t[i]
                continue
            imp_row = implicit_weights[i] if i < len(implicit_weights) else {}
            row_total = sum(float(w) for w in out_weights[i].values() if w > 0)
            for j, share in row:
                delivered = (1.0 - alpha) * t[i] * share
                w_comb = float(out_weights[i].get(j, 0.0))
                w_imp = float(imp_row.get(j, 0.0)) if imp_row else 0.0
                if w_imp > 0.0 and w_comb > 0.0:
                    imp_part = delivered * min(1.0, w_imp / w_comb)
                else:
                    imp_part = 0.0
                implicit_mass[j] += imp_part
                explicit_mass[j] += delivered - imp_part
        if dangling_total:
            add = (1.0 - alpha) * dangling_total
            for j in range(n):
                anchor[j] += add * p[j]
        sset = set(sybil_nodes or ())
        def _sum_group(vec, want_sybil):
            return sum(vec[u] for u in range(n)
                       if (u in sset) == want_sybil)
        out["flow_attribution"] = {
            "anchor_mass": sum(anchor),
            "explicit_mass": sum(explicit_mass),
            "implicit_mass": sum(implicit_mass),
            "sybil_mass_anchor": _sum_group(anchor, True),
            "sybil_mass_explicit": _sum_group(explicit_mass, True),
            "sybil_mass_implicit": _sum_group(implicit_mass, True),
            "honest_mass_anchor": _sum_group(anchor, False),
            "honest_mass_explicit": _sum_group(explicit_mass, False),
            "honest_mass_implicit": _sum_group(implicit_mass, False),
        }
    if sybil_nodes:
        sset = set(sybil_nodes)
        out["sybil_trust_share"] = sum(t[u] for u in sset)
        out["sybil_top10_count"] = sum(1 for u in order[:10] if u in sset)
        out["sybil_top10_share"] = sum(t[u] for u in order[:10] if u in sset)
    return out


def analyze_eigentrust_pov(out_sets, in_sets, node, alpha=0.15,
                           mode="followees", sybil_nodes=None,
                           tol=1e-10, max_iter=800, out_weights=None):
    """Personalized EigenTrust from one node's POV.

    mode="followees": pre-trust = uniform over the accounts ``node`` follows
    (the graph pattern itself is the pre-trust seed).
    mode="self": classic personalized PageRank anchored on ``node``.
    Dangling (out-degree 0) mass is redistributed via the same teleport vector.
    ``out_weights`` optionally supplies weighted local trust (row-normalized).
    """
    n = len(out_sets)
    q = [0.0] * n
    if mode == "self" or not out_sets[node]:
        q[node] = 1.0
    else:
        share = 1.0 / len(out_sets[node])
        for v in out_sets[node]:
            q[v] = share
    rows = _normalized_rows(out_sets, out_weights)
    t = list(q)
    alpha = float(alpha)
    iterations = 0
    delta = 1.0
    deltas = []
    for it in range(1, max_iter + 1):
        acc = [0.0] * n
        dangling = 0.0
        for i in range(n):
            ti = t[i]
            if ti == 0.0:
                continue
            row = rows[i]
            if row is not None:
                for j, share in row:
                    acc[j] += ti * share
            else:
                dangling += ti
        qw = alpha + (1.0 - alpha) * dangling
        t_new = [(1.0 - alpha) * acc[j] + qw * q[j] for j in range(n)]
        delta = sum(abs(a - b) for a, b in zip(t_new, t))
        t = t_new
        iterations = it
        deltas.append(delta)
        if delta <= tol:
            break
    order = sorted(range(n), key=lambda u: (-t[u], u))
    out = {
        "mode": mode,
        "seed_node": node,
        "pretrust_followees": len(out_sets[node]) if mode == "followees" else 0,
        "alpha": alpha,
        "iterations": iterations,
        "converged": delta <= tol,
        "final_delta": delta,
        "top1_share": t[order[0]] if order else 0.0,
        "top10_share": sum(t[u] for u in order[:10]),
        "gini": gini(t),
        "deltas": deltas,
        "scores": t,
        "top_nodes": order[:10],
    }
    if sybil_nodes:
        sset = set(sybil_nodes)
        out["sybil_trust_share"] = sum(t[u] for u in sset)
        out["sybil_top10_count"] = sum(1 for u in order[:10] if u in sset)
        out["sybil_top10_share"] = sum(t[u] for u in order[:10] if u in sset)
    return out


# --------------------------------------------------------------------------- #
# DHT implicit-trust overlay
# --------------------------------------------------------------------------- #

def build_dht_implicit_layer(out_sets, sybil_nodes=None, share=0.10,
                             degree=20, target_mode="uniform",
                             sybil_multiplier=5.0, skew_fraction=0.0,
                             weight_mode="equal", seed=1):
    """Generate a weak additive implicit-trust layer over active followers.

    Each node i with explicit out-degree d assigns total implicit weight
    share/(1-share) * d to ``degree`` distinct random DHT-observed targets while
    explicit follows stay at weight 1 (so after row normalization the implicit
    share is exactly ``share``). At ``share=1`` the explicit edges get weight 0
    (the layer reports ``explicit_scale=0`` for combine_trust_weights): all trust
    of active rows goes to implicit DHT targets, while pre-trust is still
    computed from the explicit graph.

    Parameters mirror the analysis in docs/social-graph-pattern.md:
    * ``target_mode="uniform"`` draws targets uniformly among all accounts.
    * ``target_mode="sybil-skew"``: for a fraction ``skew_fraction`` of
      observers, sybil targets receive ``sybil_multiplier`` times the sampling
      weight of honest targets; other observers stay uniform.
    * ``weight_mode="equal"`` splits a row's implicit budget equally;
      ``"random"`` draws iid uniform(0,1) per-link weights then normalizes them
      to the same row budget (so the total share is still controlled).
    * ``degree`` is the number of distinct targets per row (routing-table
      size); sinks (out-degree 0) get no implicit edges and stay dangling.
    """
    n = len(out_sets)
    share = float(share)
    degree = int(degree)
    if not (0.0 <= share <= 1.0):
        raise ValueError("share must be in [0, 1]")
    if share > 0.0 and degree < 1:
        raise ValueError("degree must be >= 1 when share > 0")
    if target_mode not in ("uniform", "sybil-skew"):
        raise ValueError("target_mode must be uniform or sybil-skew")
    if weight_mode not in ("equal", "random"):
        raise ValueError("weight_mode must be equal or random")
    syb = set(sybil_nodes or ())
    rng = random.Random(seed)
    weights = [{} for _ in range(n)]
    params = {
        "share": share, "degree": degree, "target_mode": target_mode,
        "sybil_multiplier": float(sybil_multiplier),
        "skew_fraction": float(skew_fraction),
        "weight_mode": weight_mode, "seed": seed,
    }
    explicit_scale = 0.0 if share >= 1.0 else 1.0
    if share <= 0.0 or degree <= 0 or n < 2:
        return {
            "weights": weights, "params": params,
            "explicit_scale": explicit_scale,
            "implicit_edges": 0, "implicit_weight_total": 0.0,
            "sybil_target_weight_share": 0.0,
            "sybil_target_edge_share": 0.0,
            "skewed_observers": 0,
        }
    # Cumulative sampling weights (inclusive) for uniform and sybil-skewed draws.
    cum_uniform = list(range(1, n + 1))
    total_uniform = float(n)
    use_skew = bool(syb) and target_mode == "sybil-skew"
    cum_skew = None
    total_skew = 0.0
    if use_skew:
        cum_skew = []
        acc_w = 0.0
        mult = max(0.0, float(sybil_multiplier))
        for u in range(n):
            acc_w += mult if u in syb else 1.0
            cum_skew.append(acc_w)
        total_skew = acc_w
    skewed_observers = 0
    implicit_edges = 0
    implicit_weight_total = 0.0
    sybil_edge_count = 0
    sybil_weight_total = 0.0
    for i in range(n):
        d = len(out_sets[i])
        if d == 0:
            continue
        use_skew_here = False
        if use_skew and total_skew > 0.0 and rng.random() < float(skew_fraction):
            use_skew_here = True
            skewed_observers += 1
        if use_skew_here:
            cum, total = cum_skew, total_skew
        else:
            cum, total = cum_uniform, total_uniform
        want = min(degree, n - 1)
        chosen = set()
        attempts = 0
        max_attempts = max(100, want * 50)
        while len(chosen) < want and attempts < max_attempts:
            attempts += 1
            x = rng.random() * total
            j = bisect.bisect_right(cum, x)
            if j >= n:
                j = n - 1
            if j == i or j in chosen:
                continue
            chosen.add(j)
        if not chosen:
            continue
        chosen_list = list(chosen)
        budget = float(d) if share >= 1.0 else share / (1.0 - share) * d
        if weight_mode == "equal":
            vals = [1.0] * len(chosen_list)
        else:
            vals = [rng.random() + 1e-12 for _ in chosen_list]
        vsum = sum(vals)
        row = {}
        for j, v in zip(chosen_list, vals):
            w = budget * v / vsum
            row[j] = w
            implicit_weight_total += w
            if j in syb:
                sybil_weight_total += w
                sybil_edge_count += 1
        weights[i] = row
        implicit_edges += len(row)
    return {
        "weights": weights,
        "params": params,
        "explicit_scale": explicit_scale,
        "implicit_edges": implicit_edges,
        "implicit_weight_total": implicit_weight_total,
        "sybil_target_weight_share": (
            sybil_weight_total / implicit_weight_total
            if implicit_weight_total > 0 else 0.0),
        "sybil_target_edge_share": (
            sybil_edge_count / implicit_edges if implicit_edges else 0.0),
        "skewed_observers": skewed_observers,
    }


def combine_trust_weights(out_sets, implicit_weights, explicit_scale=1.0):
    """Combine explicit follows with an implicit layer (explicit weight scale)."""
    n = len(out_sets)
    combined = [{} for _ in range(n)]
    scale = float(explicit_scale)
    for i in range(n):
        row = {j: scale for j in out_sets[i]} if scale > 0.0 else {}
        for j, w in implicit_weights[i].items():
            if w > 0.0:
                row[j] = row.get(j, 0.0) + float(w)
        combined[i] = row
    return combined


# --------------------------------------------------------------------------- #
# combined + CLI
# --------------------------------------------------------------------------- #

def _trust_propagate(out_sets, source, alpha, tol=1e-10, max_iter=2000,
                     out_weights=None):
    """Solve x = source + (1-alpha) C x (row-normalized followee averaging)."""
    n = len(out_sets)
    rows = _normalized_rows(out_sets, out_weights)
    x = [float(v) for v in source]
    one_minus = 1.0 - alpha
    for _ in range(max_iter):
        nx = [0.0] * n
        delta = 0.0
        for i in range(n):
            row = rows[i]
            v = float(source[i])
            if row is not None:
                ssum = 0.0
                for j, share in row:
                    ssum += share * x[j]
                v += one_minus * ssum
            nx[i] = v
            delta += abs(v - x[i])
        x = nx
        if delta < tol:
            break
    return x


def analyze_sybil_pov_shares(out_sets, in_sets, sybil_nodes, alpha=0.15,
                             tol=1e-10, max_iter=2000, out_weights=None):
    """Exact per-node sybil mass in every node's POV (followees / self modes).

    Uses two reverse linear solves: a solves a = 1 + (1-alpha) C a and r solves
    r = 1_S + (1-alpha) C r, where C averages over followees. Then
      self-POV sybil share of node i = r_i / a_i
      followees-POV sybil share of node i = sum_{f in followees(i)} r_f / sum a_f
    (matching analyze_eigentrust_pov, including dangling-mass redistribution).
    ``out_weights`` optionally supplies weighted local trust.
    """
    n = len(out_sets)
    syb = set(sybil_nodes or ())
    a = _trust_propagate(out_sets, [1.0] * n, alpha, tol, max_iter,
                         out_weights=out_weights)
    src = [1.0 if i in syb else 0.0 for i in range(n)]
    r = _trust_propagate(out_sets, src, alpha, tol, max_iter,
                         out_weights=out_weights)
    self_shares = [r[i] / a[i] if a[i] > 0 else 0.0 for i in range(n)]
    follow_shares = [0.0] * n
    for i in range(n):
        outs = out_sets[i]
        if outs:
            num = sum(r[j] for j in outs)
            den = sum(a[j] for j in outs)
            follow_shares[i] = num / den if den > 0 else 0.0
        else:
            follow_shares[i] = self_shares[i]
    honest = [i for i in range(n) if i not in syb]
    def summarize(shares):
        vals = [shares[i] for i in honest]
        cnt = sum(1 for v in vals if v > 0.5)
        return {
            "catastrophic_count": cnt,
            "catastrophic_fraction": (cnt / len(honest)) if honest else 0.0,
            "shares": shares,
            "mean_honest_share": (sum(vals) / len(vals)) if vals else 0.0,
        }
    return {
        "alpha": alpha,
        "threshold": 0.5,
        "honest_nodes": len(honest),
        "sybil_nodes": len(syb),
        "followees": summarize(follow_shares),
        "self": summarize(self_shares),
    }


def _summary_without_shares(d):
    return {k: v for k, v in d.items() if k not in ("shares",)}


def _et_summary(d):
    return {k: v for k, v in d.items() if k not in ("scores", "deltas")}


def _pov_summary(d):
    return {
        k: (_summary_without_shares(v) if isinstance(v, dict) and "shares" in v else v)
        for k, v in d.items()
    }


def analyze_graph(edge_pairs, extra_nodes=(), truth_roles=None,
                  scp_threshold="2/3", genesis_size=20,
                  eigentrust_alpha=0.15, pretrust_size=20,
                  scp_include_sybils=False, pov_sybil=False, dht_params=None):
    n, out_sets, in_sets, ids, idx = intern_graph(edge_pairs, extra_nodes)
    sybil = None
    if truth_roles:
        sybil = [idx[ident] for ident, role in truth_roles.items()
                 if role == "sybil" and ident in idx]
        if not sybil:
            sybil = None
    scp_exclude = None if (scp_include_sybils or not sybil) else sybil
    scp = analyze_scp(out_sets, in_sets, scp_threshold, genesis_size, ids=ids,
                      exclude_nodes=scp_exclude)
    scp["sybil_mode"] = ("participant" if sybil and scp_include_sybils else
                         "oracle_excluded" if sybil else "no_sybils")
    # Explicit-only baseline also fixes the shared pre-trust set, which must
    # never be derived from implicit DHT edges.
    et_explicit = analyze_eigentrust(out_sets, in_sets, eigentrust_alpha,
                                     pretrust_size, sybil_nodes=sybil, ids=ids)
    et = et_explicit
    result = {
        "nodes": n,
        "edges": int(sum(len(s) for s in out_sets)),
        "scp": {k: v for k, v in scp.items() if k != "wave_of_node"},
        "eigentrust": _et_summary(et),
    }
    dht_weights = None
    combined_w = None
    if dht_params is not None:
        layer = build_dht_implicit_layer(
            out_sets, sybil_nodes=sybil,
            share=dht_params.get("share", 0.10),
            degree=dht_params.get("degree", 20),
            target_mode=dht_params.get("target_mode", "uniform"),
            sybil_multiplier=dht_params.get("sybil_multiplier", 5.0),
            skew_fraction=dht_params.get("skew_fraction", 0.0),
            weight_mode=dht_params.get("weight_mode", "equal"),
            seed=dht_params.get("seed", 1),
        )
        dht_weights = layer["weights"]
        combined_w = combine_trust_weights(
            out_sets, dht_weights, layer.get("explicit_scale", 1.0))
        pretrust_nodes = et_explicit["pretrust_nodes"]
        et_comb = analyze_eigentrust(
            out_sets, in_sets, eigentrust_alpha, pretrust_size,
            pretrust_nodes=pretrust_nodes, sybil_nodes=sybil, ids=ids,
            out_weights=combined_w, implicit_weights=dht_weights,
        )
        et_imp = analyze_eigentrust(
            out_sets, in_sets, eigentrust_alpha, pretrust_size,
            pretrust_nodes=pretrust_nodes, sybil_nodes=sybil, ids=ids,
            out_weights=dht_weights,
        )
        et = et_comb
        result["eigentrust"] = _et_summary(et_comb)
        baseline = _et_summary(et_explicit)
        combined = _et_summary(et_comb)
        result["dht_implicit"] = {
            "params": layer["params"],
            "implicit_edges": layer["implicit_edges"],
            "implicit_weight_total": layer["implicit_weight_total"],
            "sybil_target_weight_share": layer["sybil_target_weight_share"],
            "sybil_target_edge_share": layer["sybil_target_edge_share"],
            "skewed_observers": layer["skewed_observers"],
            "explicit_only": baseline,
            "implicit_only": _et_summary(et_imp),
            "combined": combined,
            "delta_sybil_share": (
                combined.get("sybil_trust_share", 0.0)
                - baseline.get("sybil_trust_share", 0.0)),
        }
    if pov_sybil and sybil:
        shares = analyze_sybil_pov_shares(
            out_sets, in_sets, sybil, eigentrust_alpha,
            out_weights=combined_w,
        )
        result["sybil_pov"] = _pov_summary(shares)
        if dht_weights is not None:
            base_shares = analyze_sybil_pov_shares(
                out_sets, in_sets, sybil, eigentrust_alpha,
            )
            result["dht_implicit"]["sybil_pov_explicit_only"] = _pov_summary(base_shares)
    return result


def main():
    import argparse
    import json

    ap = argparse.ArgumentParser(description="Run SCP/FBA and EigenTrust metrics on an edge list")
    ap.add_argument("edges", help="directed edge list CSV/TSV/whitespace")
    ap.add_argument("--nodes", help="extra node list (to include isolates)")
    ap.add_argument("--node-col", help="node id column in --nodes file")
    ap.add_argument("--source-col")
    ap.add_argument("--target-col")
    ap.add_argument("--truth", help="generate_graph --truth-out file (for sybil metrics)")
    ap.add_argument("--scp-threshold", default="2/3")
    ap.add_argument("--genesis-size", type=int, default=20)
    ap.add_argument("--eigentrust-alpha", type=float, default=0.15)
    ap.add_argument("--pretrust-size", type=int, default=20)
    ap.add_argument("--scp-include-sybils", action="store_true",
                    help="include sybils in SCP/FBA (default: oracle-exclude them when --truth is given)")
    ap.add_argument("--pov-sybil", action="store_true",
                    help="compute per-node POV sybil shares and count honest catastrophic POVs")
    ap.add_argument("--dht-share", type=float, default=0.0,
                    help="per-row implicit DHT trust budget as a fraction of total row trust (0 = off)")
    ap.add_argument("--dht-degree", type=int, default=20,
                    help="implicit DHT targets per active follower (routing-table-like size)")
    ap.add_argument("--dht-target-mode", choices=["uniform", "sybil-skew"],
                    default="uniform")
    ap.add_argument("--dht-sybil-multiplier", type=float, default=5.0,
                    help="target sampling weight multiplier for sybils when observer is skewed")
    ap.add_argument("--dht-skew-fraction", type=float, default=0.0,
                    help="fraction of observers whose DHT sampling favors sybils")
    ap.add_argument("--dht-weight-mode", choices=["equal", "random"],
                    default="equal",
                    help="equal per-link implicit weights or random iid weights normalized to the row budget")
    ap.add_argument("--dht-seed", type=int, default=1)
    ap.add_argument("--json", help="write full metrics JSON")
    args = ap.parse_args()

    edges_map, _, _ = load_edges(args.edges, args.source_col, args.target_col, None)
    edge_pairs = [(u, v) for (u, v) in edges_map.keys()]
    extra = load_nodes(args.nodes, args.node_col) if args.nodes else []
    roles = {}
    if args.truth:
        roles = load_truth_roles(args.truth)
        # the truth file lists every generated account (including isolates/sybils)
        seed_nodes = list(extra)
        seen = set(seed_nodes)
        for ident in roles:
            if ident not in seen:
                seed_nodes.append(ident)
                seen.add(ident)
        extra = seed_nodes
    dht_params = None
    if args.dht_share > 0.0:
        dht_params = {
            "share": args.dht_share,
            "degree": args.dht_degree,
            "target_mode": args.dht_target_mode,
            "sybil_multiplier": args.dht_sybil_multiplier,
            "skew_fraction": args.dht_skew_fraction,
            "weight_mode": args.dht_weight_mode,
            "seed": args.dht_seed,
        }
    result = analyze_graph(
        edge_pairs, extra, roles,
        scp_threshold=args.scp_threshold, genesis_size=args.genesis_size,
        eigentrust_alpha=args.eigentrust_alpha, pretrust_size=args.pretrust_size,
        scp_include_sybils=args.scp_include_sybils,
        pov_sybil=args.pov_sybil,
        dht_params=dht_params,
    )
    s = result["scp"]
    e = result["eigentrust"]
    print(f"== {args.edges}: {result['nodes']:,} nodes, {result['edges']:,} edges ==")
    print(f"  SCP: validators={s['validators']} ({s['validator_fraction']:.1%}) "
          f"tier1={s['tier1_size']}@wave{s['tier1_wave']} "
          f"agreed={s['final_yes']}/{s['validators']} ({s['agreed_fraction']:.1%}) "
          f"holdouts={s['holdouts']} waves={s['waves']} "
          f"disjoint_quorum_witness={s['disjoint_quorum_witness']} sybil_mode={s.get('sybil_mode')}")
    print(f"  EigenTrust: top1={e['top1_share']:.3f} top10={e['top10_share']:.3f} "
          f"gini={e['gini']:.3f} iters={e['iterations']} converged={e['converged']}"
          + (f" sybil_share={e['sybil_trust_share']:.3f}" if "sybil_trust_share" in e else ""))
    dht = result.get("dht_implicit")
    if dht:
        b = dht["explicit_only"]
        print(f"  DHT implicit: share={dht['params']['share']:.2f} "
              f"degree={dht['params']['degree']} edges={dht['implicit_edges']} "
              f"sybil_target_share={dht['sybil_target_weight_share']:.3f} "
              f"sybil_share explicit={b.get('sybil_trust_share', 0.0):.3f} "
              f"-> combined={e.get('sybil_trust_share', 0.0):.3f} "
              f"delta={dht['delta_sybil_share']:+.3f}")
        fa = e.get("flow_attribution")
        if fa:
            print(f"  DHT flow: anchor={fa['anchor_mass']:.3f} "
                  f"explicit={fa['explicit_mass']:.3f} implicit={fa['implicit_mass']:.3f} "
                  f"sybil(anchor/explicit/implicit)="
                  f"{fa['sybil_mass_anchor']:.3f}/{fa['sybil_mass_explicit']:.3f}/"
                  f"{fa['sybil_mass_implicit']:.3f}")
    sp = result.get("sybil_pov")
    if sp:
        print(f"  POV sybil: catastrophic honest POVs "
              f"followees={sp['followees']['catastrophic_count']}/{sp['honest_nodes']} "
              f"self={sp['self']['catastrophic_count']}/{sp['honest_nodes']}")
    if args.json:
        Path(args.json).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"  json -> {args.json}")


if __name__ == "__main__":
    main()
