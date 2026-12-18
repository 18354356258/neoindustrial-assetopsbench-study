# -*- coding: utf-8 -*-
"""NeoAOB 复核 + 统计：从原始产物重算指标、核对 summary_official、算配对效应量。

口径（v2，见 01_方法协议.md §4）：
  主指标 = 全 20 题正确率（每 run 20 题；超时/空答/判官失败 一律计错）
  副指标 = 完成条目条件正确率（有正文且判官有效） + 完成率
  配对     = both / semantic-only / flat-only / neither；risk difference + bootstrap CI；McNemar 精确检验

用法：python verify.py   → 打印核对结果与 PASS/FAIL（退出码 0/2）
"""
import glob
import hashlib
import io
import json
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
RES = r"F:\WEB\NeoAOB\50_结果"
SCEN = r"F:\WEB\NeoAOB\10_数据\scenarios\all_utterance.jsonl"
DIMS = ["task_completion", "data_retrieval_accuracy", "generalized_result_verification",
        "agent_sequence_correct", "clarity_and_justification", "hallucinations"]


def sha256_file(p):
    h = hashlib.sha256()
    with io.open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_jsonl(p):
    return [json.loads(l) for l in io.open(p, encoding="utf-8") if l.strip()]


def find_runs():
    out = {}
    for arm in ("semantic", "flat"):
        for d in sorted(glob.glob(os.path.join(RES, "dryrun_%s_*" % arm))):
            sp = os.path.join(d, "summary.json")
            if not os.path.isfile(sp):
                continue
            s = json.load(io.open(sp, encoding="utf-8"))
            t = (list((s.get("by_type") or {}).keys()) or ["?"])[0]
            out[(arm, t)] = d
    return out


def check_run(d):
    errs = []
    s = json.load(io.open(os.path.join(d, "summary.json"), encoding="utf-8"))
    man = json.load(io.open(os.path.join(d, "manifest.json"), encoding="utf-8"))
    ans = load_jsonl(os.path.join(d, "answers.jsonl"))
    tr = load_jsonl(os.path.join(d, "traces.jsonl"))
    gfiles = sorted([f for f in glob.glob(os.path.join(d, "grades_official_*.jsonl")) if "_retry" not in f],
                    key=os.path.getmtime)

    if man["dataset"]["sha256"] != sha256_file(SCEN):
        errs.append("dataset sha256 mismatch vs manifest")
    if len(ans) != 20:
        errs.append("answers count %d != 20" % len(ans))
    for a in ans:
        try:
            inner = json.loads(a["answer"])
            if "trace" not in inner or "result" not in inner:
                errs.append("answer %s missing trace/result" % a.get("scenario_id"))
        except Exception as e:
            errs.append("answer %s not json: %s" % (a.get("scenario_id"), e))
    if not gfiles:
        return {"dir": d, "errors": errs + ["no grades_official file"]}
    gs = load_jsonl(gfiles[-1])
    gmap = {str(g["scenario_id"]): g for g in gs}
    n = len(ans)
    completed = 0
    correct = 0
    correct_completed = 0
    valid = 0
    dim = {k: 0 for k in DIMS}
    for a in ans:
        sid = str(a["scenario_id"])
        inner = json.loads(a["answer"])
        g = gmap.get(sid)
        nonempty = bool((inner.get("result") or "").strip())
        if nonempty:
            completed += 1
        if g is None or g.get("error"):
            continue            # 判官失败 → 主指标计错
        valid += 1
        c = all((g.get(k) or 0) >= 0.5 for k in DIMS[:5]) and (g.get("hallucinations") is not None and g["hallucinations"] < 0.5)
        if bool(c) != bool(g.get("correct")):
            errs.append("scenario %s: stored correct=%s recomputed=%s" % (sid, g.get("correct"), c))
        if c:
            correct += 1
            if nonempty:
                correct_completed += 1
        for k in DIMS:
            dim[k] += 1 if g.get(k) else 0
    so = None
    for f in sorted(glob.glob(os.path.join(d, "summary_official_*.json")), key=os.path.getmtime):
        so = json.load(io.open(f, encoding="utf-8"))
    if so:
        ov = so["overall"]
        # v2 口径：summary.n = 全题数；correct = 全题分母（error/空答计错）；维度率分母 = 判官有效条目
        if ov["n"] != n:
            errs.append("summary n %s != answers %s" % (ov["n"], n))
        exp_rate = (correct / n) if n else 0
        if abs((ov["correct"] or 0) - exp_rate) > 1e-6:
            errs.append("summary correct rate mismatch: %s vs %.4f" % (ov["correct"], exp_rate))
        for k in DIMS:
            expd = (dim[k] / valid) if valid else None
            if expd is not None and ov.get(k) is not None and abs(ov[k] - expd) > 1e-3:
                errs.append("summary dim %s mismatch: %s vs %.4f" % (k, ov[k], expd))
    else:
        errs.append("no summary_official json")

    calls = sem_calls = ms_total = n_ms = 0
    for t in tr:
        meta = (t.get("response") or {}).get("meta") or {}
        tl = meta.get("tools") or []
        calls += len(tl)
        sem_calls += sum(1 for x in tl if x.startswith("semantic_") or x.startswith("ontology_") or
                         x in ("find_related", "search_equipment", "get_equipment_tree", "query_data"))
        m = (t.get("response") or {}).get("ms") or meta.get("ms") or 0
        if m:
            ms_total += m
            n_ms += 1
    denied = sum((json.loads(a["answer"]).get("trace") or "").count("[tool-denied]") for a in ans)
    return {
        "dir": os.path.basename(d), "n": n, "completed": completed, "valid": valid,
        "correct_all_rate": round(correct / n, 4) if n else None,
        "correct_all_n": correct,
        "correct_completed_rate": round(correct_completed / valid, 4) if valid else None,
        "dims": {k: round(v / valid, 4) if valid else None for k, v in dim.items()},
        "avg_tools": round(calls / n, 2) if n else None, "sem_tools": sem_calls, "denied": denied,
        "avg_s": round(ms_total / n_ms / 1000, 1) if n_ms else None,
        "errors": errs,
    }


def mcnemar_exact(b, c):
    """双侧精确 McNemar：b/c 为不一致对子的两个方向。返回 p。"""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, k) for k in range(0, min(b, c) + 1)) / (2 ** n)
    return min(1.0, 2 * tail)


def paired_stats(sem, flat, n_boot=4000, seed=42):
    """sem/flat: {sid: correct(bool)}"""
    sids = sorted(set(sem) & set(flat))
    both = so = fo = ne = 0
    for sid in sids:
        a, b = bool(sem[sid]), bool(flat[sid])
        if a and b: both += 1
        elif a and not b: so += 1
        elif b and not a: fo += 1
        else: ne += 1
    n = len(sids)
    rd = (so - fo) / n if n else 0
    rng = random.Random(seed)
    boots = []
    for _ in range(n_boot):
        a = b = 0
        for _i in range(n):
            sid = sids[rng.randrange(n)]
            x, y = bool(sem[sid]), bool(flat[sid])
            if x and not y: a += 1
            elif y and not x: b += 1
        boots.append((a - b) / n)
    boots.sort()
    lo, hi = boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot)]
    return {"n": n, "both": both, "sem_only": so, "flat_only": fo, "neither": ne,
            "risk_difference": round(rd, 4), "rd_ci95": [round(lo, 4), round(hi, 4)],
            "mcnemar_p": round(mcnemar_exact(so, fo), 4)}


def main():
    runs = find_runs()
    need = [("semantic", "IoT"), ("semantic", "FMSR"), ("flat", "IoT"), ("flat", "FMSR")]
    miss = [k for k in need if k not in runs]
    if miss:
        print("缺少 run:", miss); return 2
    ok = True
    res = {}
    print("run                          n complet valid  corr_all  corr_comp  avg_tools sem den  avg_s")
    for k in need:
        r = check_run(runs[k]); res[k] = r
        errs = r.get("errors") or []
        ok = ok and not errs
        print("%-9s %-4s %-22s %2d %5d %5d %8s %10s %9s %4d %4d %6s  %s" % (
            k[0], k[1], r["dir"][-22:], r.get("n", 0), r.get("completed", 0), r.get("valid", 0),
            r.get("correct_all_rate"), r.get("correct_completed_rate"), r.get("avg_tools"),
            r.get("sem_tools", 0), r.get("denied", 0), r.get("avg_s"),
            "OK" if not errs else "; ".join(errs)[:100]))

    # 配对（读 grades）
    def corr_map(k):
        d = runs[k]
        gf = sorted([f for f in glob.glob(os.path.join(d, "grades_official_*.jsonl")) if "_retry" not in f],
                    key=os.path.getmtime)[-1]
        m = {}
        for g in load_jsonl(gf):
            m[str(g["scenario_id"])] = bool(g.get("correct")) and not g.get("error")
        return m
    print("\npaired (same question, same judge):")
    for t in ("IoT", "FMSR"):
        st = paired_stats(corr_map(("semantic", t)), corr_map(("flat", t)))
        print("  %-4s n=%d both=%d sem_only=%d flat_only=%d neither=%d  RD=%+.3f CI95=[%+.3f,%+.3f] McNemar p=%.4f" % (
            t, st["n"], st["both"], st["sem_only"], st["flat_only"], st["neither"],
            st["risk_difference"], st["rd_ci95"][0], st["rd_ci95"][1], st["mcnemar_p"]))
    all_sem = {**corr_map(("semantic", "IoT")), **corr_map(("semantic", "FMSR"))}
    all_flat = {**corr_map(("flat", "IoT")), **corr_map(("flat", "FMSR"))}
    st = paired_stats(all_sem, all_flat)
    print("  ALL  n=%d both=%d sem_only=%d flat_only=%d neither=%d  RD=%+.3f CI95=[%+.3f,%+.3f] McNemar p=%.4f" % (
        st["n"], st["both"], st["sem_only"], st["flat_only"], st["neither"],
        st["risk_difference"], st["rd_ci95"][0], st["rd_ci95"][1], st["mcnemar_p"]))
    print("\nVERIFY", "PASS" if ok else "FAIL")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
