#!/usr/bin/env python3
"""Sweep generator parameters/seeds and measure SCP + EigenTrust outcomes.

Examples
--------
Sweep one knob across 5 seeds on the calibrated Epinions preset:

    python3 scripts/benchmark.py --preset epinions-trust --nodes 1500 \\
        --seeds 5 --sweep "p_out_one=0.2,0.4;reciprocity=0.1,0.5" \\
        --out /tmp/bench.csv

    python3 scripts/benchmark.py --preset fedi-mastodon --nodes 1000 \\
        --seeds 3 --sweep "homophily=0.6,0.9;sybil_frac=0,0.05" \\
        --out /tmp/bench-fedi.csv

Output: one CSV row per (parameter combination x seed) with SCP and EigenTrust
metrics. Standard library only.
"""

from __future__ import annotations

import argparse
import csv
import statistics
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import analyze_metrics as am
import generate_graph as gg
from profile_graph import load_edges, load_truth_roles


def parse_sweep(spec):
    """'a=1,2;b=x,y' -> [('a',['1','2']), ('b',['x','y'])]"""
    out = []
    if not spec:
        return out
    for part in spec.split(";"):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise SystemExit(f"bad --sweep entry {part!r}; expected name=v1,v2")
        name, vals = part.split("=", 1)
        name = name.strip()
        values = [v.strip() for v in vals.split(",") if v.strip() != ""]
        if name not in gg.BASE_DEFAULTS:
            raise SystemExit(f"unknown parameter {name!r}")
        out.append((name, values))
    return out


def cast_like(name, raw):
    base = gg.BASE_DEFAULTS[name]
    if isinstance(base, bool):
        return raw.lower() in ("1", "true", "yes", "on")
    if isinstance(base, int):
        return int(raw)
    if isinstance(base, float):
        return float(raw)
    return raw


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--preset", choices=["none", *gg.PRESETS.keys()], default="typical-social")
    ap.add_argument("--nodes", type=int, default=1500)
    ap.add_argument("--seeds", type=int, default=10,
                    help="number of seeds per sweep cell (default 10)")
    ap.add_argument("--seed-start", type=int, default=1)
    ap.add_argument("--sweep", default="", help="semicolon-separated name=v1,v2 knobs")
    ap.add_argument("--set", dest="sets", action="append", default=[],
                    help="fixed override name=value (repeatable)")
    ap.add_argument("--scp-threshold", default="2/3")
    ap.add_argument("--genesis-size", type=int, default=20)
    ap.add_argument("--eigentrust-alpha", type=float, default=0.15)
    ap.add_argument("--pretrust-size", type=int, default=20)
    ap.add_argument("--scp-include-sybils", action="store_true",
                    help="let sybils participate in SCP (default oracle-excludes them when truth is present)")
    ap.add_argument("--out", required=True, help="output results CSV")
    args = ap.parse_args()

    sweep = parse_sweep(args.sweep)
    fixed = {}
    for item in args.sets:
        if "=" not in item:
            raise SystemExit(f"bad --set {item!r}")
        k, v = item.split("=", 1)
        k = k.strip()
        if k not in gg.BASE_DEFAULTS:
            raise SystemExit(f"unknown parameter {k!r}")
        fixed[k] = cast_like(k, v.strip())

    combos = [{}]
    for name, values in sweep:
        combos = [
            {**c, name: cast_like(name, v)}
            for c in combos for v in values
        ]

    param_keys = [k for k in gg.BASE_DEFAULTS
                  if k not in ("out", "nodes_out", "truth_out")]
    analysis_keys = ["scp_threshold", "genesis_size", "eigentrust_alpha", "pretrust_size"]
    metric_keys = [
        "nodes", "edges", "sybil_nodes",
        "scp_sybil_mode", "scp_excluded_nodes", "scp_validators", "scp_validator_fraction", "scp_validator_edges",
        "scp_validator_mean_out", "scp_validator_frac_out_1",
        "scp_validator_frac_out_le_2",
        "scp_quorum_found", "scp_tier1_size", "scp_tier1_wave", "scp_tier2_size",
        "scp_agreed_fraction", "scp_final_yes", "scp_holdouts", "scp_num_waves",
        "scp_closed_dyads", "scp_disjoint_quorum_witness",
        "eig_top1_share", "eig_top10_share", "eig_gini", "eig_iterations",
        "eig_converged", "eig_sybil_share", "eig_sybil_top10_count",
    ]
    sweep_names = [name for name, _ in sweep]
    fieldnames = ["preset", "seed", *sweep_names, *param_keys, *analysis_keys, *metric_keys]
    out_rows = []
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        for combo in combos:
            for s in range(args.seed_start, args.seed_start + args.seeds):
                params = dict(gg.BASE_DEFAULTS)
                if args.preset != "none":
                    params.update(gg.PRESETS[args.preset])
                params.update(fixed)
                params.update(combo)
                if "nodes" not in combo and "nodes" not in fixed:
                    params["nodes"] = args.nodes
                params["seed"] = s
                edges_path = td / "edges.csv"
                truth_path = td / "truth.csv"
                params["out"] = str(edges_path)
                params["nodes_out"] = None
                params["truth_out"] = str(truth_path)
                params["preset"] = args.preset
                ns = argparse.Namespace(**params)
                try:
                    gg.validate_params(vars(ns))
                except ValueError as exc:
                    raise SystemExit(f"invalid parameters for seed {s}: {exc}")
                gg.generate(ns)

                edges_map, _, _ = load_edges(str(edges_path), None, None, None)
                roles = load_truth_roles(str(truth_path))
                result = am.analyze_graph(
                    list(edges_map.keys()), list(roles.keys()), roles,
                    scp_threshold=args.scp_threshold,
                    genesis_size=args.genesis_size,
                    eigentrust_alpha=args.eigentrust_alpha,
                    pretrust_size=args.pretrust_size,
                    scp_include_sybils=args.scp_include_sybils,
                )
                s_ = result["scp"]
                e = result["eigentrust"]
                row = {
                    "preset": args.preset,
                    "seed": s,
                    **{name: params[name] for name in param_keys},
                    "scp_threshold": args.scp_threshold,
                    "genesis_size": args.genesis_size,
                    "eigentrust_alpha": args.eigentrust_alpha,
                    "pretrust_size": args.pretrust_size,
                    "nodes": result["nodes"],
                    "edges": result["edges"],
                    "sybil_nodes": sum(1 for r in roles.values() if r == "sybil"),
                    "scp_sybil_mode": s_.get("sybil_mode", ""),
                    "scp_excluded_nodes": s_.get("excluded_nodes", 0),
                    "scp_validators": s_["validators"],
                    "scp_validator_fraction": round(s_["validator_fraction"], 4),
                    "scp_validator_edges": s_["validator_edges"],
                    "scp_validator_mean_out": round(s_["validator_mean_out"], 4),
                    "scp_validator_frac_out_1": round(s_["validator_frac_out_1"], 4),
                    "scp_validator_frac_out_le_2": round(s_["validator_frac_out_le_2"], 4),
                    "scp_quorum_found": s_["quorum_found"],
                    "scp_tier1_size": s_["tier1_size"],
                    "scp_tier1_wave": s_["tier1_wave"],
                    "scp_tier2_size": s_["tier2_size"],
                    "scp_agreed_fraction": round(s_["agreed_fraction"], 4),
                    "scp_final_yes": s_["final_yes"],
                    "scp_holdouts": s_["holdouts"],
                    "scp_num_waves": s_["num_waves"],
                    "scp_closed_dyads": s_["closed_dyads"],
                    "scp_disjoint_quorum_witness": s_["disjoint_quorum_witness"],
                    "eig_top1_share": round(e["top1_share"], 5),
                    "eig_top10_share": round(e["top10_share"], 5),
                    "eig_gini": round(e["gini"], 4),
                    "eig_iterations": e["iterations"],
                    "eig_converged": e["converged"],
                    "eig_sybil_share": round(e.get("sybil_trust_share", 0.0), 5),
                    "eig_sybil_top10_count": e.get("sybil_top10_count", 0),
                }
                out_rows.append(row)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(out_rows)
    print(f"wrote {len(out_rows)} rows -> {out_path}")

    # Aggregate summary across seeds per sweep cell
    groups = {}
    for row in out_rows:
        key = tuple(row[name] for name in sweep_names) if sweep_names else ()
        groups.setdefault(key, []).append(row)
    summary_path = out_path.with_name(out_path.stem + ".summary.csv")
    summary_fields = [
        *sweep_names, "runs", "scp_quorum_found_rate",
        "scp_agreed_fraction_mean", "scp_agreed_fraction_median",
        "scp_agreed_fraction_iqr", "scp_holdouts_mean", "scp_holdouts_median",
        "scp_tier1_wave_median", "scp_num_waves_mean",
        "eig_top10_share_mean", "eig_gini_mean", "eig_sybil_share_mean",
    ]
    with summary_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=summary_fields, extrasaction="ignore")
        writer.writeheader()
        for key, rows in groups.items():
            def col(name):
                return [r[name] for r in rows]
            def mean_of(name):
                vals = [v for v in col(name) if v is not None]
                return round(statistics.mean(vals), 5) if vals else ""
            def median_of(name):
                vals = [v for v in col(name) if v is not None]
                return round(statistics.median(vals), 5) if vals else ""
            agreed = sorted(r["scp_agreed_fraction"] for r in rows)
            n = len(agreed)
            q25 = agreed[int(0.25 * (n - 1))]
            q75 = agreed[int(0.75 * (n - 1))]
            tier1 = [r["scp_tier1_wave"] for r in rows if r["scp_tier1_wave"] is not None]
            qfound = sum(1 for r in rows if r["scp_quorum_found"])
            srow = {
                **{name: key[i] for i, name in enumerate(sweep_names)},
                "runs": n,
                "scp_quorum_found_rate": round(qfound / n, 3) if n else 0,
                "scp_agreed_fraction_mean": round(statistics.mean(agreed), 4) if n else "",
                "scp_agreed_fraction_median": round(statistics.median(agreed), 4) if n else "",
                "scp_agreed_fraction_iqr": round(q75 - q25, 4) if n else "",
                "scp_holdouts_mean": mean_of("scp_holdouts"),
                "scp_holdouts_median": median_of("scp_holdouts"),
                "scp_tier1_wave_median": round(statistics.median(tier1), 2) if tier1 else "",
                "scp_num_waves_mean": mean_of("scp_num_waves"),
                "eig_top10_share_mean": mean_of("eig_top10_share"),
                "eig_gini_mean": mean_of("eig_gini"),
                "eig_sybil_share_mean": mean_of("eig_sybil_share"),
            }
            writer.writerow(srow)
    print(f"wrote summary ({len(groups)} cells) -> {summary_path}")


if __name__ == "__main__":
    main()
