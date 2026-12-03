"""Analyze CosmosAlpha Graph mining trajectories. Usage: python -I trajectory_analysis.py <runs_root> <out_json>"""
import collections
import csv
import glob
import json
import os
import re
import sys

import numpy as np

ROOT = sys.argv[1]
OUT = sys.argv[2]
FIELDS = ["open", "high", "low", "close", "volume", "vwap", "turn", "free_turn", "returns"]


def load_dir(run, t):
    out = {}
    for f in glob.glob(os.path.join(ROOT, run, "objects", t, "*.json")):
        with open(f, encoding="utf-8") as fh:
            out[os.path.basename(f)[:-5]] = json.load(fh)
    return out


def ops(expr):
    return re.findall(r"([a-z_]+)\(", expr)


def fields(expr):
    toks = set(re.findall(r"\b([a-z_]+)\b(?!\()", expr))
    return sorted(t for t in toks if t in FIELDS)


def windows(expr):
    return [int(w) for w in re.findall(r",\s*(\d+)\)", expr)]


def family(expr):
    e = expr.replace(" ", "")
    fams = []
    if "sub(close,low)" in e and "sub(high,low)" in e:
        fams.append("close_location(CLV)")
    if re.search(r"div\(close,vwap\)|sub\(close,vwap\)|div\(vwap,close\)", e):
        fams.append("close_vs_vwap")
    if "turn" in e:
        fams.append("turnover")
    if "returns" in e or re.search(r"div\(close,ts_delay|delta\(close", e):
        fams.append("past_return")
    if "volume" in e:
        fams.append("volume")
    if "open" in e:
        fams.append("open_gap")
    return fams or ["other"]


def analyze(run):
    res = {"run": run}
    snaps = load_dir(run, "graph_snapshot")
    snap = max(snaps.values(), key=lambda d: d["round_index"])
    nodes = snap["graph"]["nodes"]
    gen = snap["graph"]["generation_events"]
    parent_of = {}
    for ev in gen:
        parent_of[ev["child_id"]] = ev["parent_ids"][0]
    attempts = load_dir(run, "graph_expansion_attempt")
    att_round = {a["attempt_id"]: a["round_id"] for a in attempts.values()}
    # creation round of each node
    node_round = {}
    for ev in gen:
        node_round[ev["child_id"]] = att_round.get(ev["attempt_id"], -1)
    for nid in nodes:
        node_round.setdefault(nid, -1)  # initial nodes

    # ---------- attempts ----------
    status = collections.Counter(a["status"] for a in attempts.values())
    codes = collections.Counter(c for a in attempts.values() for c in a["outcome_codes"])
    per_parent = collections.defaultdict(list)
    for a in sorted(attempts.values(), key=lambda a: (a["round_id"], a["attempt_id"])):
        per_parent[a["parent_id"]].append(a)
    res["attempts_total"] = len(attempts)
    res["attempt_status"] = dict(status)
    res["attempt_outcome_codes"] = dict(codes)
    res["rounds"] = 1 + max(a["round_id"] for a in attempts.values())
    zero_child = [a for a in attempts.values() if not a["child_ids"]]
    res["attempts_zero_child"] = len(zero_child)
    res["attempts_zero_fertility"] = sum(1 for a in attempts.values() if (a.get("fertility_outcome") or 0) <= 0)

    # parent concentration
    cnt = sorted(((len(v), k) for k, v in per_parent.items()), reverse=True)
    res["distinct_parents"] = len(per_parent)
    res["top_parents"] = []
    for n, pid in cnt[:8]:
        al = per_parent[pid]
        nd = nodes.get(pid, {})
        res["top_parents"].append({
            "parent": pid[-8:], "attempts": n,
            "rounds": [a["round_id"] for a in al],
            "children": sum(len(a["child_ids"]) for a in al),
            "fertile_attempts": sum(1 for a in al if (a.get("fertility_outcome") or 0) > 0),
            "statuses": [a["status"] for a in al],
            "expr": nd.get("expression", "?")[:140], "rank_ic": nd.get("rank_ic_mean"),
        })
    # dead-end parents: >=3 attempts, no fertile outcome
    dead = []
    for pid, al in per_parent.items():
        if len(al) >= 3 and all((a.get("fertility_outcome") or 0) <= 0 for a in al):
            dead.append({"parent": pid[-8:], "attempts": len(al), "rounds": [a["round_id"] for a in al],
                         "children": sum(len(a["child_ids"]) for a in al),
                         "statuses": [a["status"] for a in al],
                         "expr": nodes.get(pid, {}).get("expression", "?")[:160],
                         "rank_ic": nodes.get(pid, {}).get("rank_ic_mean")})
    res["dead_end_parents"] = sorted(dead, key=lambda d: -d["attempts"])
    res["attempts_on_dead_end_parents"] = sum(d["attempts"] for d in dead)

    # ---------- candidates ----------
    cands = list(csv.DictReader(open(os.path.join(ROOT, run, "graph", "candidate_outcomes.csv"), encoding="utf-8")))
    res["candidates_total"] = len(cands)
    res["candidate_outcome"] = dict(collections.Counter(c["outcome"] for c in cands))
    res["candidate_reasons"] = dict(collections.Counter(r for c in cands for r in c["reason_codes"].split("|") if r))
    res["candidate_failure_codes"] = dict(collections.Counter(c["failure_error_code"] for c in cands if c["failure_error_code"]))
    res["candidate_gate"] = dict(collections.Counter(c["pre_calculation_gate_reason"] for c in cands if c["pre_calculation_gate_reason"]))
    fails = [c for c in cands if c["outcome"] not in ("accepted", "rejected")]
    res["failure_examples"] = [{"round": c["round_id"], "outcome": c["outcome"], "code": c["failure_error_code"] or c["pre_calculation_gate_reason"],
                                "msg": (c["failure_message"] or "")[:200], "expr": c["expression"][:160]} for c in fails[:6]]

    # validation reports
    vals = load_dir(run, "validation_report")
    vcodes = collections.Counter(i["code"] for v in vals.values() for i in v["issues"] if i["severity"] == "error")
    res["validation_reports"] = len(vals)
    res["validation_invalid"] = sum(1 for v in vals.values() if not v["is_valid"])
    res["validation_error_codes"] = dict(vcodes)
    res["validation_examples"] = []
    for v in vals.values():
        if not v["is_valid"]:
            res["validation_examples"].append([i["code"] + ": " + i["message"][:120] for i in v["issues"]][:2])
        if len(res["validation_examples"]) >= 8:
            break

    # ---------- nodes / quality trajectory ----------
    rows = []
    for nid, n in nodes.items():
        rows.append({"id": nid, "round": node_round[nid], "ric": n["rank_ic_mean"], "absric": abs(n["rank_ic_mean"]),
                     "std": n["rank_ic_std"], "top20": n["top20_return"], "q": n["self_quality"],
                     "expr": n["expression"], "orient": n.get("orientation"), "parent": parent_of.get(nid)})
    rows.sort(key=lambda r: r["round"])
    R = res["rounds"]
    by_round = []
    best = 0.0
    bestq = 0.0
    for r in range(-1, R):
        rr = [x for x in rows if x["round"] == r]
        if rr:
            best = max(best, max(x["absric"] for x in rr))
            bestq = max(bestq, max(x["q"] for x in rr))
        by_round.append({"round": r, "n_new": len(rr),
                         "mean_absric": float(np.mean([x["absric"] for x in rr])) if rr else None,
                         "mean_q": float(np.mean([x["q"] for x in rr])) if rr else None,
                         "best_absric_so_far": best, "best_q_so_far": bestq})
    res["by_round"] = by_round
    # thirds of the search
    thirds = np.array_split([x for x in rows if x["round"] >= 0], 3)
    res["thirds"] = [{"n": len(t), "mean_absric": float(np.mean([x["absric"] for x in t])),
                      "median_absric": float(np.median([x["absric"] for x in t])),
                      "mean_q": float(np.mean([x["q"] for x in t])),
                      "share_absric_ge_0.04": float(np.mean([x["absric"] >= 0.04 for x in t]))} for t in thirds]
    # when was the best found
    top = sorted(rows, key=lambda x: -x["absric"])[:5]
    res["top5_nodes"] = [{"round": x["round"], "ric": x["ric"], "q": x["q"], "expr": x["expr"][:170]} for x in top]
    # child vs parent improvement
    deltas = []
    for x in rows:
        p = x["parent"]
        if p and p in nodes:
            deltas.append((x["absric"] - abs(nodes[p]["rank_ic_mean"]), x["q"] - nodes[p]["self_quality"]))
    d = np.array(deltas)
    res["child_vs_parent"] = {"n": len(d), "share_absric_improved": float(np.mean(d[:, 0] > 0)),
                              "mean_delta_absric": float(np.mean(d[:, 0])), "median_delta_absric": float(np.median(d[:, 0])),
                              "share_q_improved": float(np.mean(d[:, 1] > 0)), "mean_delta_q": float(np.mean(d[:, 1]))}
    # lineage depth
    def depth(nid):
        k = 0
        while nid in parent_of:
            nid = parent_of[nid]
            k += 1
        return k
    depths = collections.Counter(depth(x["id"]) for x in rows)
    res["lineage_depth"] = dict(sorted(depths.items()))
    # root share: which initial node does each node descend from
    def root(nid):
        while nid in parent_of:
            nid = parent_of[nid]
        return nid
    roots = collections.Counter(root(x["id"])[-8:] for x in rows)
    res["root_share"] = dict(roots)

    # ---------- tendency ----------
    exprs = [x["expr"] for x in rows]
    res["n_nodes"] = len(rows)
    res["field_usage_share"] = {f: float(np.mean([f in fields(e) for e in exprs])) for f in FIELDS}
    opc = collections.Counter(o for e in exprs for o in set(ops(e)))
    res["operator_usage_share"] = {o: c / len(exprs) for o, c in opc.most_common(14)}
    res["window_usage"] = dict(collections.Counter(w for e in exprs for w in windows(e) if w in (5, 10, 20)))
    fam = collections.Counter(f for e in exprs for f in family(e))
    res["family_share"] = {k: v / len(exprs) for k, v in fam.most_common()}
    res["sign_share_negative_ic"] = float(np.mean([x["ric"] < 0 for x in rows]))
    hyps = load_dir(run, "research_hypothesis")
    res["hypothesis_expected_direction"] = dict(collections.Counter(h.get("expected_direction") for h in hyps.values()))
    words = collections.Counter()
    kw = ["reversal", "revert", "momentum", "continuation", "overextended", "exhaustion", "liquidity", "crowd",
          "fundamental", "industry", "size", "volatility", "trend", "close location", "vwap", "turnover"]
    for h in hyps.values():
        txt = (h.get("statement", "") + " " + h.get("mechanism", "")).lower()
        for k in kw:
            if k in txt:
                words[k] += 1
    res["hypothesis_keyword_share"] = {k: words[k] / len(hyps) for k in kw}
    res["n_hypotheses"] = len(hyps)
    # structural similarity of nodes (graph structure weights)
    ws = np.array(snap["graph"]["w_structure"])
    wc = np.array(snap["graph"]["w_correlation"])
    iu = np.triu_indices(len(ws), 1)
    res["mean_pairwise_structure_sim"] = float(ws[iu].mean())
    res["share_pairs_struct_edge"] = float((ws[iu] > 0).mean())
    res["share_pairs_corr_edge"] = float((wc[iu] > 0).mean())
    res["mean_corr_weight_on_edges"] = float(wc[iu][wc[iu] > 0].mean()) if (wc[iu] > 0).any() else 0.0
    # birth correlation from factors.csv
    fc = list(csv.DictReader(open(os.path.join(ROOT, run, "factor_library", "factors.csv"), encoding="utf-8")))
    mc = [float(r["factor_max_abs_daily_correlation"]) for r in fc if r["factor_max_abs_daily_correlation"]]
    res["birth_max_abs_corr"] = {"n": len(mc), "median": float(np.median(mc)), "share_ge_0.7": float(np.mean(np.array(mc) >= 0.7)),
                                 "share_ge_0.5": float(np.mean(np.array(mc) >= 0.5))}
    res["library_status"] = dict(collections.Counter(r["status"] for r in fc))
    # IS vs OOS within training (if present)
    pairs = [(float(r["rank_ic_mean"]), float(r["rank_ic_oos_mean"])) for r in fc if r["rank_ic_oos_mean"]]
    if pairs:
        p = np.array(pairs)
        res["is_vs_oos"] = {"n": len(p), "sign_agree": float(np.mean(np.sign(p[:, 0]) == np.sign(p[:, 1]))),
                            "mean_abs_is": float(np.abs(p[:, 0]).mean()), "mean_abs_oos": float(np.abs(p[:, 1]).mean())}

    # ---------- LLM calls ----------
    calls = load_dir(run, "llm_call_record")
    fin = [c for c in calls.values() if c["status"] != "started"]
    res["llm_calls_final"] = len(fin)
    res["llm_status"] = dict(collections.Counter(c["status"] for c in fin))
    by_step = collections.defaultdict(lambda: [0, 0, 0, 0.0])
    for c in fin:
        s = by_step[c["step_id"]]
        s[0] += 1
        s[1] += c.get("input_tokens") or 0
        s[2] += c.get("output_tokens") or 0
        s[3] += (c.get("elapsed_milliseconds") or 0) / 1000
    res["llm_by_step"] = {k: {"calls": v[0], "in_tok": v[1], "out_tok": v[2], "sec": round(v[3])} for k, v in by_step.items()}
    res["llm_tokens_total"] = sum(v[1] + v[2] for v in by_step.values())
    res["llm_failures"] = dict(collections.Counter((c.get("failure") or {}).get("code", "?") for c in fin if c["status"] != "succeeded"))
    # wall time from generation timestamps
    ts = sorted(ev["created_at"] for ev in gen)
    res["first_last_generation"] = [ts[0], ts[-1]] if ts else None
    return res


out = {}
for u in ("csi300", "csi500", "csi1000"):
    out[u] = analyze(f"graph-{u}-001")
json.dump(out, open(OUT, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
print("ok")
