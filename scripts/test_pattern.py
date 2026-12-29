#!/usr/bin/env python3
"""Regression / validation tests for the pattern toolkit (stdlib only).

Run:  python3 scripts/test_pattern.py
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import analyze_metrics as am
import generate_graph as gg
import profile_graph as pg

NODE = shutil.which("node")


def _run_gen(params, td):
    p = dict(gg.BASE_DEFAULTS)
    p.update(params)
    if "sybil_frac" not in params:
        p["sybil_frac"] = 0.0
    if not p.get("out"):
        p["out"] = str(Path(td) / "e.csv")
    if not p.get("truth_out"):
        p["truth_out"] = str(Path(td) / "t.csv")
    p["nodes_out"] = None
    gg.generate(argparse.Namespace(**p))
    return p


class ProfilerTests(unittest.TestCase):
    def test_gini(self):
        self.assertAlmostEqual(pg.gini([0, 0, 1, 3]), 0.625)
        self.assertEqual(pg.gini([]), 0.0)
        self.assertEqual(pg.gini([0, 0]), 0.0)

    def test_powerlaw_ties_not_dropped(self):
        vals = [1] * 100 + [2] * 30 + [3] * 20
        res = pg.fit_powerlaw_tail(vals, min_tail=50)
        self.assertEqual(res["xmin"], 1)
        self.assertEqual(res["n_tail"], 150)
        self.assertEqual(res["method"], "discrete_mle")
        self.assertIsNotNone(res["alpha_se"])
        self.assertLessEqual(res["ci95"][0], res["alpha"])
        self.assertGreaterEqual(res["ci95"][1], res["alpha"])

    def test_clustering_exact(self):
        edges = {("a", "b"): None, ("b", "c"): None, ("c", "a"): None}
        p = pg.profile(edges, ["d"], 0)
        self.assertAlmostEqual(p["closure"]["transitivity"], 1.0)
        self.assertAlmostEqual(p["closure"]["avg_local_clustering"], 1.0)
        self.assertTrue(p["closure"]["clustering_exact"])
        self.assertIn("2", p["closure"]["clustering_by_degree"])
        self.assertEqual(p["sampling_frame"], "full_universe")
        self.assertEqual(p["populations"]["isolate_fraction"], 0.25)

    def test_modularity_known(self):
        und = [[1], [0], [3], [2]]
        self.assertAlmostEqual(pg.modularity(4, und, [0, 0, 1, 1]), 0.5)

    def test_spectral_gap_giant_component(self):
        # two disjoint K2 components: giant component is a single K2; gap is 0
        und = [[1], [0], [3], [2]]
        sg = pg.spectral_gap_stats(4, und, [0, 1])
        self.assertAlmostEqual(sg["value"], 0.0, places=6)
        # triangle has eigenvalues 1,-1/2,-1/2 -> gap 1 - 1/2 = 0.5
        tri = [[1, 2], [0, 2], [0, 1]]
        sg2 = pg.spectral_gap_stats(3, tri, [0, 1, 2])
        self.assertAlmostEqual(sg2["value"], 0.5, places=4)

    def test_communities_exclude_isolates_from_active_count(self):
        edges = {("a", "b"): None, ("b", "c"): None, ("c", "a"): None}
        p = pg.profile(edges, ["x", "y", "z"], 0)
        self.assertEqual(p["communities"]["count"], 4)
        self.assertEqual(p["communities"]["active_count"], 1)
        self.assertEqual(p["communities"]["active_sizes_top5"], [3])

    def test_self_loops_counted_and_dropped(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "e.csv"
            path.write_text("source,target\na,b\na,a\nb,a\n", encoding="utf-8")
            em, dup, loops = pg.load_edges(str(path), None, None, None)
            self.assertEqual(loops, 1)
            self.assertEqual(len(em), 2)
            p = pg.profile(em, [], dup, self_loops=loops)
            self.assertEqual(p["self_loops"], 1)
            self.assertEqual(p["edges"], 2)

    def test_signed_profile(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "signed.csv"
            path.write_text(
                "source,target,sign\n"
                "a,b,1\n"
                "b,a,1\n"
                "c,d,-1\n"
                "d,c,-1\n"
                "a,c,-1\n"
                "c,a,1\n",
                encoding="utf-8",
            )
            em, signs, dup, loops = pg.load_signed_edges(str(path), None, None, "sign")
            p = pg.profile(em, [], dup, edge_signs=signs)
            s = p["signed"]
            self.assertEqual(s["edges"], 6)
            self.assertEqual(s["negative_edges"], 3)
            self.assertAlmostEqual(s["negative_edge_fraction"], 0.5)
            self.assertEqual(s["mutual_pairs"], 3)
            self.assertEqual(s["mutual_both_positive_pairs"], 1)
            self.assertEqual(s["mutual_both_negative_pairs"], 1)
            self.assertEqual(s["mutual_mixed_pairs"], 1)
            self.assertAlmostEqual(s["mutual_same_sign_fraction"], 2 / 3)
            self.assertAlmostEqual(s["negative_edge_fraction_mutual"], 0.5)
            self.assertEqual(p["signed"]["max_negative_in_degree"], 2)

    def test_overlap_invariants_present(self):
        with tempfile.TemporaryDirectory() as td:
            _run_gen({"nodes": 300, "seed": 3, "isolate_frac": 0.2}, td)
            em, dup, loops = pg.load_edges(str(Path(td) / "e.csv"), None, None, None)
            nodes = pg.load_nodes(str(Path(td) / "t.csv"), "id")
            p = pg.profile(em, nodes, dup, self_loops=loops)
            s = p["scp_relevant"]
            for key in (
                "validator_edges_into_genesis_share",
                "validator_genesis_followee_frac_p50",
                "validator_genesis_followee_frac_p90",
                "validator_out_histogram",
                "validator_out_modes_top5",
                "validator_frac_orig_out_1",
                "validator_pruned_from_gt1_to_1",
            ):
                self.assertIn(key, s)
            self.assertIn("top_target_sole_followers", p["artifacts"])
            self.assertIn("pretrust_in_degree_share", p["eigentrust_relevant"])
            self.assertEqual(p["sampling_frame"], "full_universe")


class GeneratorTests(unittest.TestCase):
    def test_default_preset_and_sybil_stress(self):
        self.assertGreater(gg.BASE_DEFAULTS["sybil_frac"], 1.0)
        self.assertIn("typical-social", gg.PRESETS)
        self.assertIn("sybil-stress", gg.PRESETS)
        merged = dict(gg.BASE_DEFAULTS)
        merged.update(gg.PRESETS["typical-social"])
        self.assertEqual(merged["sybil_frac"], 0.0)  # honest structural baseline
        with tempfile.TemporaryDirectory() as td:
            td2 = tempfile.mkdtemp()
            p = dict(gg.BASE_DEFAULTS)
            p.update(gg.PRESETS["sybil-stress"])
            p.update(nodes=100, seed=3, out=str(Path(td2) / "e.csv"),
                     truth_out=str(Path(td2) / "t.csv"), nodes_out=None)
            gg.validate_params(p)
            gg.generate(argparse.Namespace(**p))
            roles = pg.load_truth_roles(str(Path(td2) / "t.csv"))
            syb = sum(1 for r in roles.values() if r == "sybil")
            honest = sum(1 for r in roles.values() if r != "sybil")
            self.assertGreater(syb, honest)
            shutil.rmtree(td2)

    def test_scp_excludes_sybils(self):
        with tempfile.TemporaryDirectory() as td:
            td2 = tempfile.mkdtemp()
            p = dict(gg.BASE_DEFAULTS)
            p.update(gg.PRESETS["sybil-stress"])
            p.update(nodes=160, seed=4, out=str(Path(td2) / "e.csv"),
                     truth_out=str(Path(td2) / "t.csv"), nodes_out=None)
            gg.generate(argparse.Namespace(**p))
            roles = pg.load_truth_roles(str(Path(td2) / "t.csv"))
            em, _, _ = pg.load_edges(str(Path(td2) / "e.csv"), None, None, None)
            res = am.analyze_graph(list(em.keys()), list(roles.keys()), roles)
            syb = sum(1 for r in roles.values() if r == "sybil")
            self.assertGreater(syb, 0)
            self.assertEqual(res["scp"]["excluded_nodes"], syb)
            self.assertEqual(res["scp"]["sybil_mode"], "oracle_excluded")
            honest = len(roles) - syb
            self.assertLessEqual(res["scp"]["validators"], honest)
            self.assertLessEqual(res["scp"]["validator_fraction"], 1.0)
            # Non-oracle / participant mode includes sybils in SCP
            res_all = am.analyze_graph(list(em.keys()), list(roles.keys()), roles,
                                       scp_include_sybils=True)
            self.assertEqual(res_all["scp"]["sybil_mode"], "participant")
            self.assertEqual(res_all["scp"]["excluded_nodes"], 0)
            # EigenTrust still includes sybil accounts and reports capture
            self.assertIn("sybil_trust_share", res["eigentrust"])
            self.assertGreaterEqual(res["eigentrust"]["sybil_trust_share"], 0.0)
            shutil.rmtree(td2)

    def test_all_presets_generate(self):
        with tempfile.TemporaryDirectory() as td:
            for name in gg.PRESETS:
                td2 = tempfile.mkdtemp()
                p = dict(gg.BASE_DEFAULTS)
                p.update(gg.PRESETS[name])
                p.update(nodes=120, seed=2, out=str(Path(td2) / "e.csv"),
                         truth_out=str(Path(td2) / "t.csv"), nodes_out=None)
                gg.validate_params(p)
                gg.generate(argparse.Namespace(**p))
                em, dup, loops = pg.load_edges(str(Path(td2) / "e.csv"), None, None, None)
                self.assertGreater(len(em), 0, name)
                shutil.rmtree(td2)

    def test_validate_params(self):
        bad = dict(gg.BASE_DEFAULTS)
        bad.update(p_out_zero=0.6, p_out_one=0.5)
        with self.assertRaises(ValueError):
            gg.validate_params(bad)
        bad = dict(gg.BASE_DEFAULTS)
        bad.update(closure=0.6, reciprocity=0.6)
        with self.assertRaises(ValueError):
            gg.validate_params(bad)

    def test_mutualize_preserves_out_degree(self):
        with tempfile.TemporaryDirectory() as td:
            outs = []
            for mf in (0.0, 0.9):
                td2 = tempfile.mkdtemp()
                _run_gen({"nodes": 400, "seed": 5, "mutualize_frac": mf,
                          "p_out_zero": 0.1, "p_out_one": 0.15}, td2)
                em, _, _ = pg.load_edges(str(Path(td2) / "e.csv"), None, None, None)
                nodes = pg.load_nodes(str(Path(td2) / "t.csv"), "id")
                p = pg.profile(em, nodes, 0)
                out_hist = {}
                for u, v in em:
                    out_hist[u] = out_hist.get(u, 0) + 1
                out_deg_sorted = sorted(out_hist.get(x, 0) for x in nodes)
                outs.append((out_deg_sorted, p))
                shutil.rmtree(td2)
            self.assertEqual(outs[0][0], outs[1][0])
            self.assertGreater(
                outs[1][1]["populations"]["mutual_edge_fraction"],
                outs[0][1]["populations"]["mutual_edge_fraction"],
            )

    def test_utility_leaves_receive_no_edges(self):
        with tempfile.TemporaryDirectory() as td:
            _run_gen({
                "nodes": 500, "seed": 7, "isolate_frac": 0.5,
                "utility_hubs": 1, "utility_leaf_frac": 0.3,
                "utility_hub_boost": 20.0, "in_alpha": 2.9,
                "p_out_zero": 0.133, "p_out_one": 0.113,
                "out_median": 10, "out_sigma": 0.9,
                "closure": 0.25, "reciprocity": 0.75,
            }, td)
            roles = pg.load_truth_roles(str(Path(td) / "t.csv"))
            em, _, _ = pg.load_edges(str(Path(td) / "e.csv"), None, None, None)
            in_deg = {}
            for u, v in em:
                in_deg[v] = in_deg.get(v, 0) + 1
            leaves = [i for i, r in roles.items() if r == "utility_leaf"]
            self.assertGreater(len(leaves), 0)
            self.assertTrue(all(in_deg.get(x, 0) == 0 for x in leaves))

    def test_sybil_inflow_is_additive_and_preserves_honest_base(self):
        with tempfile.TemporaryDirectory() as td:
            td_base = tempfile.mkdtemp()
            _run_gen({"nodes": 400, "seed": 11, "sybil_frac": 0.0}, td_base)
            base_roles = pg.load_truth_roles(str(Path(td_base) / "t.csv"))
            base_edges, _, _ = pg.load_edges(str(Path(td_base) / "e.csv"), None, None, None)
            base_honest = set(base_edges.keys())
            reports = []
            for inflow in (0.0, 0.2):
                td2 = tempfile.mkdtemp()
                _run_gen({"nodes": 400, "seed": 11, "sybil_frac": 0.05,
                          "sybil_strategy": "clique",
                          "sybil_inflow_frac": inflow}, td2)
                roles = pg.load_truth_roles(str(Path(td2) / "t.csv"))
                syb = {i for i, r in roles.items() if r == "sybil"}
                em, _, _ = pg.load_edges(str(Path(td2) / "e.csv"), None, None, None)
                honest_edges = {(u, v) for (u, v) in em if u not in syb and v not in syb}
                inflow_edges = sum(1 for (u, v) in em if u not in syb and v in syb)
                reports.append((inflow_edges, honest_edges))
                shutil.rmtree(td2)
            self.assertEqual(reports[0][0], 0)
            self.assertGreater(reports[1][0], 0)
            self.assertEqual(reports[0][1], base_honest)
            self.assertEqual(reports[1][1], base_honest)
            shutil.rmtree(td_base)

    def test_template_overlap_and_mode(self):
        with tempfile.TemporaryDirectory() as td:
            base = dict(nodes=600, seed=3, isolate_frac=0.3, p_out_zero=0.1,
                        p_out_one=0.1, out_median=8, communities=5,
                        closure=0.2, reciprocity=0.5)
            _run_gen(base, td)
            em, dup, loops = pg.load_edges(str(Path(td) / "e.csv"), None, None, None)
            nodes = pg.load_nodes(str(Path(td) / "t.csv"), "id")
            p0 = pg.profile(em, nodes, dup, self_loops=loops)
            td2 = tempfile.mkdtemp()
            _run_gen(dict(base, template_frac=0.3, template_size=10,
                          template_pool_k=14, template_jitter_frac=0.05), td2)
            em2, dup2, loops2 = pg.load_edges(str(Path(td2) / "e.csv"), None, None, None)
            nodes2 = pg.load_nodes(str(Path(td2) / "t.csv"), "id")
            p1 = pg.profile(em2, nodes2, dup2, self_loops=loops2)
            s0, s1 = p0["scp_relevant"], p1["scp_relevant"]
            self.assertGreater(s1["validator_edges_into_genesis_share"],
                               s0["validator_edges_into_genesis_share"])
            self.assertGreater(s1["validator_genesis_followee_frac_p50"],
                               s0["validator_genesis_followee_frac_p50"])
            tmpl_hi = sum(s1["validator_out_histogram"].get(str(d), 0) for d in (8, 9, 10))
            base_hi = sum(s0["validator_out_histogram"].get(str(d), 0) for d in (8, 9, 10))
            self.assertGreater(tmpl_hi, base_hi + 50)
            shutil.rmtree(td2)

    def test_unfollowed_sources(self):
        with tempfile.TemporaryDirectory() as td:
            base = dict(nodes=500, seed=4, isolate_frac=0.0, p_out_zero=0.1,
                        p_out_one=0.2, out_median=6, communities=5,
                        closure=0.1, reciprocity=0.3)
            _run_gen(base, td)
            em, dup, loops = pg.load_edges(str(Path(td) / "e.csv"), None, None, None)
            nodes = pg.load_nodes(str(Path(td) / "t.csv"), "id")
            p0 = pg.profile(em, nodes, dup, self_loops=loops)
            td2 = tempfile.mkdtemp()
            _run_gen(dict(base, p_unfollowed=0.25), td2)
            em2, dup2, loops2 = pg.load_edges(str(Path(td2) / "e.csv"), None, None, None)
            nodes2 = pg.load_nodes(str(Path(td2) / "t.csv"), "id")
            p1 = pg.profile(em2, nodes2, dup2, self_loops=loops2)
            self.assertGreater(p1["populations"]["source_fraction"],
                               p0["populations"]["source_fraction"] + 0.05)
            shutil.rmtree(td2)

    def test_out_degree_mode(self):
        with tempfile.TemporaryDirectory() as td:
            _run_gen(dict(nodes=300, seed=5, isolate_frac=0.0,
                          p_out_zero=0.0, p_out_one=0.0, out_median=60,
                          out_mode_degree=7, out_mode_frac=0.5), td)
            em, dup, loops = pg.load_edges(str(Path(td) / "e.csv"), None, None, None)
            nodes = pg.load_nodes(str(Path(td) / "t.csv"), "id")
            out_deg = {}
            for u, v in em:
                out_deg[u] = out_deg.get(u, 0) + 1
            hist = {}
            for uid in nodes:
                d = out_deg.get(uid, 0)
                hist[d] = hist.get(d, 0) + 1
            self.assertGreater(hist.get(7, 0), 100)

    def test_symmetric_pair_mode(self):
        with tempfile.TemporaryDirectory() as td:
            base = dict(nodes=500, seed=6, isolate_frac=0.0, p_out_zero=0.125,
                        p_out_one=0.3, out_median=6, communities=10,
                        homophily=0.45, closure=0.05, reciprocity=0.2)
            _run_gen(base, td)
            em, dup, loops = pg.load_edges(str(Path(td) / "e.csv"), None, None, None)
            nodes = pg.load_nodes(str(Path(td) / "t.csv"), "id")
            p0 = pg.profile(em, nodes, dup, self_loops=loops)
            td2 = tempfile.mkdtemp()
            _run_gen(dict(base, symmetric_frac=0.95), td2)
            em2, dup2, loops2 = pg.load_edges(str(Path(td2) / "e.csv"), None, None, None)
            nodes2 = pg.load_nodes(str(Path(td2) / "t.csv"), "id")
            p1 = pg.profile(em2, nodes2, dup2, self_loops=loops2)
            self.assertGreater(p1["populations"]["mutual_edge_fraction"],
                               p0["populations"]["mutual_edge_fraction"] + 0.35)
            self.assertGreater(p1["populations"]["reciprocity_undirected"],
                               p0["populations"]["reciprocity_undirected"] + 0.3)
            self.assertAlmostEqual(p1["degrees"]["out"]["frac_one"],
                                   p0["degrees"]["out"]["frac_one"], places=2)
            self.assertAlmostEqual(p1["degrees"]["out"]["frac_zero"],
                                   p0["degrees"]["out"]["frac_zero"], places=2)
            shutil.rmtree(td2)



    def test_local_closure_improves_clustering_without_degree_changes(self):
        with tempfile.TemporaryDirectory() as td:
            base = dict(nodes=500, seed=12, isolate_frac=0.0,
                        p_out_zero=0.2, p_out_one=0.35, out_median=6,
                        communities=20, homophily=0.5, closure=0.02,
                        reciprocity=0.4)
            _run_gen(base, td)
            em, dup, loops = pg.load_edges(str(Path(td) / "e.csv"), None, None, None)
            nodes = pg.load_nodes(str(Path(td) / "t.csv"), "id")
            p0 = pg.profile(em, nodes, dup, self_loops=loops)
            td2 = tempfile.mkdtemp()
            _run_gen(dict(base, local_closure_frac=1.0), td2)
            em2, dup2, loops2 = pg.load_edges(str(Path(td2) / "e.csv"), None, None, None)
            nodes2 = pg.load_nodes(str(Path(td2) / "t.csv"), "id")
            p1 = pg.profile(em2, nodes2, dup2, self_loops=loops2)
            self.assertGreater(p1["closure"]["avg_local_clustering"],
                               p0["closure"]["avg_local_clustering"] + 0.01)
            self.assertEqual(p0["degrees"]["out"]["histogram"],
                             p1["degrees"]["out"]["histogram"])
            self.assertEqual(p0["edges"], p1["edges"])
            shutil.rmtree(td2)

    def test_temporal_burst_and_age_attachment(self):
        with tempfile.TemporaryDirectory() as td:
            base = dict(nodes=600, seed=13, isolate_frac=0.1,
                        p_out_zero=0.1, p_out_one=0.1, out_median=6,
                        communities=10, closure=0.1, reciprocity=0.3,
                        timestamps=True, span_days=120, edge_delay_days=20)
            _run_gen(base, td)
            em, dup, loops = pg.load_edges(str(Path(td) / "e.csv"), None, None, None)
            nodes = pg.load_nodes(str(Path(td) / "t.csv"), "id")
            p0 = pg.profile(em, nodes, dup, self_loops=loops)
            td2 = tempfile.mkdtemp()
            _run_gen(dict(base, edge_burst_frac=0.6, burst_days=3), td2)
            em2, dup2, loops2 = pg.load_edges(str(Path(td2) / "e.csv"), None, None, None)
            nodes2 = pg.load_nodes(str(Path(td2) / "t.csv"), "id")
            p1 = pg.profile(em2, nodes2, dup2, self_loops=loops2)
            self.assertGreater(p1["temporal"]["busiest_day_share"],
                               p0["temporal"]["busiest_day_share"] * 1.2)
            self.assertGreater(p1["temporal"]["daily_gini"],
                               p0["temporal"]["daily_gini"])
            shutil.rmtree(td2)
        # age attachment shifts in-degree toward older (lower-index) accounts
        with tempfile.TemporaryDirectory() as td:
            def early_share(age):
                td2 = tempfile.mkdtemp()
                _run_gen(dict(nodes=500, seed=14, isolate_frac=0.0,
                              p_out_zero=0.1, p_out_one=0.2, out_median=8,
                              communities=10, homophily=0.5, closure=0.1,
                              reciprocity=0.3, age_attachment=age), td2)
                # truth ids list order is account index; load roles file ids
                ids = pg.load_nodes(str(Path(td2) / "t.csv"), "id")
                em, _, _ = pg.load_edges(str(Path(td2) / "e.csv"), None, None, None)
                idx = {x: i for i, x in enumerate(ids)}
                indeg = {}
                for u, v in em:
                    indeg[idx[v]] = indeg.get(idx[v], 0) + 1
                n = len(ids)
                first = sum(indeg.get(i, 0) for i in range(n // 4))
                last = sum(indeg.get(i, 0) for i in range(3 * n // 4, n))
                shutil.rmtree(td2)
                return first / max(1, last)
            self.assertGreater(early_share(2.0), early_share(0.0) * 1.5)

    def test_signed_generator_output(self):
        with tempfile.TemporaryDirectory() as td:
            td2 = tempfile.mkdtemp()
            _run_gen(dict(nodes=500, seed=15, isolate_frac=0.0,
                          p_out_zero=0.1, p_out_one=0.3, out_median=6,
                          communities=10, closure=0.1, reciprocity=0.4,
                          negative_oneway_frac=0.2,
                          negative_mutual_pair_frac=0.02,
                          negative_mutual_mixed_frac=0.02), td2)
            path = str(Path(td2) / "e.csv")
            with open(path) as fh:
                self.assertEqual(fh.readline().strip(), "source,target,sign")
            em, signs, dup, loops = pg.load_signed_edges(path, None, None, "sign")
            prof = pg.profile(em, [], dup, edge_signs=signs)
            sg = prof["signed"]
            self.assertGreater(sg["negative_edge_fraction"], 0.05)
            self.assertLess(sg["negative_edge_fraction"], 0.35)
            self.assertGreater(sg["mutual_same_sign_fraction"], 0.9)
            self.assertGreater(sg["mutual_both_negative_pairs"], 0)
            shutil.rmtree(td2)

class AnalyzerTests(unittest.TestCase):
    def test_scp_cycle_and_quorum(self):
        # 0->1->2->3->0, all out-degree 1; genesis top-2 by id tie = 0,1
        out = [{1}, {2}, {3}, {0}]
        inn = [{3}, {0}, {1}, {2}]
        s = am.analyze_scp(out, inn, "2/3", 2, ids=["a", "b", "c", "d"])
        self.assertEqual(s["validators"], 4)
        self.assertEqual(s["waves"], [1, 1])
        self.assertEqual(s["final_yes"], 4)
        self.assertTrue(s["quorum_found"])
        self.assertEqual(s["tier1_wave"], 2)
        self.assertEqual(s["tier1_size"], 4)
        self.assertEqual(s["holdouts"], 0)

    def test_scp_zero_genesis_and_closed_dyad(self):
        out = [{1}, {0}]
        inn = [{1}, {0}]
        s0 = am.analyze_scp(out, inn, "2/3", 0)
        self.assertEqual(s0["final_yes"], 0)
        s = am.analyze_scp(out, inn, "2/3", 1, ids=["a", "b"])
        self.assertEqual(s["closed_dyads"], 1)
        self.assertEqual(s["final_yes"], 2)
        self.assertTrue(s["quorum_found"])

    def test_canonical_tie_break_by_external_id(self):
        # edges inserted in different order with tied in-degrees
        pairs = [("n3", "n1"), ("n1", "n2"), ("n2", "n3"), ("n3", "n4")]
        a = am.analyze_graph(pairs, scp_threshold="2/3", genesis_size=1)
        b = am.analyze_graph(list(reversed(pairs)), scp_threshold="2/3", genesis_size=1)
        self.assertEqual(a["scp"]["waves"], b["scp"]["waves"])
        self.assertEqual(a["scp"]["final_yes"], b["scp"]["final_yes"])

    def test_pretrust_ranking_ignores_sybil_edges(self):
        # honest 0(a) <-> 1(b); sybils 2,3 follow honest 1 so 1 has higher raw
        # in-degree, but non-sybil popularity is tied 1 vs 1 and id "a" wins.
        out = [{1}, {0}, {1}, {1}]
        inn = [{1}, {0, 2, 3}, set(), set()]
        et = am.analyze_eigentrust(out, inn, alpha=0.15, pretrust_size=1,
                                   sybil_nodes=[2, 3], ids=["a", "b", "s1", "s2"])
        self.assertEqual(et["pretrust_nodes"], [0])

    def test_sybil_pov_share_formula_matches_direct_pov(self):
        with tempfile.TemporaryDirectory() as td:
            td2 = tempfile.mkdtemp()
            p = dict(gg.BASE_DEFAULTS)
            p.update(gg.PRESETS["typical-social"])
            p.update(nodes=140, seed=33, sybil_frac=0.8,
                     sybil_strategy="clique", sybil_inflow_frac=0.25,
                     out=str(Path(td2) / "e.csv"),
                     truth_out=str(Path(td2) / "t.csv"), nodes_out=None)
            gg.generate(argparse.Namespace(**p))
            roles = pg.load_truth_roles(str(Path(td2) / "t.csv"))
            em, _, _ = pg.load_edges(str(Path(td2) / "e.csv"), None, None, None)
            n, outs, ins, ids, idx = am.intern_graph(list(em.keys()), list(roles.keys()))
            syb = [idx[i] for i, r in roles.items() if r == "sybil" and i in idx]
            sh = am.analyze_sybil_pov_shares(outs, ins, syb, 0.15)
            honest = [i for i in range(n) if i not in set(syb)]
            for mode, key in (("followees", "followees"), ("self", "self")):
                for node in honest[:3]:
                    direct = am.analyze_eigentrust_pov(outs, ins, node, 0.15, mode, syb)
                    expected = sum(direct["scores"][u] for u in syb)
                    self.assertAlmostEqual(sh[key]["shares"][node], expected, places=7)
            self.assertLessEqual(sh["followees"]["catastrophic_count"], len(honest))
            self.assertLessEqual(sh["self"]["catastrophic_count"], len(honest))
            self.assertGreaterEqual(sh["followees"]["catastrophic_count"], 0)
            shutil.rmtree(td2)

    def test_eigentrust_simple(self):
        # two nodes trust each other; pretrust top by in-degree
        out = [{1}, {0}]
        inn = [{1}, {0}]
        et = am.analyze_eigentrust(out, inn, alpha=0.15, pretrust_size=1, ids=["a", "b"])
        self.assertAlmostEqual(sum(et["scores"]), 2 * 0.5, places=1)  # mass 1
        self.assertAlmostEqual(sum(et["scores"]), 1.0, places=6)
        self.assertTrue(et["converged"])
        pov = am.analyze_eigentrust_pov(out, inn, 0, alpha=0.15, mode="followees")
        self.assertAlmostEqual(sum(pov["scores"]), 1.0, places=6)
        self.assertGreater(pov["scores"][1], pov["scores"][0])

    def test_weighted_eigentrust_and_flow_attribution(self):
        # explicit 0->1, 1->0, 2->1; implicit 0->2 and 1->3; node 3 is sybil.
        out = [{1}, {0}, {1}, set()]
        inn = [{1}, {0, 2}, set(), set()]
        imp = [{2: 0.5}, {3: 0.5}, {}, {}]
        combined = am.combine_trust_weights(out, imp)
        et = am.analyze_eigentrust(
            out, inn, alpha=0.15, pretrust_size=1, pretrust_nodes=[0],
            sybil_nodes=[3], out_weights=combined, implicit_weights=imp,
        )
        self.assertTrue(et["converged"])
        self.assertAlmostEqual(sum(et["scores"]), 1.0, places=6)
        fa = et["flow_attribution"]
        self.assertAlmostEqual(fa["anchor_mass"] + fa["explicit_mass"]
                               + fa["implicit_mass"], 1.0, places=6)
        self.assertGreater(fa["implicit_mass"], 0.0)
        syb_chan = (fa["sybil_mass_anchor"] + fa["sybil_mass_explicit"]
                    + fa["sybil_mass_implicit"])
        self.assertAlmostEqual(syb_chan, et["sybil_trust_share"], places=6)
        self.assertAlmostEqual(fa["sybil_mass_anchor"], 0.0, places=9)
        self.assertGreater(fa["sybil_mass_implicit"], 0.0)
        # weighted node 0 splits 1:0.5 between 1 and 2, so 2 gets trust that it
        # would not get in the unweighted graph (where 0 only follows 1).
        base = am.analyze_eigentrust(out, inn, alpha=0.15, pretrust_size=1,
                                     pretrust_nodes=[0], sybil_nodes=[3])
        self.assertNotAlmostEqual(base["scores"][2], et["scores"][2], places=6)
        self.assertLess(et["sybil_trust_share"], 1.0)

    def test_weighted_pov_shares_match_direct(self):
        out = [{1, 2}, {0}, {0}, {1}]
        inn = [{1, 2}, {0, 3}, {0}, set()]
        imp = [{3: 0.4}, {}, {3: 1.0}, {}]
        combined = am.combine_trust_weights(out, imp)
        syb = [3]
        sh = am.analyze_sybil_pov_shares(out, inn, syb, 0.15,
                                         out_weights=combined)
        for node in (0, 1, 2):
            for mode, key in (("followees", "followees"), ("self", "self")):
                direct = am.analyze_eigentrust_pov(
                    out, inn, node, 0.15, mode, syb, out_weights=combined,
                )
                expected = sum(direct["scores"][u] for u in syb)
                self.assertAlmostEqual(sh[key]["shares"][node], expected, places=7)

    def test_dht_implicit_layer_budget_and_modes(self):
        n = 100
        # ring-like explicit graph, every node follows the next two
        out = [{(i + 1) % n, (i + 2) % n} for i in range(n)]
        out[0] = set()  # sink must stay dangling (no implicit row)
        syb = list(range(n - 50, n))
        layer = am.build_dht_implicit_layer(
            out, sybil_nodes=syb, share=0.2, degree=8,
            target_mode="uniform", seed=7,
        )
        self.assertEqual(len(layer["weights"]), n)
        self.assertEqual(layer["weights"][0], {})
        for i in range(1, n):
            row = layer["weights"][i]
            d = len(out[i])
            self.assertLessEqual(len(row), 8)
            self.assertGreater(len(row), 0)
            self.assertNotIn(i, row)
            imp_total = sum(row.values())
            self.assertAlmostEqual(imp_total / (d + imp_total), 0.2, places=9)
        # deterministic for the same seed
        layer2 = am.build_dht_implicit_layer(
            out, sybil_nodes=syb, share=0.2, degree=8,
            target_mode="uniform", seed=1,
        )
        layer3 = am.build_dht_implicit_layer(
            out, sybil_nodes=syb, share=0.2, degree=8,
            target_mode="uniform", seed=1,
        )
        self.assertEqual(layer2["weights"], layer3["weights"])
        # random weights keep the same per-row budget and stay positive
        layer_r = am.build_dht_implicit_layer(
            out, sybil_nodes=syb, share=0.2, degree=8,
            target_mode="uniform", weight_mode="random", seed=2,
        )
        for i in range(1, n):
            row = layer_r["weights"][i]
            d = len(out[i])
            self.assertTrue(all(w > 0 for w in row.values()))
            self.assertAlmostEqual(sum(row.values()) / (d + sum(row.values())), 0.2,
                                   places=9)
        # sybil-skewed observers sample sybils far more often; uniform tracks share
        self.assertAlmostEqual(layer["sybil_target_weight_share"], 0.5, delta=0.15)
        skew = am.build_dht_implicit_layer(
            out, sybil_nodes=syb, share=0.2, degree=8,
            target_mode="sybil-skew", sybil_multiplier=10.0,
            skew_fraction=1.0, seed=3,
        )
        self.assertEqual(skew["skewed_observers"], n - 1)
        self.assertGreater(skew["sybil_target_weight_share"], 0.75)
        self.assertGreater(skew["sybil_target_weight_share"],
                           layer["sybil_target_weight_share"] + 0.2)
        # half the observers skewed stays between uniform and full skew
        half = am.build_dht_implicit_layer(
            out, sybil_nodes=syb, share=0.2, degree=8,
            target_mode="sybil-skew", sybil_multiplier=10.0,
            skew_fraction=0.5, seed=4,
        )
        self.assertGreater(half["sybil_target_weight_share"],
                           layer["sybil_target_weight_share"])

        # β=1: explicit weight scale goes to zero, active rows only have implicit
        # targets, sinks still dangling; combined rows equal implicit rows.
        full = am.build_dht_implicit_layer(
            out, sybil_nodes=syb, share=1.0, degree=8,
            target_mode="uniform", seed=5,
        )
        self.assertEqual(full["explicit_scale"], 0.0)
        comb_full = am.combine_trust_weights(
            out, full["weights"], full["explicit_scale"])
        self.assertEqual(comb_full[0], {})
        for i in range(1, n):
            self.assertEqual(set(comb_full[i]), set(full["weights"][i]))
            self.assertAlmostEqual(
                sum(comb_full[i].values()), sum(full["weights"][i].values()))


    def test_analyze_graph_dht_ablation_and_pretrust(self):
        with tempfile.TemporaryDirectory() as td:
            _run_gen({
                "nodes": 180, "seed": 11, "sybil_frac": 0.5,
                "sybil_strategy": "clique", "sybil_cell_size": 10,
                "sybil_inflow_frac": 0.2,
            }, td)
            edges = list(pg.load_edges(str(Path(td) / "e.csv"), None, None, None)[0])
            roles = pg.load_truth_roles(str(Path(td) / "t.csv"))
            base = am.analyze_graph(edges, list(roles), roles, pov_sybil=True)
            dht_params = {"share": 0.1, "degree": 12, "target_mode": "uniform",
                          "seed": 5}
            res = am.analyze_graph(edges, list(roles), roles, pov_sybil=True,
                                   dht_params=dht_params)
            d = res["dht_implicit"]
            self.assertEqual(base["eigentrust"]["pretrust_nodes"],
                             res["eigentrust"]["pretrust_nodes"])
            self.assertEqual(base["eigentrust"]["top1_share"],
                             d["explicit_only"]["top1_share"])
            self.assertEqual(base["eigentrust"]["sybil_trust_share"],
                             d["explicit_only"]["sybil_trust_share"])
            self.assertAlmostEqual(
                d["combined"]["sybil_trust_share"]
                - d["explicit_only"]["sybil_trust_share"],
                d["delta_sybil_share"], places=12,
            )
            fa = res["eigentrust"]["flow_attribution"]
            self.assertAlmostEqual(fa["anchor_mass"] + fa["explicit_mass"]
                                   + fa["implicit_mass"], 1.0, places=6)
            self.assertAlmostEqual(
                fa["sybil_mass_anchor"] + fa["sybil_mass_explicit"]
                + fa["sybil_mass_implicit"],
                res["eigentrust"]["sybil_trust_share"], places=6,
            )
            self.assertIn("sybil_pov_explicit_only", d)
            self.assertGreater(d["implicit_edges"], 0)
            # β=1: all local trust flows over implicit DHT edges (explicit_mass 0)
            full = am.analyze_graph(
                edges, list(roles), roles,
                dht_params=dict(dht_params, share=1.0),
            )
            fa_full = full["eigentrust"]["flow_attribution"]
            self.assertAlmostEqual(fa_full["explicit_mass"], 0.0, places=9)
            self.assertAlmostEqual(fa_full["anchor_mass"] + fa_full["implicit_mass"],
                                   1.0, places=6)
            self.assertEqual(base["eigentrust"]["pretrust_nodes"],
                             full["eigentrust"]["pretrust_nodes"])
            skew_res = am.analyze_graph(
                edges, list(roles), roles,
                dht_params=dict(dht_params, target_mode="sybil-skew",
                                sybil_multiplier=10.0, skew_fraction=1.0),
            )
            self.assertGreater(
                skew_res["dht_implicit"]["sybil_target_weight_share"],
                res["dht_implicit"]["sybil_target_weight_share"],
            )


@unittest.skipUnless(NODE, "node not installed")
class ParityTests(unittest.TestCase):
    def _node_eval(self, script, payload):
        proc = subprocess.run(
            [NODE, "-e", script], input=json.dumps(payload), text=True,
            capture_output=True, cwd=str(ROOT), timeout=120,
        )
        if proc.returncode != 0:
            self.fail(f"node failed: {proc.stderr}")
        return json.loads(proc.stdout)

    def test_python_js_parity_generated_graph(self):
        with tempfile.TemporaryDirectory() as td:
            _run_gen({
                "nodes": 240, "seed": 21, "isolate_frac": 0.15,
                "utility_hubs": 1, "utility_leaf_frac": 0.15,
                "utility_hub_boost": 10.0, "sybil_frac": 0.04,
                "sybil_strategy": "mixed", "sybil_inflow_frac": 0.08,
                "p_out_zero": 0.08, "p_out_one": 0.12, "out_median": 6,
                "communities": 5, "closure": 0.25, "reciprocity": 0.4,
            }, td)
            em, dup, loops = pg.load_edges(str(Path(td) / "e.csv"), None, None, None)
            nodes = pg.load_nodes(str(Path(td) / "t.csv"), "id")
            roles = pg.load_truth_roles(str(Path(td) / "t.csv"))
            py_profile = pg.profile(em, nodes, dup, self_loops=loops)
            edge_pairs = list(em.keys())
            n, outs, ins, ids, idx = am.intern_graph(edge_pairs, nodes)
            syb = [idx[i] for i, r in roles.items() if r == "sybil" and i in idx]
            py_scp = am.analyze_scp(outs, ins, "2/3", 20, ids=ids, exclude_nodes=syb)
            py_et = am.analyze_eigentrust(outs, ins, 0.15, 20, sybil_nodes=syb, ids=ids)
            pov_node = py_et["top_nodes"][0]
            py_pov = am.analyze_eigentrust_pov(outs, ins, pov_node, 0.15, "followees", syb)

            # include a duplicate and a self-loop in the JS edge input to test dedup
            js_edges = [[idx[u], idx[v]] for u, v in edge_pairs]
            if js_edges:
                js_edges.append(js_edges[0][:])
            n_idx = max(idx.values()) + 1
            js_edges.append([0, 0])
            script = r"""
const core = require('./web/pattern-core.js');
let raw = '';
process.stdin.on('data', d => raw += d);
process.stdin.on('end', () => {
  const data = JSON.parse(raw);
  const graph = { n: data.n, ids: data.ids, edges: data.edges };
  const prof = core.computeProfile(graph);
  const scp = core.analyzeScp(prof.outSets, prof.inSets, '2/3', 20, data.ids, data.sybilIds);
  const et = core.analyzeEigenTrust(prof.outSets, prof.inSets, 0.15, 20, data.sybilIds, 1e-10, 500, data.ids);
  const pov = core.analyzeEigenTrustPOV(prof.outSets, prof.inSets, et.top_nodes[0], 0.15, 'followees', data.sybilIds);
  console.log(JSON.stringify({
    profile: { nodes: prof.nodes, edges: prof.edges, out_mean: prof.out_mean,
      out_median: prof.out_median, out_frac_zero: prof.out_frac_zero,
      out_frac_one: prof.out_frac_one, mutual_frac: prof.mutual_frac,
      reciprocity: prof.reciprocity, transitivity: prof.transitivity,
      clustering: prof.clustering, assortativity: prof.assortativity,
      modularity: prof.modularity, in_alpha: prof.in_alpha,
      in_top10: prof.in_top10 },
    scp: { validators: scp.validators, validator_edges: scp.validator_edges,
      waves: scp.waves, final_yes: scp.final_yes, holdouts: scp.holdouts,
      quorum_found: scp.quorum_found, tier1_size: scp.tier1_size,
      tier1_wave: scp.tier1_wave, closed_dyads: scp.closed_dyads },
    et: { top1: et.top1_share, top10: et.top10_share, gini: et.gini,
      iterations: et.iterations, converged: et.converged,
      sybil: et.sybil_trust_share, sybil_top10: et.sybil_top10_count },
    pov: { iterations: pov.iterations, top1: pov.top1_share,
      top10: pov.top10_share, gini: pov.gini,
      sybil: pov.sybil_trust_share },
    sybil_pov: (() => {
      const sp = core.analyzeSybilPovShares(prof.outSets, prof.inSets, data.sybilIds, 0.15);
      return { followees_count: sp.followees.catastrophic_count,
        self_count: sp.self.catastrophic_count,
        followees_mean: sp.followees.mean_honest_share,
        self_mean: sp.self.mean_honest_share };
    })()
  }));
});
"""
            js = self._node_eval(script, {
                "n": len(nodes), "ids": nodes, "edges": js_edges, "sybilIds": syb,
            })
            py_vals = {
                "nodes": py_profile["nodes"],
                "edges": py_profile["edges"],
                "out_mean": py_profile["degrees"]["out"]["mean"],
                "out_median": py_profile["degrees"]["out"]["median"],
                "out_frac_zero": py_profile["degrees"]["out"]["frac_zero"],
                "out_frac_one": py_profile["degrees"]["out"]["frac_one"],
                "mutual_frac": py_profile["populations"]["mutual_edge_fraction"],
                "reciprocity": py_profile["populations"]["reciprocity_undirected"],
                "transitivity": py_profile["closure"]["transitivity"],
                "clustering": py_profile["closure"]["avg_local_clustering"],
                "assortativity": py_profile["closure"]["degree_assortativity"],
                "modularity": py_profile["communities"]["modularity"],
                "in_alpha": py_profile["degrees"]["in"]["tail"]["alpha"],
                "in_top10": py_profile["degrees"]["in"]["top10_share"],
            }
            for k, val in js["profile"].items():
                py = py_vals[k]
                if isinstance(py, (int, float)) and isinstance(val, (int, float)):
                    self.assertAlmostEqual(val, py, places=6, msg=f"profile.{k}")
                else:
                    self.assertEqual(val, py, msg=f"profile.{k}")
            self.assertEqual(js["scp"], {
                "validators": py_scp["validators"],
                "validator_edges": py_scp["validator_edges"],
                "waves": py_scp["waves"],
                "final_yes": py_scp["final_yes"],
                "holdouts": py_scp["holdouts"],
                "quorum_found": py_scp["quorum_found"],
                "tier1_size": py_scp["tier1_size"],
                "tier1_wave": py_scp["tier1_wave"],
                "closed_dyads": py_scp["closed_dyads"],
            })
            self.assertAlmostEqual(js["et"]["top1"], py_et["top1_share"], places=9)
            self.assertAlmostEqual(js["et"]["top10"], py_et["top10_share"], places=9)
            self.assertAlmostEqual(js["et"]["gini"], py_et["gini"], places=9)
            self.assertEqual(js["et"]["iterations"], py_et["iterations"])
            self.assertEqual(js["et"]["converged"], py_et["converged"])
            self.assertAlmostEqual(js["et"]["sybil"], py_et["sybil_trust_share"], places=9)
            self.assertEqual(js["et"]["sybil_top10"], py_et["sybil_top10_count"])
            self.assertEqual(js["pov"]["iterations"], py_pov["iterations"])
            self.assertAlmostEqual(js["pov"]["top1"], py_pov["top1_share"], places=9)
            self.assertAlmostEqual(js["pov"]["top10"], py_pov["top10_share"], places=9)
            self.assertAlmostEqual(js["pov"]["gini"], py_pov["gini"], places=9)
            self.assertAlmostEqual(js["pov"]["sybil"], py_pov["sybil_trust_share"], places=9)
            py_sp = am.analyze_sybil_pov_shares(outs, ins, syb, 0.15)
            self.assertEqual(js["sybil_pov"]["followees_count"], py_sp["followees"]["catastrophic_count"])
            self.assertEqual(js["sybil_pov"]["self_count"], py_sp["self"]["catastrophic_count"])
            self.assertAlmostEqual(js["sybil_pov"]["followees_mean"], py_sp["followees"]["mean_honest_share"], places=6)
            self.assertAlmostEqual(js["sybil_pov"]["self_mean"], py_sp["self"]["mean_honest_share"], places=6)

    def test_python_js_parity_weighted_dht(self):
        edges = [(0, 1), (1, 0), (1, 2), (2, 1), (3, 1), (4, 0), (5, 3)]
        syb = [4, 5]
        imp = [{2: 0.5, 4: 0.25}, {5: 0.3}, {}, {4: 0.5}, {}, {}]
        n, outs, ins, ids, idx = am.intern_graph(edges)
        combined = am.combine_trust_weights(outs, imp)
        py_et = am.analyze_eigentrust(
            outs, ins, 0.15, 2, sybil_nodes=syb, ids=ids,
            out_weights=combined, implicit_weights=imp,
        )
        py_pov = am.analyze_eigentrust_pov(
            outs, ins, 0, 0.15, "followees", syb, out_weights=combined,
        )
        py_sp = am.analyze_sybil_pov_shares(outs, ins, syb, 0.15,
                                            out_weights=combined)
        script = r"""
const core = require('./web/pattern-core.js');
let raw = '';
process.stdin.on('data', d => raw += d);
process.stdin.on('end', () => {
  const data = JSON.parse(raw);
  const n = data.n;
  const outSets = Array.from({ length: n }, () => new Set());
  const inSets = Array.from({ length: n }, () => new Set());
  for (const [u, v] of data.edges) { outSets[u].add(v); inSets[v].add(u); }
  const toMaps = (rows) => rows.map(r => {
    const m = new Map();
    for (const [k, w] of Object.entries(r || {})) m.set(Number(k), w);
    return m;
  });
  const imp = toMaps(data.imp);
  const comb = core.combineTrustWeights(outSets, imp);
  const et = core.analyzeEigenTrust(outSets, inSets, 0.15, 2, data.syb,
    1e-10, 500, data.ids, comb, imp);
  const pov = core.analyzeEigenTrustPOV(outSets, inSets, 0, 0.15, 'followees',
    data.syb, 1e-10, 800, comb);
  const sp = core.analyzeSybilPovShares(outSets, inSets, data.syb, 0.15,
    1e-10, 2000, comb);
  // JS builder budget check
  const sets = Array.from({ length: 20 }, (_, i) => new Set([(i + 1) % 20]));
  sets[0] = new Set();
  const layer = core.buildDhtImplicitLayer(sets, [18, 19],
    { share: 0.2, degree: 4, target_mode: 'uniform', seed: 3 });
  let maxErr = 0;
  for (let i = 1; i < 20; i++) {
    let s = 0;
    for (const w of layer.weights[i].values()) s += w;
    maxErr = Math.max(maxErr, Math.abs(s / (1 + s) - 0.2));
  }
  const full = core.buildDhtImplicitLayer(sets, [18, 19],
    { share: 1.0, degree: 4, target_mode: 'uniform', seed: 3 });
  let fullOk = full.explicit_scale === 0;
  for (let i = 1; i < 20; i++) {
    if (!full.weights[i].size) fullOk = false;
  }
  const combFull = core.combineTrustWeights(sets, full.weights, full.explicit_scale);
  for (let i = 1; i < 20; i++) {
    let a = 0, b = 0;
    for (const w of full.weights[i].values()) a += w;
    for (const w of combFull[i].values()) b += w;
    if (Math.abs(a - b) > 1e-12 || combFull[i].size !== full.weights[i].size) fullOk = false;
  }
  if (combFull[0].size !== 0) fullOk = false;
  console.log(JSON.stringify({
    scores: Array.from(et.scores),
    top1: et.top1_share, top10: et.top10_share, gini: et.gini,
    sybil: et.sybil_trust_share, flow: et.flow_attribution,
    povScores: Array.from(pov.scores), povIter: pov.iterations,
    spFollow: sp.followees.mean_honest_share,
    spSelf: sp.self.mean_honest_share,
    spCount: sp.followees.catastrophic_count + sp.self.catastrophic_count,
    builderMaxErr: maxErr, builderEdges: layer.implicit_edges,
    builderFullOk: fullOk,
  }));
});
"""
        js = self._node_eval(script, {
            "n": n, "edges": edges, "syb": syb, "ids": ids,
            "imp": [{str(k): v for k, v in row.items()} for row in imp],
        })
        for a, b in zip(js["scores"], py_et["scores"]):
            self.assertAlmostEqual(a, b, places=8)
        self.assertAlmostEqual(js["top1"], py_et["top1_share"], places=9)
        self.assertAlmostEqual(js["top10"], py_et["top10_share"], places=9)
        self.assertAlmostEqual(js["gini"], py_et["gini"], places=9)
        self.assertAlmostEqual(js["sybil"], py_et["sybil_trust_share"], places=9)
        for k in ("anchor_mass", "explicit_mass", "implicit_mass",
                  "sybil_mass_anchor", "sybil_mass_explicit",
                  "sybil_mass_implicit"):
            self.assertAlmostEqual(js["flow"][k], py_et["flow_attribution"][k],
                                   places=9, msg=k)
        for a, b in zip(js["povScores"], py_pov["scores"]):
            self.assertAlmostEqual(a, b, places=8)
        self.assertEqual(js["povIter"], py_pov["iterations"])
        self.assertAlmostEqual(js["spFollow"],
                               py_sp["followees"]["mean_honest_share"], places=6)
        self.assertAlmostEqual(js["spSelf"],
                               py_sp["self"]["mean_honest_share"], places=6)
        self.assertEqual(js["spCount"],
                         py_sp["followees"]["catastrophic_count"]
                         + py_sp["self"]["catastrophic_count"])
        self.assertLess(js["builderMaxErr"], 1e-9)
        self.assertGreater(js["builderEdges"], 0)
        self.assertTrue(js["builderFullOk"])

    def test_js_p1_generator_features(self):
        script = r"""
const core = require('./web/pattern-core.js');
const base = Object.assign({}, core.BASE_DEFAULTS, {
  nodes: 500, seed: 9, isolate_frac: 0.3, p_out_zero: 0.1, p_out_one: 0.1,
  out_median: 8, communities: 5, closure: 0.2, reciprocity: 0.5, sybil_frac: 0
});
const g0 = core.generateGraph(base);
const p0 = core.computeProfile(g0);
const g1 = core.generateGraph(Object.assign({}, base, {
  template_frac: 0.3, template_size: 10, template_pool_k: 14,
  template_jitter_frac: 0.05, p_unfollowed: 0.15
}));
const p1 = core.computeProfile(g1);
const g2 = core.generateGraph(Object.assign({}, base, {
  symmetric_frac: 0.95, closure: 0.05, reciprocity: 0.2
}));
const p2 = core.computeProfile(g2);
const hist10 = Array.from(p1.outDeg).filter(d => d === 10).length;
const hist10_0 = Array.from(p0.outDeg).filter(d => d === 10).length;
console.log(JSON.stringify({
  mode10_base: hist10_0, mode10_template: hist10,
  source_base: p0.source_frac, source_unfollowed: p1.source_frac,
  mutual_base: p0.mutual_frac, mutual_sym: p2.mutual_frac,
  out1_base: p0.out_frac_one, out1_sym: p2.out_frac_one
}));
"""
        out = self._node_eval(script, {})
        self.assertGreater(out["mode10_template"], out["mode10_base"])
        self.assertGreater(out["source_unfollowed"], out["source_base"] + 0.04)
        self.assertGreater(out["mutual_sym"], out["mutual_base"] + 0.3)
        self.assertAlmostEqual(out["out1_sym"], out["out1_base"], places=2)

    def test_js_local_closure_and_age(self):
        script = r"""
const core = require('./web/pattern-core.js');
const base = Object.assign({}, core.BASE_DEFAULTS, {
  nodes: 400, seed: 22, isolate_frac: 0.0, p_out_zero: 0.15,
  p_out_one: 0.25, out_median: 6, communities: 10, homophily: 0.5,
  closure: 0.02, reciprocity: 0.4, sybil_frac: 0
});
const p0 = core.computeProfile(core.generateGraph(base));
const p1 = core.computeProfile(core.generateGraph(Object.assign({}, base, {local_closure_frac: 1.0})));
const g0 = core.generateGraph(Object.assign({}, base, {age_attachment: 0}));
const g2 = core.generateGraph(Object.assign({}, base, {age_attachment: 2}));
function earlyShare(g) {
  const prof = core.computeProfile(g);
  let first = 0, last = 0;
  for (let i = 0; i < g.n / 4; i++) first += prof.inDeg[i] || 0;
  for (let i = Math.floor(3 * g.n / 4); i < g.n; i++) last += prof.inDeg[i] || 0;
  return first / Math.max(1, last);
}
console.log(JSON.stringify({
  clust0: p0.clustering, clust1: p1.clustering,
  early0: earlyShare(g0), early2: earlyShare(g2)
}));
"""
        out = self._node_eval(script, {})
        self.assertGreater(out["clust1"], out["clust0"] + 0.01)
        self.assertGreater(out["early2"], out["early0"] * 1.5)

    def test_js_mutual_edges_ignore_duplicates(self):
        script = r"""
const core = require('./web/pattern-core.js');
const edges = [[0,1],[1,0],[1,2],[0,1],[1,1]];
const prof = core.computeProfile({ n: 3, ids: ['a','b','c'], edges });
console.log(JSON.stringify({ edges: prof.edges, mutual_frac: prof.mutual_frac }));
"""
        out = self._node_eval(script, {})
        # unique edges: 0->1, 1->0, 1->2 => 2 mutual of 3 total
        self.assertEqual(out["edges"], 3)
        self.assertAlmostEqual(out["mutual_frac"], 2 / 3, places=9)


class BenchmarkTests(unittest.TestCase):
    def test_benchmark_summary_and_columns(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "b.csv"
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "benchmark.py"),
                 "--preset", "modern-follow", "--nodes", "150", "--seeds", "2",
                 "--sweep", "p_out_one=0.1,0.2", "--out", str(out)],
                capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            with out.open() as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 4)
            for col in ("nodes", "seed", "closure", "in_alpha",
                        "scp_threshold", "genesis_size", "eigentrust_alpha",
                        "scp_quorum_found", "scp_validator_frac_out_le_2"):
                self.assertIn(col, rows[0])
            summary = out.with_name(out.stem + ".summary.csv")
            self.assertTrue(summary.exists())
            with summary.open() as fh:
                srows = list(csv.DictReader(fh))
            self.assertEqual(len(srows), 2)
            self.assertIn("scp_agreed_fraction_median", srows[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
