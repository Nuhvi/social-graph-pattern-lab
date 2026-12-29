# Social-graph pattern: invariants and synthetic generator recipe

Goal: generate synthetic directed follow/trust graphs that are **typical of real
social graphs**, so that consensus/trust systems (FBA/SCP, EigenTrust,
PageRank-style WoT) can be tested on realistic structures without depending on
one dataset.

The object to reproduce is a **parameterized family**:

```
population mixture  +  link mechanism  +  optional artifact layers (utility hubs, sybils)
```

Tooling:

| Tool | Purpose |
| --- | --- |
| `scripts/profile_graph.py` | measure invariants + signed/temporal/SCP-overlap stats |
| `scripts/generate_graph.py` | reference generator + calibrated presets |
| `scripts/compare_profiles.py` | side-by-side invariant comparison |
| `scripts/analyze_metrics.py` | SCP cascade + EigenTrust (+ POV) metrics |
| `scripts/benchmark.py` | multi-seed parameter sweeps with summary statistics |
| `scripts/test_pattern.py` | unit, regression and Python/JS parity tests |
| `web/pattern-lab.html` | browser lab for generation, profiling, SCP and EigenTrust |

Everything is deterministic given `--seed`. Core tooling is standard-library
Python; the browser lab uses a JS mirror (`web/pattern-core.js`) with vendored D3.

---

## 1. Reference datasets (external, public)

| Dataset | Size | Regime / why |
| --- | --- | --- |
| **SNAP `soc-Epinions1`** | 75,879 nodes / 508,837 edges | directed who-trusts-whom |
| **SNAP `soc-sign-epinions`** | 131,580 nodes / 840,799 edges | signed trust (+1 trust / −1 distrust) |
| **SNAP `soc-Slashdot0902`** | 82,168 nodes / 870,161 edges | symmetric "friend" graph |
| **SNAP `wiki-Vote`** | 7,115 nodes / 103,689 edges | voting/delegation (not a follow graph) |
| **FediData Mastodon** (CIKM 2025, Zenodo 15621244, CC-BY-4.0) | 64,345 accounts / 1,523,736 `following` edges (after removing inverse `follower` rows) | federated Mastodon follows; also 12,548 labeled accounts (human/bot/unclassifiable/not-found) |
| **Bluesky 2025 snapshot** (Zenodo 14669616) | 4,099,699 accounts / 144,581,603 follows (exact full degree pass); no timestamps | modern high-out-degree follows |
| **Bluesky induced 1/8 sample** | 333,737 nodes / 2,292,559 edges | qualitative closure/community/SCP estimates (biased sample; see caveats) |
| **TwiBot-22 / Mastodon bot sets** | labeled bot graphs | optional bot/sybil-layer calibration only |

SNAP edge lists contain only accounts incident to an edge (no zero-degree
accounts, `sampling_frame = edge_list_observed`). FediData uses the full account
file (`full_universe`, isolates present). The Bluesky sample is
`induced_subgraph` and must not be mixed with the exact full-graph degree stats;
its induced sampling thins degrees and suppresses out=0/1 mass.

Licensing/trust: SNAP research cite; FediData CC-BY-4.0; Bluesky Zenodo record
license metadata must be checked before redistribution; TwiBot/Twitter-derived
labels have redistribution limits. Keep raw data out of the repo; store profiles
and commands.

---

## 2. Measured invariants

Measured with `scripts/profile_graph.py` unless noted. Tail alpha values are
discrete-MLE when reported by the current profiler; where a power law is a poor
fit (high KS / low p) treat alpha as a shape indicator only.

| Invariant | Field | Measured range / notes |
| --- | --- | --- |
| Out-degree body | `degrees.out.mean/median/p90`, `histogram` | trust graphs 6–7 mean / median 1; symmetric friend 10.6 / median 2; Mastodon 23.7 / median 3; Bluesky full 35.3 / median 8 |
| Low out-degree mass | `degrees.out.frac_zero/one` | Epinions 20.5/38.5%; Slashdot 12.5/30.1%; FediData 39.4/4.4%; Bluesky 3.5/14.1% |
| In-degree tail / concentration | `degrees.in.tail`, `top1/top10_share`, `gini` | heavy-tailed; top-10 share Epinions 2.7%, Slashdot 2.0%, FediData 2.0%, Bluesky full 1.84%; Gini .76–.95 |
| Populations | `populations.*` | Epinions sinks 20.5%, sources 31.5%; FediData isolates 8.5%, sinks 30.9%, sources 6.8%; Bluesky full sources 21.4%, out=0 3.5% |
| Reciprocity | `mutual_edge_fraction`, `reciprocity_undirected` | directed trust 31–40% edges / 18–25% undirected; symmetric friend 84% / 73%; FediData 27% / 16%; Bluesky sample 39% / 24% |
| Giant / SCC | `components.*` | giant 90–100%; largest SCC 42% Epinions, 87% Slashdot, 52% FediData |
| Closure | `closure.transitivity`, `avg_local_clustering`, `clustering_by_degree` | transitivity .017–.125; avg clustering .09–.26 external (strongly degree-dependent) |
| Assortativity | `closure.degree_assortativity` | negative .04–.08 typical |
| Communities | `communities.active_count`, `active_sizes_top5`, `modularity` | modularity Epinions .413, Slashdot .309, wiki .425, FediData .653 |
| Core / distances | `core.*`, `shortest_paths.*` | small-world mean distance ~3–4 on SNAP/FediData; sampled BFS with 95% CI |
| SCP structure | `scp_relevant.*` | validators Epinions 76.4%, Slashdot 87.5%, FediData 58.3%; validator out=1 49%, 37%, 9%; genesis overlap fields |
| Genesis/top-K overlap | `validator_edges_into_genesis_share`, `validator_genesis_followee_frac_p50/p90` | external graphs generally low (Epinions ~4–10%, Slashdot ~4–6%, FediData 4%); template-heavy graphs can be much higher |
| Utility/sole-follower artifacts | `artifacts.*` | top-target follower share, sole-follower share, max sole-follower target |
| Pretrust composition | `eigentrust_relevant.*` | top-20 in-degree share/cutoff (EigenTrust shared pre-trust set) |
| Signed edges | `signed.*` | signed Epinions: negative 14.7%, mutual same-sign 97.9%, both-negative pairs 2,348, mixed 2,703, negative edges 2.9% of mutual vs 20.0% of one-way |
| Temporal | `temporal.*` | fields available when timestamps present (span, burstiness, daily Gini, age→in-degree Spearman); presets do not yet fit temporal profiles |

### Measured SNAP table

| Invariant | Epinions (trust) | Signed Epinions | Slashdot 0902 (friend) | wiki-Vote (votes) |
| --- | ---: | ---: | ---: | ---: |
| nodes / edges | 75,879 / 508,837 | 131,580 / 840,799 | 82,168 / 870,161 | 7,115 / 103,689 |
| out mean / median / p90 | 6.71 / 1 / 12 | 6.39 / 1 / 8 | 10.59 / 2 / 21 | 14.57 / 2 / 38 |
| out zero / one | 20.5% / 38.5% | 27.8% / 40.0% | 12.5% / 30.1% | 14.1% / 33.5% |
| in top1 / top10 share | 0.6% / 2.7% | 0.4% / 1.9% | 0.3% / 2.0% | 0.4% / 3.0% |
| sinks / sources | 20.5% / 31.5% | 27.8% / 35.9% | 12.5% / 0% | 14.1% / 66.5% |
| mutual edges / reciprocity | 40.5% / 25.4% | 30.8% / 18.2% | 84.1% / 72.6% | 5.6% / 2.9% |
| giant / largest SCC | 100% / 42.5% | 90.5% / 31.5% | 100% / 86.8% | 99.3% / 18.3% |
| transitivity / clustering | .018 / .256 | .097 / .267 | .040 / .094 | .125 / .209 |
| modularity | .413 | .432 | .309 | .425 |
| SCP validators / validator out=1 | 76.4% / 48.9% | 64.0% / 53.1% | 87.5% / 36.5% | 72.5% / 37.3% |
| closed dyads | 351 | 828 | 216 | 0 |

### FediData Mastodon profile (`sampling_frame=full_universe`)

- 64,345 nodes, 1,523,736 following edges (filter `relation == following` from
  `edge_60k_anonymized.csv`; `follower` rows are inverse duplicates).
- Out mean 23.68 / median 3 / p90 67 / max 2,023; out=0 39.4%, out=1 4.4%;
  in median 6 / p99 281 / max 4,754, top-10 2.0%, tail α 2.67 (xmin 179, KS .026).
- Isolates 8.5%, sinks 30.9%, sources 6.8%; mutual edges 27.2%, reciprocity
  15.7%; giant 91.3%, SCC 52.3%; transitivity .082, clustering .233, modularity
  .653; SCP validators 58.3%, validator out=1 9.0%, closed dyads 71, →genesis
  4.0% (p50/p90 0.00/0.12).
- Labeled subset: 10,613 human, 1,109 bot, 195 unclassifiable, 631 not-found.
  Cached metadata: human median followers/following = 490/251 (mean 1,275/417);
  bots = 380/27 (mean 1,589/189). Bots follow far less; use as sybil guidance
  (`sybil_frac` ~0.05–0.10, follower-light cells).

### Bluesky 2025 snapshot

- **Full graph exact degree pass** (streamed, no edge storage): 144,581,603
  follows over 4,099,699 accounts (every id 0..4,099,698 present; no isolates).
  - out: mean 35.27, median 8, p90 75, p99 386, max 225,094; out=0 3.48%,
    out=1 14.08%, Gini .775, top-10 share 0.88%.
  - in: mean 35.27, median 3, p90 52, p99 478, max 770,556; in=0 21.38%
    (sources), Gini .885, top-1/10/20 shares 0.53%/1.84%/2.58%; approximate
    Hill α 2.1–2.4 (xmin 97–1000; no full discrete MLE).
- **Induced 1/8 vertex sample** (`splitmix64(id) & 7 == 0`, both endpoints):
  333,737 nodes, 2,292,559 edges. Sample out mean 6.87 / median 2, out=0 7.8%,
  out=1 28.8%; in top-10 6.0%, α 2.40 (xmin 97, KS .013); mutual 38.7%,
  reciprocity 24.0%; giant 96.9%, SCC 50.1%; transitivity .017, clustering .258,
  modularity .643; SCP validators 87.6%, validator out=1 31.4%, closed dyads
  4,200, →genesis 7.0%.
  - **Bias caveat:** induced sampling thins degrees (6.87 vs full 35.3), suppresses
    out=0/1 mass and shifts reciprocity/SCP fractions. Use for qualitative
    closure/community/SCP estimates only; for unbiased modern structure need an
    account-level/degree-preserving sample or streaming profiler.
  - No timestamps in this snapshot.

### Signed Epinions (`profile_graph.py --sign-col 2`)

`profile_graph.py` emits a `signed` section: sign mix, signed mutual pairs,
same-sign fraction, negative fraction among mutual vs one-way edges, negative
degree stats. Results: negative edges 14.7%; 129,589 mutual pairs with 97.9%
same-sign; 2,348 both-negative pairs; 2,703 mixed-sign pairs; negative edges are
2.9% of mutual edges vs 20.0% of one-way edges (distrust is mostly one-way).

---

## 3. Profiler methodology

- **Sampling frame:** each profile records `sampling_frame` (`full_universe` if
  `--nodes` supplied, `edge_list_observed`, or `induced_subgraph`/CLI override).
  Frame-normalized population fields (`*_non_isolated`) are provided. Do not
  compare isolate/source fractions across frames.
- **Tail fit:** discrete power-law MLE (Hurwitz zeta) with tie-safe `xmin` over
  all unique values having ≥50 observations, plus `alpha_se`, `ci95`, `n_tail`
  and asymptotic `ks_p`. It is not a claim that every degree tail is a power law.
- **Communities:** deterministic Louvain local moving (single level) with
  `active_count`/`active_sizes_top5` excluding isolates. Method is labelled;
  full multilevel Louvain/Leiden is future work.
- **Clustering:** exact forward-algorithm transitivity/local clustering with
  `clustering_by_degree`; above 300k undirected edges it samples 800 nodes
  without replacement and labels `clustering_method: sampled_ratio`. JS uses the
  same thresholds but its own RNG, so parity is exact in the exact regime only.
- **Spectral gap:** computed on the induced giant weak component with
  status/iterations; skipped above 30k giant nodes/300k edges (not calibrated on
  large SNAP targets).
- **Shortest paths:** undirected giant-component BFS with an 8M edge budget,
  per-source means and 95% CI, explicit `scope`; no tautological reachability.
- **SCP invariants:** validators after peer-pruning, validator out-degree
  histogram/modes, closed dyads, seed/genesis edge share and followee-fraction
  quantiles, original-vs-pruned out=1 counts.
- **Artifacts & pretrust:** top-target sole-follower shares; EigenTrust top-20
  pretrust in-degree share/mean/cutoff.
- **Bug fixes already in:** self-loop counting, ns/µs/ms timestamp epochs,
  log-scale consistency, JS mutual-edge dedup, JS `genesis_size=0`, canonical
  tie-breaking by external ID for genesis and pretrust, shared genesis definition
  in analyzers.

---

## 4. Generator model

1. **Universe:** `N` accounts; `isolate_frac` have no edges.
2. **Utility hubs (optional):** `utility_hubs` accounts are visible; a fraction
   `utility_leaf_frac` of active accounts are passive leaves following only a
   hub; `utility_hub_boost` scales organic attention; `utility_hub_out_degree`
   (default 0 = passive) controls whether hubs can follow/validate.
3. **Communities:** `K` communities with Dirichlet(`community_alpha`) sizes;
   `homophily` is within-community preference for attachments.
4. **Fitness:** Pareto fitness with `in_alpha`, optional `fitness_cap`, and age
   factor `((n-u)/n)^age_attachment` for older accounts.
5. **Out-degree:** each active account draws from a mixture: `p_out_zero` →0,
   `p_out_one` →1, optional point mass `out_mode_degree`/`out_mode_frac`, else
   lognormal(`out_median`, `out_sigma`).
6. **Unfollowed sources:** `p_unfollowed` fraction of active low-out-degree
   accounts are unfollowable (in=0, out>0) and excluded from all incoming paths.
7. **Template hub overlap:** `template_frac` accounts follow a pool of top
   `template_pool_k` fitness accounts (positive out-degree, excluding
   passive/unfollowed), with optional fixed `template_size` (out-degree mode)
   and `template_jitter_frac` normal slots.
8. **Wiring** (oldest → newest): target selection mixture of template slots,
   reciprocity (`reciprocity`), triadic closure (`closure`), and preferential
   attachment `fitness · age_factor · (pa_prior + indeg)^pa_exponent` with
   homophily; uniform positive-weight fallback excludes zero-fitness leaves and
   unfollowable sources.
9. **Symmetric pairs:** `symmetric_frac` mirrors accepted edges; nodes with
   target out-degree ≥2 can exceed planned capacity, others reciprocate within
   planned slots; protects out=0/1 mass.
10. **Reciprocity completion:** `mutualize_frac` converts one-way edges u→v into
    mutual pairs by redirecting one of v's existing out-edges to v→u
    (preserves total edges/out-degrees, avoids isolating sinks).
11. **Frame completion:** non-isolated accounts get at least one incident edge
    from positive-weight donors of out-degree ≥2.
12. **Local triangle closure:** `local_closure_frac` of low-degree accounts
    (out-degree ≤ `local_closure_max_degree`) get a degree-preserving triangle
    closure among their followees.
13. **Sybils:** `sybil_frac * N` extra accounts with `clique`/`star`/`mixed`
    topology (`mixed` alternates whole cells clique/star), target hubs, cell
    size, and optional additive `sybil_inflow_frac` (extra follow from organic
    victims to sybils; honest edges are untouched). Sybils are excluded from
    shared pretrust membership, and pretrust popularity is ranked using
    non-sybil followers only.
14. **Signed edges:** optional `negative_oneway_frac`,
    `negative_mutual_pair_frac`, `negative_mutual_mixed_frac`; output gets a
    `sign` column (+1/−1).
15. **Timestamps:** `join_time` from account order; edge delays exponential with
    optional `edge_burst_frac` over `burst_days` event windows.

### Parameter table (highlights)

| Flag | Default | What it moves |
| --- | ---: | --- |
| `--nodes` / `--seed` | 3000 / 42 | scale / determinism |
| `--isolate-frac` | 0.10 | isolate fraction |
| `--p-out-zero`, `--p-out-one` | 0.05 / 0.07 | out=0/1 mass |
| `--out-median`, `--out-sigma` | 60 / 0.9 | lognormal body |
| `--out-mode-degree`, `--out-mode-frac` | 0 / 0 | optional out-degree point mass |
| `--in-alpha`, `--fitness-cap` | 2.5 / 0 | heavy-tail fitness + cap |
| `--pa-prior`, `--pa-exponent` | 1 / 1 | PA kernel |
| `--p-unfollowed` | 0 | unfollowed source population |
| `--communities`, `--community-alpha`, `--homophily` | 12 / 1.5 / 0.70 | community structure |
| `--closure`, `--reciprocity` | 0.30 / 0.25 | triadic closure / follow-back slots |
| `--mutualize-frac` | 0 | out-degree-preserving reciprocal completion |
| `--symmetric-frac` | 0 | symmetric-pair regime |
| `--template-frac`, `--template-size`, `--template-pool-k`, `--template-jitter-frac` | 0 / 0 / 20 / 0 | template hub-overlap layer |
| `--utility-hubs`, `--utility-leaf-frac`, `--utility-hub-boost`, `--utility-hub-out-degree` | 0 / 0 / 1 / 0 | default-follow hub artifact |
| `--local-closure-frac`, `--local-closure-max-degree` | 0 / 6 | low-degree triangle closure |
| `--age-attachment` | 0 | older-account attachment bias |
| `--sybil-frac`, `--sybil-strategy`, `--sybil-targets`, `--sybil-cell-size`, `--sybil-inflow-frac` | 1.5 / clique / 2 / 25 / 0.20 | sybil overlay (BASE defaults; all honest presets set `sybil_frac=0`; `sybil-stress` enables it; UI default overlay) |
| `--negative-oneway-frac`, `--negative-mutual-pair-frac`, `--negative-mutual-mixed-frac` | 0 | signed edge generation |
| `--timestamps`, `--span-days`, `--edge-delay-days`, `--edge-burst-frac`, `--burst-days` | off / 730 / 30 / 0 / 5 | temporal generation |

---

## 5. Calibrated presets

`python3 scripts/generate_graph.py --preset <name>` starts from a fit to a
measured external pattern; explicit flags override any knob, including `--nodes`.

| Preset | Fits | Source |
| --- | --- | --- |
| `typical-social` **(default pattern)** | honest structural baseline from cross-dataset medians (exploratory mixed-regime; sybil_frac=0) | median of Epinions / Slashdot / FediData / Bluesky |
| `sybil-stress` | same pattern + majority sybil overlay (1.5× honest, clique cells 25, 20% additive inflow) | explicit adversarial stress scenario |
| `epinions-trust` | directed who-trusts-whom | SNAP `soc-Epinions1` |
| `slashdot-symmetric` | reciprocal friend graph | SNAP `soc-Slashdot0902` |
| `fedi-mastodon` | federated Mastodon follows | FediData |
| `bluesky-modern` | modern high-out-degree follows | Bluesky 2025 snapshot |
| `modern-follow` | generic dense-follow defaults | **not fitted** to a dataset |

`typical-social` is fitted to cross-dataset medians (out mean 17.13, out0
16.5%, out1 22.1%, top-10 2.0%, mutual 39.6% / reciprocity 24.7%, clustering
.245, modularity .528, validators 82.0%, sources 14.1%). Fit at N=6,000 seed 1:
out mean 17.17, out0 16.9%, out1 21.2%, top-10 3.2%, mutual 38.7% /
reciprocity 24.0%, clustering .244, modularity .600, validators 80.3%, sources
14.3%, validator out=1 23.8% (target 34.0%), transitivity .084 (target .029).
`typical-social` is an **honest structural baseline** (`sybil_frac=0`). Sybils
are an independent overlay: `sybil-stress` adds the majority stress scenario
(`sybil_frac=1.5`, `sybil_strategy=clique`, `sybil_cell_size=25`,
`sybil_inflow_frac=0.20`), and the UI starts with that overlay on top of
`typical-social` while preserving the honest base graph. This is an
**exploratory mixed-regime baseline**, not a validated empirical clone: it
misses transitivity (.084 vs target .029), top-10 share (3.2% vs 2.0%),
validator out=1 (23.8% vs 34%), modularity (.600 vs .528) and is
scale-dependent; only selected margins match. Sybil inflow is additive (extra
follows to sybils), so excluding sybils restores the honest base graph exactly.
Sybils are excluded from SCP/FBA only in an explicit **oracle** mode (known
labels) and excluded from pattern comparison; they are always included in
EigenTrust, where UI reports share vs honest share, capture multiple vs account
share, majority/over/under status and selected-POV capture.

Fit snapshots (single seed; scale noted; approximate regime points, not clones):

| Invariant | Epinions target / gen (N=8k) | Slashdot target / gen (N=8k) | FediData target / gen (N=6k) | Bluesky target / gen (N=6k) |
| --- | ---: | ---: | ---: | ---: |
| mean out | 6.71 / 6.63 | 10.59 / 10.89 | 23.68 / 23.16 | 35.27 / 35.22 |
| out=0 | 20.5% / 20.5% | 12.5% / 12.5% | 39.4% / 40.6% | 3.48% / 3.6% |
| out=1 | 38.5% / 38.4% | 30.1% / 29.0% | 4.4% / 4.1% | 14.08% / 14.2% |
| in top-10 share | 2.7% / 5.3% | 2.0% / 2.7% | 2.0% / 2.1% | 1.84% / 3.5%* |
| mutual / reciprocity | 40.5%·25.4% / 41.1%·25.9% | 84.1%·72.6% / 85.9%·75.2% | 27.2%·15.7% / 28.1%·16.4% | 38.7%·24.0% (sample) / 37.7%·23.2% |
| transitivity / clustering | .018·.256 / .023·.061 | .040·.094 / .027·.060 | .082·.233 / .159·.388 | .017·.258 (sample) / .108·.291 |
| modularity | .413 / .382 | .309 / .385 | .653 / .680 | .643 (sample) / .463 |
| SCP validators | 76.4% / 71.1% | 87.5% / 86.5% | 58.3% / 57.7% | 87.6% (sample) / .960 |
| validator out=1 | 48.9% / 44.1% | 36.5% / 32.7% | 9.0% / 5.9% | 31.4% (sample) / 14.9% |
| sources | 31.5% / 30.4% | 0% / 2.1% | 6.8% / 5.7% | 21.4% / 21.2% |

*Bluesky top-10 share is scale-dependent (N=6k generates fewer nodes than the
4.1M target); Gini .620 vs .885. Bluesky closure/community/SCP targets come from
the biased induced sample while degrees/sources are exact full-graph values.

Known gaps:
- Local clustering remains too low for Epinions/FediData/Bluesky and is still
  far below real high-clustering trust graphs; `local_closure_frac` helps
  modestly (Epinions .070→.127 at N=4k) with identical out-degrees.
- Bluesky needs an unbiased account/degree-preserving sample or streaming
  profiler for closure/community/SCP targets.
- `modern-follow` is only a generic starting point — do not cite it as empirical.
- Presets are single-seed fits at smaller N than their targets; use multi-seed
  benchmarks rather than single-run claims.

---

## 6. Calibration workflow

1. Profile datasets from §1; keep each `sampling_frame` explicit. Never average
   isolate degrees across full-universe and edge-list frames.
2. Compute the backbone invariants (§2) across datasets; track SCP/EigenTrust
   relevant ones (low out-degree tail, reciprocity, validator out=1, genesis
   overlap, pretrust composition, signed mix, source mass).
3. Fit knobs in order: `isolate_frac`, out-degree mixture/point mass, fitness/
   PA kernel, source population, communities/homophily, closure/reciprocity/
   symmetric/template layers, then optional utility/sybil/signed/temporal layers.
4. Compare with `scripts/compare_profiles.py`; validate across ≥10 seeds and
   matched scale/frame; report medians/IQR rather than a single seed.
5. Freeze parameter grids and reuse them for algorithm comparisons.

---

## 7. SCP / FBA notes and EigenTrust lab

### SCP/FBA model

- Validators survive peer-pruning (repeatedly drop accounts with no outgoing
  follow to a remaining account).
- Quorum set `Q(v) = {v} ∪ validators(v follows)`; threshold
  `ceil(f·(1+d))`; a validator joins once it has `ceil(f·(1+d))−1` agreeing
  followees (own vote included).
- **Genesis** is a simulation seed set, not a protocol primitive: the
  `genesis_size` most-followed validators by validator-subgraph in-degree, ties
  broken by external ID. Wave 0 is genesis; synchronous waves add validators
  meeting threshold. Tier-1 quorum = first wave prefix in which every member
  (genesis included) is self-supporting.
- `disjoint_quorum_witness`: holdouts form a quorum disjoint from the Tier-1
  prefix (quorum intersection fails). `False` means no such witness found, not a
  proof of intersection.

At f=2/3, genesis=20 on real/external graph profiles: Epinions agrees 2.9%
(no Tier-1 quorum), signed Epinions 2.8%, Slashdot 3.4%, wiki-Vote 8.2%. A tiny
genesis on large sparse graphs normally fails to bootstrap — wave depth and
whether a self-supporting prefix appears depend heavily on genesis overlap/
template structure. Always sweep genesis size/policy and threshold; do not read
a single failing 2/3 run as a graph artifact.

### EigenTrust vs personal POV (PPR) and sybil capture

- **Shared pre-trust (classic EigenTrust):** one global pre-trust distribution
  over top-K most-followed non-sybil accounts; everyone converges to one ranking.
- **Personal POV (pattern as pre-trust seed):** each node's pre-trust is uniform
  over its own followees (its local trust row), i.e. personalized EigenTrust
  approaching personalized PageRank. A second mode anchors 100% on the node
  itself (classic PPR). Dangling mass is redistributed via the same teleport
  vector.
- Both regimes have `(1−α)` as a contraction bound per power iteration, but
  iteration counts are **not** a head-to-head speed comparison: starting
  vectors differ, and the actual rate depends on the operator's second
  eigenvalue (dangling-mass handling differs between shared and personal
  pre-trust). The lab plots L1 delta per iteration as a diagnostic trace.
- **Sybil simulation:** the default overlay is a **majority-sybil stress
  scenario**: 1.5 sybils per honest account (60% of accounts), clique cells of
  25, targets 2, 20% additive inflow. This is not an empirical typical bot
  prevalence (FediData labels suggest 5–10%). Sybils need inflow
  (`sybil_inflow_frac`, extra organic follows to sybils; additive so removing
  sybils restores the honest graph) or pre-trust membership to gain weight; a
  closed clique alone gets zero stationary mass, with inflow it amplifies by
  ≈(1−α)/α minus target-edge leakage. **Capture multiple vs account share**
  is sensitive to injected sybil count and should not be read alone as attack
  strength: with fixed inflow, smaller realistic sybil fractions can capture
  more relative share than the 60% stress default; sweep
  sybil_frac × inflow × strategy × cell size. Sybils are excluded from SCP/FBA
  only when the explicit oracle mode is on (known labels); unchecking it lets
  sybils participate in SCP. They are always included in EigenTrust, which
  reports sybil trust share, honest share, capture multiple, top-10 presence,
  majority/over/under-represented status, and selected-POV share.
- **Catastrophic honest POVs:** the lab computes every honest account's POV
  sybil trust share for all nodes exactly in two reverse solves
  (`a = 1 + (1−α) C a`, `r = 1_S + (1−α) C r`; self share = r_i/a_i,
  own-followees share = Σ_followees r / Σ_followees a) and reports how many
  honest accounts give sybils **>50% of POV trust mass** in both personal
  pre-trust modes. Those honest nodes get amber rings + halos on the graph and can be
  isolated with the `Catastrophic honest POV (>50% sybil)` color mode. Default
  majority-sybil stress graph: 58/800 (7.2%) honest nodes in own-followees mode,
  29/800 (3.6%) in self-PPR mode.

### Weak implicit DHT trust layer

`build_dht_implicit_layer` / `analyze_graph(..., dht_params=...)` (and the JS
mirror `buildDhtImplicitLayer`, `analyzeEigenTrust` weighted arguments) adds an
optional additive layer of weak trust for nodes an account has seen in a DHT
(routing-table-like degree) but does not explicitly follow. The explicit graph
is unchanged and pre-trust stays explicit-only.

- Each active follower i with explicit out-degree d keeps explicit edges at
  weight 1 and assigns total implicit weight `share/(1−share) · d` to `degree`
  distinct sampled targets. After row normalization the implicit share of that
  row is exactly `share`; sinks remain dangling. `β=1` is supported: explicit
  edges get weight 0 (`explicit_scale=0`), so all trust of active rows flows to
  implicit DHT targets while pre-trust remains computed from the explicit
  graph. `weight_mode=equal` splits the
  ledger evenly; `weight_mode=random` draws iid uniform(0,1) per-link weights
  and normalizes them to the same row budget.
- `target_mode=uniform` samples all accounts uniformly. `target_mode=sybil-skew`
  applies a sybil sampling multiplier to a fraction `skew_fraction` of
  observers (e.g. observers whose DHT neighborhood is sybil-enriched); the
  remaining observers sample uniformly. This is an observer-model stress test,
  not a hard-coded sybil bonus.
- Uniform implicit links behave mathematically like an extra teleport
  distribution: with a constant row share β the implicit component is
  approximately equivalent to `α' = α + (1−α)β` and a teleport mixture
  `(α p + (1−α)β u)/α'`. Keep β small (0.05–0.15) so explicit trust remains
  dominant; β=0.1 with α=0.15 means ~36% of teleport mass is uniform.
- Reporting: `dht_implicit` contains the layer params, implicit edge/weight
  totals, sybil target weight/edge share, skewed observer count, and explicit-
  only / implicit-only / combined ablations. The combined result includes
  `flow_attribution`: exact equilibrium incoming mass split into `anchor`
  (teleport + dangling), `explicit`, and `implicit` channels, with sybil and
  honest components; the three channel masses sum to 1 and the three sybil
  masses sum to `sybil_trust_share`. Weighted POV and catastrophic-POV
  diagnostics use the same combined rows; `sybil_pov_explicit_only` keeps the
  baseline.
- CLI:
  `python3 scripts/analyze_metrics.py edges.csv --truth truth.csv --pov-sybil \
  --dht-share 0.1 --dht-degree 20 --dht-target-mode sybil-skew \
  --dht-sybil-multiplier 10 --dht-skew-fraction 0.25 --dht-weight-mode equal`
  (`--dht-seed` controls sampling). Example on `sybil-stress` N=2000 seed 42
  (1200 sybils): explicit sybil share 0.142; uniform β=0.10 degree 20 raises it
  to 0.268 with implicit mass 0.082 (sybil implicit mass 0.048, sybil target
  weight share 0.596); 25% of observers skewed ×10 raises it to 0.301 (implicit
  sybil mass 0.057, target share 0.689). In both cases explicit mass remains
  ~0.74 and anchor ~0.18; catastrophe POV counts move only slightly.

---

## 8. Verification and tools

- `python3 scripts/test_pattern.py`: **39 tests** covering profiler analytics
  (Gini, discrete tail tie handling, clustering, modularity, spectral gap,
  active communities, self loops, signed profile, overlap invariants), generator
  side-effect fixes (falls/lives, mutualize/out-degree preservation, sybil
  incoming preservation, template overlap/mode, unfollowed sources, out-degree
  mode, symmetric pairs, local closure, temporal burst/age, signed output),
  SCP/EigenTrust fixtures, weighted rows + DHT implicit-layer budget/skew/
  ablation/flow attribution, Python↔JS parity (including duplicates/self-loops,
  POV EigenTrust, weighted DHT parity, P1 generator features, local closure/
  age), and benchmark schema/summary. Run `python3 scripts/test_pattern.py`.
- `web/pattern-lab.html`: FBA/SCP tab (unchanged generic view) and EigenTrust &
  Sybils tab (POV click-through, convergence chart, sybil lab). Works over
  `file://`.
- JS limitations: `computeProfile` in `web/pattern-core.js` is a subset (no
  k-core/shortest paths/spectral/temporal/overlap invariants), JS generator has
  no timestamp or signed output; parity tests cover the shared subset/analyzers.
  Weighted EigenTrust and `buildDhtImplicitLayer` are mirrored in the JS core
  (and `analyzeGraph(..., {dht})`); the browser lab exposes the DHT implicit
  layer controls in the EigenTrust sidebar and the DHT results card. Implicit
  links are not drawn on the force-directed graph (only the underlying explicit
  graph edges are), but global/POV scores, rings, rankings and attribution use
  the combined weighted rows.
- Future work: full multilevel Louvain/Leiden + truth recovery metrics, stronger
  local-clique generator, unbiased/timed modern follow sample, signed
  EigenTrust/SCP variants, temporal preset fitting, `modern-follow` empirical fit.


---

## P0 safety corrections (latest)

- `typical-social` is an honest structural preset (`sybil_frac=0`); `sybil-stress`
  is the explicit majority-sybil scenario; UI keeps sybils as an independent
  overlay and preserves the honest pattern comparison.
- Sybil inflow is additive: excluding sybils restores the honest base graph
  exactly (tested).
- SCP uses the full graph with `exclude_nodes` for oracle mode (default when
  truth roles exist) or no exclusion for non-oracle participant mode (CLI
  `--scp-include-sybils`, UI checkbox "Exclude sybils (oracle)"). `analyze_scp`
  reports `excluded_nodes`/`sybil_mode` correctly and `profile_graph.py
  --truth ... --exclude-role sybil` supports honest-only profiling.
- EigenTrust pretrust popularity ranks by followers from non-sybil accounts
  only; sybil follows can no longer promote honest accounts into pretrust.
- UI sybil denominators fixed: organic followers as share of honest accounts,
  inflow edges as share of organic out-edges; sybil POV shows an explicit
  warning; capture-multiple caveat and convergence diagnostic wording added.
- Fixed missing UI TARGETS for `fedi-mastodon` and `bluesky-modern`, and
  `typical-social` out_p90 target (44.0).
- Mixed sybil strategy alternates whole cells (clique cell vs star cell)
  instead of mixing star nodes into clique peer lists.
- Benchmark default preset is `typical-social`; adds
  `--scp-include-sybils` and sybil-mode columns.
- Tests: 34 passing (incl. all-node POV sybil-share formula vs direct POV and
  Python↔JS parity).
