#!/usr/bin/env python3
"""Profile a directed follow/trust graph into a reusable invariant table.

The output is the structural signature ("pattern") used to calibrate synthetic
social-graph generators. It works on any directed edge list whose semantics are
``follower -> followee`` (a.k.a. trustor -> trustee).

Edge-list formats
-----------------
* CSV / TSV / semicolon / whitespace separated.
* Header names are auto-detected (``source,target[,timestamp]``,
  ``follower_id,following_id``, ``u,v``, ``from,to``, ...), or pass
  ``--source-col`` / ``--target-col`` / ``--time-col`` explicitly (name or
  0-based index).
* Headerless files use column 0 = source, column 1 = target; pass
  ``--time-col 2`` if a third timestamp column exists.
* ``--nodes`` adds accounts that appear in no edge (isolated / lurker accounts),
  which matters for isolate fractions when a full account universe is known. Use
  ``--node-col`` to pick the id column of a CSV.

Examples
--------
    python3 scripts/generate_graph.py --nodes 2000 --out /tmp/synthetic.csv
    python3 scripts/profile_graph.py /tmp/synthetic.csv --json /tmp/synth.json

    python3 scripts/profile_graph.py /path/to/edges.csv \\
        --nodes /path/to/accounts.csv --node-col id --json /tmp/profile.json

All metrics are exact except where noted (path lengths are BFS-sampled;
in-degree tail is a Clauset-style Hill/KS fit; spectral gap is power iteration
and is skipped on very large graphs). Standard library only.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import sys
from collections import defaultdict
from datetime import datetime, timezone
from heapq import heappop, heappush
from pathlib import Path

SOURCE_NAMES = {
    "source", "src", "from", "u", "follower", "follower_id", "followerid",
    "follower_did", "actor", "user", "user_id", "account", "account_id",
    "from_id", "source_id", "trustor", "member",
}
TARGET_NAMES = {
    "target", "tgt", "to", "v", "following", "following_id", "followingid",
    "followee", "followee_id", "followee_did", "followed", "followed_id",
    "to_id", "target_id", "trustee",
}
TIME_NAMES = {
    "timestamp", "time", "ts", "created_at", "createdat", "created", "date",
    "datetime", "t", "event_time", "followed_at",
}
SIGN_NAMES = {
    "sign", "weight", "sentiment", "polarity", "label", "value", "trust",
}
HEADER_VOCAB = SOURCE_NAMES | TARGET_NAMES | TIME_NAMES | {
    "id", "name", "follower_name", "following_name", "is_mutual",
}


# --------------------------------------------------------------------------- #
# small stats helpers
# --------------------------------------------------------------------------- #

def mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def quantile_sorted(xs, q):
    if not xs:
        return 0.0
    if len(xs) == 1:
        return float(xs[0])
    pos = q * (len(xs) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(xs[lo])
    return float(xs[lo] + (xs[hi] - xs[lo]) * (pos - lo))


def gini(xs):
    xs = sorted(x for x in xs if x >= 0)
    n = len(xs)
    total = sum(xs)
    if n == 0 or total == 0:
        return 0.0
    weighted = sum((2 * (i + 1) - n - 1) * x for i, x in enumerate(xs))
    return weighted / (n * total)


def pearson(a, b):
    n = len(a)
    if n < 3:
        return 0.0
    ma = sum(a) / n
    mb = sum(b) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    if va == 0 or vb == 0:
        return 0.0
    return cov / math.sqrt(va * vb)


def ranks(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    r = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def spearman(a, b):
    if len(a) < 3:
        return 0.0
    return pearson(ranks(a), ranks(b))


def _hurwitz_zeta(s, a, terms=80):
    """Hurwitz zeta(s, a) = sum_{k>=0} (a+k)^-s via Euler-Maclaurin."""
    if s <= 1.0:
        return float("inf")
    total = 0.0
    for k in range(terms):
        total += (a + k) ** (-s)
    x = a + terms
    total += (x ** (1.0 - s)) / (s - 1.0)
    total += 0.5 * (x ** (-s))
    total += (s / 12.0) * (x ** (-s - 1.0))
    total -= (s * (s + 1.0) * (s + 2.0) / 720.0) * (x ** (-s - 3.0))
    return total


def _discrete_loglik(alpha, xmin, n, sum_log):
    z = _hurwitz_zeta(alpha, float(xmin))
    if not math.isfinite(z) or z <= 0:
        return -float("inf")
    return -n * math.log(z) - alpha * sum_log


def _fit_alpha_discrete(xmin, n, sum_log):
    """Golden-section MLE of alpha for a discrete power law x>=xmin."""
    lo, hi = 1.05, 25.0
    gr = (math.sqrt(5.0) - 1.0) / 2.0
    c = hi - gr * (hi - lo)
    d = lo + gr * (hi - lo)
    fc = _discrete_loglik(c, xmin, n, sum_log)
    fd = _discrete_loglik(d, xmin, n, sum_log)
    for _ in range(58):
        if fc > fd:
            hi = d
            d, fd = c, fc
            c = hi - gr * (hi - lo)
            fc = _discrete_loglik(c, xmin, n, sum_log)
        else:
            lo = c
            c, fc = d, fd
            d = lo + gr * (hi - lo)
            fd = _discrete_loglik(d, xmin, n, sum_log)
    alpha = 0.5 * (lo + hi)
    # observed Fisher information via second difference of log-likelihood
    h = 0.01
    f0 = _discrete_loglik(alpha, xmin, n, sum_log)
    fp = _discrete_loglik(alpha + h, xmin, n, sum_log)
    fm = _discrete_loglik(alpha - h, xmin, n, sum_log)
    info = -(fp - 2.0 * f0 + fm) / (h * h)
    se = math.sqrt(1.0 / info) if info > 0 else None
    return alpha, se


def _ks_discrete(alpha, xmin, tail):
    """KS distance between discrete power-law CDF and empirical CDF."""
    n = len(tail)
    z0 = _hurwitz_zeta(alpha, float(xmin))
    ks = 0.0
    cum = 0
    i = 0
    while i < n:
        v = tail[i]
        j = i
        while j < n and tail[j] == v:
            j += 1
        count = j - i
        cum += count
        # model CDF at v = 1 - zeta(alpha, v+1)/zeta(alpha, xmin)
        # zeta(alpha, v+1) = zeta(alpha, xmin) - sum_{k=xmin}^{v} k^-alpha
        tail_prob = _hurwitz_zeta(alpha, float(v + 1)) / z0
        model_cdf = 1.0 - tail_prob
        model_prev = 1.0 - (_hurwitz_zeta(alpha, float(v)) / z0) if v > xmin else 0.0
        d1 = abs(cum / n - model_cdf)
        d2 = abs((cum - count) / n - model_prev)
        if d1 > ks:
            ks = d1
        if d2 > ks:
            ks = d2
        i = j
    return ks


def _ks_p_value(ks, n):
    """Asymptotic Kolmogorov-Smirnov p-value (approximate)."""
    en = math.sqrt(n) * ks
    if en <= 0:
        return 1.0
    total = 0.0
    for k in range(1, 100):
        term = math.exp(-2.0 * k * k * en * en)
        if k % 2 == 1:
            total += term
        else:
            total -= term
        if term < 1e-18:
            break
    return max(0.0, min(1.0, 2.0 * total))


def fit_powerlaw_tail(values, min_tail=50):
    """Discrete power-law fit: discrete MLE alpha and KS-chosen xmin.

    All unique positive values with at least ``min_tail`` observations are
    candidate xmins (tie-safe via bisect). Returns alpha, approximate SE/CI,
    KS distance and asymptotic KS p-value, or None if too few positive values.
    """
    import bisect
    xs = sorted(v for v in values if v > 0)
    n = len(xs)
    if n < min_tail:
        return None
    # suffix sums of log(x) for O(1) sum_log per candidate
    prefix_log = [0.0] * (n + 1)
    for i, x in enumerate(xs):
        prefix_log[i + 1] = prefix_log[i] + math.log(x)
    candidates = []
    i = 0
    while i < n:
        v = xs[i]
        j = i + 1
        while j < n and xs[j] == v:
            j += 1
        if n - i >= min_tail:
            candidates.append(i)
        i = j
    if not candidates:
        # only one unique value repeated; fall back to it
        candidates = [0]
    best = None
    for idx in candidates:
        xmin = xs[idx]
        tail = xs[idx:]
        nt = len(tail)
        if nt < min_tail:
            continue
        sum_log = prefix_log[n] - prefix_log[idx]
        alpha, se = _fit_alpha_discrete(xmin, nt, sum_log)
        ks = _ks_discrete(alpha, xmin, tail)
        cand = {
            "method": "discrete_mle",
            "alpha": alpha,
            "alpha_se": se,
            "ci95": [alpha - 1.96 * se, alpha + 1.96 * se] if se else None,
            "xmin": xmin,
            "ks": ks,
            "ks_p": _ks_p_value(ks, nt),
            "n_tail": nt,
        }
        if best is None or cand["ks"] < best["ks"]:
            best = cand
    return best


def norm_name(s):
    return s.strip().lower().replace("-", "_").replace(" ", "_")


def detect_delimiter(line):
    if "\t" in line:
        return "\t"
    if "," in line:
        return ","
    if ";" in line:
        return ";"
    return None  # whitespace


def parse_timestamp(raw):
    s = str(raw).strip()
    if not s:
        return None
    try:
        val = float(s)
        # heuristic: ns / us / ms vs seconds
        av = abs(val)
        if av > 1e17:
            val /= 1e9
        elif av > 1e14:
            val /= 1e6
        elif av > 1e11:
            val /= 1000.0
        return val
    except ValueError:
        pass
    text = s.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return None


def resolve_col(spec, header):
    """spec is a column name or 0-based index (string); header may be None."""
    if spec is None:
        return None
    try:
        idx = int(spec)
        return idx
    except ValueError:
        pass
    if header is None:
        raise SystemExit(f"column {spec!r} requested but file has no header")
    target = norm_name(spec)
    for i, name in enumerate(header):
        if norm_name(name) == target:
            return i
    raise SystemExit(f"column {spec!r} not found; columns are {header}")


def read_table(path):
    """Return (rows, header) where rows are lists of strings, comments skipped."""
    rows = []
    header = None
    with open(path, newline="", encoding="utf-8") as fh:
        raw_lines = fh.readlines()
    lines = [ln for ln in raw_lines if ln.strip() and not ln.lstrip().startswith("#")]
    if not lines:
        return rows, header
    delim = detect_delimiter(lines[0])
    if delim is None:
        rows = [ln.split() for ln in lines]
    else:
        reader = csv.reader(lines, delimiter=delim, quotechar='"')
        rows = [r for r in reader if r]
    return rows, None


def load_edges(path, source_col, target_col, time_col):
    rows, _ = read_table(path)
    if not rows:
        raise SystemExit(f"no rows in {path}")
    first = [norm_name(c) for c in rows[0]]
    has_header = (
        (any(c in SOURCE_NAMES for c in first) and any(c in TARGET_NAMES for c in first))
        or (source_col is not None and norm_name(str(source_col)) in first and target_col is not None and norm_name(str(target_col)) in first)
    )
    if has_header:
        header = rows[0]
        data = rows[1:]
        src_i = resolve_col(source_col, header) if source_col is not None else next(
            i for i, c in enumerate(first) if c in SOURCE_NAMES)
        tgt_i = resolve_col(target_col, header) if target_col is not None else next(
            i for i, c in enumerate(first) if c in TARGET_NAMES)
        if time_col is not None:
            time_i = resolve_col(time_col, header)
        else:
            time_i = next((i for i, c in enumerate(first) if c in TIME_NAMES), None)
    else:
        header = None
        data = rows
        src_i = int(source_col) if source_col is not None else 0
        tgt_i = int(target_col) if target_col is not None else 1
        time_i = int(time_col) if time_col is not None else None
    if src_i >= len(rows[0]) or tgt_i >= len(rows[0]):
        raise SystemExit(f"column index out of range in {path}")

    edges = {}
    duplicates = 0
    self_loops = 0
    for r in data:
        if len(r) <= max(src_i, tgt_i):
            continue
        u = r[src_i].strip()
        v = r[tgt_i].strip()
        if not u or not v:
            continue
        t = None
        if time_i is not None and time_i < len(r):
            t = parse_timestamp(r[time_i])
        key = (u, v)
        if u == v:
            self_loops += 1
            continue
        if key in edges:
            duplicates += 1
            if t is not None and (edges[key] is None or t < edges[key]):
                edges[key] = t
        else:
            edges[key] = t
    return edges, duplicates, self_loops


def load_signed_edges(path, source_col, target_col, sign_col):
    """Load a signed directed edge list. Returns (edges_map, signs, duplicates, self_loops)."""
    rows, _ = read_table(path)
    if not rows:
        raise SystemExit(f"no rows in {path}")
    first = [norm_name(c) for c in rows[0]]
    has_header = (
        (any(c in SOURCE_NAMES for c in first) and any(c in TARGET_NAMES for c in first))
        or (source_col is not None and norm_name(str(source_col)) in first
            and target_col is not None and norm_name(str(target_col)) in first)
    )
    if has_header:
        header = rows[0]
        data = rows[1:]
        src_i = resolve_col(source_col, header) if source_col is not None else next(
            i for i, c in enumerate(first) if c in SOURCE_NAMES)
        tgt_i = resolve_col(target_col, header) if target_col is not None else next(
            i for i, c in enumerate(first) if c in TARGET_NAMES)
        if sign_col is not None:
            sign_i = resolve_col(sign_col, header)
        else:
            sign_i = next((i for i, c in enumerate(first) if c in SIGN_NAMES), None)
            if sign_i is None:
                raise SystemExit("could not detect sign column; pass --sign-col")
    else:
        data = rows
        src_i = int(source_col) if source_col is not None else 0
        tgt_i = int(target_col) if target_col is not None else 1
        sign_i = int(sign_col) if sign_col is not None else 2
    edges = {}
    signs = {}
    duplicates = 0
    self_loops = 0
    for r in data:
        if len(r) <= max(src_i, tgt_i, sign_i):
            continue
        u = r[src_i].strip(); v = r[tgt_i].strip()
        if not u or not v:
            continue
        if u == v:
            self_loops += 1
            continue
        try:
            sign = float(r[sign_i])
        except (ValueError, IndexError):
            continue
        key = (u, v)
        if key in edges:
            duplicates += 1
        edges[key] = None
        signs[key] = sign
    return edges, signs, duplicates, self_loops


def load_nodes(path, node_col):
    ids = []
    with open(path, newline="", encoding="utf-8") as fh:
        sample = fh.read(4096)
        fh.seek(0)
        first_line = sample.splitlines()[0] if sample.splitlines() else ""
        delim = detect_delimiter(first_line)
        if delim is None:
            for ln in fh:
                s = ln.strip()
                if not s or s.startswith("#"):
                    continue
                tok = s.split()[0]
                if norm_name(tok) == "id" and node_col is None and not ids:
                    continue
                ids.append(tok)
            return ids
        rows = list(csv.reader(fh, delimiter=delim, quotechar='"'))
    if not rows:
        return ids
    header_names = [norm_name(c) for c in rows[0]]
    if node_col is not None and norm_name(str(node_col)) in header_names:
        idx = header_names.index(norm_name(str(node_col)))
        data = rows[1:]
    elif node_col is not None:
        try:
            idx = int(node_col)
        except ValueError:
            raise SystemExit(f"node column {node_col!r} not found in {path}")
        data = rows[1:] if not _is_int(rows[0][idx] if idx < len(rows[0]) else "") else rows
    else:
        # single-column csv or first column, skip a header row if it looks like one
        idx = 0
        if header_names and header_names[0] in HEADER_VOCAB | {"node", "node_id"}:
            data = rows[1:]
        else:
            data = rows
    for r in data:
        if idx < len(r) and r[idx].strip():
            ids.append(r[idx].strip())
    return ids


def _is_int(s):
    try:
        int(str(s))
        return True
    except ValueError:
        return False


def load_truth_roles(path):
    """Read generate_graph.py --truth-out (id,community,role) -> {id: role}."""
    roles = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if "id" in row and "role" in row:
                roles[row["id"].strip()] = row["role"].strip()
    return roles


# --------------------------------------------------------------------------- #
# graph algorithms
# --------------------------------------------------------------------------- #

def weak_components(n, und):
    comp_id = [-1] * n
    sizes = []
    for s in range(n):
        if comp_id[s] != -1:
            continue
        cid = len(sizes)
        size = 0
        stack = [s]
        comp_id[s] = cid
        while stack:
            u = stack.pop()
            size += 1
            for v in und[u]:
                if comp_id[v] == -1:
                    comp_id[v] = cid
                    stack.append(v)
        sizes.append(size)
    return comp_id, sizes


def kosaraju(n, out_adj, in_adj):
    visited = bytearray(n)
    order = []
    for s in range(n):
        if visited[s]:
            continue
        visited[s] = 1
        stack = [(s, 0)]
        while stack:
            v, i = stack[-1]
            if i < len(out_adj[v]):
                stack[-1] = (v, i + 1)
                w = out_adj[v][i]
                if not visited[w]:
                    visited[w] = 1
                    stack.append((w, 0))
            else:
                order.append(v)
                stack.pop()
    comp = [-1] * n
    sizes = []
    for s in reversed(order):
        if comp[s] != -1:
            continue
        cid = len(sizes)
        size = 0
        comp[s] = cid
        stack = [s]
        while stack:
            v = stack.pop()
            size += 1
            for w in in_adj[v]:
                if comp[w] == -1:
                    comp[w] = cid
                    stack.append(w)
        sizes.append(size)
    return comp, sizes


def triangle_stats(n, und, max_exact_edges=300000, sample_nodes=800):
    """Return (global_transitivity, avg_local_clustering, exact_flag)."""
    deg = [len(a) for a in und]
    m = sum(deg) // 2
    if m == 0:
        return 0.0, 0.0, True, [None] * n
    exact = m <= max_exact_edges
    if exact:
        focus = None
    else:
        active = [u for u in range(n) if deg[u] >= 2]
        rng = random.Random(2026)
        if len(active) > sample_nodes:
            active = rng.sample(active, sample_nodes)
        focus = set(active)

    if exact:
        order = sorted(range(n), key=lambda v: (deg[v], v))
        pos = [0] * n
        for i, v in enumerate(order):
            pos[v] = i
        fwd = [[] for _ in range(n)]
        for u in range(n):
            pu = pos[u]
            fwd[u] = [v for v in und[u] if pos[v] > pu]
        tri = [0] * n
        mark = [0] * n
        stamp = 0
        for u in range(n):
            stamp += 1
            for v in fwd[u]:
                mark[v] = stamp
            for v in fwd[u]:
                for w in fwd[v]:
                    if mark[w] == stamp:
                        tri[u] += 1
                        tri[v] += 1
                        tri[w] += 1
        triangles = sum(tri) // 3
        triples = sum(d * (d - 1) // 2 for d in deg)
        transitivity = 3.0 * triangles / triples if triples else 0.0
        cl_sum = 0.0
        cl_cnt = 0
        local = [None] * n
        for u in range(n):
            if deg[u] >= 2:
                c = tri[u] / (deg[u] * (deg[u] - 1) / 2.0)
                local[u] = c
                cl_sum += c
                cl_cnt += 1
        return transitivity, (cl_sum / cl_cnt if cl_cnt else 0.0), True, local

    # sampled local clustering + transitivity estimated over sampled nodes
    total_tri = 0
    total_triples = 0
    cl_sum = 0.0
    cl_cnt = 0
    for u in focus:
        neigh = und[u]
        if len(neigh) < 2:
            continue
        nset = set(neigh)
        t = 0
        for v in neigh:
            for w in und[v]:
                if w != u and w in nset and v < w:
                    t += 1
        t //= 1  # each edge between neighbors counted once? see note
        # Each triangle at u is counted once per neighbor-neighbor edge (u,v),(u,w)
        # in the loop above: for v in neigh, w in und[v] & nset & v<w -> once.
        triples_u = len(neigh) * (len(neigh) - 1) / 2.0
        total_tri += t
        total_triples += triples_u
        cl_sum += t / triples_u if triples_u else 0.0
        cl_cnt += 1
    trans = total_tri / total_triples if total_triples else 0.0
    return trans, (cl_sum / cl_cnt if cl_cnt else 0.0), False, None


def degree_assortativity(n, und):
    """Newman's degree assortativity on the undirected simple projection."""
    edges = []
    deg = [len(a) for a in und]
    for u in range(n):
        for v in und[u]:
            if u < v:
                edges.append((u, v))
    if not edges:
        return 0.0
    m = len(edges)
    # directed edges in both directions as Newman defines it
    s1 = 0.0
    s2 = 0.0
    s3 = 0.0
    for u, v in edges:
        ku, kv = deg[u], deg[v]
        s1 += ku + kv
        s2 += ku * kv
        s3 += ku * ku + kv * kv
    # sums over the 2m directed half-edges
    mean_k = s1 / (2.0 * m)
    num = s2 / m - mean_k * mean_k
    den = s3 / (2.0 * m) - mean_k * mean_k
    return num / den if den else 0.0


def kcore_decomposition(n, und):
    deg = [len(a) for a in und]
    heap = [(deg[u], u) for u in range(n)]
    heap = [(d, u) for d, u in heap if d > 0]
    # heapify with all nodes (including zeros) so isolated get core 0
    heap = [(deg[u], u) for u in range(n)]
    heap.sort()
    removed = bytearray(n)
    core = [0] * n
    while heap:
        d, u = heappop(heap)
        if removed[u] or d != deg[u]:
            continue
        removed[u] = 1
        core[u] = d
        for v in und[u]:
            if not removed[v] and deg[v] > d:
                deg[v] -= 1
                heappush(heap, (deg[v], v))
    return core


def louvain_communities(n, und, max_iter=25):
    """Deterministic Louvain local-moving phase (returns labels + count)."""
    deg = [len(a) for a in und]
    m2 = float(sum(deg))
    if m2 == 0:
        return list(range(n)), n
    comm = list(range(n))
    tot = [float(deg[u]) for u in range(n)]
    for _ in range(max_iter):
        moved = 0
        for u in range(n):
            ku = deg[u]
            if ku == 0:
                continue
            cu = comm[u]
            tot[cu] -= ku
            neigh_w = defaultdict(float)
            for v in und[u]:
                neigh_w[comm[v]] += 1.0
            best_c = cu
            best_gain = neigh_w.get(cu, 0.0) - tot[cu] * ku / m2
            for c, w in neigh_w.items():
                gain = w - tot[c] * ku / m2
                if gain > best_gain + 1e-12 or (abs(gain - best_gain) <= 1e-12 and c < best_c):
                    best_gain = gain
                    best_c = c
            comm[u] = best_c
            tot[best_c] += ku
            if best_c != cu:
                moved += 1
        if moved == 0:
            break
    mapping = {}
    canon = [0] * n
    for u in range(n):
        c = comm[u]
        if c not in mapping:
            mapping[c] = len(mapping)
        canon[u] = mapping[c]
    return canon, len(mapping)


def modularity(n, und, labels):
    m = sum(len(a) for a in und) // 2
    if m == 0:
        return 0.0
    internal = defaultdict(int)
    degree_sum = defaultdict(int)
    for u in range(n):
        cu = labels[u]
        degree_sum[cu] += len(und[u])
        for v in und[u]:
            if u < v and labels[v] == cu:
                internal[cu] += 1
    q = 0.0
    for c, dsum in degree_sum.items():
        lc = internal.get(c, 0)
        q += lc / m - (dsum / (2.0 * m)) ** 2
    return q


def bfs_distances(source, und):
    dist = {source: 0}
    frontier = [source]
    d = 0
    while frontier:
        d += 1
        nxt = []
        for u in frontier:
            for v in und[u]:
                if v not in dist:
                    dist[v] = d
                    nxt.append(v)
        frontier = nxt
    return dist


def shortest_path_stats(n, und, giant_nodes, max_sources=100, edge_budget=8_000_000):
    """BFS-sampled undirected distances inside the giant weak component."""
    m = sum(len(a) for a in und) // 2
    if not giant_nodes:
        return None
    k = max(3, min(max_sources, edge_budget // max(m, 1)))
    rng = random.Random(7)
    nodes = list(giant_nodes)
    if len(nodes) > k:
        sources = rng.sample(nodes, k)
    else:
        sources = nodes
    all_d = []
    per_source_means = []
    for s in sources:
        dist = bfs_distances(s, und)
        ds = [d for t, d in dist.items() if t != s]
        if ds:
            per_source_means.append(mean(ds))
        all_d.extend(ds)
    if not all_d:
        return None
    all_d.sort()
    ci = None
    if len(per_source_means) >= 2:
        mval = mean(per_source_means)
        var = sum((x - mval) ** 2 for x in per_source_means) / (len(per_source_means) - 1)
        ci = 1.96 * math.sqrt(var / len(per_source_means))
    return {
        "scope": "undirected_giant_component",
        "sampled_sources": len(sources),
        "mean_distance": mean(all_d),
        "mean_distance_ci95": ci,
        "median_distance": quantile_sorted(all_d, 0.5),
        "p90_distance": quantile_sorted(all_d, 0.9),
        "max_distance": max(all_d),
    }


def spectral_gap_stats(n, und, giant_nodes, max_nodes=30000, max_edges=300000):
    """Random-walk spectral gap estimated on the induced giant weak component.

    Returns {value, status, iterations, residual}. ``value`` is 1 - |lambda_2|
    of the degree-normalised adjacency of the giant component (0 for disconnected
    or disconnected within the component). Skipped (value=None) on large graphs.
    """
    nodes = [u for u in giant_nodes if len(und[u]) > 0]
    gn = len(nodes)
    if gn <= 1:
        return {"value": None, "status": "trivial", "iterations": 0, "residual": None}
    loc = {u: i for i, u in enumerate(nodes)}
    adj = []
    m2 = 0
    for u in nodes:
        row = [loc[v] for v in und[u] if v in loc]
        adj.append(row)
        m2 += len(row)
    gm = m2 // 2
    if gn > max_nodes or gm > max_edges:
        return {"value": None, "status": "skipped_large", "iterations": 0, "residual": None}
    deg = [len(a) for a in adj]
    total_deg = sum(deg)
    if total_deg == 0:
        return {"value": None, "status": "trivial", "iterations": 0, "residual": None}
    sq = [math.sqrt(d) for d in deg]
    uvec = [sq[i] / math.sqrt(total_deg) for i in range(gn)]
    rng = random.Random(999)
    x = [rng.uniform(-1.0, 1.0) for _ in range(gn)]
    dot = sum(a * b for a, b in zip(x, uvec))
    x = [a - dot * b for a, b in zip(x, uvec)]
    norm = math.sqrt(sum(a * a for a in x))
    if norm == 0:
        return {"value": None, "status": "trivial", "iterations": 0, "residual": None}
    x = [a / norm for a in x]

    def apply_B(vec):
        z = [0.0] * gn
        for i in range(gn):
            s = 0.0
            for j in adj[i]:
                s += vec[j] / sq[j]
            z[i] = s / sq[i]
        return z

    eig = 0.0
    iters = 0
    residual = None
    converged = False
    for it in range(1, 241):
        z = apply_B(x)
        eig = sum(a * b for a, b in zip(x, z))
        uz = sum(a * b for a, b in zip(uvec, z))
        z = [zj - uz * uj for zj, uj in zip(z, uvec)]
        nz = math.sqrt(sum(a * a for a in z))
        if nz < 1e-12:
            x = z
            eig = 1.0
            iters = it
            residual = 0.0
            converged = True
            break
        xn = [a / nz for a in z]
        diff = math.sqrt(sum((a - b) ** 2 for a, b in zip(xn, x)))
        x = xn
        iters = it
        residual = diff
        if diff < 1e-9:
            z = apply_B(x)
            eig = sum(a * b for a, b in zip(x, z))
            converged = True
            break
    gap = max(0.0, 1.0 - min(1.0, abs(eig)))
    return {
        "value": gap,
        "status": "ok" if converged else "max_iter",
        "iterations": iters,
        "residual": residual,
    }

def peer_pruned_validators(n, out_adj, in_adj):
    """Greatest fixed point of 'follows at least one remaining account'."""
    out_rem = [len(out_adj[u]) for u in range(n)]
    alive = bytearray([1]) * n
    queue = [u for u in range(n) if out_rem[u] == 0]
    for u in queue:
        alive[u] = 0
    head = 0
    while head < len(queue):
        v = queue[head]
        head += 1
        for p in in_adj[v]:
            if alive[p] and out_rem[p] > 0:
                out_rem[p] -= 1
                if out_rem[p] == 0:
                    alive[p] = 0
                    queue.append(p)
    survivors = [u for u in range(n) if alive[u]]
    edges = sum(out_rem[u] for u in survivors)
    return survivors, out_rem, edges


# --------------------------------------------------------------------------- #
# profiling
# --------------------------------------------------------------------------- #

def profile(edges_map, extra_nodes, duplicates, label="", sampling_frame=None, self_loops=0, edge_signs=None):
    if sampling_frame is None:
        sampling_frame = "full_universe" if extra_nodes else "edge_list_observed"
    # intern node ids
    idx = {}
    id_list = []

    def nid(x):
        i = idx.get(x)
        if i is None:
            i = len(id_list)
            idx[x] = i
            id_list.append(x)
        return i

    for node in extra_nodes:
        nid(node)
    edge_list = []
    has_time = False
    for (u, v), t in edges_map.items():
        if u == v:
            self_loops += 1
            continue
        ui, vi = nid(u), nid(v)
        edge_list.append((ui, vi, t))
        if t is not None:
            has_time = True
    n = len(id_list)
    out_adj = [[] for _ in range(n)]
    in_adj = [[] for _ in range(n)]
    und = [set() for _ in range(n)]
    seen = set()
    uniq_edges = []
    for ui, vi, t in edge_list:
        if (ui, vi) in seen:
            continue
        seen.add((ui, vi))
        out_adj[ui].append(vi)
        in_adj[vi].append(ui)
        und[ui].add(vi)
        und[vi].add(ui)
        uniq_edges.append((ui, vi, t))
    m = len(uniq_edges)
    out_deg = [len(a) for a in out_adj]
    in_deg = [len(a) for a in in_adj]
    und_lists = [list(s) for s in und]

    # ---- populations ---- #
    isolates = sum(1 for u in range(n) if out_deg[u] == 0 and in_deg[u] == 0)
    sinks = sum(1 for u in range(n) if out_deg[u] == 0 and in_deg[u] > 0)
    sources = sum(1 for u in range(n) if in_deg[u] == 0 and out_deg[u] > 0)
    mutual_pairs = 0
    mutual_edges = 0
    closed_dyads_all = 0
    for ui, vi, _ in uniq_edges:
        if (vi, ui) in seen:
            mutual_edges += 1
            if out_deg[ui] == 1 and out_deg[vi] == 1:
                closed_dyads_all += 1
    mutual_pairs = mutual_edges // 2
    closed_dyads_all //= 2
    und_pairs = mutual_pairs + (m - mutual_edges)
    reciprocity = mutual_pairs / und_pairs if und_pairs else 0.0
    mutual_edge_frac = mutual_edges / m if m else 0.0

    # ---- degrees ---- #
    out_sorted = sorted(out_deg)
    in_sorted = sorted(in_deg)
    total_in = sum(in_deg)
    total_out = sum(out_deg)
    top_in = sorted(in_deg, reverse=True)
    out_hist = {
        "0": sum(1 for d in out_deg if d == 0),
        "1": sum(1 for d in out_deg if d == 1),
        "2": sum(1 for d in out_deg if d == 2),
        "3": sum(1 for d in out_deg if d == 3),
        "4-9": sum(1 for d in out_deg if 4 <= d <= 9),
        "10-24": sum(1 for d in out_deg if 10 <= d <= 24),
        "25-99": sum(1 for d in out_deg if 25 <= d <= 99),
        "100-499": sum(1 for d in out_deg if 100 <= d <= 499),
        "500+": sum(1 for d in out_deg if d >= 500),
    }
    log_out = [math.log1p(d) for d in out_deg if d > 0]
    log_in = [math.log1p(d) for d in in_deg if d > 0]
    in_tail = fit_powerlaw_tail(in_deg)
    degrees = {
        "out": {
            "mean": mean(out_deg),
            "mean_nonzero": mean([d for d in out_deg if d > 0]),
            "median": quantile_sorted(out_sorted, 0.5),
            "p90": quantile_sorted(out_sorted, 0.9),
            "p99": quantile_sorted(out_sorted, 0.99),
            "max": max(out_deg) if out_deg else 0,
            "frac_zero": (sum(1 for d in out_deg if d == 0) / n) if n else 0.0,
            "frac_one": (sum(1 for d in out_deg if d == 1) / n) if n else 0.0,
            "frac_le_two": (sum(1 for d in out_deg if d <= 2) / n) if n else 0.0,
            "gini": gini(out_deg),
            "histogram": out_hist,
            "log_scale": mean([abs(math.log1p(d) - mean(log_out)) for d in out_deg if d > 0]) if log_out else 0.0,
        },
        "in": {
            "mean": mean(in_deg),
            "median": quantile_sorted(in_sorted, 0.5),
            "p90": quantile_sorted(in_sorted, 0.9),
            "p99": quantile_sorted(in_sorted, 0.99),
            "max": max(in_deg) if in_deg else 0,
            "frac_zero": (sum(1 for d in in_deg if d == 0) / n) if n else 0.0,
            "gini": gini(in_deg),
            "top1_share": (top_in[0] / total_in) if top_in and total_in else 0.0,
            "top10_share": (sum(top_in[:10]) / total_in) if top_in and total_in else 0.0,
            "tail": in_tail,
        },
    }
    # ---- components / bow-tie ---- #
    weak_id, weak_sizes = weak_components(n, und)
    weak_sizes_sorted = sorted(weak_sizes, reverse=True)
    giant_id = max(range(len(weak_sizes)), key=lambda i: weak_sizes[i]) if weak_sizes else -1
    giant_nodes = [u for u in range(n) if weak_id[u] == giant_id] if giant_id >= 0 else []
    scc_id, scc_sizes = kosaraju(n, out_adj, in_adj)
    lscc_id = max(range(len(scc_sizes)), key=lambda i: scc_sizes[i]) if scc_sizes else -1
    lscc_nodes = [u for u in range(n) if scc_id[u] == lscc_id] if lscc_id >= 0 else []

    def reach(nodes, adj):
        seen_r = set(nodes)
        stack = list(nodes)
        while stack:
            v = stack.pop()
            for w in adj[v]:
                if w not in seen_r:
                    seen_r.add(w)
                    stack.append(w)
        return seen_r

    fwd_reach = reach(lscc_nodes, out_adj)
    bwd_reach = reach(lscc_nodes, in_adj)
    giant_set = set(giant_nodes)
    in_set = bwd_reach - set(lscc_nodes)
    out_set = fwd_reach - set(lscc_nodes)
    tendrils = giant_set - bwd_reach - fwd_reach
    components = {
        "weak_count": len(weak_sizes),
        "weak_sizes_top5": weak_sizes_sorted[:5],
        "giant_weak_fraction": (weak_sizes_sorted[0] / n) if n and weak_sizes_sorted else 0.0,
        "giant_weak_fraction_non_isolated": (
            weak_sizes_sorted[0] / (n - isolates) if (n - isolates) else 0.0
        ),
        "scc_count": len(scc_sizes),
        "largest_scc_fraction": (max(scc_sizes) / n) if (n and scc_sizes) else 0.0,
        "bowtie": {
            "scc": len(lscc_nodes) / n if n else 0.0,
            "in": len(in_set) / n if n else 0.0,
            "out": len(out_set) / n if n else 0.0,
            "tendrils": len(tendrils) / n if n else 0.0,
        },
    }

    # ---- closure / assortativity ---- #
    transitivity, avg_clustering, exact_cluster, local_cluster_nodes = triangle_stats(n, und_lists)
    pair_in_in, pair_out_out = [], []
    for ui, vi, _ in uniq_edges:
        pair_in_in.append((math.log1p(in_deg[ui]), math.log1p(in_deg[vi])))
        pair_out_out.append((math.log1p(out_deg[ui]), math.log1p(out_deg[vi])))
    # degree-binned local clustering (undirected degree bins) where exact
    clustering_by_degree = None
    if local_cluster_nodes is not None:
        bins = [(2, 2), (3, 5), (6, 10), (11, 50), (51, 10 ** 9)]
        labels_b = ["2", "3-5", "6-10", "11-50", "51+"]
        clustering_by_degree = {}
        for bin_label, (lo, hi) in zip(labels_b, bins):
            vals = [local_cluster_nodes[u] for u in range(n)
                    if local_cluster_nodes[u] is not None and lo <= len(und_lists[u]) <= hi]
            if vals:
                clustering_by_degree[bin_label] = {
                    "nodes": len(vals), "mean": mean(vals),
                    "median": quantile_sorted(sorted(vals), 0.5),
                }
    sg = spectral_gap_stats(n, und_lists, giant_nodes)
    closure = {
        "transitivity": transitivity,
        "avg_local_clustering": avg_clustering,
        "clustering_exact": exact_cluster,
        "clustering_method": "exact" if exact_cluster else "sampled_ratio",
        "clustering_by_degree": clustering_by_degree,
        "degree_assortativity": degree_assortativity(n, und_lists),
        "pearson_log_in_in": pearson([a for a, _ in pair_in_in], [b for _, b in pair_in_in]),
        "pearson_log_out_out": pearson([a for a, _ in pair_out_out], [b for _, b in pair_out_out]),
        "spectral_gap_est": sg["value"],
        "spectral_gap_status": sg["status"],
        "spectral_gap_iterations": sg["iterations"],
    }

    # ---- k-core ---- #
    core = kcore_decomposition(n, und_lists)
    max_core = max(core) if core else 0
    core_hist = {}
    for k in range(0, min(max_core, 10) + 1):
        core_hist[str(k)] = sum(1 for c in core if c == k)
    if max_core > 10:
        core_hist[f"{11}+"] = sum(1 for c in core if c > 10)
    core_stats = {
        "max_core": max_core,
        "frac_nodes_core_ge_2": (sum(1 for c in core if c >= 2) / n) if n else 0.0,
        "frac_nodes_core_ge_5": (sum(1 for c in core if c >= 5) / n) if n else 0.0,
        "core_histogram": core_hist,
    }

    # ---- communities ---- #
    labels, n_comm = louvain_communities(n, und_lists)
    comm_sizes = defaultdict(int)
    active_labels = set()
    for u in range(n):
        comm_sizes[labels[u]] += 1
        if und_lists[u]:
            active_labels.add(labels[u])
    comm_sizes_sorted = sorted(comm_sizes.values(), reverse=True)
    active_sizes = sorted((comm_sizes[c] for c in active_labels), reverse=True)
    communities = {
        "method": "louvain_local_moving_single_level",
        "count": n_comm,
        "active_count": len(active_labels),
        "active_sizes_top5": active_sizes[:5],
        "sizes_top5": comm_sizes_sorted[:5],
        "n_singletons": sum(1 for s in comm_sizes_sorted if s == 1),
        "modularity": modularity(n, und_lists, labels),
    }

    # ---- shortest paths ---- #
    sp = shortest_path_stats(n, und_lists, giant_nodes)

    # ---- SCP-relevant + genesis overlap ---- #
    survivors, out_rem, surv_edges = peer_pruned_validators(n, out_adj, in_adj)
    surv_set = set(survivors)
    surv_out_set = {u: set(v for v in out_adj[u] if v in surv_set) for u in survivors}
    surv_out_counts = [len(surv_out_set[u]) for u in survivors]
    surv_edge_set = set()
    for u in survivors:
        for v in surv_out_set[u]:
            surv_edge_set.add((u, v))
    surv_in_deg = defaultdict(int)
    for (u, v) in surv_edge_set:
        surv_in_deg[v] += 1
    surv_mutual_pairs = 0
    surv_closed_dyads = 0
    for (u, v) in surv_edge_set:
        if u < v and (v, u) in surv_edge_set:
            surv_mutual_pairs += 1
            if len(surv_out_set[u]) == 1 and len(surv_out_set[v]) == 1:
                surv_closed_dyads += 1
    genesis_k = 20
    genesis = sorted(
        survivors, key=lambda u: (-surv_in_deg.get(u, 0), id_list[u])
    )[: min(genesis_k, len(survivors))]
    genesis_set = set(genesis)
    edges_into_genesis = sum(1 for (u, v) in surv_edge_set if v in genesis_set)
    fracs = []
    gen_followee_counts = []
    for u in survivors:
        if not surv_out_set[u]:
            continue
        k = sum(1 for v in surv_out_set[u] if v in genesis_set)
        gen_followee_counts.append(k)
        fracs.append(k / len(surv_out_set[u]))
    fracs_sorted = sorted(fracs)
    v_out_hist = {}
    max_hist = 15
    for d in range(1, max_hist + 1):
        c = sum(1 for x in surv_out_counts if x == d)
        if c:
            v_out_hist[str(d)] = c
    c_more = sum(1 for x in surv_out_counts if x > max_hist)
    if c_more:
        v_out_hist[f"{max_hist + 1}+"] = c_more
    mode_counts = defaultdict(int)
    for x in surv_out_counts:
        mode_counts[x] += 1
    modes = sorted(mode_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    scp = {
        "validators": len(survivors),
        "validator_fraction": (len(survivors) / n) if n else 0.0,
        "validator_edges": surv_edges,
        "validator_frac_out_1": (
            sum(1 for d in surv_out_counts if d == 1) / len(survivors)
            if survivors else 0.0
        ),
        "validator_frac_out_le_2": (
            sum(1 for d in surv_out_counts if d <= 2) / len(survivors)
            if survivors else 0.0
        ),
        "validator_mean_out": mean(surv_out_counts),
        "validator_mutual_pairs": surv_mutual_pairs,
        "closed_dyads": surv_closed_dyads,
        "closed_dyads_per_1k_validators": (
            1000.0 * surv_closed_dyads / len(survivors) if survivors else 0.0
        ),
        "closed_dyads_fraction_of_validators": (
            2 * surv_closed_dyads / len(survivors) if survivors else 0.0
        ),
        "validator_frac_orig_out_1": (
            sum(1 for u in survivors if out_deg[u] == 1) / len(survivors)
            if survivors else 0.0
        ),
        "validator_pruned_from_gt1_to_1": sum(
            1 for u in survivors if out_deg[u] > 1 and len(surv_out_set[u]) == 1
        ),
        "genesis_size": len(genesis),
        "validator_edges_into_genesis_share": (
            edges_into_genesis / len(surv_edge_set) if surv_edge_set else 0.0
        ),
        "validator_genesis_followee_frac_p10": quantile_sorted(fracs_sorted, 0.1) if fracs_sorted else 0.0,
        "validator_genesis_followee_frac_p50": quantile_sorted(fracs_sorted, 0.5) if fracs_sorted else 0.0,
        "validator_genesis_followee_frac_p90": quantile_sorted(fracs_sorted, 0.9) if fracs_sorted else 0.0,
        "validator_genesis_followee_frac_mean": mean(fracs_sorted),
        "validator_out_histogram": v_out_hist,
        "validator_out_modes_top5": [[d, c] for d, c in modes],
    }

    # ---- utility-hub / sole-follower artifacts ---- #
    top_target = None
    if n and total_in > 0:
        top_target = sorted(range(n), key=lambda u: (-in_deg[u], id_list[u]))[0]
    sole_by_target = defaultdict(int)
    for u in range(n):
        if out_deg[u] == 1 and out_adj[u]:
            sole_by_target[out_adj[u][0]] += 1
    top_sole = sole_by_target.get(top_target, 0) if top_target is not None else 0
    max_sole = max(sole_by_target.values()) if sole_by_target else 0
    artifacts = {
        "top_target_in_degree": in_deg[top_target] if top_target is not None else 0,
        "top_target_follower_share": (
            in_deg[top_target] / n if top_target is not None and n else 0.0
        ),
        "top_target_sole_followers": top_sole,
        "top_target_sole_follower_share": (top_sole / n) if n else 0.0,
        "max_target_sole_followers": max_sole,
        "max_target_sole_follower_share": (max_sole / n) if n else 0.0,
        "out_1_nodes": sum(1 for d in out_deg if d == 1),
    }

    # ---- EigenTrust pre-trust composition ---- #
    pretrust_k = 20
    pretrust_cands = [u for u in range(n) if out_deg[u] > 0]
    pretrust_cands.sort(key=lambda u: (-in_deg[u], id_list[u]))
    pretrust = pretrust_cands[: min(pretrust_k, len(pretrust_cands))]
    pretrust_in = sum(in_deg[u] for u in pretrust)
    eigentrust_relevant = {
        "pretrust_size": len(pretrust),
        "pretrust_in_degree_share": (pretrust_in / total_in) if total_in else 0.0,
        "pretrust_mean_in_degree": mean([in_deg[u] for u in pretrust]) if pretrust else 0.0,
        "pretrust_cutoff_in_degree": min((in_deg[u] for u in pretrust), default=0),
    }

    # ---- signed edges (optional) ---- #
    signed = None
    if edge_signs is not None:
        signed_edges = {}
        for key, sign in edge_signs.items():
            u, v = key
            if u == v or u not in idx or v not in idx:
                continue
            ui, vi = idx[u], idx[v]
            signed_edges[(ui, vi)] = sign
        n_signed = len(signed_edges)
        neg_edges = sum(1 for s in signed_edges.values() if s < 0)
        pos_edges = sum(1 for s in signed_edges.values() if s > 0)
        zero_edges = n_signed - neg_edges - pos_edges
        neg_out = [0] * n
        neg_in = [0] * n
        for (ui, vi), s in signed_edges.items():
            if s < 0:
                neg_out[ui] += 1
                neg_in[vi] += 1
        mut_pairs = 0
        same = both_pos = both_neg = mixed = 0
        neg_mut_edges = 0
        for (ui, vi), s in signed_edges.items():
            if ui < vi and (vi, ui) in signed_edges:
                t = signed_edges[(vi, ui)]
                mut_pairs += 1
                if s < 0:
                    neg_mut_edges += 1
                if t < 0:
                    neg_mut_edges += 1
                if s < 0 and t < 0:
                    same += 1; both_neg += 1
                elif s > 0 and t > 0:
                    same += 1; both_pos += 1
                else:
                    mixed += 1
        one_way_edges = n_signed - 2 * mut_pairs
        neg_one_way = neg_edges - neg_mut_edges
        neg_in_sorted = sorted(neg_in, reverse=True)
        signed = {
            "edges": n_signed,
            "positive_edges": pos_edges,
            "negative_edges": neg_edges,
            "zero_sign_edges": zero_edges,
            "negative_edge_fraction": (neg_edges / n_signed) if n_signed else 0.0,
            "mutual_pairs": mut_pairs,
            "mutual_both_positive_pairs": both_pos,
            "mutual_both_negative_pairs": both_neg,
            "mutual_mixed_pairs": mixed,
            "mutual_same_sign_fraction": (same / mut_pairs) if mut_pairs else 0.0,
            "mutual_both_negative_share": (both_neg / mut_pairs) if mut_pairs else 0.0,
            "negative_edge_fraction_mutual": (
                neg_mut_edges / (2 * mut_pairs) if mut_pairs else 0.0
            ),
            "negative_edge_fraction_one_way": (
                neg_one_way / one_way_edges if one_way_edges else 0.0
            ),
            "nodes_with_negative_in": sum(1 for x in neg_in if x > 0),
            "nodes_with_negative_out": sum(1 for x in neg_out if x > 0),
            "mean_negative_in_degree": (neg_edges / n) if n else 0.0,
            "mean_negative_out_degree": (neg_edges / n) if n else 0.0,
            "max_negative_in_degree": neg_in_sorted[0] if neg_in_sorted else 0,
            "max_negative_out_degree": max(neg_out) if neg_out else 0,
            "negative_in_top10_share": (
                sum(neg_in_sorted[:10]) / neg_edges if neg_edges else 0.0
            ),
        }

    # ---- temporal ---- #
    temporal = None
    if has_time:
        times = [t for _, _, t in uniq_edges if t is not None]
        if times:
            span_days = (max(times) - min(times)) / 86400.0
            day_counts = defaultdict(int)
            first_seen = {}
            for ui, vi, t in uniq_edges:
                if t is None:
                    continue
                day = int(t // 86400)
                day_counts[day] += 1
                for node in (ui, vi):
                    if node not in first_seen or t < first_seen[node]:
                        first_seen[node] = t
            daily = list(day_counts.values())
            days_sorted = sorted(daily, reverse=True)
            top_n = max(1, len(days_sorted) // 100)
            nodes_arr = list(first_seen.keys())
            tmp = sorted(nodes_arr, key=lambda u: first_seen[u])
            first_rank = {u: i for i, u in enumerate(tmp)}
            first_rank_vals = [first_rank[u] for u in nodes_arr]
            in_vals = [in_deg[u] for u in nodes_arr]
            temporal = {
                "span_days": span_days,
                "active_days": len(daily),
                "edges_per_active_day_mean": mean(daily),
                "busiest_day_share": (days_sorted[0] / len(times)) if days_sorted else 0.0,
                "top_1pct_days_share": (sum(days_sorted[:top_n]) / len(times)) if times else 0.0,
                "daily_gini": gini(daily),
                "spearman_first_seen_rank_vs_in_degree": spearman(first_rank_vals, in_vals),
            }

    return {
        "label": label,
        "nodes": n,
        "edges": m,
        "duplicates": duplicates,
        "self_loops": self_loops,
        "populations": {
            "isolates": isolates,
            "isolate_fraction": isolates / n if n else 0.0,
            "sinks": sinks,
            "sink_fraction": sinks / n if n else 0.0,
            "sources": sources,
            "source_fraction": sources / n if n else 0.0,
            "non_isolated": n - isolates,
            "out_frac_zero_non_isolated": (
                sum(1 for d in out_deg if d == 0) / (n - isolates)
                if (n - isolates) else 0.0
            ),
            "out_frac_one_non_isolated": (
                sum(1 for d in out_deg if d == 1) / (n - isolates)
                if (n - isolates) else 0.0
            ),
            "sink_fraction_non_isolated": (
                sinks / (n - isolates) if (n - isolates) else 0.0
            ),
            "source_fraction_non_isolated": (
                sources / (n - isolates) if (n - isolates) else 0.0
            ),
            "mutual_pairs": mutual_pairs,
            "mutual_edges": mutual_edges,
            "mutual_edge_fraction": mutual_edge_frac,
            "reciprocity_undirected": reciprocity,
            "closed_dyads_all_nodes": closed_dyads_all,
        },
        "degrees": degrees,
        "components": components,
        "closure": closure,
        "core": core_stats,
        "communities": communities,
        "shortest_paths": sp,
        "scp_relevant": scp,
        "artifacts": artifacts,
        "eigentrust_relevant": eigentrust_relevant,
        "sampling_frame": sampling_frame,
        "signed": signed,
        "temporal": temporal,
    }


# --------------------------------------------------------------------------- #
# output
# --------------------------------------------------------------------------- #

def print_summary(p):
    n = p["nodes"]
    ne = p["edges"]
    print(f"== {p['label'] or 'graph'}: {n:,} nodes, {ne:,} unique directed edges "
          f"[frame={p.get('sampling_frame')}] ==")
    d = p["degrees"]
    print(f"  out-degree: mean={d['out']['mean']:.2f} median={d['out']['median']:.0f} "
          f"p90={d['out']['p90']:.0f} max={d['out']['max']} "
          f"zero={d['out']['frac_zero']:.1%} one={d['out']['frac_one']:.1%} "
          f"gini={d['out']['gini']:.3f}")
    tail = d["in"]["tail"]
    tail_txt = (f"alpha={tail['alpha']:.2f} xmin={tail['xmin']:g} ks={tail['ks']:.3f}"
                if tail else "n/a")
    print(f"  in-degree:  mean={d['in']['mean']:.2f} median={d['in']['median']:.0f} "
          f"p99={d['in']['p99']:.0f} max={d['in']['max']} "
          f"top1={d['in']['top1_share']:.1%} top10={d['in']['top10_share']:.1%} "
          f"gini={d['in']['gini']:.3f} tail[{tail_txt}]")
    pop = p["populations"]
    print(f"  population: isolates={pop['isolate_fraction']:.1%} sinks={pop['sink_fraction']:.1%} "
          f"sources={pop['source_fraction']:.1%} mutual_pairs={pop['mutual_pairs']} "
          f"mutual_edges={pop['mutual_edge_fraction']:.1%} reciprocity={pop['reciprocity_undirected']:.1%}")
    c = p["components"]
    print(f"  components: weak={c['weak_count']} giant={c['giant_weak_fraction']:.1%} "
          f"largest_scc={c['largest_scc_fraction']:.1%} "
          f"bowtie(scc/in/out/tendril)={c['bowtie']['scc']:.2f}/"
          f"{c['bowtie']['in']:.2f}/{c['bowtie']['out']:.2f}/{c['bowtie']['tendrils']:.2f}")
    cl = p["closure"]
    spec = cl["spectral_gap_est"]
    print(f"  closure: transitivity={cl['transitivity']:.3f} "
          f"avg_clustering={cl['avg_local_clustering']:.3f} "
          f"assortativity={cl['degree_assortativity']:.3f} "
          f"spectral_gap={('%.4f' % spec) if spec is not None else 'n/a'}")
    k = p["core"]
    print(f"  k-core: max={k['max_core']} frac>=2={k['frac_nodes_core_ge_2']:.1%} "
          f"frac>=5={k['frac_nodes_core_ge_5']:.1%}")
    cm = p["communities"]
    print(f"  communities: count={cm['count']} top5={cm['sizes_top5']} "
          f"modularity={cm['modularity']:.3f}")
    sp = p["shortest_paths"]
    if sp:
        print(f"  distances: mean={sp['mean_distance']:.2f} p90={sp['p90_distance']:.0f} "
              f"max={sp['max_distance']} (sources={sp['sampled_sources']})")
    s = p["scp_relevant"]
    print(f"  SCP: validators={s['validators']} ({s['validator_fraction']:.1%}) "
          f"edges={s['validator_edges']} out1={s['validator_frac_out_1']:.1%} "
          f"out<=2={s['validator_frac_out_le_2']:.1%} mutual_pairs={s['validator_mutual_pairs']} "
          f"closed_dyads={s['closed_dyads']} "
          f"->genesis={s['validator_edges_into_genesis_share']:.2f} "
          f"gen_frac_p50/p90={s['validator_genesis_followee_frac_p50']:.2f}/{s['validator_genesis_followee_frac_p90']:.2f}")
    sg = p.get("signed")
    if sg:
        print(f"  signed: negative={sg['negative_edge_fraction']:.1%} "
              f"mutual={sg['mutual_pairs']} "
              f"same_sign={sg['mutual_same_sign_fraction']:.1%} "
              f"both_neg={sg['mutual_both_negative_pairs']} "
              f"mixed={sg['mutual_mixed_pairs']} "
              f"neg_mutual_frac={sg['negative_edge_fraction_mutual']:.1%} "
              f"neg_oneway_frac={sg['negative_edge_fraction_one_way']:.1%}")
    t = p["temporal"]
    if t:
        print(f"  temporal: span={t['span_days']:.1f}d active_days={t['active_days']} "
              f"busiest_day={t['busiest_day_share']:.1%} daily_gini={t['daily_gini']:.3f} "
              f"age~in_degree_rho={t['spearman_first_seen_rank_vs_in_degree']:.3f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("edges", help="directed edge list (CSV/TSV/whitespace)")
    ap.add_argument("--nodes", help="extra node list (to include isolates/lurkers)")
    ap.add_argument("--node-col", help="id column name or index in --nodes file")
    ap.add_argument("--source-col", help="source column name or index")
    ap.add_argument("--target-col", help="target column name or index")
    ap.add_argument("--time-col", help="timestamp column name or index")
    ap.add_argument("--sign-col",
                    help="signed edges: sign column name or index (+1 trust / -1 distrust)")
    ap.add_argument("--truth", help="truth-role CSV (id,community,role) to exclude a role from profiling")
    ap.add_argument("--exclude-role", default="sybil",
                    help="role to exclude when --truth is given (default: sybil)")
    ap.add_argument("--json", help="write full profile JSON here")
    ap.add_argument("--quiet", action="store_true", help="do not print summary")
    ap.add_argument("--sampling-frame",
                    choices=["full_universe", "edge_list_observed", "induced_subgraph"],
                    help="how the node set was observed (default inferred: nodes file => full_universe)")
    args = ap.parse_args()

    edge_signs = None
    if args.sign_col is not None:
        edges_map, edge_signs, duplicates, self_loops = load_signed_edges(
            args.edges, args.source_col, args.target_col, args.sign_col
        )
    else:
        edges_map, duplicates, self_loops = load_edges(
            args.edges, args.source_col, args.target_col, args.time_col
        )
    extra_nodes = load_nodes(args.nodes, args.node_col) if args.nodes else []
    excluded_truth = set()
    if args.truth:
        roles = load_truth_roles(args.truth)
        excluded_truth = {ident for ident, role in roles.items()
                          if role == args.exclude_role}
        edges_map = {k: v for k, v in edges_map.items()
                     if k[0] not in excluded_truth and k[1] not in excluded_truth}
        if edge_signs is not None:
            edge_signs = {k: v for k, v in edge_signs.items()
                          if k[0] not in excluded_truth and k[1] not in excluded_truth}
        extra_nodes = [x for x in extra_nodes if x not in excluded_truth]
    result = profile(edges_map, extra_nodes, duplicates,
                     label=Path(args.edges).as_posix(),
                     sampling_frame=args.sampling_frame,
                     self_loops=self_loops,
                     edge_signs=edge_signs)
    if args.truth:
        result["excluded_truth_role"] = args.exclude_role
        result["excluded_truth_nodes"] = len(excluded_truth)
    if not args.quiet:
        print_summary(result)
    if args.json:
        out = Path(args.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        if not args.quiet:
            print(f"  json -> {out}")


if __name__ == "__main__":
    main()
