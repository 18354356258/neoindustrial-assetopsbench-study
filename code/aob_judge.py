# -*- coding: utf-8 -*-
"""NeoAOB 判官：用「官方 prompt」（仓库 result_evaluation_prompt.py，6 布尔）给指定 run 的答案打分。

⚠ 口径声明：官方判官 = watsonx 上的 llama-4-maverick（每条轨迹评 5 次取平均）。
本脚本默认用任意 OpenAI 兼容模型（--judge-model gpt-6-astra 等）跑**同一份 prompt**，
属于「官方 prompt + 非官方模型」——报告里必须写明，不得与公开榜直接比较。

用法：
  python aob_judge.py --run 50_结果\\dryrun_xxx --judge-model gpt-6-astra --repeats 1 --concurrency 6
产出（写到 run 目录）：
  grades_official_<model>.jsonl / summary_official_<model>.json
"""
import argparse
import concurrent.futures as cf
import io
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request

ROOT = r"F:\WEB\NeoAOB"
SCEN = os.path.join(ROOT, "10_数据", "scenarios", "all_utterance.jsonl")
PROMPT_FILE = os.path.join(ROOT, "10_数据", "official", "result_evaluation_prompt.py")
KEYS_FILE = r"F:\WEB\Web_version\.scratch\keys\llm.txt"

_SSL = ssl.create_default_context()
_SSL.check_hostname = False
_SSL.verify_mode = ssl.CERT_NONE
try:
    _SSL.set_ciphers("DEFAULT@SECLEVEL=1")
except Exception:
    pass
KEYS = ["task_completion", "data_retrieval_accuracy", "generalized_result_verification",
        "agent_sequence_correct", "clarity_and_justification", "hallucinations"]


def load_prompt():
    src = io.open(PROMPT_FILE, encoding="utf-8-sig").read()
    m = re.search(r'system_prompt_template\s*=\s*"""(.*?)"""', src, re.S)
    return m.group(1)


def load_key():
    kv = {}
    for line in io.open(KEYS_FILE, encoding="utf-8-sig").read().splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()
    return kv.get("api_key", ""), kv.get("base_url", "").strip()


def judge_one(prompt_tpl, sc, ans, base, key, model, timeout):
    prompt = prompt_tpl.format(
        question=sc.get("text", ""),
        characteristic_answer=sc.get("characteristic_form", ""),
        agent_think=ans.get("trace", ""),
        agent_response=ans.get("result", ""),
    )
    body = json.dumps({"model": model, "temperature": 0.3,
                       "messages": [{"role": "system", "content": prompt}],
                       "response_format": {"type": "json_object"}}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(base.rstrip("/") + "/chat/completions", data=body, method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + key,
                                           "User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout, context=_SSL) as r:
        jo = json.loads(r.read().decode("utf-8", "replace"))
    txt = jo["choices"][0]["message"]["content"]
    m = re.search(r"\{.*\}", txt, re.S)
    if not m:
        raise ValueError("judge output not json: " + txt[:200])
    return json.loads(m.group(0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--judge-model", default="gpt-6-astra")
    ap.add_argument("--judge-base", default="")
    ap.add_argument("--judge-key-env", default="")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--concurrency", type=int, default=6)
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--ids", default="", help="只判这些 scenario_id（逗号分隔）")
    ap.add_argument("--tag", default="", help="输出文件后缀（判官稳定性重测用）")
    args = ap.parse_args()

    run = args.run if os.path.isabs(args.run) else os.path.join(ROOT, args.run)
    scen = {}
    for l in io.open(SCEN, encoding="utf-8"):
        if l.strip():
            r = json.loads(l)
            scen[str(r["id"])] = r
    answers = [json.loads(l) for l in io.open(os.path.join(run, "answers.jsonl"), encoding="utf-8") if l.strip()]
    if args.ids:
        keep = {x.strip() for x in args.ids.split(",") if x.strip()}
        answers = [a for a in answers if str(a.get("scenario_id")) in keep]

    key, base_env = load_key()
    base = args.judge_base or os.environ.get(args.judge_key_env or "_NONE_", "") or base_env
    if args.judge_key_env:
        key = os.environ.get(args.judge_key_env, key)
    if not base:
        print("没有 judge base"); return 2
    prompt_tpl = load_prompt()

    jobs = []
    for a in answers:
        sid = str(a["scenario_id"])
        inner = json.loads(a["answer"])
        jobs.append((a, sid, inner))

    def work(job):
        a, sid, inner = job
        sc = scen[sid]
        verdicts, err = [], ""
        for _ in range(args.repeats):
            last = None
            for attempt in range(max(1, args.retries)):
                try:
                    verdicts.append(judge_one(prompt_tpl, sc, inner, base, key, args.judge_model, args.timeout))
                    last = None
                    break
                except Exception as e:
                    last = e
                    time.sleep(2 + 2 * attempt)
            if last is not None:
                err = "%s: %s" % (type(last).__name__, last)
        agg = {"scenario_id": sid, "run": a.get("run"), "type": sc.get("type"),
               "category": sc.get("category"), "judge_model": args.judge_model,
               "repeats": len(verdicts), "error": err}
        for k in KEYS:
            vals = [bool(v.get(k)) for v in verdicts if isinstance(v.get(k), bool)]
            agg[k] = (sum(vals) / len(vals)) if vals else None
        agg["correct"] = bool(all((agg.get(k) or 0) >= 0.5 for k in KEYS[:5])
                              and agg.get("hallucinations") is not None
                              and agg.get("hallucinations") < 0.5)
        agg["raw"] = verdicts
        return agg

    t0 = time.time()
    out = []
    with cf.ThreadPoolExecutor(max_workers=args.concurrency) as ex:
        for i, g in enumerate(ex.map(work, jobs), 1):
            out.append(g)
            print("[%02d/%d] %-4s %-6s correct=%s hallu=%s y2=%s %s" % (
                i, len(jobs), g["scenario_id"], g["type"], g["correct"], g["hallucinations"],
                g["data_retrieval_accuracy"], (g["error"] or "")[:60]))
            sys.stdout.flush()

    slug = re.sub(r"[^0-9A-Za-z]+", "_", args.judge_model).strip("_")
    if args.tag:
        slug += "_" + re.sub(r"[^0-9A-Za-z]+", "_", args.tag).strip("_")
    with io.open(os.path.join(run, "grades_official_%s.jsonl" % slug), "w", encoding="utf-8") as f:
        for g in out:
            f.write(json.dumps(g, ensure_ascii=False) + "\n")

    def rate(items, k):
        v = [x[k] for x in items if x.get(k) is not None]
        return round(sum(v) / len(v), 4) if v else None

    by_type = {}
    for g in out:
        by_type.setdefault(g["type"], []).append(g)
    summary = {
        "run": os.path.basename(run), "judge_model": args.judge_model,
        "judge_prompt": "官方 result_evaluation_prompt.py（6 布尔全真口径）",
        "repeats": args.repeats, "calls": len(out),
        "note": "非官方判官口径：模型≠llama-4-maverick / 非 watsonx；不得与公开榜直接比较",
        "elapsed_sec": round(time.time() - t0, 1),
        "overall": {
            "n": len(out), "correct": rate(out, "correct"),
            "task_completion": rate(out, "task_completion"),
            "data_retrieval_accuracy": rate(out, "data_retrieval_accuracy"),
            "generalized_result_verification": rate(out, "generalized_result_verification"),
            "agent_sequence_correct": rate(out, "agent_sequence_correct"),
            "clarity_and_justification": rate(out, "clarity_and_justification"),
            "hallucinations": rate(out, "hallucinations"),
            "judge_errors": sum(1 for g in out if g.get("error")),
        },
        "by_type": {t: {"n": len(v), "correct": rate(v, "correct"),
                        "task_completion": rate(v, "task_completion"),
                        "data_retrieval_accuracy": rate(v, "data_retrieval_accuracy"),
                        "generalized_result_verification": rate(v, "generalized_result_verification")}
                    for t, v in sorted(by_type.items())},
    }
    with io.open(os.path.join(run, "summary_official_%s.json" % slug), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print("\n" + json.dumps(summary["overall"], ensure_ascii=False))
    for t, v in summary["by_type"].items():
        print("  %-6s n=%d correct=%s" % (t, v["n"], v["correct"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
