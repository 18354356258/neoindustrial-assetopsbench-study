# -*- coding: utf-8 -*-
"""把 *_retry 判官结果并回主 grades 文件并重算 summary_official。

用法：python merge_retry.py <run_dir> <slug，如 Qwen_Qwen3_8_Max>
"""
import glob
import io
import json
import os
import sys

DIMS = ["task_completion", "data_retrieval_accuracy", "generalized_result_verification",
        "agent_sequence_correct", "clarity_and_justification", "hallucinations"]


def load(p):
    return [json.loads(l) for l in io.open(p, encoding="utf-8") if l.strip()]


def rate(items, k):
    v = [x.get(k) for x in items if x.get(k) is not None]
    return round(sum(v) / len(v), 4) if v else None


def main():
    run, slug = sys.argv[1], sys.argv[2]
    if not os.path.isabs(run):
        run = os.path.join(r"F:\WEB\NeoAOB", run)
    main_p = os.path.join(run, "grades_official_%s.jsonl" % slug)
    retry_p = os.path.join(run, "grades_official_%s_retry.jsonl" % slug)
    rows = load(main_p)
    by = {str(r["scenario_id"]): r for r in rows}
    order = [str(r["scenario_id"]) for r in rows]
    n_repl = 0
    for g in load(retry_p):
        sid = str(g["scenario_id"])
        if sid in by and (by[sid].get("error") or not by[sid].get("raw")):
            by[sid] = g
            n_repl += 1
    out = [by[s] for s in order]
    with io.open(main_p, "w", encoding="utf-8") as f:
        for g in out:
            f.write(json.dumps(g, ensure_ascii=False) + "\n")

    n = len(out)
    errs = sum(1 for g in out if g.get("error"))
    valid = [g for g in out if not g.get("error")]
    correct = sum(1 for g in out if g.get("correct"))
    overall = {"n": n, "correct": round(correct / n, 4) if n else None,
               "judge_errors": errs}
    for k in DIMS:
        overall[k] = rate(out, k)
    by_type = {}
    for g in out:
        by_type.setdefault(g.get("type") or "?", []).append(g)
    summary = {
        "run": os.path.basename(run), "judge_model": out[0].get("judge_model") if out else slug,
        "judge_prompt": "官方 result_evaluation_prompt.py（6 布尔全真口径）",
        "repeats": (out[0].get("repeats") if out else 1),
        "calls": n, "note": "非官方判官口径；main = 全题分母（error/空答计错）；retry 已并回 %d 条" % n_repl,
        "overall": overall,
        "by_type": {t: {"n": len(v), "correct": rate(v, "correct"),
                        "task_completion": rate(v, "task_completion"),
                        "data_retrieval_accuracy": rate(v, "data_retrieval_accuracy"),
                        "generalized_result_verification": rate(v, "generalized_result_verification")}
                    for t, v in sorted(by_type.items())},
    }
    with io.open(os.path.join(run, "summary_official_%s.json" % slug), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print("merged %d retry rows; correct=%d/%d judge_errors=%d" % (n_repl, correct, n, errs))


if __name__ == "__main__":
    main()
