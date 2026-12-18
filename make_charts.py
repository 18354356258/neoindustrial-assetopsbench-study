# -*- coding: utf-8 -*-
"""NeoAOB 对比图 v2：语义层 vs 裸工具（4 个 run）。

口径：correct 用「全 20 题」分母（超时/空答/判官失败计错）；另画完成率；维度的分母是判官有效条目。
用法：python make_charts.py → charts/*.png
"""
import glob
import io
import json
import os
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "charts")
RES = r"F:\WEB\NeoAOB\50_结果"
SCEN = r"F:\WEB\NeoAOB\10_数据\scenarios\all_utterance.jsonl"
os.makedirs(OUT, exist_ok=True)

DIMS = ["task_completion", "data_retrieval_accuracy", "generalized_result_verification",
        "agent_sequence_correct", "clarity_and_justification", "hallucinations"]
DIM_LABEL = {
    "task_completion": "Task Completion",
    "data_retrieval_accuracy": "Data Retrieval Accuracy",
    "generalized_result_verification": "Result Verification",
    "agent_sequence_correct": "Agent Sequence Correct",
    "clarity_and_justification": "Clarity & Justification",
    "hallucinations": "Hallucinations (lower=better)",
}
SEM_RE = re.compile(r"^(semantic_|ontology_|find_related$|search_equipment$|get_equipment_tree$|query_data$)")


def load_jsonl(p):
    return [json.loads(l) for l in io.open(p, encoding="utf-8") if l.strip()]


def find_runs():
    out = {}
    for arm in ("semantic", "flat"):
        for d in sorted(glob.glob(os.path.join(RES, "dryrun_%s_*" % arm))):
            sp = os.path.join(d, "summary.json")
            if not os.path.isfile(sp) or not os.path.isfile(os.path.join(d, "answers.jsonl")):
                continue
            s = json.load(io.open(sp, encoding="utf-8"))
            t = (list((s.get("by_type") or {}).keys()) or ["?"])[0]
            out[(arm, t)] = d
    return out


def load_run(d):
    ans = {str(a["scenario_id"]): json.loads(a["answer"]) for a in load_jsonl(os.path.join(d, "answers.jsonl"))}
    trs = {}
    for t in load_jsonl(os.path.join(d, "traces.jsonl")):
        trs.setdefault(str(t["scenario_id"]), []).append(t)
    gfiles = sorted([f for f in glob.glob(os.path.join(d, "grades_official_*.jsonl")) if "_retry" not in f], key=os.path.getmtime)
    grades = {str(g["scenario_id"]): g for g in load_jsonl(gfiles[-1])} if gfiles else {}
    summ = json.load(io.open(os.path.join(d, "summary.json"), encoding="utf-8"))
    return {"dir": d, "answers": ans, "traces": trs, "grades": grades, "summary": summ}


def metrics(run):
    n = len(run["answers"])
    valid = [g for g in run["grades"].values() if not g.get("error")]
    correct = sum(1 for g in valid if g.get("correct"))
    completed = sum(1 for a in run["answers"].values() if (a.get("result") or "").strip())
    dims = {k: (sum(1 for g in valid if g.get(k)) / len(valid) if valid else 0.0) for k in DIMS}
    calls, sem, ms_tot, n_ms = 0, 0, 0, 0
    for sid, ts in run["traces"].items():
        for t in ts:
            meta = (t.get("response") or {}).get("meta") or {}
            tl = meta.get("tools") or []
            calls += len(tl)
            sem += sum(1 for x in tl if SEM_RE.match(x))
            m = (t.get("response") or {}).get("ms") or meta.get("ms") or 0
            if m:
                ms_tot += m
                n_ms += 1
    denied = sum((a.get("trace") or "").count("[tool-denied]") for a in run["answers"].values())
    correct_set = {str(g["scenario_id"]) for g in valid if g.get("correct")}
    return {
        "n": n, "valid": len(valid), "completed": completed,
        "correct_all": correct / n if n else 0.0, "correct_n": correct,
        "correct_completed": correct / len(valid) if valid else 0.0,
        "completion": completed / n if n else 0.0,
        "dims": dims, "avg_tools": calls / n if n else 0.0, "sem_tools": sem, "denied": denied,
        "avg_s": ms_tot / n_ms / 1000 if n_ms else 0.0,
        "correct_set": correct_set,
    }


def save(fig, name):
    p = os.path.join(OUT, name)
    fig.savefig(p, dpi=170, bbox_inches="tight")
    plt.close(fig)
    print("chart ->", os.path.basename(p))


def main():
    runs = find_runs()
    need = [("semantic", "IoT"), ("flat", "IoT"), ("semantic", "FMSR"), ("flat", "FMSR")]
    if [k for k in need if k not in runs]:
        print("缺少 run:", [k for k in need if k not in runs]); return 2
    M = {k: metrics(load_run(runs[k])) for k in need}
    C = {"semantic": "#2f6f9f", "flat": "#c9772a"}
    types = ["IoT", "FMSR"]

    # 1) correct (all-item) + completion
    fig, axes = plt.subplots(1, 2, figsize=(8.8, 3.6))
    x = range(2)
    for i, arm in enumerate(("semantic", "flat")):
        v = [M[(arm, t)]["correct_all"] * 100 for t in types]
        b = axes[0].bar([xi + (i - .5) * .36 for xi in x], v, width=.34, color=C[arm],
                        label=("Semantic layer" if arm == "semantic" else "Flat (no semantic layer)"))
        for bb, vv, t in zip(b, v, types):
            axes[0].text(bb.get_x() + bb.get_width() / 2, vv + 1, "%d/%d" % (M[(arm, t)]["correct_n"], M[(arm, t)]["n"]),
                         ha="center", fontsize=8)
        comp = [M[(arm, t)]["completion"] * 100 for t in types]
        axes[1].bar([xi + (i - .5) * .36 for xi in x], comp, width=.34, color=C[arm],
                    label=("Semantic layer" if arm == "semantic" else "Flat"))
        for bb, vv in zip(axes[1].patches[-2:], comp):
            axes[1].text(bb.get_x() + bb.get_width() / 2, vv + 1, "%.0f%%" % vv, ha="center", fontsize=8)
    for a in axes:
        a.set_xticks(list(x)); a.set_xticklabels(types); a.set_ylim(0, 105); a.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("Correct % (all items; timeout = incorrect)")
    axes[0].set_title("Correctness (6-boolean all-true)")
    axes[1].set_ylabel("Completion % (non-empty answer)")
    axes[1].set_title("Completion rate")
    axes[0].legend(frameon=False, fontsize=7)
    fig.suptitle("AssetOpsBench 40 questions (IoT 20 + FMSR 20), paired design", y=1.02)
    save(fig, "chart1_correct_and_completion.png")

    # 2) six dimensions (judged items)
    fig, ax = plt.subplots(figsize=(6.8, 3.8))
    tot = {arm: sum(M[(arm, t)]["valid"] for t in types) for arm in ("semantic", "flat")}
    for i, arm in enumerate(("semantic", "flat")):
        vals = [sum(M[(arm, t)]["dims"][k] * M[(arm, t)]["valid"] for t in types) / tot[arm] * 100 for k in DIMS]
        ax.barh([y + (.5 - i) * .36 for y in range(len(DIMS))], vals, height=.34, color=C[arm],
                label=("Semantic layer" if arm == "semantic" else "Flat (no semantic layer)"))
        if arm == "semantic":
            for y, v in zip(range(len(DIMS)), vals):
                ax.text(v + 1, y + .18, "%.0f%%" % v, fontsize=7, va="center")
    ax.set_yticks(range(len(DIMS))); ax.set_yticklabels([DIM_LABEL[k] for k in DIMS], fontsize=8)
    ax.invert_yaxis(); ax.set_xlim(0, 105); ax.set_xlabel("Pass rate % (judged items only)")
    ax.set_title("Six-dimension judge pass rate")
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    save(fig, "chart2_dimensions.png")

    # 3) efficiency
    fig, axes = plt.subplots(1, 2, figsize=(8.6, 3.4))
    for i, arm in enumerate(("semantic", "flat")):
        calls = [M[(arm, t)]["avg_tools"] for t in types]
        lat = [M[(arm, t)]["avg_s"] for t in types]
        axes[0].bar([xi + (i - .5) * .36 for xi in x], calls, width=.34, color=C[arm],
                    label=("Semantic" if arm == "semantic" else "Flat"))
        axes[1].bar([xi + (i - .5) * .36 for xi in x], lat, width=.34, color=C[arm],
                    label=("Semantic" if arm == "semantic" else "Flat"))
        for xi, v in zip(x, calls):
            axes[0].text(xi + (i - .5) * .36, v + .2, "%.1f" % v, ha="center", fontsize=8)
        for xi, v in zip(x, lat):
            axes[1].text(xi + (i - .5) * .36, v + 1.5, "%.0fs" % v, ha="center", fontsize=8)
    axes[0].set_xticks(list(x)); axes[0].set_xticklabels(types); axes[0].set_ylabel("tool calls / question")
    axes[0].set_title("Tool calls per question")
    axes[1].set_xticks(list(x)); axes[1].set_xticklabels(types); axes[1].set_ylabel("seconds / question")
    axes[1].set_title("Latency per question")
    for a in axes:
        a.legend(frameon=False, fontsize=7); a.spines[["top", "right"]].set_visible(False)
    save(fig, "chart3_efficiency.png")

    # 4) paired outcomes
    both = so = fo = ne = 0
    sem_all = set().union(*[M[("semantic", t)]["correct_set"] for t in types])
    flat_all = set().union(*[M[("flat", t)]["correct_set"] for t in types])
    sids = set().union(*[set(load_run(runs[k])["answers"].keys()) for k in need])
    for sid in sids:
        a, b = sid in sem_all, sid in flat_all
        if a and b: both += 1
        elif a: so += 1
        elif b: fo += 1
        else: ne += 1
    fig, ax = plt.subplots(figsize=(5.8, 2.6))
    cats = [("both correct", both, "#4d7d4d"), ("semantic only", so, C["semantic"]),
            ("flat only", fo, C["flat"]), ("neither", ne, "#999999")]
    ax.barh([c[0] for c in cats], [c[1] for c in cats], color=[c[2] for c in cats])
    for i, c in enumerate(cats):
        ax.text(c[1] + .3, i, str(c[1]), va="center", fontsize=9)
    ax.set_title("Paired outcomes over 40 questions (same judge)")
    ax.spines[["top", "right"]].set_visible(False)
    save(fig, "chart4_paired_outcomes.png")

    # 5) tool mix
    def mix(arm):
        ds = sem = meta = other = 0
        for t in types:
            run = load_run(runs[(arm, t)])
            for ts in run["traces"].values():
                for tt in ts:
                    for name in ((tt.get("response") or {}).get("meta") or {}).get("tools") or []:
                        if name.startswith("datasource_"): ds += 1
                        elif SEM_RE.match(name): sem += 1
                        elif name in ("tool_search", "tool_invoke", "todo", "capability_scan"): meta += 1
                        else: other += 1
        return [ds, sem, meta, other]
    fig, ax = plt.subplots(figsize=(6.8, 3.2))
    names = ["datasource_* (bare SQL)", "semantic/ontology", "meta (search/invoke/todo)", "other"]
    for i, arm in enumerate(("semantic", "flat")):
        vals = mix(arm)
        ax.bar([xi + (i - .5) * .36 for xi in range(4)], vals, width=.34, color=C[arm],
               label=("Semantic layer" if arm == "semantic" else "Flat"))
    ax.set_xticks(range(4)); ax.set_xticklabels(names, fontsize=7, rotation=10)
    ax.set_ylabel("total tool calls (40 questions)")
    ax.set_title("Where the tool budget goes")
    ax.legend(frameon=False, fontsize=8); ax.spines[["top", "right"]].set_visible(False)
    save(fig, "chart5_tool_mix.png")

    # 6) stratified by semantic coverage
    scen = {str(r["id"]): r for r in (json.loads(l) for l in io.open(SCEN, encoding="utf-8") if l.strip())}
    def group(sid):
        r = scen.get(sid) or {}
        t = r.get("type") or ""
        txt = (r.get("text") or "").lower()
        if t == "FMSR":
            return "FMSR\n(no failure-mode nodes)"
        if "chiller 6" in txt or "chiller6" in txt:
            return "IoT · Chiller 6\n(variables modeled)"
        return "IoT · other assets\n(partial / no data)"
    groups = ["IoT · Chiller 6\n(variables modeled)", "IoT · other assets\n(partial / no data)",
              "FMSR\n(no failure-mode nodes)"]
    data = {g: {"semantic": [0, 0], "flat": [0, 0]} for g in groups}   # [correct, total]
    for arm in ("semantic", "flat"):
        for t in types:
            run = load_run(runs[(arm, t)])
            for sid in run["answers"].keys():
                g = group(sid)
                data[g][arm][1] += 1
                if sid in M[(arm, t)]["correct_set"]:
                    data[g][arm][0] += 1
    fig, ax = plt.subplots(figsize=(7.6, 3.4))
    xs = range(len(groups))
    for i, arm in enumerate(("semantic", "flat")):
        vals = [(data[g][arm][0] / data[g][arm][1] * 100) if data[g][arm][1] else 0 for g in groups]
        b = ax.bar([xi + (i - .5) * .36 for xi in xs], vals, width=.34, color=C[arm],
                   label=("Semantic layer" if arm == "semantic" else "Flat"))
        for bb, v, g in zip(b, vals, groups):
            c, n = data[g][arm]
            ax.text(bb.get_x() + bb.get_width() / 2, v + 1, "%d/%d" % (c, n), ha="center", fontsize=7)
    ax.set_xticks(list(xs)); ax.set_xticklabels(groups, fontsize=7)
    ax.set_ylim(0, 105); ax.set_ylabel("Correct % (all items)")
    ax.set_title("Stratified by semantic-tree coverage")
    ax.legend(frameon=False, fontsize=8); ax.spines[["top", "right"]].set_visible(False)
    save(fig, "chart6_stratified_coverage.png")

    print("\nheadline:")
    for k in need:
        m = M[k]
        print("  %-9s %-4s correct=%d/%d (%.1f%%) completed=%d/%d (%.0f%%) tools=%.1f sem=%d denied=%d avg=%.0fs"
              % (k[0], k[1], m["correct_n"], m["n"], m["correct_all"] * 100, m["completed"], m["n"],
                 m["completion"] * 100, m["avg_tools"], m["sem_tools"], m["denied"], m["avg_s"]))
    print("  paired: both=%d sem_only=%d flat_only=%d neither=%d" % (both, so, fo, ne))
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
