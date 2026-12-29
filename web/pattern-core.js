/* Social-graph pattern lab core: generator + invariant profiler + SCP + EigenTrust.
 * Pure JS (no DOM); works in the browser (window.PatternCore) and Node
 * (module.exports) so it can be verified against scripts/generate_graph.py and
 * scripts/analyze_metrics.py. Mirrors the Python implementations.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.PatternCore = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const BASE_DEFAULTS = {
    nodes: 3000,
    seed: 42,
    isolate_frac: 0.10,
    p_out_zero: 0.05,
    p_out_one: 0.07,
    out_median: 60.0,
    out_sigma: 0.9,
    out_mode_degree: 0,
    out_mode_frac: 0.0,
    in_alpha: 2.5,
    fitness_cap: 0.0,
    pa_prior: 1.0,
    pa_exponent: 1.0,
    p_unfollowed: 0.0,
    template_frac: 0.0,
    template_size: 0,
    template_pool_k: 20,
    template_jitter_frac: 0.0,
    symmetric_frac: 0.0,
    local_closure_frac: 0.0,
    local_closure_max_degree: 6,
    age_attachment: 0.0,
    edge_burst_frac: 0.0,
    burst_days: 5,
    negative_oneway_frac: 0.0,
    negative_mutual_pair_frac: 0.0,
    negative_mutual_mixed_frac: 0.0,
    communities: 12,
    community_alpha: 1.5,
    homophily: 0.70,
    closure: 0.30,
    reciprocity: 0.25,
    mutualize_frac: 0.0,
    utility_hubs: 0,
    utility_leaf_frac: 0.0,
    utility_hub_boost: 1.0,
    utility_hub_out_degree: 0,
    sybil_frac: 1.5,
    sybil_strategy: "clique",
    sybil_targets: 2,
    sybil_cell_size: 25,
    sybil_inflow_frac: 0.20,
  };

  // Parameter presets calibrated against measured datasets (see docs/social-graph-pattern.md).
  const PRESETS = {
    "typical-social": {
      label: "Typical social + sybils (cross-dataset median)",
      nodes: 2000,
      isolate_frac: 0.02,
      p_out_zero: 0.148,
      p_out_one: 0.224,
      out_median: 13.0,
      out_sigma: 1.2,
      in_alpha: 3.5,
      fitness_cap: 8.0,
      communities: 30,
      community_alpha: 0.6,
      homophily: 0.80,
      closure: 0.0,
      reciprocity: 0.55,
      mutualize_frac: 0.18,
      p_unfollowed: 0.13,
      sybil_frac: 0.0,
    },
    "sybil-stress": {
      label: "Sybil-stress (typical pattern + majority sybils)",
      nodes: 2000,
      isolate_frac: 0.02,
      p_out_zero: 0.148,
      p_out_one: 0.224,
      out_median: 13.0,
      out_sigma: 1.2,
      in_alpha: 3.5,
      fitness_cap: 8.0,
      communities: 30,
      community_alpha: 0.6,
      homophily: 0.80,
      closure: 0.0,
      reciprocity: 0.55,
      mutualize_frac: 0.18,
      p_unfollowed: 0.13,
      sybil_frac: 1.5,
      sybil_strategy: "clique",
      sybil_targets: 2,
      sybil_cell_size: 25,
      sybil_inflow_frac: 0.20,
    },
    "epinions-trust": {
      label: "Epinions (directed trust)",
      nodes: 75879,
      isolate_frac: 0.0,
      p_out_zero: 0.205,
      p_out_one: 0.385,
      out_median: 7.8,
      out_sigma: 1.1,
      in_alpha: 4.0,
      fitness_cap: 5.0,
      communities: 30,
      community_alpha: 0.5,
      homophily: 0.48,
      closure: 0.02,
      reciprocity: 0.90,
      mutualize_frac: 0.42,
      utility_hubs: 0,
      utility_leaf_frac: 0.0,
      utility_hub_boost: 1.0,
      p_unfollowed: 0.27,
      sybil_frac: 0.0,
    },
    "slashdot-symmetric": {
      label: "Slashdot (symmetric friend)",
      nodes: 82168,
      isolate_frac: 0.0,
      p_out_zero: 0.125,
      p_out_one: 0.301,
      out_median: 6.95,
      out_sigma: 1.0,
      in_alpha: 6.0,
      fitness_cap: 4.0,
      communities: 24,
      community_alpha: 0.8,
      homophily: 0.45,
      closure: 0.05,
      reciprocity: 0.2,
      mutualize_frac: 0.0,
      utility_hubs: 0,
      utility_leaf_frac: 0.0,
      utility_hub_boost: 1.0,
      symmetric_frac: 0.95,
      sybil_frac: 0.0,
    },
    "fedi-mastodon": {
      label: "FediData Mastodon (federated)",
      nodes: 64345,
      isolate_frac: 0.085,
      p_out_zero: 0.338,
      p_out_one: 0.048,
      out_median: 23.0,
      out_sigma: 1.1,
      in_alpha: 4.5,
      fitness_cap: 8.0,
      communities: 60,
      community_alpha: 0.6,
      homophily: 0.92,
      closure: 0.02,
      reciprocity: 0.28,
      mutualize_frac: 0.0,
      p_unfollowed: 0.06,
      utility_hubs: 0,
      utility_leaf_frac: 0.0,
      utility_hub_boost: 1.0,
      sybil_frac: 0.0,
    },
    "bluesky-modern": {
      label: "Bluesky modern follow (2025 snapshot)",
      nodes: 4099699,
      isolate_frac: 0.0,
      p_out_zero: 0.035,
      p_out_one: 0.141,
      out_median: 17.5,
      out_sigma: 1.35,
      in_alpha: 4.0,
      fitness_cap: 8.0,
      communities: 40,
      community_alpha: 0.6,
      homophily: 0.75,
      closure: 0.05,
      reciprocity: 0.40,
      mutualize_frac: 0.05,
      utility_hubs: 0,
      utility_leaf_frac: 0.0,
      utility_hub_boost: 1.0,
      p_unfollowed: 0.21,
      sybil_frac: 0.0,
    },
    "modern-follow": {
      label: "Modern dense follow (generic)",
      nodes: 3000,
      isolate_frac: 0.10,
      p_out_zero: 0.05,
      p_out_one: 0.07,
      out_median: 60.0,
      out_sigma: 0.9,
      in_alpha: 2.5,
      fitness_cap: 0.0,
      communities: 12,
      community_alpha: 1.5,
      homophily: 0.70,
      closure: 0.30,
      reciprocity: 0.25,
      mutualize_frac: 0.0,
      utility_hubs: 0,
      utility_leaf_frac: 0.0,
      utility_hub_boost: 1.0,
      sybil_frac: 0.0,
    },
  };

  // Measured reference profiles (scripts/profile_graph.py) for the presets.
  const TARGETS = {
    "typical-social": {
      label: "Cross-dataset median (Epinions · Slashdot · FediData · Bluesky)",
      nodes: 0, edges: 0,
      out_mean: 17.13, out_median: 2.5, out_p90: 44.0, out_frac_zero: 0.165,
      out_frac_one: 0.221, out_gini: 0.787, in_gini: 0.815,
      in_top1: 0.0042, in_top10: 0.0199, in_alpha: 2.53,
      isolate_frac: 0.0, sink_frac: 0.165, source_frac: 0.141,
      mutual_frac: 0.396, reciprocity: 0.247, giant_frac: 0.985,
      scc_frac: 0.512, transitivity: 0.029, clustering: 0.245,
      assortativity: -0.067, modularity: 0.528,
      validators_frac: 0.820, validator_out1: 0.340,
    },
    "epinions-trust": {
      label: "SNAP soc-Epinions1 (75,879 nodes, 508,837 edges)",
      nodes: 75879, edges: 508837,
      out_mean: 6.7059, out_median: 1, out_p90: 12, out_frac_zero: 0.20477,
      out_frac_one: 0.38472, out_gini: 0.81266, in_gini: 0.85771,
      in_top1: 0.00596, in_top10: 0.02652, in_alpha: 1.70,
      isolate_frac: 0.0, sink_frac: 0.20477, source_frac: 0.31527,
      mutual_frac: 0.40523, reciprocity: 0.2541, giant_frac: 0.99997,
      scc_frac: 0.42466, transitivity: 0.01808, clustering: 0.25558,
      assortativity: -0.04065, modularity: 0.41329,
      validators_frac: 0.76356, validator_out1: 0.48949,
    },
    "fedi-mastodon": {
      label: "FediData Mastodon (64,345 nodes, 1,523,736 following edges)",
      nodes: 64345, edges: 1523736,
      out_mean: 23.68072, out_median: 3, out_p90: 67, out_frac_zero: 0.39389,
      out_frac_one: 0.04384, out_gini: 0.78126, in_gini: 0.77084,
      in_top1: 0.00312, in_top10: 0.02024, in_alpha: 2.66752,
      isolate_frac: 0.0849, sink_frac: 0.30899, source_frac: 0.06826,
      mutual_frac: 0.27193, reciprocity: 0.15736, giant_frac: 0.91298,
      scc_frac: 0.52332, transitivity: 0.08205, clustering: 0.23291,
      assortativity: -0.08024, modularity: 0.65261,
      validators_frac: 0.58266, validator_out1: 0.0901,
    },
    "bluesky-modern": {
      label: "Bluesky 2025 snapshot (full degree stats + 1/8 induced sample for closure/community/SCP)",
      nodes: 4099699, edges: 144581603,
      out_mean: 35.26639, out_median: 8, out_p90: 75, out_frac_zero: 0.03483,
      out_frac_one: 0.14077, out_gini: 0.77529, in_gini: 0.88487,
      in_top1: 0.00533, in_top10: 0.01835, in_alpha: 2.40,
      isolate_frac: 0.0, sink_frac: 0.03483, source_frac: 0.21385,
      mutual_frac: 0.3867, reciprocity: 0.240, giant_frac: 0.969,
      scc_frac: 0.501, transitivity: 0.017, clustering: 0.258,
      assortativity: -0.059, modularity: 0.643,
      validators_frac: 0.876, validator_out1: 0.314,
    },
    "slashdot-symmetric": {
      label: "SNAP soc-Slashdot0902 (82,168 nodes, 870,161 edges)",
      nodes: 82168, edges: 870161,
      out_mean: 10.59002, out_median: 2, out_p90: 21, out_frac_zero: 0.12507,
      out_frac_one: 0.3006, out_gini: 0.79299, in_gini: 0.76101,
      in_top1: 0.00293, in_top10: 0.01951, in_alpha: 3.37,
      isolate_frac: 0.0, sink_frac: 0.12507, source_frac: 0.0,
      mutual_frac: 0.84107, reciprocity: 0.72572, giant_frac: 1.0,
      scc_frac: 0.86782, transitivity: 0.04036, clustering: 0.09426,
      assortativity: -0.07383, modularity: 0.3095,
      validators_frac: 0.87457, validator_out1: 0.36523,
    },
  };

  // ------------------------------------------------------------------ RNG --
  function makeRng(seed) {
    let a = (seed >>> 0) || 1;
    let spare = null;
    function rng() {
      a |= 0; a = (a + 0x6D2B79F5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    }
    rng.gauss = function () {
      if (spare !== null) { const s = spare; spare = null; return s; }
      let u = 0, v = 0;
      while (u === 0) u = rng();
      while (v === 0) v = rng();
      const r = Math.sqrt(-2.0 * Math.log(u));
      spare = r * Math.sin(2.0 * Math.PI * v);
      return r * Math.cos(2.0 * Math.PI * v);
    };
    rng.gamma = function (shape) {
      if (shape < 1) {
        return rng.gamma(shape + 1) * Math.pow(rng(), 1 / shape);
      }
      const d = shape - 1 / 3;
      const c = 1 / Math.sqrt(9 * d);
      for (;;) {
        let x, v;
        do { x = rng.gauss(); v = 1 + c * x; } while (v <= 0);
        v = v * v * v;
        const u = rng();
        if (u < 1 - 0.0331 * x * x * x * x) return d * v;
        if (Math.log(u) < 0.5 * x * x + d * (1 - v + Math.log(v))) return d * v;
      }
    };
    return rng;
  }

  function sampleIndices(rng, n, k) {
    const arr = new Array(n);
    for (let i = 0; i < n; i++) arr[i] = i;
    const out = [];
    for (let i = 0; i < k; i++) {
      const j = i + Math.floor(rng() * (n - i));
      const tmp = arr[i]; arr[i] = arr[j]; arr[j] = tmp;
      out.push(arr[i]);
    }
    return out;
  }

  function shuffle(rng, arr) {
    for (let i = arr.length - 1; i > 0; i--) {
      const j = Math.floor(rng() * (i + 1));
      const t = arr[i]; arr[i] = arr[j]; arr[j] = t;
    }
    return arr;
  }

  function choice(rng, arr) {
    return arr[Math.floor(rng() * arr.length)];
  }

  // -------------------------------------------------------------- Fenwick --
  class Fenwick {
    constructor(n) { this.n = n; this.tree = new Float64Array(n + 1); }
    add(i, delta) {
      i += 1;
      const tree = this.tree, n = this.n;
      while (i <= n) { tree[i] += delta; i += i & -i; }
    }
    prefix(end) {
      let s = 0; const tree = this.tree;
      let i = end;
      while (i > 0) { s += tree[i]; i -= i & -i; }
      return s;
    }
    total() { return this.prefix(this.n); }
    sample(rng) {
      const total = this.total();
      if (total <= 0) return null;
      let r = rng() * total;
      let idx = 0;
      let bit = 1 << (this.n.toString(2).length - 1);
      const tree = this.tree, n = this.n;
      while (bit) {
        const nxt = idx + bit;
        if (nxt <= n && tree[nxt] <= r) {
          idx = nxt;
          r -= tree[nxt];
        }
        bit >>= 1;
      }
      if (idx >= n) return null;
      return idx;
    }
  }

  // ----------------------------------------------------------- Generator --
  function drawOutDegree(rng, p0, p1, median, sigma, cap) {
    const r = rng();
    if (r < p0) return 0;
    if (r < p0 + p1) return 1;
    const mu = Math.log(Math.max(median, 2.0));
    let d = Math.round(Math.exp(rng.gauss() * sigma + mu));
    d = Math.max(2, Math.min(d, cap));
    return d;
  }

  function communitySizes(rng, k, alpha) {
    if (k <= 1) return [1.0];
    const raw = [];
    let s = 0;
    for (let i = 0; i < k; i++) {
      const x = rng.gamma(Math.max(alpha, 0.05));
      raw.push(x); s += x;
    }
    return raw.map(x => x / s);
  }

  function generateGraph(userParams) {
    const params = Object.assign({}, BASE_DEFAULTS, userParams || {});
    const rng = makeRng(params.seed);
    const n = Math.max(2, Math.floor(params.nodes));
    const ids = new Array(n);
    for (let i = 0; i < n; i++) ids[i] = "u" + String(i).padStart(6, "0");

    if (params.p_out_zero + params.p_out_one >= 1.0) {
      throw new Error("p_out_zero + p_out_one must be < 1");
    }
    if (params.closure + params.reciprocity > 1.0) {
      throw new Error("closure + reciprocity must be <= 1");
    }
    if (params.in_alpha <= 1.0) throw new Error("in_alpha must be > 1");
    if (params.sybil_frac < 0 || params.sybil_frac > 5)
      throw new Error("sybil_frac must be in [0, 5]");
    if (params.sybil_inflow_frac < 0 || params.sybil_inflow_frac > 1)
      throw new Error("sybil_inflow_frac must be in [0, 1]");
    if (!["mixed", "clique", "star"].includes(params.sybil_strategy))
      throw new Error("sybil_strategy must be mixed/clique/star");
    if (params.sybil_targets < 1 || params.sybil_cell_size < 0)
      throw new Error("bad sybil_targets / sybil_cell_size");
    if (params.out_mode_degree < 0 || params.out_mode_frac < 0 || params.out_mode_frac > 1)
      throw new Error("bad out_mode_degree/out_mode_frac");
    if (params.pa_prior < 0 || params.pa_exponent <= 0)
      throw new Error("pa_prior >= 0 and pa_exponent > 0 required");
    if (params.p_unfollowed < 0 || params.p_unfollowed > 1)
      throw new Error("p_unfollowed must be in [0, 1]");
    if (params.template_frac < 0 || params.template_frac > 1 ||
        params.template_size < 0 || params.template_pool_k < 1 ||
        params.template_jitter_frac < 0 || params.template_jitter_frac > 1)
      throw new Error("bad template parameters");
    if (params.symmetric_frac < 0 || params.symmetric_frac > 1)
      throw new Error("symmetric_frac must be in [0, 1]");
    if (params.local_closure_frac < 0 || params.local_closure_frac > 1 ||
        params.local_closure_max_degree < 2)
      throw new Error("bad local_closure parameters");
    if (params.age_attachment < 0 || params.age_attachment > 5)
      throw new Error("age_attachment must be in [0, 5]");
    if (params.edge_burst_frac < 0 || params.edge_burst_frac > 1 || params.burst_days < 1)
      throw new Error("bad burst parameters");
    for (const k of ["negative_oneway_frac", "negative_mutual_pair_frac",
                     "negative_mutual_mixed_frac"]) {
      if (params[k] < 0 || params[k] > 1) throw new Error(k + " must be in [0, 1]");
    }

    const isIso = new Uint8Array(n);
    const isoCount = Math.min(n, Math.round(params.isolate_frac * n));
    if (isoCount > 0) {
      for (const u of sampleIndices(rng, n, isoCount)) isIso[u] = 1;
    }
    const active = [];
    for (let i = 0; i < n; i++) if (!isIso[i]) active.push(i);

    // utility hubs + hub-only default-follow leaves
    const hubs = [];
    const hubOnly = new Map();
    const hubSet = new Set();
    if (params.utility_hubs > 0 && active.length > 0) {
      const h = Math.min(Math.floor(params.utility_hubs), active.length);
      for (let i = 0; i < h; i++) { hubs.push(active[i]); hubSet.add(active[i]); }
      const remaining = active.filter(u => !hubSet.has(u));
      const nLeaf = Math.min(remaining.length, Math.round(params.utility_leaf_frac * active.length));
      for (const u of sampleIndices(rng, remaining.length, nLeaf)) {
        hubOnly.set(remaining[u], choice(rng, hubs));
      }
    }

    // communities
    let k = Math.max(0, Math.floor(params.communities));
    const comm = new Int32Array(n).fill(-1);
    let commMembers = [];
    if (k > 0 && active.length > 0) {
      const sizes = communitySizes(rng, k, params.community_alpha);
      const counts = sizes.map(s => Math.round(s * active.length));
      let diff = active.length - counts.reduce((a, b) => a + b, 0);
      let idx = 0;
      let guard = 0;
      while (diff !== 0 && guard++ < 100000) {
        const c = idx % k;
        if (diff > 0) { counts[c] += 1; diff -= 1; }
        else if (counts[c] > 1) { counts[c] -= 1; diff += 1; }
        idx++;
      }
      const pool = shuffle(rng, active.slice());
      let pos = 0;
      k = 0;
      for (let c = 0; c < counts.length; c++) {
        const members = pool.slice(pos, pos + counts[c]);
        for (const u of members) comm[u] = k;
        commMembers.push(members);
        pos += counts[c];
        if (counts[c] > 0) k++;
      }
    } else {
      k = 0;
      commMembers = [[]];
    }

    // fitness
    const fitness = new Float64Array(n);
    for (const u of active) {
      let q;
      if (params.in_alpha > 1.0) {
        q = Math.pow(1.0 - rng(), -1.0 / (params.in_alpha - 1.0));
        q = params.fitness_cap > 0 ? Math.min(q, params.fitness_cap) : Math.min(q, 1e9);
      } else q = 1.0;
      fitness[u] = q;
    }
    for (const u of hubOnly.keys()) fitness[u] = 0.0;
    for (const u of hubs) fitness[u] *= params.utility_hub_boost;

    // --- template hub-overlap account set ---
    const templateSet = new Set();
    if (params.template_frac > 0 && active.length) {
      const eligible = active.filter(u => !hubSet.has(u) && !hubOnly.has(u));
      const nT = Math.min(eligible.length, Math.round(params.template_frac * active.length));
      if (nT > 0) {
        for (const idx of sampleIndices(rng, eligible.length, nT)) templateSet.add(eligible[idx]);
      }
    }

    const indeg = new Int32Array(n);
    const outdegTarget = new Int32Array(n);
    const capDegree = Math.max(1, active.length - 1);
    for (const u of active) {
      if (hubSet.has(u)) outdegTarget[u] = Math.max(0, Math.floor(params.utility_hub_out_degree || 0));
      else if (hubOnly.has(u)) outdegTarget[u] = 1;
      else if (templateSet.has(u) && params.template_size > 0)
        outdegTarget[u] = Math.min(capDegree, Math.max(1, Math.floor(params.template_size)));
      else {
        let d;
        if (params.out_mode_degree > 0 && rng() < params.out_mode_frac)
          d = Math.floor(params.out_mode_degree);
        else
          d = drawOutDegree(rng, params.p_out_zero, params.p_out_one,
            params.out_median, params.out_sigma, capDegree);
        outdegTarget[u] = Math.min(d, capDegree);
      }
    }

    // --- unfollowed / source population ---
    const unfollowable = new Set();
    if (params.p_unfollowed > 0 && active.length) {
      const eligible = active.filter(u => !hubSet.has(u) && !hubOnly.has(u) &&
        !templateSet.has(u) && outdegTarget[u] > 0);
      const nU = Math.min(eligible.length, Math.round(params.p_unfollowed * active.length));
      if (nU > 0) {
        shuffle(rng, eligible);
        eligible.sort((a, b) => (outdegTarget[a] - outdegTarget[b]) || (a - b));
        for (let i = 0; i < nU; i++) {
          const u = eligible[i];
          unfollowable.add(u);
          fitness[u] = 0.0;
        }
      }
    }
    const positiveActive = active.filter(u => fitness[u] > 0);

    // --- template hub pool ---
    let templatePool = [];
    if (templateSet.size) {
      templatePool = active.filter(u => !hubSet.has(u) && !hubOnly.has(u) &&
        !unfollowable.has(u) && outdegTarget[u] > 0);
      templatePool.sort((a, b) => (fitness[b] - fitness[a]) || (a - b));
      templatePool = templatePool.slice(0, Math.max(1, Math.floor(params.template_pool_k)));
    }

    const paPrior = params.pa_prior;
    const paExp = params.pa_exponent;
    const ageFactor = new Float64Array(n).fill(1.0);
    if (params.age_attachment > 0 && n > 1) {
      for (let u = 0; u < n; u++) {
        ageFactor[u] = Math.pow((n - u) / n, params.age_attachment);
      }
    }

    const weight = (u) => {
      const val = paPrior + indeg[u];
      return val > 0 ? fitness[u] * ageFactor[u] * Math.pow(val, paExp) : 0.0;
    };
    const globalFw = new Fenwick(n);
    const commFw = [];
    for (let c = 0; c < k; c++) commFw.push(new Fenwick(n));
    const initMult = paPrior > 0 ? Math.pow(paPrior, paExp) : 0.0;
    for (const u of active) {
      const w = fitness[u] * ageFactor[u] * initMult;
      if (w <= 0) continue;
      globalFw.add(u, w);
      if (k > 0) commFw[comm[u]].add(u, w);
    }
    function updateWeight(u, delta) {
      if (delta <= 0) return;
      const newI = indeg[u], oldI = newI - delta;
      const vNew = paPrior + newI, vOld = paPrior + oldI;
      const nw = vNew > 0 ? fitness[u] * ageFactor[u] * Math.pow(vNew, paExp) : 0.0;
      const ow = vOld > 0 ? fitness[u] * ageFactor[u] * Math.pow(vOld, paExp) : 0.0;
      const w = nw - ow;
      if (w !== 0) {
        globalFw.add(u, w);
        if (k > 0) commFw[comm[u]].add(u, w);
      }
    }

    const followingSet = Array.from({ length: n }, () => new Set());
    const followingList = Array.from({ length: n }, () => []);
    const followers = Array.from({ length: n }, () => []);
    const edges = [];

    function addEdge(u, v) {
      if (u === v || followingSet[u].has(v)) return false;
      followingSet[u].add(v);
      followingList[u].push(v);
      followers[v].push(u);
      edges.push([u, v]);
      indeg[v] += 1;
      updateWeight(v, 1.0);
      return true;
    }

    function place(i, v) {
      if (!addEdge(i, v)) return false;
      const tv = outdegTarget[v];
      if (params.symmetric_frac > 0 && !unfollowable.has(i) && !unfollowable.has(v) &&
          !hubOnly.has(v) && !templateSet.has(v) && tv > 0 &&
          (followingList[v].length < tv || tv >= 2) &&
          rng() < params.symmetric_frac && !followingSet[v].has(i)) {
        addEdge(v, i);
      }
      return true;
    }

    const capRetries = 40;
    for (const i of active) {
      if (hubSet.has(i) && outdegTarget[i] <= 0) continue;
      if (hubOnly.has(i)) { addEdge(i, hubOnly.get(i)); continue; }
      const already = followingList[i].length;
      const d = Math.max(0, outdegTarget[i] - already);
      if (d <= 0) continue;
      for (let s = 0; s < d; s++) {
        if (followingList[i].length >= Math.max(0, active.length - 1)) break;
        let placed = false;

        // 0) template hub-overlap
        if (templateSet.has(i) && templatePool.length) {
          if (rng() >= params.template_jitter_frac) {
            const cands = templatePool.filter(p => p !== i && !followingSet[i].has(p));
            if (cands.length) placed = place(i, choice(rng, cands));
          }
        }

        // 1) reciprocity
        if (!placed && params.reciprocity > 0 && followers[i].length &&
            rng() < params.reciprocity) {
          const cands = followers[i].filter(f => !followingSet[i].has(f) && !unfollowable.has(f));
          if (cands.length) placed = place(i, choice(rng, cands));
        }

        // 2) triadic closure
        if (!placed && params.closure > 0 && followingList[i].length &&
            rng() < params.closure) {
          for (let t = 0; t < 3; t++) {
            const j = choice(rng, followingList[i]);
            const cands = followingList[j].filter(x =>
              x !== i && !followingSet[i].has(x) && !unfollowable.has(x));
            if (cands.length) {
              placed = place(i, choice(rng, cands));
              if (placed) break;
            }
          }
        }

        // 3) preferential attachment + homophily
        if (!placed) {
          for (let t = 0; t < capRetries; t++) {
            const useLocal = k > 0 && rng() < params.homophily &&
              commFw[comm[i]].total() > weight(i);
            const fw = useLocal ? commFw[comm[i]] : globalFw;
            const v = fw.sample(rng);
            if (v === null || isIso[v] || v === i ||
                followingSet[i].has(v) || unfollowable.has(v)) continue;
            placed = place(i, v);
            if (placed) break;
          }
        }
        if (!placed) {
          const pool = positiveActive.length ? positiveActive : active;
          for (let t = 0; t < capRetries; t++) {
            const v = choice(rng, pool);
            if (v !== i && !isIso[v] && !followingSet[i].has(v)) {
              placed = place(i, v);
              if (placed) break;
            }
          }
        }
      }
    }

    // frame completion (edge-list frame: no accidental isolated accounts)
    for (const u of active) {
      if (indeg[u] === 0 && followingList[u].length === 0) {
        let donors = positiveActive.filter(w => w !== u && followingList[w].length >= 2);
        if (!donors.length) {
          donors = positiveActive.filter(w => w !== u && followingList[w].length > 0);
        }
        if (donors.length) addEdge(choice(rng, donors), u);
      }
    }

    // reciprocity completion without changing out-degrees: for selected
    // one-way u->v, replace one of v's non-mutual outgoing edges v->w with v->u
    if (params.mutualize_frac > 0 && edges.length) {
      const edgePos = new Map();
      edges.forEach(([u, v], i) => edgePos.set(u + "," + v, i));
      const oneWay = [];
      for (const [u, v] of edges) if (!followingSet[v].has(u)) oneWay.push([u, v]);
      shuffle(rng, oneWay);
      for (const [u0, v0] of oneWay) {
        if (rng() >= params.mutualize_frac) continue;
        if (isIso[u0] || isIso[v0] || unfollowable.has(u0)) continue;
        if (!followingSet[u0].has(v0) || followingSet[v0].has(u0)) continue;
        const cands = followingList[v0].filter(w =>
          !followingSet[w].has(v0) && !(followingList[w].length === 0 && indeg[w] <= 1));
        if (!cands.length) continue;
        const w = choice(rng, cands);
        const idx = edgePos.get(v0 + "," + w);
        if (idx === undefined) continue;
        edgePos.delete(v0 + "," + w);
        followingSet[v0].delete(w);
        const wi = followingList[v0].indexOf(w);
        if (wi >= 0) followingList[v0].splice(wi, 1);
        const fw = followers[w];
        const vi = fw.indexOf(v0);
        if (vi >= 0) fw.splice(vi, 1);
        indeg[w] -= 1;
        followingSet[v0].add(u0);
        followingList[v0].push(u0);
        followers[u0].push(v0);
        indeg[u0] += 1;
        edges[idx] = [v0, u0];
        edgePos.set(v0 + "," + u0, idx);
      }
    }

    // local low-degree triangle closure (degree/edge-count preserving)
    if (params.local_closure_frac > 0 && edges.length) {
      const maxd = Math.max(2, Math.floor(params.local_closure_max_degree));
      const candidates = active.filter(u =>
        followingList[u].length >= 2 && followingList[u].length <= maxd &&
        followers[u].length <= maxd * 2 && !unfollowable.has(u) && !hubOnly.has(u));
      shuffle(rng, candidates);
      const nClose = Math.min(candidates.length,
        Math.round(params.local_closure_frac * candidates.length));
      const edgePos = new Map();
      edges.forEach(([u, v], idx) => edgePos.set(u + "," + v, idx));
      for (let ci = 0; ci < nClose; ci++) {
        const i = candidates[ci];
        const targets = followingList[i].slice();
        if (targets.length < 2) continue;
        let done = false;
        for (let t = 0; t < 6 && !done; t++) {
          const ai = Math.floor(rng() * targets.length);
          let bi = Math.floor(rng() * (targets.length - 1));
          if (bi >= ai) bi++;
          const a = targets[ai], b = targets[bi];
          if (followingSet[a].has(b) || followingSet[b].has(a)) continue;
          for (const [a0, b0] of [[a, b], [b, a]]) {
            const candW = followingList[a0].filter(w =>
              !followingSet[w].has(a0) &&
              !(followingList[w].length === 0 && indeg[w] <= 1));
            if (!candW.length) continue;
            const w = choice(rng, candW);
            const key = a0 + "," + w;
            const idx = edgePos.get(key);
            if (idx === undefined) continue;
            edgePos.delete(key);
            followingSet[a0].delete(w);
            const wi = followingList[a0].indexOf(w);
            if (wi >= 0) followingList[a0].splice(wi, 1);
            const fw = followers[w];
            const ai2 = fw.indexOf(a0);
            if (ai2 >= 0) fw.splice(ai2, 1);
            indeg[w] -= 1;
            followingSet[a0].add(b0);
            followingList[a0].push(b0);
            followers[b0].push(a0);
            indeg[b0] += 1;
            edges[idx] = [a0, b0];
            edgePos.set(a0 + "," + b0, idx);
            done = true;
            break;
          }
        }
      }
    }

    // sybil layer (extra accounts)
    const sybilIds = [];
    const baseN = n;
    if (params.sybil_frac > 0 && active.length) {
      const sCount = Math.max(1, Math.round(params.sybil_frac * n));
      const start = ids.length;
      for (let j = 0; j < sCount; j++) {
        ids.push("s" + String(j).padStart(6, "0"));
        sybilIds.push(start + j);
        followingSet.push(new Set());
        followingList.push([]);
        followers.push([]);
        if (j === 0) { /* grow other arrays below */ }
      }
      const ranked = active.filter(u => !hubSet.has(u))
        .sort((a, b) => (indeg[b] - indeg[a]) || (a - b));
      let targets = ranked.slice(0, Math.max(1, Math.floor(params.sybil_targets)));
      if (hubs.length && params.sybil_targets > targets.length) {
        targets = [hubs[0]].concat(targets);
      }
      const cell = Math.max(2, Math.min(sCount, params.sybil_cell_size > 0 ?
        Math.floor(params.sybil_cell_size) : sCount));
      function addSybilEdge(u, v) {
        if (u !== v && !followingSet[u].has(v)) {
          followingSet[u].add(v);
          followingList[u].push(v);
          followers[v].push(u);
          edges.push([u, v]);
          if (v < n) indeg[v] += 1;
        }
      }
      for (let idx = 0; idx < sybilIds.length; idx++) {
        const u = sybilIds[idx];
        let mode = params.sybil_strategy;
        if (mode === "mixed") mode = (Math.floor(idx / cell) % 2 === 0) ? "clique" : "star";
        if (mode === "clique") {
          const cellId = Math.floor(idx / cell);
          const peers = sybilIds.slice(cellId * cell, (cellId + 1) * cell);
          for (const v of peers) addSybilEdge(u, v);
          if (rng() < 0.3) addSybilEdge(u, choice(rng, targets));
        } else {
          addSybilEdge(u, choice(rng, targets));
        }
      }
      // Sybil inflow: additive extra follow from a fraction of organic accounts
      // to a sybil (honest base graph stays intact when sybils are excluded).
      if (params.sybil_inflow_frac > 0) {
        const victimPool = active.filter(u => !hubSet.has(u) && !hubOnly.has(u));
        const nVictims = Math.min(victimPool.length,
          Math.round(params.sybil_inflow_frac * active.length));
        for (const vi of sampleIndices(rng, victimPool.length, nVictims)) {
          addSybilEdge(victimPool[vi], choice(rng, sybilIds));
        }
      }
    }

    // roles + community labels
    const totalN = ids.length;
    const roles = new Array(totalN);
    const sybilStart = baseN;
    for (let u = 0; u < totalN; u++) {
      if (u >= sybilStart) roles[u] = "sybil";
      else if (isIso[u]) roles[u] = "isolate";
      else if (hubSet.has(u)) roles[u] = "utility_hub";
      else if (hubOnly.has(u)) roles[u] = "utility_leaf";
      else if (outdegTarget[u] === 0) roles[u] = "sink";
      else roles[u] = "organic";
    }
    const commFull = new Array(totalN);
    for (let u = 0; u < totalN; u++) commFull[u] = u < baseN ? comm[u] : -1;
    return {
      n: totalN,
      ids,
      edges,
      comm: commFull,
      roles,
      sybilIds,
      params,
    };
  }

  // ------------------------------------------------------------- Profiler --
  function gini(values) {
    const xs = Array.from(values).filter(x => x >= 0).sort((a, b) => a - b);
    const n = xs.length;
    let total = 0;
    for (const x of xs) total += x;
    if (n === 0 || total === 0) return 0;
    let weighted = 0;
    for (let i = 0; i < n; i++) weighted += (2 * (i + 1) - n - 1) * xs[i];
    return weighted / (n * total);
  }

  function quantileSorted(xs, q) {
    if (!xs.length) return 0;
    if (xs.length === 1) return xs[0];
    const pos = q * (xs.length - 1);
    const lo = Math.floor(pos), hi = Math.ceil(pos);
    if (lo === hi) return xs[lo];
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo);
  }

  function mean(xs) {
    if (!xs.length) return 0;
    let s = 0;
    for (const x of xs) s += x;
    return s / xs.length;
  }

  function hurwitzZeta(s, a, terms = 82) {
    if (s <= 1.0) return Infinity;
    let total = 0.0;
    for (let k = 0; k < terms; k++) total += Math.pow(a + k, -s);
    const x = a + terms;
    total += Math.pow(x, 1.0 - s) / (s - 1.0);
    total += 0.5 * Math.pow(x, -s);
    total += (s / 12.0) * Math.pow(x, -s - 1.0);
    total -= (s * (s + 1.0) * (s + 2.0) / 720.0) * Math.pow(x, -s - 3.0);
    return total;
  }
  function discreteLogLik(alpha, xmin, n, sumLog) {
    const z = hurwitzZeta(alpha, xmin);
    if (!isFinite(z) || z <= 0) return -Infinity;
    return -n * Math.log(z) - alpha * sumLog;
  }
  function fitAlphaDiscrete(xmin, n, sumLog) {
    let lo = 1.05, hi = 25.0;
    const gr = (Math.sqrt(5.0) - 1.0) / 2.0;
    let c = hi - gr * (hi - lo);
    let d = lo + gr * (hi - lo);
    let fc = discreteLogLik(c, xmin, n, sumLog);
    let fd = discreteLogLik(d, xmin, n, sumLog);
    for (let it = 0; it < 58; it++) {
      if (fc > fd) {
        hi = d; d = c; fd = fc;
        c = hi - gr * (hi - lo);
        fc = discreteLogLik(c, xmin, n, sumLog);
      } else {
        lo = c; c = d; fc = fd;
        d = lo + gr * (hi - lo);
        fd = discreteLogLik(d, xmin, n, sumLog);
      }
    }
    const alpha = 0.5 * (lo + hi);
    const h = 0.01;
    const f0 = discreteLogLik(alpha, xmin, n, sumLog);
    const fp = discreteLogLik(alpha + h, xmin, n, sumLog);
    const fm = discreteLogLik(alpha - h, xmin, n, sumLog);
    const info = -(fp - 2.0 * f0 + fm) / (h * h);
    const se = info > 0 ? Math.sqrt(1.0 / info) : null;
    return { alpha, se };
  }
  function ksDiscrete(alpha, xmin, tail, xs) {
    const n = tail.length;
    const z0 = hurwitzZeta(alpha, xmin);
    let ks = 0.0;
    for (let i = 0; i < n; i++) {
      let j = i;
      while (j < n && tail[j] === tail[i]) j++;
      const count = j - i;
      const cum = j;
      const v = tail[i];
      const modelCdf = 1.0 - hurwitzZeta(alpha, v + 1) / z0;
      const modelPrev = v > xmin ? 1.0 - hurwitzZeta(alpha, v) / z0 : 0.0;
      const d1 = Math.abs(cum / n - modelCdf);
      const d2 = Math.abs((cum - count) / n - modelPrev);
      if (d1 > ks) ks = d1;
      if (d2 > ks) ks = d2;
      i = j - 1;
    }
    return ks;
  }
  function ksPValue(ks, n) {
    const en = Math.sqrt(n) * ks;
    if (en <= 0) return 1.0;
    let total = 0.0;
    for (let k = 1; k < 100; k++) {
      const term = Math.exp(-2.0 * k * k * en * en);
      total += (k % 2 === 1 ? term : -term);
      if (term < 1e-18) break;
    }
    return Math.max(0.0, Math.min(1.0, 2.0 * total));
  }
  function fitPowerlawTail(values, minTail = 50) {
    const xs = values.filter(v => v > 0).sort((a, b) => a - b);
    const n = xs.length;
    if (n < minTail) return null;
    const prefixLog = new Float64Array(n + 1);
    for (let i = 0; i < n; i++) prefixLog[i + 1] = prefixLog[i] + Math.log(xs[i]);
    const candidates = [];
    let i = 0;
    while (i < n) {
      let j = i + 1;
      while (j < n && xs[j] === xs[i]) j++;
      if (n - i >= minTail) candidates.push(i);
      i = j;
    }
    if (!candidates.length) candidates.push(0);
    let best = null;
    for (const idx of candidates) {
      const xmin = xs[idx];
      const nt = n - idx;
      if (nt < minTail) continue;
      const sumLog = prefixLog[n] - prefixLog[idx];
      const fit = fitAlphaDiscrete(xmin, nt, sumLog);
      const tail = xs.slice(idx);
      const ks = ksDiscrete(fit.alpha, xmin, tail, xs);
      const cand = {
        method: "discrete_mle", alpha: fit.alpha, alpha_se: fit.se,
        ci95: fit.se ? [fit.alpha - 1.96 * fit.se, fit.alpha + 1.96 * fit.se] : null,
        xmin, ks, ks_p: ksPValue(ks, nt), n_tail: nt,
      };
      if (!best || cand.ks < best.ks) best = cand;
    }
    return best;
  }

  function weakComponents(n, und) {
    const comp = new Int32Array(n).fill(-1);
    const sizes = [];
    for (let s = 0; s < n; s++) {
      if (comp[s] !== -1) continue;
      const cid = sizes.length;
      let size = 0;
      const stack = [s];
      comp[s] = cid;
      while (stack.length) {
        const u = stack.pop();
        size++;
        for (const v of und[u]) {
          if (comp[v] === -1) { comp[v] = cid; stack.push(v); }
        }
      }
      sizes.push(size);
    }
    return { comp, sizes };
  }

  function largestSccFraction(n, outSets, inSets) {
    // iterative Kosaraju
    const visited = new Uint8Array(n);
    const order = [];
    for (let s = 0; s < n; s++) {
      if (visited[s]) continue;
      visited[s] = 1;
      const stack = [[s, 0, null]];
      // use explicit arrays to avoid per-node arrays overhead
      stack.pop();
      const vs = [s];
      const its = [0];
      const outs = [Array.from(outSets[s])];
      while (vs.length) {
        const top = vs.length - 1;
        const v = vs[top];
        const it = its[top];
        const adj = outs[top];
        if (it < adj.length) {
          its[top] = it + 1;
          const w = adj[it];
          if (!visited[w]) {
            visited[w] = 1;
            vs.push(w); its.push(0); outs.push(Array.from(outSets[w]));
          }
        } else {
          order.push(v);
          vs.pop(); its.pop(); outs.pop();
        }
      }
    }
    const comp = new Int32Array(n).fill(-1);
    let maxSize = 0;
    let count = 0;
    for (let oi = order.length - 1; oi >= 0; oi--) {
      const s = order[oi];
      if (comp[s] !== -1) continue;
      let size = 0;
      const stack = [s];
      comp[s] = count;
      while (stack.length) {
        const v = stack.pop();
        size++;
        for (const w of inSets[v]) {
          if (comp[w] === -1) { comp[w] = count; stack.push(w); }
        }
      }
      if (size > maxSize) maxSize = size;
      count++;
    }
    return n ? maxSize / n : 0;
  }

  function triangleStats(n, und, maxExactEdges = 300000) {
    const deg = new Int32Array(n);
    let m2 = 0;
    for (let u = 0; u < n; u++) { deg[u] = und[u].length; m2 += deg[u]; }
    if (m2 === 0) return { transitivity: 0, avgClustering: 0, exact: true };
    const exact = m2 / 2 <= maxExactEdges;
    if (exact) {
      const order = new Int32Array(n);
      for (let i = 0; i < n; i++) order[i] = i;
      const orderArr = Array.from(order).sort((a, b) => (deg[a] - deg[b]) || (a - b));
      const pos = new Int32Array(n);
      for (let i = 0; i < n; i++) pos[orderArr[i]] = i;
      const fwd = Array.from({ length: n }, () => []);
      for (let u = 0; u < n; u++) {
        const pu = pos[u];
        const fu = fwd[u];
        for (const v of und[u]) if (pos[v] > pu) fu.push(v);
      }
      const tri = new Float64Array(n);
      const mark = new Int32Array(n);
      let stamp = 0;
      for (let u = 0; u < n; u++) {
        stamp++;
        const fu = fwd[u];
        for (let a = 0; a < fu.length; a++) mark[fu[a]] = stamp;
        for (let a = 0; a < fu.length; a++) {
          const v = fu[a];
          const fv = fwd[v];
          for (let b = 0; b < fv.length; b++) {
            const w = fv[b];
            if (mark[w] === stamp) { tri[u]++; tri[v]++; tri[w]++; }
          }
        }
      }
      let triangles = 0;
      for (let u = 0; u < n; u++) triangles += tri[u];
      triangles /= 3;
      let triples = 0, clSum = 0, clCnt = 0;
      for (let u = 0; u < n; u++) {
        const d = deg[u];
        if (d >= 2) {
          triples += d * (d - 1) / 2;
          clSum += tri[u] / (d * (d - 1) / 2);
          clCnt++;
        }
      }
      return {
        transitivity: triples ? 3 * triangles / triples : 0,
        avgClustering: clCnt ? clSum / clCnt : 0,
        exact: true,
      };
    }
    // sample local clustering
    const active = [];
    for (let u = 0; u < n; u++) if (deg[u] >= 2) active.push(u);
    const rng = makeRng(2026);
    let sample = active;
    if (active.length > 800) {
      const arr = active.slice();
      sample = [];
      for (let i = 0; i < 800; i++) {
        const j = i + Math.floor(rng() * (arr.length - i));
        const tmp = arr[i]; arr[i] = arr[j]; arr[j] = tmp;
        sample.push(arr[i]);
      }
    }
    let clSum = 0, clCnt = 0, triTotal = 0, tripleTotal = 0;
    for (const u of sample) {
      const neigh = und[u];
      const set = new Set(neigh);
      let t = 0;
      for (const v of neigh) {
        for (const w of und[v]) {
          if (w !== u && set.has(w) && v < w) t++;
        }
      }
      const triples = neigh.length * (neigh.length - 1) / 2;
      triTotal += t; tripleTotal += triples;
      if (triples) { clSum += t / triples; clCnt++; }
    }
    return {
      transitivity: tripleTotal ? triTotal / tripleTotal : 0,
      avgClustering: clCnt ? clSum / clCnt : 0,
      exact: false,
    };
  }

  function degreeAssortativity(n, und) {
    let m = 0, s1 = 0, s2 = 0, s3 = 0;
    for (let u = 0; u < n; u++) {
      for (const v of und[u]) {
        if (u < v) {
          m++;
          const ku = und[u].length, kv = und[v].length;
          s1 += ku + kv;
          s2 += ku * kv;
          s3 += ku * ku + kv * kv;
        }
      }
    }
    if (!m) return 0;
    const meanK = s1 / (2 * m);
    const num = s2 / m - meanK * meanK;
    const den = s3 / (2 * m) - meanK * meanK;
    return den ? num / den : 0;
  }

  function louvainCommunities(n, und, maxIter = 25) {
    const deg = new Int32Array(n);
    let m2 = 0;
    for (let u = 0; u < n; u++) { deg[u] = und[u].length; m2 += deg[u]; }
    const comm = new Int32Array(n);
    const tot = new Float64Array(n);
    for (let u = 0; u < n; u++) { comm[u] = u; tot[u] = deg[u]; }
    if (m2 === 0) return { labels: comm, count: n };
    for (let iter = 0; iter < maxIter; iter++) {
      let moved = 0;
      for (let u = 0; u < n; u++) {
        const ku = deg[u];
        if (ku === 0) continue;
        const cu = comm[u];
        tot[cu] -= ku;
        const neighW = new Map();
        for (const v of und[u]) {
          const c = comm[v];
          neighW.set(c, (neighW.get(c) || 0) + 1);
        }
        let bestC = cu;
        let bestGain = (neighW.get(cu) || 0) - tot[cu] * ku / m2;
        for (const [c, w] of neighW) {
          const gain = w - tot[c] * ku / m2;
          if (gain > bestGain + 1e-12 || (Math.abs(gain - bestGain) <= 1e-12 && c < bestC)) {
            bestGain = gain; bestC = c;
          }
        }
        comm[u] = bestC;
        tot[bestC] += ku;
        if (bestC !== cu) moved++;
      }
      if (moved === 0) break;
    }
    // canonicalize
    const mapping = new Map();
    const labels = new Int32Array(n);
    let count = 0;
    for (let u = 0; u < n; u++) {
      const c = comm[u];
      if (!mapping.has(c)) mapping.set(c, count++);
      labels[u] = mapping.get(c);
    }
    return { labels, count };
  }

  function modularity(n, und, labels) {
    let m = 0;
    for (let u = 0; u < n; u++) m += und[u].length;
    m /= 2;
    if (m === 0) return 0;
    const internal = new Map(), degreeSum = new Map();
    for (let u = 0; u < n; u++) {
      const cu = labels[u];
      degreeSum.set(cu, (degreeSum.get(cu) || 0) + und[u].length);
      for (const v of und[u]) {
        if (u < v && labels[v] === cu) {
          internal.set(cu, (internal.get(cu) || 0) + 1);
        }
      }
    }
    let q = 0;
    for (const [c, dsum] of degreeSum) {
      const lc = internal.get(c) || 0;
      q += lc / m - Math.pow(dsum / (2 * m), 2);
    }
    return q;
  }

  function computeProfile(graph) {
    const n = graph.n;
    const edges = graph.edges;
    const m = edges.length;
    const outSets = Array.from({ length: n }, () => new Set());
    const inSets = Array.from({ length: n }, () => new Set());
    for (const [u, v] of edges) {
      if (u === v) continue;
      if (!outSets[u].has(v)) {
        outSets[u].add(v);
        inSets[v].add(u);
      }
    }
    const outDeg = new Int32Array(n), inDeg = new Int32Array(n);
    const undSets = Array.from({ length: n }, () => new Set());
    let uniqueEdges = 0;
    for (let u = 0; u < n; u++) {
      outDeg[u] = outSets[u].size;
      inDeg[u] = inSets[u].size;
      for (const v of outSets[u]) {
        uniqueEdges++;
        undSets[u].add(v); undSets[v].add(u);
      }
    }
    const und = undSets.map(s => Array.from(s));

    let isolates = 0, sinks = 0, sources = 0;
    let topIn = [];
    for (let u = 0; u < n; u++) {
      if (outDeg[u] === 0 && inDeg[u] === 0) isolates++;
      else if (outDeg[u] === 0) sinks++;
      else if (inDeg[u] === 0) sources++;
      topIn.push(inDeg[u]);
    }
    topIn.sort((a, b) => b - a);
    let mutualPairs = 0;
    for (let u = 0; u < n; u++) {
      for (const v of outSets[u]) if (v > u && outSets[v].has(u)) mutualPairs++;
    }
    const mutualEdges = 2 * mutualPairs;
    const undPairs = mutualPairs + (uniqueEdges - mutualEdges);
    const reciprocity = undPairs ? mutualPairs / undPairs : 0;
    const mutualFrac = uniqueEdges ? mutualEdges / uniqueEdges : 0;

    const totalIn = topIn.reduce((a, b) => a + b, 0);
    const outArr = Array.from(outDeg).sort((a, b) => a - b);
    const inArr = Array.from(inDeg).sort((a, b) => a - b);
    const top10Sum = topIn.slice(0, 10).reduce((a, b) => a + b, 0);

    const tail = fitPowerlawTail(Array.from(inDeg));

    const wc = weakComponents(n, und);
    const sortedSizes = wc.sizes.slice().sort((a, b) => b - a);
    const giantFrac = n ? (sortedSizes[0] || 0) / n : 0;
    const sccFrac = largestSccFraction(n, outSets, inSets);

    const tri = triangleStats(n, und);
    const assort = degreeAssortativity(n, und);
    const louv = louvainCommunities(n, und);
    const mod = modularity(n, und, louv.labels);

    const outHistZero = outDeg.filter(d => d === 0).length;
    const outOne = outDeg.filter(d => d === 1).length;

    return {
      n, edges: uniqueEdges,
      outSets, inSets, outDeg, inDeg,
      nodes: n,
      out_mean: mean(outArr),
      out_median: quantileSorted(outArr, 0.5),
      out_p90: quantileSorted(outArr, 0.9),
      out_frac_zero: n ? outHistZero / n : 0,
      out_frac_one: n ? outOne / n : 0,
      out_gini: gini(outArr),
      in_gini: gini(inArr),
      in_top1: totalIn ? topIn[0] / totalIn : 0,
      in_top10: totalIn ? top10Sum / totalIn : 0,
      in_alpha: tail ? tail.alpha : null,
      in_tail: tail,
      isolate_frac: n ? isolates / n : 0,
      sink_frac: n ? sinks / n : 0,
      source_frac: n ? sources / n : 0,
      mutual_frac: mutualFrac,
      reciprocity,
      giant_frac: giantFrac,
      scc_frac: sccFrac,
      transitivity: tri.transitivity,
      clustering: tri.avgClustering,
      clustering_exact: tri.exact,
      assortativity: assort,
      modularity: mod,
      communityLabels: louv.labels,
      communityCount: louv.count,
    };
  }

  // ------------------------------------------------------------------ SCP --
  function analyzeScp(outSets, inSets, thresholdStr = "2/3", genesisSize = 20,
                      ids = null, excludeNodes = null) {
    const n = outSets.length;
    let nHonest = n;
    if (excludeNodes && (excludeNodes.size || excludeNodes.length)) {
      const excluded = excludeNodes instanceof Set ? excludeNodes : new Set(excludeNodes);
      let inRange = 0;
      for (const u of excluded) if (u >= 0 && u < n) inRange++;
      nHonest = n - inRange;
      outSets = outSets.map((s, u) => excluded.has(u) ? new Set() :
        new Set(Array.from(s).filter(v => !excluded.has(v))));
      inSets = inSets.map((s, v) => excluded.has(v) ? new Set() :
        new Set(Array.from(s).filter(u => !excluded.has(u))));
    }
    const parts = String(thresholdStr).split("/");
    const num = parts.length === 2 ? parseInt(parts[0], 10) : Math.round(parseFloat(parts[0]) * 10000);
    const den = parts.length === 2 ? parseInt(parts[1], 10) : 10000;
    if (!num || !den) throw new Error("bad threshold " + thresholdStr);

    const outRem = new Int32Array(n);
    const alive = new Uint8Array(n).fill(1);
    const queue = [];
    for (let u = 0; u < n; u++) {
      outRem[u] = outSets[u].size;
      if (outRem[u] === 0) { alive[u] = 0; queue.push(u); }
    }
    let head = 0;
    while (head < queue.length) {
      const v = queue[head++];
      for (const p of inSets[v]) {
        if (alive[p] && outRem[p] > 0) {
          outRem[p] -= 1;
          if (outRem[p] === 0) { alive[p] = 0; queue.push(p); }
        }
      }
    }
    const validators = [];
    for (let u = 0; u < n; u++) if (alive[u]) validators.push(u);
    const vset = new Set(validators);
    const outV = new Array(n), inV = new Array(n);
    for (let u = 0; u < n; u++) { outV[u] = new Set(); inV[u] = new Set(); }
    let validatorEdges = 0;
    for (const u of validators) {
      for (const v of outSets[u]) {
        if (vset.has(v)) {
          outV[u].add(v); inV[v].add(u); validatorEdges++;
        }
      }
    }
    const followers = (u) => inV[u].size;
    const tie = (u) => ids ? ids[u] : u;
    const gsize = Math.max(0, Math.min(genesisSize, validators.length));
    const cmpByFollowers = (a, b) => {
      const d = followers(b) - followers(a);
      if (d !== 0) return d;
      const ta = tie(a), tb = tie(b);
      return ta < tb ? -1 : ta > tb ? 1 : 0;
    };
    const genesis = validators.slice().sort(cmpByFollowers).slice(0, gsize);

    const need = new Int32Array(n);
    for (const u of validators) {
      const d = outV[u].size;
      const total = Math.floor((num * (d + 1) + den - 1) / den);
      need[u] = Math.max(0, Math.min(d, total - 1));
    }
    function countInSet(setA, setB) {
      let c = 0;
      const [small, big] = setA.size <= setB.size ? [setA, setB] : [setB, setA];
      for (const x of small) if (big.has(x)) c++;
      return c;
    }
    function violations(qset) {
      for (const u of qset) {
        if (countInSet(outV[u], qset) < need[u]) return true;
      }
      return false;
    }

    const yes = new Set(genesis);
    const waveByNode = new Int32Array(n).fill(-1);
    for (const u of genesis) waveByNode[u] = 0;
    const waves = [];
    let waveNo = 0;
    for (;;) {
      waveNo++;
      const next = [];
      for (const u of validators) {
        if (yes.has(u)) continue;
        if (countInSet(outV[u], yes) >= need[u]) next.push(u);
      }
      if (!next.length) break;
      next.sort(cmpByFollowers);
      for (const u of next) waveByNode[u] = waveNo;
      waves.push(next);
      for (const u of next) yes.add(u);
    }
    const qset = new Set(genesis);
    let quorumIndex = null, quorumSize = null;
    if (qset.size && !violations(qset)) { quorumIndex = 0; quorumSize = qset.size; }
    if (quorumIndex === null) {
      for (let wi = 0; wi < waves.length; wi++) {
        for (const u of waves[wi]) qset.add(u);
        if (!violations(qset)) { quorumIndex = wi + 1; quorumSize = qset.size; break; }
      }
    }
    const holdouts = [];
    for (const u of validators) if (!yes.has(u)) holdouts.push(u);
    const holdoutSet = new Set(holdouts);
    const holdoutIsQuorum = holdouts.length > 0 && !violations(holdoutSet);
    const disjointWitness = quorumIndex !== null && holdoutIsQuorum;
    let closedDyads = 0;
    for (const u of validators) {
      if (outV[u].size === 1) {
        const v = outV[u].values().next().value;
        if (v > u && vset.has(v) && outV[v].size === 1) {
          const w = outV[v].values().next().value;
          if (w === u) closedDyads++;
        }
      }
    }
    const nv = validators.length;
    let out1 = 0;
    for (const u of validators) if (outV[u].size === 1) out1++;
    return {
      threshold: thresholdStr,
      genesis_size: genesis.length,
      validators: nv,
      validator_fraction: nHonest ? nv / nHonest : 0,
      excluded_nodes: n - nHonest,
      validator_edges: validatorEdges,
      validator_mean_out: nv ? validatorEdges / nv : 0,
      validator_frac_out_1: nv ? out1 / nv : 0,
      validator_frac_out_le_2: nv ? validators.reduce((a, u) => a + (outV[u].size <= 2 ? 1 : 0), 0) / nv : 0,
      closed_dyads: closedDyads,
      waves: waves.map(w => w.length),
      num_waves: waves.length,
      final_yes: yes.size,
      final_no: holdouts.length,
      agreed_fraction: nv ? yes.size / nv : 0,
      quorum_found: quorumIndex !== null,
      tier1_wave: quorumIndex,
      tier1_size: quorumSize,
      tier2_size: quorumIndex !== null ? yes.size - quorumSize : null,
      holdouts: holdouts.length,
      disjoint_quorum_witness: disjointWitness,
      waveByNode,
      validatorAlive: alive,
    };
  }

  // --------------------------------------------------- weighted trust rows --
  function weightEntries(row) {
    if (row == null) return [];
    if (row instanceof Map) return Array.from(row.entries());
    if (Array.isArray(row)) {
      // array of [target, weight] pairs (or plain array -> weight 1)
      if (row.length && Array.isArray(row[0])) return row;
      return row.map(j => [j, 1]);
    }
    if (typeof row === "object") {
      return Object.keys(row).map(k => [Number(k), row[k]]);
    }
    return [];
  }

  function weightMap(row) {
    if (row instanceof Map) return row;
    const m = new Map();
    for (const [j, w] of weightEntries(row)) {
      if (w > 0) m.set(j, (m.get(j) || 0) + w);
    }
    return m;
  }

  function normalizeTrustRows(outSets, outWeights) {
    const n = outSets.length;
    const rows = new Array(n);
    if (!outWeights) {
      for (let i = 0; i < n; i++) {
        const outs = outSets[i];
        if (outs.size) {
          const share = 1 / outs.size;
          rows[i] = Array.from(outs, j => [j, share]);
        }
      }
      return rows;
    }
    for (let i = 0; i < n; i++) {
      let total = 0;
      const entries = [];
      for (const [j, w] of weightEntries(outWeights[i])) {
        if (w > 0) { entries.push([j, w]); total += w; }
      }
      if (total > 0) rows[i] = entries.map(([j, w]) => [j, w / total]);
    }
    return rows;
  }

  // ----------------------------------------------------------- EigenTrust --
  function analyzeEigenTrust(outSets, inSets, alpha = 0.15, pretrustSize = 20,
                             sybilNodes = null, tol = 1e-10, maxIter = 500, ids = null,
                             outWeights = null, implicitWeights = null) {
    const n = outSets.length;
    if (!n) return { error: "empty graph" };
    let pretrust;
    const sybilSetForPretrust = sybilNodes && sybilNodes.length
      ? new Set(sybilNodes) : null;
    const cand = [];
    for (let u = 0; u < n; u++) {
      if (outSets[u].size > 0 && !(sybilSetForPretrust && sybilSetForPretrust.has(u))) {
        cand.push(u);
      }
    }
    const pool = cand.length ? cand : Array.from({ length: n }, (_, i) => i);
    const popScore = (u) => {
      if (!sybilSetForPretrust) return inSets[u].size;
      let c = 0;
      for (const v of inSets[u]) if (!sybilSetForPretrust.has(v)) c++;
      return c;
    };
    pool.sort((a, b) => {
      const d = popScore(b) - popScore(a);
      if (d !== 0) return d;
      const ta = ids ? ids[a] : a, tb = ids ? ids[b] : b;
      return ta < tb ? -1 : ta > tb ? 1 : 0;
    });
    pretrust = pool.slice(0, Math.max(1, pretrustSize));
    const p = new Float64Array(n);
    for (const u of pretrust) p[u] = 1 / pretrust.length;
    const rows = normalizeTrustRows(outSets, outWeights);
    let t = Float64Array.from(p);
    let iterations = 0, delta = 1;
    const deltas = [];
    for (let it = 1; it <= maxIter; it++) {
      const acc = new Float64Array(n);
      for (let i = 0; i < n; i++) {
        const ti = t[i];
        if (ti === 0) continue;
        const row = rows[i];
        if (row) {
          for (let k = 0; k < row.length; k++) acc[row[k][0]] += ti * row[k][1];
        } else {
          for (const j of pretrust) acc[j] += ti * p[j];
        }
      }
      const tn = new Float64Array(n);
      let dl = 0;
      for (let j = 0; j < n; j++) {
        tn[j] = (1 - alpha) * acc[j] + alpha * p[j];
        dl += Math.abs(tn[j] - t[j]);
      }
      t = tn;
      delta = dl;
      deltas.push(dl);
      iterations = it;
      if (delta <= tol) break;
    }
    let best = 0;
    for (let i = 1; i < n; i++) if (t[i] > t[best]) best = i;
    const order = Array.from({ length: n }, (_, i) => i).sort((a, b) => (t[b] - t[a]) || (a - b));
    let top10 = 0;
    for (let i = 0; i < Math.min(10, order.length); i++) top10 += t[order[i]];
    const out = {
      alpha, pretrust_size: pretrust.length, pretrust_nodes: pretrust.slice(),
      iterations, converged: delta <= tol, final_delta: delta,
      top1_share: t[order[0]], top10_share: top10,
      gini: gini(t), top_node: order[0],
      scores: t, top_nodes: order.slice(0, 10), deltas,
    };
    if (implicitWeights && outWeights) {
      const anchor = new Float64Array(n);
      for (let j = 0; j < n; j++) anchor[j] = alpha * p[j];
      const explicitMass = new Float64Array(n);
      const implicitMass = new Float64Array(n);
      let danglingTotal = 0;
      for (let i = 0; i < n; i++) {
        if (t[i] === 0) continue;
        if (!rows[i]) { danglingTotal += t[i]; continue; }
        const comb = weightEntries(outWeights[i]).filter(([, w]) => w > 0);
        let totalW = 0;
        for (const [, w] of comb) totalW += w;
        if (totalW <= 0) { danglingTotal += t[i]; continue; }
        const impRow = weightMap(implicitWeights[i] || null);
        for (const [j, wComb] of comb) {
          const delivered = (1 - alpha) * t[i] * (wComb / totalW);
          const wImp = impRow.get(j) || 0;
          const impPart = wImp > 0 ? delivered * Math.min(1, wImp / wComb) : 0;
          implicitMass[j] += impPart;
          explicitMass[j] += delivered - impPart;
        }
      }
      if (danglingTotal) {
        const add = (1 - alpha) * danglingTotal;
        for (let j = 0; j < n; j++) anchor[j] += add * p[j];
      }
      const sset = new Set(sybilNodes || []);
      const sumGroup = (vec, wantSybil) => {
        let s = 0;
        for (let u = 0; u < n; u++) if (sset.has(u) === wantSybil) s += vec[u];
        return s;
      };
      let anchorMass = 0, explicitTotal = 0, implicitTotal = 0;
      for (let j = 0; j < n; j++) {
        anchorMass += anchor[j]; explicitTotal += explicitMass[j]; implicitTotal += implicitMass[j];
      }
      out.flow_attribution = {
        anchor_mass: anchorMass, explicit_mass: explicitTotal, implicit_mass: implicitTotal,
        sybil_mass_anchor: sumGroup(anchor, true),
        sybil_mass_explicit: sumGroup(explicitMass, true),
        sybil_mass_implicit: sumGroup(implicitMass, true),
        honest_mass_anchor: sumGroup(anchor, false),
        honest_mass_explicit: sumGroup(explicitMass, false),
        honest_mass_implicit: sumGroup(implicitMass, false),
      };
    }
    if (sybilNodes && sybilNodes.length) {
      const sset = new Set(sybilNodes);
      let share = 0;
      for (const u of sset) if (u >= 0 && u < n) share += t[u];
      out.sybil_trust_share = share;
      out.sybil_top10_count = order.slice(0, 10).filter(u => sset.has(u)).length;
      out.sybil_top10_share = order.slice(0, 10)
        .filter(u => sset.has(u)).reduce((a, u) => a + t[u], 0);
      // POV/ranking helpers given sybil set
    }
    if (sybilNodes && sybilNodes.length) out.sybilSet = new Set(sybilNodes);
    return out;
  }

  // Personalized EigenTrust from one node's POV.
  // mode "followees": pre-trust distribution = uniform over the nodes this
  //   account follows (its local trust row = the graph pattern as seed).
  // mode "self": classic personalized PageRank anchored on the account itself.
  // Dangling (out-degree 0) mass is redistributed via the same teleport vector.
  function analyzeEigenTrustPOV(outSets, inSets, node, alpha = 0.15,
                                mode = "followees", sybilNodes = null,
                                tol = 1e-10, maxIter = 800, outWeights = null) {
    const n = outSets.length;
    if (node < 0 || node >= n) throw new Error("bad POV node");
    const q = new Float64Array(n);
    if (mode === "self" || outSets[node].size === 0) {
      q[node] = 1;
    } else {
      const share = 1 / outSets[node].size;
      for (const v of outSets[node]) q[v] = share;
    }
    const rows = normalizeTrustRows(outSets, outWeights);
    let t = Float64Array.from(q);
    let iterations = 0, delta = 1;
    const deltas = [];
    for (let it = 1; it <= maxIter; it++) {
      const acc = new Float64Array(n);
      let dangling = 0;
      for (let i = 0; i < n; i++) {
        const ti = t[i];
        if (ti === 0) continue;
        const row = rows[i];
        if (row) {
          for (let k = 0; k < row.length; k++) acc[row[k][0]] += ti * row[k][1];
        } else {
          dangling += ti;
        }
      }
      const qWeight = alpha + (1 - alpha) * dangling;
      const tn = new Float64Array(n);
      let dl = 0;
      for (let j = 0; j < n; j++) {
        tn[j] = (1 - alpha) * acc[j] + qWeight * q[j];
        dl += Math.abs(tn[j] - t[j]);
      }
      t = tn;
      delta = dl;
      deltas.push(dl);
      iterations = it;
      if (delta <= tol) break;
    }
    const order = Array.from({ length: n }, (_, i) => i)
      .sort((a, b) => (t[b] - t[a]) || (a - b));
    let top10 = 0;
    for (let i = 0; i < Math.min(10, order.length); i++) top10 += t[order[i]];
    const out = {
      mode, seed_node: node,
      pretrust_followees: mode === "followees" && outSets[node].size > 0
        ? outSets[node].size : 0,
      alpha, iterations, converged: delta <= tol, final_delta: delta,
      top1_share: t[order[0]], top10_share: top10,
      gini: gini(t), top_node: order[0],
      scores: t, top_nodes: order.slice(0, 10), deltas,
    };
    if (sybilNodes && sybilNodes.length) {
      const sset = new Set(sybilNodes);
      let share = 0;
      for (const u of sset) if (u >= 0 && u < n) share += t[u];
      out.sybil_trust_share = share;
      out.sybil_top10_count = order.slice(0, 10).filter(u => sset.has(u)).length;
      out.sybil_top10_share = order.slice(0, 10)
        .filter(u => sset.has(u)).reduce((a, u) => a + t[u], 0);
    }
    return out;
  }

  // Exact all-node POV sybil shares via two reverse linear solves.
  // a = 1 + (1-alpha) C a ; r = 1_S + (1-alpha) C r
  // self-POV share(i) = r_i/a_i ; followees-POV share(i) = sum_f r_f / sum_f a_f
  function analyzeSybilPovShares(outSets, inSets, sybilNodes, alpha = 0.15,
                                 tol = 1e-10, maxIter = 2000, outWeights = null) {
    const n = outSets.length;
    const sybSet = sybilNodes
      ? (sybilNodes instanceof Set ? sybilNodes : new Set(sybilNodes))
      : new Set();
    const outArr = new Array(n);
    for (let i = 0; i < n; i++) outArr[i] = Array.from(outSets[i]);
    const rows = normalizeTrustRows(outSets, outWeights);
    const solve = (source) => {
      let x = Float64Array.from(source);
      const oneMinus = 1 - alpha;
      for (let it = 0; it < maxIter; it++) {
        const nx = new Float64Array(n);
        let delta = 0;
        for (let i = 0; i < n; i++) {
          const row = rows[i];
          let v = source[i];
          if (row) {
            let s = 0;
            for (let k = 0; k < row.length; k++) s += row[k][1] * x[row[k][0]];
            v += oneMinus * s;
          }
          nx[i] = v;
          delta += Math.abs(v - x[i]);
        }
        x = nx;
        if (delta < tol) break;
      }
      return x;
    };
    const ones = new Float64Array(n);
    ones.fill(1);
    const a = solve(ones);
    const srcS = new Float64Array(n);
    for (const u of sybSet) if (u >= 0 && u < n) srcS[u] = 1;
    const r = solve(srcS);
    const selfShares = new Float64Array(n);
    const followShares = new Float64Array(n);
    let honestCount = 0;
    for (let i = 0; i < n; i++) {
      selfShares[i] = a[i] > 0 ? r[i] / a[i] : 0;
      if (!sybSet.has(i)) honestCount++;
      const outs = outArr[i];
      if (outs.length) {
        let num = 0, den = 0;
        for (let k = 0; k < outs.length; k++) {
          num += r[outs[k]]; den += a[outs[k]];
        }
        followShares[i] = den > 0 ? num / den : 0;
      } else {
        followShares[i] = selfShares[i];
      }
    }
    const summarize = (shares) => {
      let cnt = 0, sum = 0;
      for (let i = 0; i < n; i++) {
        if (sybSet.has(i)) continue;
        const v = shares[i];
        sum += v;
        if (v > 0.5) cnt++;
      }
      return {
        catastrophic_count: cnt,
        catastrophic_fraction: honestCount ? cnt / honestCount : 0,
        mean_honest_share: honestCount ? sum / honestCount : 0,
        shares,
      };
    };
    return {
      alpha, threshold: 0.5,
      honest_nodes: honestCount,
      sybil_nodes: sybSet.size,
      followees: summarize(followShares),
      self: summarize(selfShares),
    };
  }

  // --------------------------------------------- DHT implicit-trust overlay --
  function upperBound(arr, x) {
    let lo = 0, hi = arr.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (arr[mid] <= x) lo = mid + 1; else hi = mid;
    }
    return lo;
  }

  function buildDhtImplicitLayer(outSets, sybilNodes, params) {
    const p = Object.assign({
      share: 0.10, degree: 20, target_mode: "uniform",
      sybil_multiplier: 5.0, skew_fraction: 0.0, weight_mode: "equal", seed: 1,
    }, params || {});
    const n = outSets.length;
    const share = Number(p.share), degree = Math.floor(Number(p.degree));
    if (!(share >= 0 && share <= 1)) throw new Error("share must be in [0, 1]");
    if (share > 0 && !(degree >= 1)) throw new Error("degree must be >= 1 when share > 0");
    if (!(p.target_mode === "uniform" || p.target_mode === "sybil-skew"))
      throw new Error("target_mode must be uniform or sybil-skew");
    if (!(p.weight_mode === "equal" || p.weight_mode === "random"))
      throw new Error("weight_mode must be equal or random");
    const syb = new Set(sybilNodes || []);
    const rng = makeRng(p.seed);
    const weights = new Array(n);
    for (let i = 0; i < n; i++) weights[i] = new Map();
    const outParams = {
      share, degree, target_mode: p.target_mode,
      sybil_multiplier: Number(p.sybil_multiplier),
      skew_fraction: Number(p.skew_fraction),
      weight_mode: p.weight_mode, seed: p.seed,
    };
    const explicitScale = share >= 1 ? 0.0 : 1.0;
    const empty = () => ({
      weights, params: outParams, explicit_scale: explicitScale,
      implicit_edges: 0, implicit_weight_total: 0,
      sybil_target_weight_share: 0, sybil_target_edge_share: 0, skewed_observers: 0,
    });
    if (share <= 0 || degree <= 0 || n < 2) return empty();
    const cumUniform = new Array(n);
    for (let i = 0; i < n; i++) cumUniform[i] = i + 1;
    const totalUniform = n;
    const useSkew = syb.size > 0 && p.target_mode === "sybil-skew";
    let cumSkew = null, totalSkew = 0;
    if (useSkew) {
      cumSkew = new Array(n);
      let accW = 0;
      const mult = Math.max(0, outParams.sybil_multiplier);
      for (let u = 0; u < n; u++) {
        accW += syb.has(u) ? mult : 1;
        cumSkew[u] = accW;
      }
      totalSkew = accW;
    }
    let skewedObservers = 0, implicitEdges = 0, implicitWeightTotal = 0;
    let sybilEdgeCount = 0, sybilWeightTotal = 0;
    for (let i = 0; i < n; i++) {
      const d = outSets[i].size;
      if (!d) continue;
      let skewed = false;
      if (useSkew && totalSkew > 0 && rng() < outParams.skew_fraction) {
        skewed = true;
        skewedObservers++;
      }
      const cum = skewed ? cumSkew : cumUniform;
      const total = skewed ? totalSkew : totalUniform;
      const want = Math.min(degree, n - 1);
      const chosen = [];
      const chosenSet = new Set();
      let attempts = 0;
      const maxAttempts = Math.max(100, want * 50);
      while (chosen.length < want && attempts < maxAttempts) {
        attempts++;
        let j = upperBound(cum, rng() * total);
        if (j >= n) j = n - 1;
        if (j === i || chosenSet.has(j)) continue;
        chosenSet.add(j);
        chosen.push(j);
      }
      if (!chosen.length) continue;
      const budget = share >= 1 ? d : share / (1 - share) * d;
      const vals = chosen.map(() => p.weight_mode === "equal" ? 1.0 : rng() + 1e-12);
      let vsum = 0;
      for (const v of vals) vsum += v;
      const row = new Map();
      for (let k = 0; k < chosen.length; k++) {
        const j = chosen[k];
        const w = budget * vals[k] / vsum;
        row.set(j, w);
        implicitWeightTotal += w;
        if (syb.has(j)) { sybilWeightTotal += w; sybilEdgeCount++; }
      }
      weights[i] = row;
      implicitEdges += row.size;
    }
    return {
      weights, params: outParams, explicit_scale: explicitScale,
      implicit_edges: implicitEdges,
      implicit_weight_total: implicitWeightTotal,
      sybil_target_weight_share: implicitWeightTotal > 0
        ? sybilWeightTotal / implicitWeightTotal : 0,
      sybil_target_edge_share: implicitEdges ? sybilEdgeCount / implicitEdges : 0,
      skewed_observers: skewedObservers,
    };
  }

  function combineTrustWeights(outSets, implicitWeights, explicitScale = 1.0) {
    const n = outSets.length;
    const combined = new Array(n);
    const scale = Number(explicitScale);
    for (let i = 0; i < n; i++) {
      const m = new Map();
      if (scale > 0) for (const j of outSets[i]) m.set(j, scale);
      const imp = weightMap(implicitWeights[i]);
      for (const [j, w] of imp) {
        if (w > 0) m.set(j, (m.get(j) || 0) + w);
      }
      combined[i] = m;
    }
    return combined;
  }

  // ---------------------------------------------------------------- analyze --
  function analyzeGraph(graph, opts) {
    opts = opts || {};
    const th = opts.scp_threshold || "2/3";
    const genesisSize = opts.genesis_size != null ? opts.genesis_size : 20;
    const alpha = opts.eigentrust_alpha != null ? opts.eigentrust_alpha : 0.15;
    const pretrustSize = opts.pretrust_size != null ? opts.pretrust_size : 20;
    const profile = computeProfile(graph);
    const includeS = !!opts.scp_include_sybils;
    const scp = analyzeScp(profile.outSets, profile.inSets, th, genesisSize, graph.ids,
      includeS ? null : graph.sybilIds);
    scp.sybil_mode = (graph.sybilIds && graph.sybilIds.length)
      ? (includeS ? "participant" : "oracle_excluded") : "no_sybils";
    const etExplicit = analyzeEigenTrust(profile.outSets, profile.inSets, alpha, pretrustSize,
      graph.sybilIds, 1e-10, 500, graph.ids);
    let et = etExplicit;
    let dhtOut = null;
    if (opts.dht) {
      const layer = buildDhtImplicitLayer(profile.outSets, graph.sybilIds, opts.dht);
      const combinedW = combineTrustWeights(profile.outSets, layer.weights,
        layer.explicit_scale);
      const etComb = analyzeEigenTrust(profile.outSets, profile.inSets, alpha, pretrustSize,
        graph.sybilIds, 1e-10, 500, graph.ids, combinedW, layer.weights);
      const etImp = analyzeEigenTrust(profile.outSets, profile.inSets, alpha, pretrustSize,
        graph.sybilIds, 1e-10, 500, graph.ids, layer.weights);
      et = etComb;
      dhtOut = {
        params: layer.params, implicit_edges: layer.implicit_edges,
        implicit_weight_total: layer.implicit_weight_total,
        sybil_target_weight_share: layer.sybil_target_weight_share,
        sybil_target_edge_share: layer.sybil_target_edge_share,
        skewed_observers: layer.skewed_observers,
        explicit_only: etExplicit, implicit_only: etImp, combined: etComb,
        delta_sybil_share: (etComb.sybil_trust_share || 0) - (etExplicit.sybil_trust_share || 0),
      };
    }
    const out = { profile, scp, eigentrust: et, graph };
    if (dhtOut) out.dht_implicit = dhtOut;
    return out;
  }

  return {
    BASE_DEFAULTS, PRESETS, TARGETS,
    generateGraph, computeProfile, analyzeScp, analyzeEigenTrust,
    analyzeEigenTrustPOV, analyzeSybilPovShares, analyzeGraph, gini,
    buildDhtImplicitLayer, combineTrustWeights,
  };
});
