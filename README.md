# Social Graph Pattern Lab

Profile real social follow/trust graphs, turn their structural pattern into
synthetic benchmark graphs, and analyse those graphs with **FBA / SCP** and
**EigenTrust** — plus a browser lab for interactive exploration.

## What is here

| Area | Files |
| --- | --- |
| Pattern spec | [`docs/social-graph-pattern.md`](docs/social-graph-pattern.md) |
| Invariant profiler | `scripts/profile_graph.py` |
| Synthetic generator + calibrated presets | `scripts/generate_graph.py` |
| Profile comparison | `scripts/compare_profiles.py` |
| SCP + EigenTrust analysis | `scripts/analyze_metrics.py` |
| Multi-seed benchmark sweeps | `scripts/benchmark.py` |
| Tests / parity checks | `scripts/test_pattern.py` |
| Interactive browser lab | [`web/pattern-lab.html`](web/pattern-lab.html) |

Tooling is standard-library Python for the CLI, with a JS mirror for the
browser lab (D3 is vendored in `web/vendor/`).

## Quick start

```bash
# Profile any directed follow/trust graph
python3 scripts/profile_graph.py edges.csv --nodes accounts.txt --json /tmp/profile.json

# Generate a synthetic graph from a calibrated preset
python3 scripts/generate_graph.py --preset epinions-trust --nodes 2000 --seed 42 \
  --out /tmp/synth.csv --nodes-out /tmp/synth-nodes.txt

# Analyse it with SCP/FBA + EigenTrust
python3 scripts/analyze_metrics.py /tmp/synth.csv --scp-threshold 2/3

# Add a weak implicit DHT trust layer (budgeted per row) + ablations/attribution
python3 scripts/analyze_metrics.py /tmp/synth.csv --truth /tmp/synth-truth.csv \
  --pov-sybil --dht-share 0.1 --dht-degree 20 --dht-target-mode sybil-skew \
  --dht-sybil-multiplier 10 --dht-skew-fraction 0.25

# Benchmark sweep across seeds/knobs
python3 scripts/benchmark.py --preset epinions-trust --nodes 1500 --seeds 10 \
  --sweep "p_out_one=0.2,0.4;reciprocity=0.1,0.5" --out /tmp/bench.csv

# Regression + Python/JS parity tests
python3 scripts/test_pattern.py
```

`benchmark.py` writes raw per-run rows plus `<out>.summary.csv` with quorum-hit
rate, median/IQR agreement, holdouts and EigenTrust means per sweep cell.

## Presets

Fitted against external public datasets (not one platform):

| Preset | Reference pattern |
| --- | --- |
| `typical-social` **(default pattern)** | honest structural baseline from cross-dataset medians (exploratory, mixed-regime) |
| `sybil-stress` | same pattern + majority sybil overlay (1.5× honest accounts, clique cells, 20% inflow) |
| `epinions-trust` | SNAP `soc-Epinions1` directed trust graph |
| `slashdot-symmetric` | SNAP `soc-Slashdot0902` symmetric friendship graph |
| `fedi-mastodon` | FediData Mastodon federated follow graph |
| `bluesky-modern` | Bluesky 2025 follow snapshot (exact degree stats + sample closure) |
| `modern-follow` | generic dense-follow defaults (not fitted to a dataset) |

Presets are approximate regime points, not exact clones; fit quality, known
gaps and methodology are documented in `docs/social-graph-pattern.md`.

## Interactive lab

Open [`web/pattern-lab.html`](web/pattern-lab.html) directly in a browser
(works over `file://`).

- **EigenTrust & Sybils tab (default):** starts from the honest `typical-social`
  pattern plus an independent sybil overlay (default majority stress: 1.5× as
  many sybils as honest accounts, clique cells, 20% additive inflow); shows
  sybil trust capture (share, honest share, capture multiple vs account share,
  top-10 presence, majority/over/under status), **catastrophic-POV count**
  (honest accounts whose POV gives sybils >50% trust mass, with red rings on the
  graph and a dedicated color mode), global EigenTrust vs personal POV (own
  followees or self-anchored PPR), convergence chart, graph coloring by
  score/POV/sybil/catastrophic/role. Inflow is additive, so removing sybils
  restores the honest base graph exactly.
- **FBA / SCP tab (secondary):** SCP cascade metrics, wave timeline,
  pattern-vs-target comparison, graph colored by wave/community/role. Sybils
  are excluded by default in an explicitly labelled **oracle** mode (known
  labels); uncheck "Exclude sybils (oracle)" to let sybils participate like any
  validator.
- **DHT implicit trust:** in the EigenTrust sidebar, expand "DHT implicit trust
  layer (weak, additive)" and raise "Implicit row share β" above 0 (range
  0–1; β=1 sends all active-row trust to implicit DHT targets and removes
  explicit-follow weight, while pre-trust still uses the explicit graph). Tune DHT
  degree, uniform vs sybil-skewed target sampling, observer skew fraction,
  multiplier, equal/random weights, and seed. A wide results card reports
  implicit channel mass, anchor/explicit/implicit mass split, sybil mass by
  channel, sybil target weight share, and explicit-only vs combined sybil share
  and catastrophic-POV counts. POV, graph coloring and rankings use combined
  weighted rows when enabled; implicit links themselves are not drawn.
