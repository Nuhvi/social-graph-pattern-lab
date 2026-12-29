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
  least one account (same flavour as the repo's WoT seeds).
* t^(k+1) = (1-alpha) C^T t^(k) + alpha p, starting from t^(0)=p.

CLI
---
    python3 scripts/analyze_metrics.py data/no-moderation-bot/follows.csv \
        --nodes data/no-moderation-bot/users.csv --scp-threshold 2/3

    python3 scripts/analyze_metrics.py synthetic.csv --truth synthetic-truth.csv
"""

from __future__ import annotations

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

def analyze_eigentrust(out_sets, in_sets, alpha=0.15, pretrust_size=20,
                       pretrust_nodes=None, sybil_nodes=None, tol=1e-10, max_iter=500,
                       ids=None):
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
            outs = out_sets[i]
            d = len(outs)
            if d:
                share = ti / d
                for j in outs:
                    acc[j] += share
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
    if sybil_nodes:
        sset = set(sybil_nodes)
        out["sybil_trust_share"] = sum(t[u] for u in sset)
        out["sybil_top10_count"] = sum(1 for u in order[:10] if u in sset)
        out["sybil_top10_share"] = sum(t[u] for u in order[:10] if u in sset)
    return out


def analyze_eigentrust_pov(out_sets, in_sets, node, alpha=0.15,
                           mode="followees", sybil_nodes=None,
                           tol=1e-10, max_iter=800):
    """Personalized EigenTrust from one node's POV.

    mode="followees": pre-trust = uniform over the accounts ``node`` follows
    (the graph pattern itself is the pre-trust seed).
    mode="self": classic personalized PageRank anchored on ``node``.
    Dangling (out-degree 0) mass is redistributed via the same teleport vector.
    """
    n = len(out_sets)
    q = [0.0] * n
    if mode == "self" or not out_sets[node]:
        q[node] = 1.0
    else:
        share = 1.0 / len(out_sets[node])
        for v in out_sets[node]:
            q[v] = share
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
            outs = out_sets[i]
            d = len(outs)
            if d:
                share = ti / d
                for j in outs:
                    acc[j] += share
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
# combined + CLI
# --------------------------------------------------------------------------- #

def _trust_propagate(out_sets, source, alpha, tol=1e-10, max_iter=2000):
    """Solve x = source + (1-alpha) C x (C averages over followees)."""
    n = len(out_sets)
    x = [float(v) for v in source]
    one_minus = 1.0 - alpha
    for _ in range(max_iter):
        nx = [0.0] * n
        delta = 0.0
        for i in range(n):
            outs = out_sets[i]
            v = float(source[i])
            if outs:
                ssum = 0.0
                for j in outs:
                    ssum += x[j]
                v += one_minus * (ssum / len(outs))
            nx[i] = v
            delta += abs(v - x[i])
        x = nx
        if delta < tol:
            break
    return x


def analyze_sybil_pov_shares(out_sets, in_sets, sybil_nodes, alpha=0.15,
                             tol=1e-10, max_iter=2000):
    """Exact per-node sybil mass in every node's POV (followees / self modes).

    Uses two reverse linear solves: a solves a = 1 + (1-alpha) C a and r solves
    r = 1_S + (1-alpha) C r, where C averages over followees. Then
      self-POV sybil share of node i = r_i / a_i
      followees-POV sybil share of node i = sum_{f in followees(i)} r_f / sum a_f
    (matching analyze_eigentrust_pov, including dangling-mass redistribution).
    """
    n = len(out_sets)
    syb = set(sybil_nodes or ())
    a = _trust_propagate(out_sets, [1.0] * n, alpha, tol, max_iter)
    src = [1.0 if i in syb else 0.0 for i in range(n)]
    r = _trust_propagate(out_sets, src, alpha, tol, max_iter)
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


def analyze_graph(edge_pairs, extra_nodes=(), truth_roles=None,
                  scp_threshold="2/3", genesis_size=20,
                  eigentrust_alpha=0.15, pretrust_size=20,
                  scp_include_sybils=False, pov_sybil=False):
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
    et = analyze_eigentrust(out_sets, in_sets, eigentrust_alpha, pretrust_size,
                            sybil_nodes=sybil, ids=ids)
    result = {
        "nodes": n,
        "edges": int(sum(len(s) for s in out_sets)),
        "scp": {k: v for k, v in scp.items() if k != "wave_of_node"},
        "eigentrust": {k: v for k, v in et.items() if k not in ("scores", "deltas")},
    }
    if pov_sybil and sybil:
        shares = analyze_sybil_pov_shares(
            out_sets, in_sets, sybil, eigentrust_alpha,
        )
        result["sybil_pov"] = {
            k: (_summary_without_shares(v) if isinstance(v, dict) and "shares" in v else v)
            for k, v in shares.items()
        }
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
    result = analyze_graph(
        edge_pairs, extra, roles,
        scp_threshold=args.scp_threshold, genesis_size=args.genesis_size,
        eigentrust_alpha=args.eigentrust_alpha, pretrust_size=args.pretrust_size,
        scp_include_sybils=args.scp_include_sybils,
        pov_sybil=args.pov_sybil,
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
