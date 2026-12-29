/* Pattern Lab UI: measured-pattern generator, FBA/SCP view, and an EigenTrust
 * lab (global vs personal POV pre-trust + sybil simulation).
 * Uses window.PatternCore (pattern-core.js) and d3 v7.
 */
(function () {
  "use strict";
  const core = window.PatternCore;
  const $ = (id) => document.getElementById(id);

  const PRESET_UI_NODES = {
    "typical-social": 800,
    "epinions-trust": 1200,
    "slashdot-symmetric": 1200,
    "fedi-mastodon": 1200,
    "bluesky-modern": 1000,
    "modern-follow": 900,
  };
  const INTEGER_KEYS = new Set(["nodes", "communities", "utility_hubs", "sybil_targets",
    "sybil_cell_size", "template_size", "template_pool_k", "out_mode_degree",
    "local_closure_max_degree"]);

  // [key, label, min, max, step]
  const MAIN_KNOBS = [
    ["nodes", "Accounts (N)", 200, 3000, 50],
    ["isolate_frac", "Isolated accounts", 0, 0.8, 0.01],
    ["p_out_zero", "Lurkers (out-degree 0)", 0, 0.5, 0.001],
    ["p_out_one", "Follow exactly 1 account", 0, 0.6, 0.001],
    ["out_median", "Out-degree median (body)", 2, 150, 0.1],
    ["out_sigma", "Out-degree σ (log)", 0.4, 1.6, 0.05],
    ["in_alpha", "In-degree fitness α", 1.6, 6, 0.1],
    ["communities", "Communities", 0, 40, 1],
    ["homophily", "Homophily", 0, 0.95, 0.01],
    ["closure", "Triadic closure", 0, 0.5, 0.01],
    ["reciprocity", "Reciprocity (follow-back)", 0, 0.95, 0.01],
    ["utility_hubs", "Utility hubs (default-follow)", 0, 3, 1],
    ["utility_leaf_frac", "Hub-only leaves", 0, 0.7, 0.0005],
  ];
  const ADVANCED_KNOBS = [
    ["fitness_cap", "Fitness cap (0 = none)", 0, 10, 0.5],
    ["community_alpha", "Community size concentration", 0.2, 5, 0.1],
    ["mutualize_frac", "Reciprocity completion", 0, 1, 0.01],
    ["utility_hub_boost", "Utility hub boost", 1, 50, 0.5],
    ["utility_hub_out_degree", "Utility hub out-degree", 0, 50, 1],
    ["p_unfollowed", "Unfollowed source fraction", 0, 0.8, 0.01],
    ["template_frac", "Template hub-overlap accounts", 0, 0.9, 0.01],
    ["template_size", "Template out-degree (0 = drawn)", 0, 30, 1],
    ["template_pool_k", "Template hub pool size", 1, 100, 1],
    ["template_jitter_frac", "Template jitter", 0, 1, 0.01],
    ["out_mode_degree", "Out-degree mode (0 = off)", 0, 50, 1],
    ["out_mode_frac", "Out-degree mode mass", 0, 1, 0.01],
    ["pa_prior", "PA prior", 0, 10, 0.1],
    ["pa_exponent", "PA exponent", 0.2, 2, 0.05],
    ["symmetric_frac", "Symmetric-pair probability", 0, 1, 0.01],
    ["local_closure_frac", "Low-degree triangle closure", 0, 1, 0.01],
    ["local_closure_max_degree", "Local closure max degree", 2, 20, 1],
    ["age_attachment", "Age attachment exponent", 0, 3, 0.1],
  ];
  const SYBIL_RANGE_KNOBS = [
    ["sybil_frac", "Sybils per honest account", 0, 3, 0.05],
    ["sybil_inflow_frac", "Organic accounts redirected to sybil", 0, 0.5, 0.01],
    ["sybil_targets", "Sybil target hubs", 1, 10, 1],
    ["sybil_cell_size", "Sybil clique cell size (0 = all)", 0, 200, 1],
  ];

  const COMPARE_ROWS = [
    { label: "Out-degree mean", key: "out_mean", get: (p) => p.out_mean, fmt: (v) => v.toFixed(2) },
    { label: "Out-degree median", key: "out_median", get: (p) => p.out_median, fmt: (v) => v.toFixed(1) },
    { label: "Out-degree p90", key: "out_p90", get: (p) => p.out_p90, fmt: (v) => v.toFixed(1) },
    { label: "Out-degree = 0", key: "out_frac_zero", get: (p) => p.out_frac_zero, fmt: pct },
    { label: "Out-degree = 1", key: "out_frac_one", get: (p) => p.out_frac_one, fmt: pct },
    { label: "Out-degree Gini", key: "out_gini", get: (p) => p.out_gini, fmt: (v) => v.toFixed(3) },
    { label: "In-degree Gini", key: "in_gini", get: (p) => p.in_gini, fmt: (v) => v.toFixed(3) },
    { label: "In-degree top-1 share", key: "in_top1", get: (p) => p.in_top1, fmt: pct },
    { label: "In-degree top-10 share", key: "in_top10", get: (p) => p.in_top10, fmt: pct },
    { label: "In-degree tail α", key: "in_alpha", get: (p) => p.in_alpha, fmt: (v) => v == null ? "—" : v.toFixed(2) },
    { label: "Isolates", key: "isolate_frac", get: (p) => p.isolate_frac, fmt: pct },
    { label: "Sinks (out=0)", key: "sink_frac", get: (p) => p.sink_frac, fmt: pct },
    { label: "Sources (in=0)", key: "source_frac", get: (p) => p.source_frac, fmt: pct },
    { label: "Mutual edges", key: "mutual_frac", get: (p) => p.mutual_frac, fmt: pct },
    { label: "Reciprocity", key: "reciprocity", get: (p) => p.reciprocity, fmt: pct },
    { label: "Giant weak component", key: "giant_frac", get: (p) => p.giant_frac, fmt: pct },
    { label: "Largest SCC", key: "scc_frac", get: (p) => p.scc_frac, fmt: pct },
    { label: "Transitivity", key: "transitivity", get: (p) => p.transitivity, fmt: (v) => v.toFixed(3) },
    { label: "Avg local clustering", key: "clustering", get: (p) => p.clustering, fmt: (v) => v.toFixed(3) },
    { label: "Degree assortativity", key: "assortativity", get: (p) => p.assortativity, fmt: (v) => v.toFixed(3) },
    { label: "Modularity", key: "modularity", get: (p) => p.modularity, fmt: (v) => v.toFixed(3) },
    { label: "SCP validators", key: "validators_frac", get: (p, s) => s.validator_fraction, fmt: pct },
    { label: "Validators out-degree = 1", key: "validator_out1", get: (p, s) => s.validator_frac_out_1, fmt: pct },
  ];

  const ROLE_COLORS = {
    organic: "#4cc9f0",
    sink: "#8b5cf6",
    isolate: "#64748b",
    utility_hub: "#ffd166",
    utility_leaf: "#f59e0b",
    sybil: "#f72585",
  };
  const ROLE_LABELS = {
    organic: "Organic",
    sink: "Sink (out=0)",
    isolate: "Isolate",
    utility_hub: "Utility hub",
    utility_leaf: "Hub-only leaf",
    sybil: "Sybil",
  };
  const PALETTE = ["#4cc9f0", "#3a86ff", "#b388ff", "#72efdd", "#ffd166", "#06d6a0", "#f59e0b", "#8b5cf6", "#ff8fab", "#f72585"];

  const knobInputs = {};
  const state = {
    preset: "typical-social",
    view: "eigentrust",
    graph: null, profile: null, scp: null, et: null,
    selected: null,
    colorModeScp: "scp", colorModeEt: "catastrophe", colorMode: "catastrophe",
    povNode: null, pov: null, povCache: new Map(),
    povSample: null, povSampleKey: null,
    dhtResult: null, dhtWeights: null, combinedWeights: null,
    dhtConfigKey: "off", sybilPovDhtKey: null, sybilPovExplicit: null,
    viz: null,
  };
  let regenTimer = null;

  // ------------------------------------------------------------- utilities --
  function pct(v) {
    if (v == null || Number.isNaN(v)) return "—";
    return (v * 100).toFixed(1) + "%";
  }
  function num(v, d = 2) {
    if (v == null || Number.isNaN(v)) return "—";
    return Number(v).toLocaleString(undefined, { maximumFractionDigits: d });
  }
  function fmtStep(v, step) {
    const s = String(step);
    if (s.includes(".")) return Number(v).toFixed(s.split(".")[1].length);
    return String(Math.round(Number(v)));
  }
  function currentColorMode() { return state.view === "scp" ? state.colorModeScp : state.colorModeEt; }
  function setCurrentColorMode(v) {
    if (state.view === "scp") state.colorModeScp = v; else state.colorModeEt = v;
    state.colorMode = v;
  }
  function roleLabel(role) { return ROLE_LABELS[role] || role; }

  // ------------------------------------------------------------- controls --
  function buildPresetSelect() {
    const sel = $("preset-select");
    for (const [key, def] of Object.entries(core.PRESETS)) {
      const opt = document.createElement("option");
      opt.value = key;
      opt.textContent = def.label + " · " + key;
      sel.appendChild(opt);
    }
    sel.value = state.preset;
  }

  function addRangeKnob(containerId, [key, label, min, max, step], isSybil) {
    const wrap = document.createElement("div");
    wrap.className = "knob";
    const lab = document.createElement("label");
    const span = document.createElement("span");
    span.textContent = label;
    const out = document.createElement("output");
    lab.appendChild(span); lab.appendChild(out);
    const input = document.createElement("input");
    input.type = "range"; input.min = min; input.max = max; input.step = step;
    input.id = "param-" + key; input.dataset.key = key;
    input.addEventListener("input", () => { out.textContent = fmtStep(input.value, step); });
    if (isSybil) {
      input.addEventListener("change", scheduleRegenerate);
    }
    wrap.appendChild(lab); wrap.appendChild(input);
    $(containerId).appendChild(wrap);
    knobInputs[key] = { input, out, step, kind: "range", isSybil: !!isSybil };
  }
  function buildKnobs() {
    for (const spec of MAIN_KNOBS) {
      addRangeKnob(spec[0] === "nodes" ? "core-knobs" : "main-knobs", spec, false);
    }
    for (const spec of ADVANCED_KNOBS) addRangeKnob("advanced-knobs", spec, false);
    for (const spec of SYBIL_RANGE_KNOBS) addRangeKnob("sybil-knobs", spec, true);
    // select knob goes into the sybil container
    const wrap = document.createElement("div");
    wrap.className = "knob";
    const lab = document.createElement("label");
    const span = document.createElement("span");
    span.textContent = "Sybil strategy";
    lab.appendChild(span);
    const sel = document.createElement("select");
    sel.id = "param-sybil_strategy"; sel.dataset.key = "sybil_strategy";
    for (const opt of ["mixed", "clique", "star"]) {
      const o = document.createElement("option");
      o.value = opt; o.textContent = opt;
      sel.appendChild(o);
    }
    sel.addEventListener("change", scheduleRegenerate);
    wrap.appendChild(lab); wrap.appendChild(sel);
    $("sybil-knobs").appendChild(wrap);
    knobInputs.sybil_strategy = { input: sel, kind: "select", isSybil: true };
  }

  function setKnobValues(params, includeSybil = true) {
    for (const [key, ref] of Object.entries(knobInputs)) {
      if (ref.isSybil && !includeSybil) continue;
      const v = params[key] != null ? params[key] : core.BASE_DEFAULTS[key];
      if (ref.kind === "range") { ref.input.value = v; ref.out.textContent = fmtStep(v, ref.step); }
      else ref.input.value = v;
    }
  }
  function readParams() {
    const params = {};
    for (const [key, ref] of Object.entries(knobInputs)) {
      if (ref.kind === "select") params[key] = ref.input.value;
      else {
        let v = Number(ref.input.value);
        if (INTEGER_KEYS.has(key)) v = Math.round(v);
        params[key] = v;
      }
    }
    params.nodes = Math.max(10, Math.round(params.nodes));
    params.seed = Math.max(1, Math.round(Number($("seed").value) || 1));
    return params;
  }
  function applyPreset(preset) {
    state.preset = preset;
    const params = Object.assign({}, core.BASE_DEFAULTS, core.PRESETS[preset]);
    params.nodes = Math.min(params.nodes || 1200, PRESET_UI_NODES[preset] || 1000);
    // Sybils are an independent overlay in the UI; only sybil-stress preset
    // resets the sybil controls.
    setKnobValues(params, preset === "sybil-stress");
    const target = core.TARGETS[preset];
    const note = $("preset-note");
    if (target) {
      const scaleNote = target.nodes > 0
        ? " (target scale " + target.nodes.toLocaleString() + ")" : "";
      note.innerHTML = "Fitted against <b>" + target.label + "</b>. Preview scale N=" +
        params.nodes.toLocaleString() + scaleNote + ".";
    } else {
      note.innerHTML = "Generic dense-follow defaults — tune knobs or pick a measured preset for a target profile.";
    }
    $("preset-select").value = preset;
    const details = $("pattern-details");
    const summaryLabel = $("pattern-summary-label");
    if (details) details.open = preset !== "typical-social";
    if (summaryLabel) {
      summaryLabel.textContent = preset === "typical-social"
        ? "typical-social · default" : preset;
    }
  }
  function scheduleRegenerate() {
    clearTimeout(regenTimer);
    regenTimer = setTimeout(generateAndAnalyze, 180);
  }

  function readAlgoSettings() {
    return {
      scp_threshold: $("scp-threshold").value,
      genesis_size: Math.round(Number($("genesis-size").value) || 20),
      eigentrust_alpha: Number($("et-alpha").value) || 0.15,
      pretrust_size: Math.round(Number($("pretrust-size").value) || 20),
      pov_mode: $("pov-mode").value,
      scp_exclude_sybils: $("scp-exclude-sybils").checked,
      dht_share: Number($("dht-share").value) || 0,
      dht_degree: Math.max(1, Math.round(Number($("dht-degree").value) || 20)),
      dht_target_mode: $("dht-target-mode").value,
      dht_sybil_multiplier: Math.max(0, Number($("dht-sybil-multiplier").value) || 5),
      dht_skew_fraction: Number($("dht-skew-fraction").value) || 0,
      dht_weight_mode: $("dht-weight-mode").value,
      dht_seed: Math.max(1, Math.round(Number($("dht-seed").value) || 1)),
    };
  }

  // -------------------------------------------------------------- analysis --
  function runAlgorithms() {
    const s = readAlgoSettings();
    const full = state.profile;
    const exclude = s.scp_exclude_sybils ? (state.graph.sybilIds || []) : null;
    state.scp = core.analyzeScp(full.outSets, full.inSets,
      s.scp_threshold, s.genesis_size, state.graph.ids, exclude);
    state.scp.sybil_mode = (state.graph.sybilIds || []).length
      ? (s.scp_exclude_sybils ? "oracle_excluded" : "participant") : "no_sybils";
    const sybils = state.graph.sybilIds || [];
    const dhtOn = s.dht_share > 0 && s.dht_degree > 0;
    state.dhtConfigKey = dhtOn
      ? [s.dht_share, s.dht_degree, s.dht_target_mode, s.dht_sybil_multiplier,
         s.dht_skew_fraction, s.dht_weight_mode, s.dht_seed].join("|")
      : "off";
    if (dhtOn) {
      const layer = core.buildDhtImplicitLayer(full.outSets, sybils, {
        share: s.dht_share,
        degree: s.dht_degree,
        target_mode: s.dht_target_mode,
        sybil_multiplier: s.dht_sybil_multiplier,
        skew_fraction: s.dht_skew_fraction,
        weight_mode: s.dht_weight_mode,
        seed: s.dht_seed,
      });
      const combined = core.combineTrustWeights(full.outSets, layer.weights,
        layer.explicit_scale);
      const baseEt = core.analyzeEigenTrust(full.outSets, full.inSets,
        s.eigentrust_alpha, s.pretrust_size, sybils,
        1e-10, 500, state.graph.ids);
      const combEt = core.analyzeEigenTrust(full.outSets, full.inSets,
        s.eigentrust_alpha, s.pretrust_size, sybils,
        1e-10, 500, state.graph.ids, combined, layer.weights);
      const impEt = core.analyzeEigenTrust(full.outSets, full.inSets,
        s.eigentrust_alpha, s.pretrust_size, sybils,
        1e-10, 500, state.graph.ids, layer.weights);
      state.et = combEt;
      state.dhtWeights = layer.weights;
      state.combinedWeights = combined;
      state.dhtResult = {
        params: layer.params,
        implicit_edges: layer.implicit_edges,
        implicit_weight_total: layer.implicit_weight_total,
        sybil_target_weight_share: layer.sybil_target_weight_share,
        sybil_target_edge_share: layer.sybil_target_edge_share,
        skewed_observers: layer.skewed_observers,
        explicit_only: baseEt,
        implicit_only: impEt,
        delta_sybil_share: (combEt.sybil_trust_share || 0)
          - (baseEt.sybil_trust_share || 0),
      };
    } else {
      state.dhtWeights = null;
      state.combinedWeights = null;
      state.dhtResult = null;
      state.et = core.analyzeEigenTrust(full.outSets, full.inSets,
        s.eigentrust_alpha, s.pretrust_size, state.graph.sybilIds,
        1e-10, 500, state.graph.ids);
    }
    if (sybils.length) {
      if (state.sybilPovGraph !== state.graph ||
          state.sybilPovAlpha !== s.eigentrust_alpha ||
          state.sybilPovDhtKey !== state.dhtConfigKey || !state.sybilPov) {
        state.sybilPov = core.analyzeSybilPovShares(
          full.outSets, full.inSets, sybils, s.eigentrust_alpha,
          1e-10, 2000, state.combinedWeights);
        state.sybilPovExplicit = dhtOn
          ? core.analyzeSybilPovShares(full.outSets, full.inSets, sybils,
              s.eigentrust_alpha)
          : null;
        state.sybilPovGraph = state.graph;
        state.sybilPovAlpha = s.eigentrust_alpha;
        state.sybilPovDhtKey = state.dhtConfigKey;
      }
    } else {
      state.sybilPov = null; state.sybilPovGraph = null;
      state.sybilPovAlpha = null; state.sybilPovExplicit = null;
      state.sybilPovDhtKey = null;
    }
  }

  function honestSubgraphProfile(graph, fullProfile) {
    const sids = graph.sybilIds || [];
    if (!sids.length) return fullProfile;
    // Build the honest-only graph (excluding sybils everywhere) for SCP + pattern cards.
    const remap = new Map();
    const ids = [], comm = [], roles = [];
    for (let i = 0; i < graph.n; i++) {
      if (graph.roles[i] === "sybil") continue;
      remap.set(i, ids.length);
      ids.push(graph.ids[i]); comm.push(graph.comm[i]); roles.push(graph.roles[i]);
    }
    const edges = [];
    for (const [u, v] of graph.edges) {
      if (remap.has(u) && remap.has(v)) edges.push([remap.get(u), remap.get(v)]);
    }
    return core.computeProfile({ n: ids.length, ids, edges, comm, roles });
  }

  function generateAndAnalyze() {
    const status = $("status");
    status.className = "hint status";
    status.textContent = "Generating graph + analyzing…";
    $("generate-btn").disabled = true;
    setTimeout(() => {
      try {
        const t0 = performance.now();
        const params = readParams();
        const graph = core.generateGraph(params);
        const profile = core.computeProfile(graph);
        state.graph = graph; state.profile = profile;
        state.honestProfile = honestSubgraphProfile(graph, profile);
        state.selected = null;
        state.povNode = null; state.pov = null; state.povSample = null; state.povSampleKey = null;
        state.povCache.clear();
        runAlgorithms();
        if (state.view === "eigentrust") ensurePovSample();
        renderAll();
        const t1 = performance.now();
        status.textContent = `Generated ${graph.n.toLocaleString()} accounts · ${graph.edges.length.toLocaleString()} edges in ${Math.round(t1 - t0)} ms`;
      } catch (err) {
        status.className = "hint status error";
        status.textContent = "Error: " + err.message;
      } finally {
        $("generate-btn").disabled = false;
      }
    }, 15);
  }

  function rerunAlgorithms() {
    if (!state.graph) return;
    try {
      runAlgorithms();
      state.povCache.clear();
      state.povSample = null; state.povSampleKey = null;
      if (state.povNode != null) {
        try { state.pov = computePov(state.povNode); } catch (e) { state.pov = null; state.povNode = null; }
      }
      if (state.view === "eigentrust") ensurePovSample();
      renderAll();
    } catch (err) {
      $("status").className = "hint status error";
      $("status").textContent = "Error: " + err.message;
    }
  }

  function ensurePovSample() {
    const s = readAlgoSettings();
    const key = [state.graph.n, state.graph.edges.length, s.eigentrust_alpha,
                 s.pov_mode, state.dhtConfigKey].join("|");
    if (state.povSampleKey === key && state.povSample) return;
    const p = state.profile;
    const syb = new Set(state.graph.sybilIds || []);
    let pool = [];
    for (let u = 0; u < state.graph.n; u++) {
      if (p.outSets[u].size > 0 && !syb.has(u)) pool.push(u);
    }
    if (!pool.length) pool = Array.from({ length: state.graph.n }, (_, i) => i).filter(u => p.outSets[u].size > 0);
    pool.sort((a, b) => (p.inSets[a].size - p.inSets[b].size) || (a - b));
    const K = Math.min(8, pool.length);
    const chosen = [];
    for (let k = 0; k < K; k++) {
      const idx = K === 1 ? 0 : Math.round(k * (pool.length - 1) / (K - 1));
      if (!chosen.includes(pool[idx])) chosen.push(pool[idx]);
    }
    const results = chosen.map(u => computePov(u));
    const maxLen = results.reduce((m, r) => Math.max(m, r.deltas.length), 0);
    const avgDeltas = [];
    for (let i = 0; i < maxLen; i++) {
      let sum = 0, cnt = 0;
      for (const r of results) if (i < r.deltas.length) { sum += r.deltas[i]; cnt++; }
      if (cnt) avgDeltas.push(sum / cnt);
    }
    const iters = results.map(r => r.iterations);
    state.povSample = {
      key, nodes: chosen, results, avgDeltas,
      avgIters: iters.reduce((a, b) => a + b, 0) / (iters.length || 1),
      minIters: Math.min(...iters), maxIters: Math.max(...iters),
    };
    state.povSampleKey = key;
  }

  function computePov(nodeIndex) {
    const s = readAlgoSettings();
    const key = [nodeIndex, s.eigentrust_alpha, s.pov_mode, state.dhtConfigKey].join("|");
    if (state.povCache.has(key)) return state.povCache.get(key);
    const res = core.analyzeEigenTrustPOV(state.profile.outSets, state.profile.inSets,
      nodeIndex, s.eigentrust_alpha, s.pov_mode, state.graph.sybilIds,
      1e-10, 800, state.dhtResult ? state.combinedWeights : null);
    state.povCache.set(key, res);
    return res;
  }

  function sybilStats(scores) {
    const g = state.graph, p = state.profile;
    const ids = g.sybilIds || [];
    const sset = new Set(ids);
    const count = ids.length;
    const popShare = count / g.n;
    let share = 0;
    for (const u of ids) share += scores[u];
    const order = Array.from({ length: g.n }, (_, i) => i)
      .sort((a, b) => (scores[b] - scores[a]) || (a - b));
    const top10 = order.slice(0, 10);
    const sybTop = top10.filter(u => sset.has(u));
    const top10Share = sybTop.reduce((a, u) => a + scores[u], 0);
    let inflowEdges = 0, organicEdges = 0;
    for (const [u, v] of g.edges) {
      if (!sset.has(u)) {
        organicEdges++;
        if (sset.has(v)) inflowEdges++;
      }
    }
    const victims = new Set();
    for (const u of ids) for (const v of p.inSets[u]) if (!sset.has(v)) victims.add(v);
    const honestCount = g.n - count;
    return {
      count, honestCount, popShare, share, capture: popShare ? share / popShare : 0,
      top10Count: sybTop.length, top10Share, inflowEdges,
      edgeShare: organicEdges ? inflowEdges / organicEdges : 0,
      organicEdges,
      victims: victims.size, victimShare: honestCount ? victims.size / honestCount : 0,
    };
  }

  function currentPovMode() {
    return $("pov-mode").value === "followees" ? "followees" : "self";
  }
  function currentPovSybilStats() {
    if (!state.sybilPov) return null;
    return state.sybilPov[currentPovMode()];
  }
  function currentPovSybilShare(i) {
    const st = currentPovSybilStats();
    return st ? (st.shares[i] || 0) : 0;
  }

  // ---------------------------------------------------------------- views --
  function applyViewVisibility() {
    document.querySelectorAll("[data-view-only]").forEach(el => {
      el.hidden = el.dataset.viewOnly !== state.view;
    });
    document.querySelectorAll(".view-tab").forEach(btn => {
      const active = btn.dataset.view === state.view;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
  }

  function populateColorSelect() {
    const sel = $("color-mode");
    const options = state.view === "scp"
      ? [["scp", "FBA / SCP wave"], ["community", "Community"], ["role", "Role"]]
      : [["eigentrust", "EigenTrust (global)"], ["pov", "Selected node's POV"], ["catastrophe", "Catastrophic honest POV (>50% sybil)"], ["sybil", "Sybil vs organic"], ["community", "Community"], ["role", "Role"]];
    sel.innerHTML = options.map(([v, label]) => `<option value="${v}">${label}</option>`).join("");
    sel.value = currentColorMode();
    state.colorMode = sel.value;
  }

  function switchView(view) {
    if (view === state.view) return;
    // remember current selection color mode before switching
    state[state.view === "scp" ? "colorModeScp" : "colorModeEt"] = $("color-mode").value;
    state.view = view;
    applyViewVisibility();
    populateColorSelect();
    if (view === "eigentrust") ensurePovSample();
    renderAll();
  }

  // --------------------------------------------------------------- render --
  function renderAll() {
    applyViewVisibility();
    $("graph-subtitle").textContent = state.view === "scp" ? "· FBA / SCP" : "· EigenTrust";
    if (state.view === "scp") {
      renderScpCards();
      renderCompare();
      renderScpDetail();
      renderWaveTimeline();
      renderGraph();
    } else {
      ensurePovSample();
      renderEtCards();
      renderEtRanking();
      renderConvergence();
      renderSybilDetail();
      renderGraph();
    }
  }

  function renderScpCards() {
    const p = state.honestProfile || state.profile, s = state.scp, g = state.graph;
    const sybils = (g.sybilIds || []).length;
    const quorumBadge = s.quorum_found
      ? `<span class="badge good">Tier-1 quorum · ${num(s.tier1_size)} @ wave ${s.tier1_wave}</span>`
      : `<span class="badge bad">no Tier-1 quorum</span>`;
    const disjointBadge = s.disjoint_quorum_witness
      ? `<span class="badge bad">disjoint quorum exists</span>`
      : `<span class="badge good">no disjoint witness</span>`;
    $("scp-cards").innerHTML = `
      <div class="card">
        <h3>FBA / SCP <span class="badge">f = ${s.threshold}</span>${sybils ? (s.sybil_mode === "participant" ? ` <span class="badge bad">sybils PARTICIPATE in SCP (${num(sybils)})</span>` : ` <span class="badge warn">sybils oracle-excluded (${num(sybils)})</span>`) : ""}</h3>
        <div class="big">${pct(s.agreed_fraction)} <small>of validators agree</small></div>
        <div class="subline">${quorumBadge} ${disjointBadge}</div>
        <div class="metrics">
          <div><span>Validators</span><b>${num(s.validators)} · ${pct(s.validator_fraction)}</b></div>
          <div><span>Validator edges</span><b>${num(s.validator_edges)}</b></div>
          <div><span>Waves after genesis</span><b>${s.num_waves}</b></div>
          <div><span>Holdouts</span><b>${num(s.holdouts)}</b></div>
          <div><span>Closed dyads</span><b>${num(s.closed_dyads)}</b></div>
          <div><span>Validator mean out</span><b>${num(s.validator_mean_out, 2)}</b></div>
        </div>
      </div>
      <div class="card">
        <h3>Generated graph <span class="badge">${state.preset}</span></h3>
        <div class="big">${num(p.n)} <small>honest accounts${sybils ? ` + ${num(sybils)} sybils` : ""} · ${num(p.edges)} honest edges</small></div>
        <div class="subline">Honest pattern · mean out ${p.out_mean.toFixed(2)} · reciprocity ${pct(p.reciprocity)}</div>
        <div class="metrics">
          <div><span>Isolates / sinks / sources</span><b>${pct(p.isolate_frac)} / ${pct(p.sink_frac)} / ${pct(p.source_frac)}</b></div>
          <div><span>Mutual edges</span><b>${pct(p.mutual_frac)}</b></div>
          <div><span>Transitivity / clustering</span><b>${p.transitivity.toFixed(3)} / ${p.clustering.toFixed(3)}</b></div>
          <div><span>Modularity</span><b>${p.modularity.toFixed(3)}</b></div>
          <div><span>Largest SCC</span><b>${pct(p.scc_frac)}</b></div>
          <div><span>Out-degree = 1</span><b>${pct(p.out_frac_one)}</b></div>
        </div>
      </div>`;
  }

  function renderCompare() {
    const target = core.TARGETS[state.preset];
    const wrap = $("compare-table");
    const note = $("compare-note");
    if (!target) {
      wrap.innerHTML = `<div style="padding:14px;color:var(--faint)">No measured target for this generic preset — choose <b>epinions-trust</b>, <b>slashdot-symmetric</b>, <b>fedi-mastodon</b> or <b>bluesky-modern</b> to compare against a real dataset profile.</div>`;
      note.textContent = "";
      return;
    }
    let rows = "";
    for (const row of COMPARE_ROWS) {
      const tv = target[row.key];
      const gv = row.get(state.honestProfile || state.profile, state.scp);
      const ts = tv == null ? "—" : row.fmt(tv);
      const gs = gv == null ? "—" : row.fmt(gv);
      let delta = "—", cls = "na";
      if (tv != null && gv != null && Number.isFinite(tv) && Number.isFinite(gv)) {
        const base = Math.max(Math.abs(tv), 1e-9);
        const rel = (gv - tv) / base;
        delta = (rel >= 0 ? "+" : "") + (rel * 100).toFixed(0) + "%";
        const absErr = Math.abs(rel);
        cls = absErr <= 0.25 ? "ok" : absErr <= 0.6 ? "mid" : "off";
      }
      rows += `<tr><td class="metric">${row.label}</td><td>${ts}</td><td>${gs}</td><td class="delta ${cls}">${delta}</td></tr>`;
    }
    wrap.innerHTML = `<table class="compare"><thead><tr><th>Invariant</th><th>Target</th><th>Generated</th><th>Δ</th></tr></thead><tbody>${rows}</tbody></table>`;
    const compP = state.honestProfile || state.profile;
    const sybils = (state.graph.sybilIds || []).length;
    note.innerHTML = `Target: <b>${target.label}</b>. Generated honest subgraph: N=${compP.n.toLocaleString()}, E=${compP.edges.toLocaleString()}` +
      (sybils ? ` (${num(sybils)} sybils excluded from pattern comparison) ` : "") +
      `. Scale-dependent rows naturally differ when preview N ≠ target N.`;
  }

  function renderScpDetail() {
    const s = state.scp;
    const wavesLine = ["seed " + s.genesis_size]
      .concat(s.waves.map((c, i) => `wave ${i + 1}: ${c}`)).join(" → ");
    $("scp-detail").innerHTML = `
      <div class="kv">
        <div><span>Tier-1 quorum</span><b>${s.quorum_found ? `${num(s.tier1_size)} at wave ${s.tier1_wave}` : "not found"}</b></div>
        <div><span>Tier-2 validators</span><b>${s.tier2_size == null ? "—" : num(s.tier2_size)}</b></div>
        <div><span>Validators out=1</span><b>${pct(s.validator_frac_out_1)}</b></div>
        <div><span>Agreed / validators</span><b>${num(s.final_yes)} / ${num(s.validators)} (${pct(s.agreed_fraction)})</b></div>
        <div><span>Holdouts</span><b>${num(s.holdouts)}</b></div>
        <div><span>Closed dyads</span><b>${num(s.closed_dyads)}</b></div>
      </div>
      <div class="waves-line"><b>Cascade:</b> ${wavesLine}</div>
      <div>${s.disjoint_quorum_witness
        ? "Quorum intersection fails: the holdouts form a closed quorum disjoint from the Tier-1 quorum."
        : "No disjoint-quorum witness at this threshold."}</div>
      ${(state.graph.sybilIds || []).length ? (s.sybil_mode === "participant"
        ? `<div><b>Non-oracle mode:</b> ${num(state.graph.sybilIds.length)} sybil accounts participate in SCP/FBA like any other validator.</div>`
        : `<div><b>Oracle exclusion:</b> ${num(state.graph.sybilIds.length)} sybil accounts (and incident edges) are removed before SCP/FBA analysis using known labels.</div>`) : ""}`;
  }

  function renderWaveTimeline() {
    const s = state.scp;
    const items = [{ label: "seed", count: s.genesis_size, cls: "seed" }];
    s.waves.forEach((c, i) => items.push({ label: "W" + (i + 1), count: c, cls: "" }));
    if (s.holdouts > 0) items.push({ label: "holdout", count: s.holdouts, cls: "holdout" });
    const max = Math.max(1, ...items.map(x => x.count));
    $("wave-timeline").innerHTML = items.map(it => {
      const h = Math.max(4, Math.round(46 * Math.sqrt(it.count / max)));
      return `<div class="bar-wrap" title="${it.label}: ${it.count}">
        <div class="bar-count">${it.count}</div>
        <div class="bar ${it.cls}" style="height:${h}px"></div>
        <div class="bar-label">${it.label}</div></div>`;
    }).join("");
  }

  function renderEtCards() {
    const e = state.et, g = state.graph, sample = state.povSample;
    const stats = sybilStats(e.scores);
    const povStats = state.pov ? sybilStats(state.pov.scores) : null;
    const povIter = state.pov ? state.pov.iterations : null;
    const kv = (label, val) => `<div><span>${label}</span><b>${val}</b></div>`;
    let sybilCard;
    if (!stats.count) {
      sybilCard = `
        <h3>Sybil simulation <span class="badge">no sybils</span></h3>
        <div class="big">0% <small>trust captured</small></div>
        <div class="subline">Use the sybil controls in the sidebar to inject a sybil layer.</div>
        <div class="metrics">
          ${kv("Sybil accounts", "0")}
          ${kv("Organic followers", "0")}
          ${kv("Inflow edges", "0")}
          ${kv("In top-10", "0")}
        </div>`;
    } else {
      const boldCls = stats.share > 0.5 ? "bad" : stats.capture > 1 ? "warn" : "";
      const status = stats.share > 0.5 ? "MAJORITY" : stats.capture > 1 ? "over-represented" : "under-represented";
      sybilCard = `
        <h3>Sybil simulation <span class="badge ${boldCls}">${stats.count} sybils · ${pct(stats.popShare)} of accounts</span></h3>
        <div class="big">${pct(stats.share)} <small>global trust captured · ${status}</small></div>
        <div class="subline">Honest accounts hold ${pct(1 - stats.share)} · capture ×${stats.capture.toFixed(2)} vs account share</div>
        <div class="metrics">
          ${kv("Sybil / honest accounts", `${num(stats.count)} / ${num(g.n - stats.count)}`)}
          ${kv("Catastrophic honest POVs", state.sybilPov ? `${currentPovSybilStats().catastrophic_count} / ${num(state.sybilPov.honest_nodes)} (${pct(currentPovSybilStats().catastrophic_fraction)})` : "—")}
          ${kv("Sybils in top-10", `${stats.top10Count} · ${pct(stats.top10Share)}`)}
          ${kv("Organic followers", `${num(stats.victims)} · ${pct(stats.victimShare)} of honest`)}
          ${kv("Inflow edges", `${pct(stats.edgeShare)} of organic out-edges`)}
          ${kv("Selected POV sybil share", povStats ? pct(povStats.share) : "—")}
        </div>`;
    }
    let dhtCard = "";
    if (state.dhtResult) {
      const d = state.dhtResult, fa = e.flow_attribution || {};
      const baseShare = d.explicit_only.sybil_trust_share || 0;
      const combShare = e.sybil_trust_share || 0;
      const signedPct = (v) => (v >= 0 ? "+" : "") + pct(v);
      const catBase = state.sybilPovExplicit ? state.sybilPovExplicit : null;
      const catNow = state.sybilPov || null;
      const catLine = catBase && catNow
        ? `${catBase.followees.catastrophic_count} → ${catNow.followees.catastrophic_count} own-followees · ` +
          `${catBase.self.catastrophic_count} → ${catNow.self.catastrophic_count} self`
        : "—";
      dhtCard = `
      <div class="card wide">
        <h3>DHT implicit trust <span class="badge">β ${pct(d.params.share)} · degree ${d.params.degree} · ${d.params.target_mode}</span></h3>
        <div class="big">${pct(fa.implicit_mass || 0)} <small>of trust mass flows via implicit DHT edges</small></div>
        <div class="subline">Sybil global share ${pct(baseShare)} → ${pct(combShare)} (${signedPct(d.delta_sybil_share)}) · sybil target weight share ${pct(d.sybil_target_weight_share)} · ${d.implicit_edges.toLocaleString()} implicit links${d.params.target_mode === "sybil-skew" ? ` · ${pct(d.params.skew_fraction)} observers ×${d.params.sybil_multiplier}` : ""}</div>
        <div class="metrics">
          ${kv("Anchor / explicit / implicit mass", `${pct(fa.anchor_mass || 0)} / ${pct(fa.explicit_mass || 0)} / ${pct(fa.implicit_mass || 0)}`)}
          ${kv("Sybil mass: anchor / explicit / implicit", `${pct(fa.sybil_mass_anchor || 0)} / ${pct(fa.sybil_mass_explicit || 0)} / ${pct(fa.sybil_mass_implicit || 0)}`)}
          ${kv("Skewed observers", d.params.target_mode === "sybil-skew" ? `${num(d.skewed_observers)} · ×${d.params.sybil_multiplier}` : "— (uniform)")}
          ${kv("Implicit weights", `${num(d.implicit_weight_total, 1)} total · ${d.params.weight_mode}`)}
          ${kv("Catastrophic POV (baseline → combined)", catLine)}
          ${kv("Sybil target edge share", pct(d.sybil_target_edge_share))}
          ${kv("Implicit-only top-10 share", pct(d.implicit_only.top10_share))}
          ${kv("Pretrust unchanged", "explicit graph only")}
        </div>
      </div>`;
    }
    $("et-cards").innerHTML = `
      <div class="card">
        <h3>Global EigenTrust <span class="badge">α = ${e.alpha}${state.dhtResult ? " · + DHT implicit" : ""}</span></h3>
        <div class="big">${pct(e.top10_share)} <small>trust in top 10</small></div>
        <div class="subline">Shared pre-trust: top ${e.pretrust_size} most-followed by non-sybil accounts</div>
        <div class="metrics">
          ${kv("Top-1 share", pct(e.top1_share))}
          ${kv("Score Gini", e.gini.toFixed(3))}
          ${kv("Iterations", `${e.iterations} ${e.converged ? "✓" : "(cap)"}`)}
          ${kv("Top node", g.ids[e.top_node])}
        </div>
      </div>
      <div class="card">${sybilCard}</div>
      <div class="card">
        <h3>Convergence <span class="badge">α = ${e.alpha}</span></h3>
        <div class="big">${e.iterations} <small>vs ${sample.avgIters.toFixed(0)} avg personal iters</small></div>
        <div class="subline">Shared pre-trust vs personal pattern-as-seed pre-trust</div>
        <div class="metrics">
          ${kv("Shared convergence", e.converged ? `converged in ${e.iterations}` : "hit cap")}
          ${kv("Personal sample", `${sample.nodes.length} accounts · avg ${sample.avgIters.toFixed(1)} (${sample.minIters}–${sample.maxIters})`)}
          ${kv("Selected POV iterations", povIter == null ? "—" : `${povIter}${state.pov.converged ? " ✓" : " (cap)"}`)}
          ${kv("POV mode", $("pov-mode").value === "followees" ? "own followees" : "self (PPR)")}
        </div>
      </div>
      ${dhtCard}`;
  }

  function renderEtRanking() {
    const e = state.et, g = state.graph, p = state.profile;
    const title = $("et-ranking-title"), note = $("et-ranking-note"), reset = $("pov-reset"), list = $("et-ranking");
    let scores, nodes, isPov = false;
    if (state.povNode == null || !state.pov) {
      title.textContent = "Top trusted · EigenTrust";
      note.innerHTML = `Global EigenTrust scores (shared pre-trust set${state.dhtResult ? " + weak implicit DHT trust" : ""}). Click a node in the graph — or a row — to see the global trust ranking from its own POV.`;
      scores = e.scores; nodes = e.top_nodes; reset.hidden = true;
    } else {
      const pov = state.pov, nodeId = g.ids[state.povNode];
      isPov = true;
      title.textContent = `Trust from ${nodeId}'s POV`;
      const sybilWarn = g.roles[state.povNode] === "sybil"
        ? `<div class="badge bad" style="margin-bottom:6px">Warning: this is a sybil account's POV</div>` : "";
      const povSybilShare = currentPovSybilShare(state.povNode);
      const catWarn = g.roles[state.povNode] !== "sybil" && povSybilShare > 0.5
        ? `<div class="badge bad" style="margin-bottom:6px">Catastrophic POV: sybils hold ${pct(povSybilShare)} of this honest account's POV trust mass</div>`
        : "";
      if (pov.mode === "followees" && pov.pretrust_followees > 0) {
        note.innerHTML = sybilWarn + catWarn + `Personal pre-trust = uniform over <b>${pov.pretrust_followees}</b> followees of <b>${nodeId}</b> — the graph pattern itself is the pre-trust seed. α = ${pov.alpha}, converged in ${pov.iterations} iterations${pov.converged ? "" : " (cap)"}.`;
      } else if (pov.mode === "followees") {
        note.innerHTML = sybilWarn + catWarn + `<b>${nodeId}</b> follows nobody, so the personal pre-trust falls back to the account itself (self-anchored PageRank). α = ${pov.alpha}, converged in ${pov.iterations} iterations.`;
      } else {
        note.innerHTML = sybilWarn + catWarn + `Classic personalized PageRank: pre-trust is 100% on <b>${nodeId}</b> itself. α = ${pov.alpha}, converged in ${pov.iterations} iterations${pov.converged ? "" : " (cap)"}.`;
      }
      scores = pov.scores; nodes = pov.top_nodes; reset.hidden = false;
    }
    list.innerHTML = nodes.slice(0, 10).map((u, idx) => {
      const role = g.roles[u];
      const globalPart = isPov ? ` · global ${(e.scores[u] * 100).toFixed(2)}%` : "";
      return `<div class="row clickable ${role === "sybil" ? "sybil" : ""}" data-idx="${u}" title="View trust from this account's POV">
        <span class="rank">#${idx + 1}</span>
        <span class="id" title="${g.ids[u]}">${g.ids[u]}</span>
        <span class="tag">${roleLabel(role)} · in ${p.inDeg[u]} / out ${p.outDeg[u]}${globalPart}</span>
        <span class="score">${(scores[u] * 100).toFixed(2)}%</span>
      </div>`;
    }).join("") || `<div class="hint">No data</div>`;
    list.querySelectorAll(".row.clickable").forEach(row => {
      row.addEventListener("click", () => selectPovByIndex(Number(row.dataset.idx)));
    });
  }

  function renderConvergence() {
    const el = $("convergence-chart"), note = $("convergence-note");
    const s = state.et, sample = state.povSample, pov = state.pov;
    const series = [
      { name: "shared pre-trust", color: "#ffd166", values: s.deltas },
      { name: "personal avg (sample)", color: "#4cc9f0", values: sample.avgDeltas },
    ];
    if (pov) series.push({ name: "selected node POV", color: "#f72585", values: pov.deltas });
    const maxLen = Math.max(1, ...series.map(x => x.values.length));
    const allVals = series.flatMap(x => x.values).filter(v => v > 0);
    const yMin = allVals.length ? Math.min(...allVals) : 1e-12;
    const yMax = allVals.length ? Math.max(...allVals) : 1;
    const W = 520, H = 195, m = { l: 44, r: 10, t: 10, b: 24 };
    const x = d3.scaleLinear().domain([1, maxLen]).range([m.l, W - m.r]);
    const y = d3.scaleLog().domain([Math.max(yMin * 0.8, 1e-14), yMax * 1.3]).range([H - m.b, m.t]);
    const legend = series.map(x => `<span class="item"><i class="dot" style="background:${x.color}"></i>${x.name}</span>`).join("");
    el.innerHTML = `<div class="legend" style="margin:0 0 4px">${legend}</div>`;
    const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${W} ${H}`);
    const g = svg.append("g");
    g.append("g").attr("class", "grid").attr("transform", `translate(${m.l},0)`)
      .call(d3.axisLeft(y).ticks(4, "~g").tickSize(-(W - m.l - m.r)).tickFormat(""));
    g.append("g").attr("class", "axis").attr("transform", `translate(0,${H - m.b})`).call(d3.axisBottom(x).ticks(5).tickFormat(d3.format("d")));
    g.append("g").attr("class", "axis").attr("transform", `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(4, "~g"));
    for (const sr of series) {
      const pts = sr.values.map((v, i) => ({ i: i + 1, v })).filter(d => d.v > 0);
      if (!pts.length) continue;
      g.append("path").datum(pts).attr("fill", "none").attr("stroke", sr.color)
        .attr("stroke-width", 1.8).attr("stroke-opacity", 0.9)
        .attr("d", d3.line().x(d => x(d.i)).y(d => y(d.v)));
    }
    // tolerance line
    const tol = 1e-10;
    if (tol >= y.domain()[0] && tol <= y.domain()[1]) {
      g.append("line").attr("x1", m.l).attr("x2", W - m.r).attr("y1", y(tol)).attr("y2", y(tol))
        .attr("stroke", "#94a3b8").attr("stroke-dasharray", "3 4").attr("stroke-width", 1);
      g.append("text").attr("class", "series-label").attr("x", W - m.r).attr("y", y(tol) - 4)
        .attr("text-anchor", "end").text("tolerance 1e-10");
    }
    const modeLabel = $("pov-mode").value === "followees" ? "own-followees (pattern)" : "self (classic PPR)";
    note.innerHTML = `L1 change per iteration (log scale). Shared pre-trust: <b>${s.iterations}</b> iterations. ` +
      `Personal (${modeLabel}) pre-trust: average <b>${sample.avgIters.toFixed(1)}</b> iterations over ${sample.nodes.length} sampled accounts (${sample.minIters}–${sample.maxIters}).` +
      (pov ? ` Selected node POV: <b>${pov.iterations}</b> iterations.` : "") +
      ` Iterations are a diagnostic trace from each regime's own starting vector and tolerance; they are not a head-to-head convergence-speed comparison. The theoretical bound per step is (1−α), but the actual rate depends on the operator's second eigenvalue (and the dangling-mass handling differs between shared and personal pre-trust). Shared pre-trust resolves to one global ranking; each node's own followee seed localizes trust to its neighborhood (personalized PageRank).`;
  }

  function renderSybilDetail() {
    const g = state.graph;
    const stats = sybilStats(state.et.scores);
    if (!stats.count) {
      $("sybil-detail").innerHTML = `<div>No sybil accounts. Increase <b>Sybils per honest account</b> in the sidebar to append sybil cliques and test capture. Set <b>Organic accounts redirected to sybil</b> &gt; 0 to give sybils an inflow channel.</div>`;
      return;
    }
    const povStats = state.pov ? sybilStats(state.pov.scores) : null;
    const params = g.params;
    const kv = (label, val) => `<div><span>${label}</span><b>${val}</b></div>`;
    const status = stats.share > 0.5 ? "Sybils hold a MAJORITY of global trust" :
      stats.capture > 1 ? "Sybils are over-represented vs their account share" :
      "Sybils are under-represented vs their account share";
    const stMode = currentPovSybilStats();
    let catListHtml = "";
    if (stMode && stMode.catastrophic_count > 0) {
      const honest = [];
      for (let i = 0; i < g.n; i++) {
        if (g.roles[i] !== "sybil" && (stMode.shares[i] || 0) > 0.5) {
          honest.push([i, stMode.shares[i]]);
        }
      }
      honest.sort((a, b) => (b[1] - a[1]) || (a[0] - b[0]));
      const shown = honest.slice(0, 16);
      catListHtml = `<div class="cat-list"><b>Honest nodes with catastrophic POV (${currentPovMode() === "followees" ? "own-followees" : "self-PPR"} mode) — click to view:</b> ` +
        shown.map(([u, share]) => `<button class="cat-chip" data-idx="${u}" title="${(share * 100).toFixed(1)}% sybil POV trust">${g.ids[u]} · ${(share * 100).toFixed(0)}%</button>`).join("") +
        (honest.length > shown.length ? ` <span class="hint">+${honest.length - shown.length} more (use the Catastrophic color mode in the graph)</span>` : "") +
        `</div>`;
    }
    $("sybil-detail").innerHTML = `
      <div class="kv">
        ${kv("Sybil accounts", `${stats.count} · ${pct(stats.popShare)}`)}
        ${kv("Honest accounts", `${num(g.n - stats.count)} · ${pct(1 - stats.popShare)}`)}
        ${kv("Sybil global trust", `${pct(stats.share)} (×${stats.capture.toFixed(2)})`)}
        ${kv("Honest global trust", pct(1 - stats.share))}
        ${kv("Organic followers", `${stats.victims} · ${pct(stats.victimShare)} of honest`)}
        ${kv("Inflow edges", `${stats.inflowEdges} · ${pct(stats.edgeShare)} of organic out-edges`)}
        ${kv("Sybils in top-10", `${stats.top10Count} · ${pct(stats.top10Share)}`)}
        ${kv("Selected POV sybil share", povStats ? `${pct(povStats.share)} (×${povStats.capture.toFixed(2)})` : "—")}
        ${kv("Catastrophic honest POVs · own followees", state.sybilPov ? `${state.sybilPov.followees.catastrophic_count} / ${num(state.sybilPov.honest_nodes)} (${pct(state.sybilPov.followees.catastrophic_fraction)})` : "—")}
        ${kv("Catastrophic honest POVs · self PPR", state.sybilPov ? `${state.sybilPov.self.catastrophic_count} / ${num(state.sybilPov.honest_nodes)} (${pct(state.sybilPov.self.catastrophic_fraction)})` : "—")}
      </div>
      <div><b>${status}.</b> ${state.scp && state.scp.sybil_mode === "participant"
        ? "Sybils participate in FBA/SCP (non-oracle mode)."
        : "Sybils are oracle-excluded from FBA/SCP analysis."} This capture is measured in EigenTrust (global + selected POV).</div>
      <div><b>Catastrophic POV:</b> an honest account counts if its own POV gives sybils more than 50% of trust mass. In the graph, such honest nodes are ringed in red with a halo in every EigenTrust color mode (and highlighted by default in the Catastrophic color mode). Both personal pre-trust modes are computed exactly for all nodes via reverse propagation.${state.dhtResult ? " Current POV mode includes the DHT implicit layer; the explicit-only baseline is shown in the DHT card." : ""}</div>
      <div>Strategy <b>${params.sybil_strategy}</b> · targets ${params.sybil_targets} · cell size ${params.sybil_cell_size || "all"} · ${Number(params.sybil_frac).toFixed(2)} sybils per honest account · inflow ${pct(params.sybil_inflow_frac)}. Closed cliques need inflow: mass leaks to pre-trusted peers at each α step (≈(1−α)/α amplification of whatever trust reaches them).</div>
      ${state.dhtResult ? `<div><b>DHT implicit layer:</b> β=${pct(state.dhtResult.params.share)} of each active row goes to ${state.dhtResult.params.degree} DHT targets (${state.dhtResult.params.target_mode}, ${state.dhtResult.params.weight_mode} weights, seed ${state.dhtResult.params.seed}). Implicit links are not drawn; global/POV scores and rings use the combined weighted rows.</div>` : ""}
      ${catListHtml}`;
    $("sybil-detail").querySelectorAll(".cat-chip").forEach(btn => {
      btn.addEventListener("click", () => selectPovByIndex(Number(btn.dataset.idx)));
    });
  }

  // ----------------------------------------------------------------- graph --
  function colorForNode(d, mode) {
    if (mode === "scp") {
      if (d.role === "sybil" && state.scp && state.scp.sybil_mode !== "participant") return "#f72585";
      if (!d.validatorAlive) return "#334155";
      if (d.wave === 0) return "#ffd166";
      if (d.wave > 0) {
        const maxW = Math.max(1, state.scp.num_waves);
        return d3.interpolateRgbBasis(["#3a86ff", "#4cc9f0", "#72efdd"])(Math.min(1, d.wave / maxW));
      }
      return "#ff5d73";
    }
    if (mode === "eigentrust" || mode === "pov") {
      let scores, maxVal;
      if (mode === "pov" && state.pov) {
        scores = state.pov.scores; maxVal = state.viz ? state.viz.maxPov : Math.max(...scores);
      } else {
        scores = state.et.scores; maxVal = state.viz ? state.viz.maxEt : Math.max(...scores);
      }
      const t = maxVal > 0 ? Math.pow(scores[d.i] / maxVal, 0.35) : 0;
      return d3.interpolateRgbBasis(["#26304a", "#3a86ff", "#4cc9f0", "#ffd166"])(t);
    }
    if (mode === "catastrophe") {
      if (d.role === "sybil") return "#f72585";
      return "#3a86ff";
    }
    if (mode === "sybil") {
      if (d.role === "sybil") return "#f72585";
      if (d.role === "isolate") return "#334155";
      return "#3a86ff";
    }
    if (mode === "community") {
      if (d.comm < 0) return "#f72585";
      return PALETTE[d.comm % PALETTE.length];
    }
    return ROLE_COLORS[d.role] || "#64748b";
  }

  function nodeRadius(d, mode) {
    let r = 2.0 + Math.min(15, Math.sqrt(d.inDeg) * 1.35);
    if (mode === "sybil" && d.role === "sybil") r += 3;
    return r;
  }

  function renderLegend() {
    const mode = state.colorMode, legend = $("graph-legend");
    let html = "";
    if (mode === "scp") {
      html = `
        <span class="item"><i class="dot" style="background:#ffd166"></i>genesis seed</span>
        <span class="item"><i class="dot" style="background:#4cc9f0"></i>agreed in waves (blue → teal)</span>
        <span class="item"><i class="dot" style="background:#ff5d73"></i>validator holdout</span>
        <span class="item"><i class="dot" style="background:#334155"></i>non-validator / pruned</span>
        <span class="item"><i class="dot" style="background:#f72585"></i>sybil (excluded from SCP)</span>`;
    } else if (mode === "eigentrust") {
      html = `<span class="item">Global EigenTrust score</span><span class="gradient"></span><span class="item">low → high</span>`;
    } else if (mode === "pov") {
      const label = state.pov && state.povNode != null ? `POV of ${state.graph.ids[state.povNode]}` : "click a node to compute its POV";
      html = `<span class="item">${label}</span><span class="gradient"></span><span class="item">low → high</span>`;
    } else if (mode === "catastrophe") {
      html = `<span class="item"><i class="dot" style="background:#f72585"></i>sybil account (pink fill)</span>
        <span class="item"><i class="ring-dot"></i>honest POV gives sybils &gt;50% trust (amber ring, honest fill)</span>
        <span class="item"><i class="dot" style="background:#3a86ff"></i>other honest account</span>`;
    } else if (mode === "sybil") {
      html = `<span class="item"><i class="dot" style="background:#f72585"></i>sybil account</span>
        <span class="item"><i class="dot" style="background:#3a86ff"></i>other account</span>
        <span class="item"><i class="dot" style="background:#334155"></i>isolate</span>`;
    } else if (mode === "community") {
      html = PALETTE.slice(0, 7).map((c, i) => `<span class="item"><i class="dot" style="background:${c}"></i>community ${i}</span>`).join("")
        + `<span class="item"><i class="dot" style="background:#f72585"></i>sybil</span><span class="item"><i class="dot" style="background:#64748b"></i>isolated</span>`;
    } else {
      html = Object.entries(ROLE_COLORS).map(([role, color]) =>
        `<span class="item"><i class="dot" style="background:${color}"></i>${ROLE_LABELS[role]}</span>`).join("");
    }
    if (state.view === "eigentrust" && state.sybilPov && state.sybilPov.honest_nodes) {
      const st = currentPovSybilStats();
      html += ` <span class="item"><i class="ring-dot"></i>ring: honest POV gives sybils &gt;50% trust (${st.catastrophic_count}/${state.sybilPov.honest_nodes})</span>`;
    }
    legend.innerHTML = html;
  }

  function applyColors() {
    if (!state.viz) return;
    const { nodeSel, edgeSel } = state.viz;
    const mode = state.colorMode;
    nodeSel.select("circle.node-dot")
      .attr("fill", d => colorForNode(d, mode))
      .attr("r", d => nodeRadius(d, mode))
      .attr("fill-opacity", d => {
        if (mode === "scp" && !d.validatorAlive) return 0.55;
        if (mode === "sybil" && d.role !== "sybil") return 0.5;
        return 0.95;
      });
    const st = currentPovSybilStats();
    const showRing = (d) => state.view === "eigentrust" && st &&
      d.role !== "sybil" && (st.shares[d.i] || 0) > 0.5;
    nodeSel.select("circle.pov-halo")
      .attr("display", d => showRing(d) ? null : "none")
      .attr("r", d => nodeRadius(d, mode) + 4.2);
    nodeSel.select("circle.pov-ring")
      .attr("display", d => showRing(d) ? null : "none")
      .attr("r", d => nodeRadius(d, mode) + 3.2);
    const showEdges = $("show-edges").checked;
    edgeSel.style("display", showEdges ? null : "none");
    renderLegend();
  }

  function showTooltip(event, d) {
    const wrap = $("graph-svg").parentElement;
    const rect = wrap.getBoundingClientRect();
    const tip = $("tooltip");
    const parts = [];
    if (state.view === "scp") {
      const waveText = d.role === "sybil" ? (state.scp.sybil_mode === "participant" ? "sybil participant" : "excluded (oracle sybil)")
        : d.wave === 0 ? "seed (wave 0)"
        : d.wave > 0 ? "wave " + d.wave
        : d.validatorAlive ? "holdout" : "non-validator";
      parts.push(`SCP: ${waveText}`);
    } else {
      parts.push(`EigenTrust: ${(d.etScore * 100).toFixed(2)}%`);
      if (d.role !== "sybil" && state.sybilPov) {
        const share = currentPovSybilShare(d.i);
        parts.push(`POV sybil mass: ${(share * 100).toFixed(1)}%${share > 0.5 ? " · CATASTROPHIC" : ""}`);
      }
      if (state.pov) parts.push(`POV ${state.graph.ids[state.povNode]}: ${(state.pov.scores[d.i] * 100).toFixed(2)}%`);
    }
    tip.innerHTML = `<b>${d.id}</b><br>
      role: ${roleLabel(d.role)}<br>
      in ${d.inDeg} · out ${d.outDeg} · community ${d.comm}<br>
      ${parts.join("<br>")}`;
    tip.classList.remove("hidden");
    const left = Math.min(rect.width - 220, event.clientX - rect.left + 12);
    const top = Math.max(6, Math.min(rect.height - 96, event.clientY - rect.top + 12));
    tip.style.left = Math.max(6, left) + "px";
    tip.style.top = top + "px";
  }
  function hideTooltip() { $("tooltip").classList.add("hidden"); }

  function selectScpNode(d) {
    state.selected = d.i;
    if (state.viz) state.viz.nodeSel.classed("selected", n => n.i === d.i);
    const s = state.scp, p = state.profile, g = state.graph;
    const waveText = d.role === "sybil" ? (s.sybil_mode === "participant" ? "sybil participating in SCP" : "excluded (oracle) — sybil account not in SCP")
      : d.wave === 0 ? "genesis seed (wave 0)"
      : d.wave > 0 ? `agreed in wave ${d.wave}`
      : d.validatorAlive ? "validator holdout" : "not a validator (peer-pruned)";
    const det = $("node-detail");
    det.classList.remove("hidden");
    det.innerHTML = `<b>${d.id}</b> ${roleLabel(d.role)} · community ${g.comm[d.i]}
      <div class="detail-grid">
        <div><span>In / out degree</span> <strong>${p.inDeg[d.i]} / ${p.outDeg[d.i]}</strong></div>
        <div><span>SCP</span> <strong>${waveText}</strong></div>
        <div><span>Role</span> <strong>${roleLabel(d.role)}</strong></div>
      </div>`;
  }

  function selectPovByIndex(idx) {
    if (state.view !== "eigentrust") return;
    try {
      state.pov = computePov(idx);
      state.povNode = idx;
      state.selected = idx;
      state.colorModeEt = "pov"; state.colorMode = "pov";
      $("color-mode").value = "pov";
      $("node-detail").classList.add("hidden");
      if (state.viz) state.viz.nodeSel.classed("selected", n => n.i === idx);
      applyColors();
      renderEtCards();
      renderEtRanking();
      renderConvergence();
      renderSybilDetail();
    } catch (err) {
      $("status").className = "hint status error";
      $("status").textContent = "POV error: " + err.message;
    }
  }

  function clearPov() {
    state.povNode = null; state.pov = null; state.selected = null;
    if (state.colorModeEt === "pov") { state.colorModeEt = "eigentrust"; state.colorMode = "eigentrust"; }
    if ($("color-mode") && state.view === "eigentrust") $("color-mode").value = state.colorModeEt;
    if (state.viz) state.viz.nodeSel.classed("selected", false);
    applyColors();
    renderEtCards();
    renderEtRanking();
    renderConvergence();
    renderSybilDetail();
  }

  function renderGraph() {
    const svgEl = $("graph-svg");
    const wrap = svgEl.parentElement;
    const width = Math.max(320, wrap.clientWidth || 900);
    const height = Math.max(360, wrap.clientHeight || 520);
    const svg = d3.select(svgEl);
    svg.selectAll("*").remove();
    svg.attr("viewBox", `0 0 ${width} ${height}`);
    hideTooltip();

    const graph = state.graph, profile = state.profile, scp = state.scp, et = state.et;
    const maxEt = Math.max(...et.scores);
    const maxPov = state.pov ? Math.max(...state.pov.scores) : maxEt;
    state.viz = { maxEt, maxPov };
    const nodes = [];
    for (let i = 0; i < graph.n; i++) {
      nodes.push({
        i, id: graph.ids[i], role: graph.roles[i], comm: graph.comm[i],
        inDeg: profile.inDeg[i], outDeg: profile.outDeg[i],
        wave: i < scp.waveByNode.length ? scp.waveByNode[i] : -1,
        validatorAlive: i < scp.validatorAlive.length ? !!scp.validatorAlive[i] : false,
        etScore: et.scores[i],
      });
    }
    let edgeList = graph.edges;
    const maxDisplayEdges = 10000;
    let sampled = false;
    if (edgeList.length > maxDisplayEdges) {
      const step = edgeList.length / maxDisplayEdges;
      const sub = [];
      for (let k = 0; k < maxDisplayEdges; k++) sub.push(edgeList[Math.floor(k * step)]);
      edgeList = sub; sampled = true;
    }
    $("graph-hint").textContent = sampled
      ? `showing ${edgeList.length.toLocaleString()} of ${graph.edges.length.toLocaleString()} edges (sampled)`
      : `${graph.edges.length.toLocaleString()} edges`;
    const links = edgeList.map(([u, v]) => ({ source: u, target: v }));

    const root = svg.append("g");
    svg.call(d3.zoom().scaleExtent([0.2, 10]).on("zoom", (ev) => root.attr("transform", ev.transform)));

    const edgeSel = root.append("g").selectAll("line").data(links).join("line").attr("class", "edge");
    const nodeSel = root.append("g").selectAll("g").data(nodes).join("g").attr("class", "node");
    nodeSel.append("circle").attr("class", "node-dot").attr("fill", d => colorForNode(d, state.colorMode));
    nodeSel.append("circle").attr("class", "pov-halo")
      .attr("fill", "none").attr("stroke", "#ffb703").attr("stroke-width", 6)
      .attr("stroke-opacity", 0.25).attr("pointer-events", "none").attr("display", "none");
    nodeSel.append("circle").attr("class", "pov-ring")
      .attr("fill", "none").attr("stroke", "#ffb703").attr("stroke-width", 3)
      .attr("stroke-opacity", 1).attr("pointer-events", "none").attr("display", "none");

    const sim = d3.forceSimulation(nodes)
      .force("link", d3.forceLink(links).id(d => d.i).distance(22).strength(0.10))
      .force("charge", d3.forceManyBody().strength(-24).theta(0.9))
      .force("center", d3.forceCenter(width / 2, height / 2))
      .force("collide", d3.forceCollide().radius(d => 3 + Math.min(15, Math.sqrt(d.inDeg) * 1.35)))
      .alphaDecay(0.035)
      .on("tick", () => {
        edgeSel.attr("x1", d => d.source.x).attr("y1", d => d.source.y)
          .attr("x2", d => d.target.x).attr("y2", d => d.target.y);
        nodeSel.attr("transform", d => `translate(${d.x},${d.y})`);
      });

    const drag = d3.drag()
      .on("start", (ev, d) => {
        ev.sourceEvent.stopPropagation();
        if (!ev.active) sim.alphaTarget(0.25).restart();
        d.fx = d.x; d.fy = d.y;
      })
      .on("drag", (ev, d) => { d.fx = ev.x; d.fy = ev.y; })
      .on("end", (ev, d) => {
        if (!ev.active) sim.alphaTarget(0);
        d.fx = null; d.fy = null;
      });
    nodeSel.call(drag)
      .on("mousemove", (ev, d) => showTooltip(ev, d))
      .on("mouseleave", hideTooltip)
      .on("click", (ev, d) => {
        ev.stopPropagation();
        if (state.view === "eigentrust") selectPovByIndex(d.i);
        else selectScpNode(d);
      });

    svg.on("click", () => {
      if (state.view === "eigentrust") clearPov();
      else {
        state.selected = null;
        nodeSel.classed("selected", false);
        $("node-detail").classList.add("hidden");
      }
    });

    state.viz = { nodeSel, edgeSel, nodes, links, sim, maxEt, maxPov };
    applyColors();
    if (state.selected != null) nodeSel.classed("selected", n => n.i === state.selected);
  }

  // ---------------------------------------------------------------- events --
  function bindEvents() {
    document.querySelectorAll(".view-tab").forEach(btn => {
      btn.addEventListener("click", () => switchView(btn.dataset.view));
    });
    $("preset-select").addEventListener("change", (ev) => {
      applyPreset(ev.target.value);
      generateAndAnalyze();
    });
    $("generate-btn").addEventListener("click", generateAndAnalyze);
    $("random-seed-btn").addEventListener("click", () => {
      $("seed").value = Math.floor(Math.random() * 999999) + 1;
      generateAndAnalyze();
    });
    $("color-mode").addEventListener("change", (ev) => {
      setCurrentColorMode(ev.target.value);
      applyColors();
    });
    $("show-edges").addEventListener("change", applyColors);
    $("pov-reset").addEventListener("click", clearPov);

    for (const [id, outId, fmt] of [
      ["genesis-size", "genesis-size-out", v => String(v)],
      ["et-alpha", "et-alpha-out", v => Number(v).toFixed(2)],
      ["pretrust-size", "pretrust-out", v => String(v)],
      ["dht-share", "dht-share-out", v => Number(v).toFixed(2)],
      ["dht-degree", "dht-degree-out", v => String(Math.round(Number(v)))],
      ["dht-sybil-multiplier", "dht-sybil-multiplier-out", v => Number(v).toFixed(1)],
      ["dht-skew-fraction", "dht-skew-fraction-out", v => Number(v).toFixed(2)],
    ]) {
      $(id).addEventListener("input", () => { $(outId).textContent = fmt($(id).value); });
    }
    for (const id of ["scp-threshold", "genesis-size", "et-alpha", "pretrust-size", "pov-mode",
                      "scp-exclude-sybils", "dht-share", "dht-degree", "dht-target-mode",
                      "dht-sybil-multiplier", "dht-skew-fraction", "dht-weight-mode", "dht-seed"]) {
      $(id).addEventListener("change", rerunAlgorithms);
    }
    let resizeTimer = null;
    window.addEventListener("resize", () => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => { if (state.graph) renderGraph(); }, 250);
    });
  }

  function init() {
    buildPresetSelect();
    buildKnobs();
    bindEvents();
    state.view = "eigentrust";
    applyViewVisibility();
    populateColorSelect();
    setKnobValues(core.BASE_DEFAULTS, true);
    applyPreset(state.preset);
    generateAndAnalyze();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
