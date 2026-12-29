#!/usr/bin/env python3
"""Compare two profiles produced by scripts/profile_graph.py.

Prints the invariants side by side so a generated graph can be tuned against a
target network (or several generated variants compared).

    python3 scripts/compare_profiles.py target.json generated.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

# invariant key -> formatting
DEFAULT_KEYS = [
    ("nodes", "{}"),
    ("edges", "{}"),
    ("degrees.out.mean", "{:.2f}"),
    ("degrees.out.median", "{:.1f}"),
    ("degrees.out.frac_zero", "{:.3f}"),
    ("degrees.out.frac_one", "{:.3f}"),
    ("degrees.out.gini", "{:.3f}"),
    ("degrees.in.mean", "{:.2f}"),
    ("degrees.in.p99", "{:.1f}"),
    ("degrees.in.gini", "{:.3f}"),
    ("degrees.in.top1_share", "{:.3f}"),
    ("degrees.in.top10_share", "{:.3f}"),
    ("degrees.in.tail.alpha", "{:.2f}"),
    ("populations.isolate_fraction", "{:.3f}"),
    ("populations.sink_fraction", "{:.3f}"),
    ("populations.source_fraction", "{:.3f}"),
    ("populations.mutual_edge_fraction", "{:.3f}"),
    ("populations.reciprocity_undirected", "{:.3f}"),
    ("components.giant_weak_fraction", "{:.3f}"),
    ("components.largest_scc_fraction", "{:.3f}"),
    ("closure.transitivity", "{:.3f}"),
    ("closure.avg_local_clustering", "{:.3f}"),
    ("closure.degree_assortativity", "{:.3f}"),
    ("closure.spectral_gap_est", "{:.4f}"),
    ("core.max_core", "{}"),
    ("core.frac_nodes_core_ge_2", "{:.3f}"),
    ("communities.modularity", "{:.3f}"),
    ("shortest_paths.mean_distance", "{:.2f}"),
    ("scp_relevant.validators", "{}"),
    ("scp_relevant.validator_fraction", "{:.3f}"),
    ("scp_relevant.validator_frac_out_1", "{:.3f}"),
    ("scp_relevant.validator_frac_out_le_2", "{:.3f}"),
    ("scp_relevant.closed_dyads", "{}"),
    ("scp_relevant.validator_frac_orig_out_1", "{:.3f}"),
    ("scp_relevant.validator_edges_into_genesis_share", "{:.3f}"),
    ("scp_relevant.validator_genesis_followee_frac_p50", "{:.3f}"),
    ("scp_relevant.validator_genesis_followee_frac_p90", "{:.3f}"),
    ("artifacts.top_target_sole_follower_share", "{:.3f}"),
    ("eigentrust_relevant.pretrust_in_degree_share", "{:.3f}"),
    ("signed.negative_edge_fraction", "{:.3f}"),
    ("signed.mutual_same_sign_fraction", "{:.3f}"),
]


def get(obj, dotted):
    cur = obj
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def fmt(val, spec):
    if val is None:
        return "-"
    if isinstance(val, bool):
        return str(val)
    if isinstance(val, (int, float)):
        if spec == "{}" and isinstance(val, float) and not val.is_integer():
            return f"{val:.2f}"
        return spec.format(val)
    return str(val)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("target")
    ap.add_argument("generated")
    ap.add_argument("--keys", nargs="*", help="override dotted invariant keys")
    args = ap.parse_args()

    target = json.loads(Path(args.target).read_text(encoding="utf-8"))
    gen = json.loads(Path(args.generated).read_text(encoding="utf-8"))
    keys = [(k, "{}") for k in args.keys] if args.keys else DEFAULT_KEYS

    w = max(len(k) for k, _ in keys)
    print(f"{'invariant'.ljust(w)}  {'target':>14}  {'generated':>14}  {'ratio/gen-target':>16}")
    for key, spec in keys:
        tv = get(target, key)
        gv = get(gen, key)
        ts = fmt(tv, spec)
        gs = fmt(gv, spec)
        rel = ""
        if isinstance(tv, (int, float)) and isinstance(gv, (int, float)):
            if tv == 0:
                rel = "inf" if gv else "0"
            else:
                rel = f"{(gv - tv) / abs(tv):+.2f}"
        print(f"{key.ljust(w)}  {ts:>14}  {gs:>14}  {rel:>16}")


if __name__ == "__main__":
    main()
