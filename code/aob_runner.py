# -*- coding: utf-8 -*-
"""NeoAOB runner: AssetOpsBench 场景 → 被测 Agent → 官方格式答案 → 判分 → 归档。

设计约束（见 00_方案/01_方案总览.md）：
  · 只用公开数据；Agent 侧拿不到 characteristic_form（判分才用）；
  · 每轮 run 产出四件套：answers.jsonl / grades.jsonl / summary.json / traces.jsonl + manifest.json；
  · 判官可插拔：offline（启发式，仅干跑）/ openai（OpenAI 兼容接口，官方 prompt）。

示例：
  python aob_runner.py --agent mock --judge offline --types IoT,FMSR --max-per-type 3
  python aob_runner.py --agent http --agent-url http://127.0.0.1:8088 --judge offline --types IoT,FMSR --max-per-type 20 --runs 3
  python aob_runner.py --agent http --agent-url http://127.0.0.1:8088 --judge openai \
      --judge-base https://api.example.com/v1 --judge-model llama-4-maverick --judge-key-env AOB_JUDGE_KEY --runs 3
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import platform
import random
import re
import sys
import time
import urllib.error
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCENARIOS = os.path.join(ROOT, "10_数据", "scenarios", "all_utterance.jsonl")
JUDGE_PROMPT = os.path.join(ROOT, "10_数据", "official", "result_evaluation_prompt.py")
RESULTS = os.path.join(ROOT, "50_结果")

STOP = set("""a an the of for in on at to from by with and or is are was were be been being
this that these those it its as if then than such into over under between across per
what which who whom whose when where why how can could should would may might must
please list all any some each their there here about after before during within
""".split())


# ───────────────────────── 基础工具 ─────────────────────────

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_scenarios(path):
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def select(rows, types, ids, max_per_type):
    picked = []
    for r in rows:
        if ids and str(r.get("id")) not in ids:
            continue
        if types and (r.get("type") or "") not in types:
            continue
        picked.append(r)
    if max_per_type and max_per_type > 0:
        by_type = {}
        limited = []
        for r in picked:
            t = r.get("type") or ""
            if by_type.get(t, 0) >= max_per_type:
                continue
            by_type[t] = by_type.get(t, 0) + 1
            limited.append(r)
        picked = limited
    return picked


def now():
    return dt.datetime.now().astimezone()


def iso(t):
    return t.isoformat(timespec="seconds")


# ───────────────────────── Agent 客户端 ─────────────────────────

def call_http_agent(url, payload, timeout):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url.rstrip("/") + "/answer", data=body,
                                 headers={"Content-Type": "application/json; charset=utf-8"},
                                 method="POST")
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", "replace")
    ms = int((time.time() - t0) * 1000)
    jo = json.loads(raw)
    return {"result": jo.get("result", ""), "trace": jo.get("trace", ""), "meta": jo.get("meta", {}), "ms": ms}


def call_mock_agent(scenario):
    """干跑用：从 characteristic_form 抽一半数字 + 若干关键词，制造"部分正确"的假答案。"""
    cf = scenario.get("characteristic_form") or ""
    nums = re.findall(r"\d[\d,\.]*", cf)
    keep = nums[: max(1, len(nums) // 2)] if nums else []
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z\-]{3,}", cf)][:12]
    time.sleep(random.uniform(0.02, 0.08))
    result = "[MOCK·干跑，不可对外] " + scenario.get("text", "") + " → " + \
             ", ".join(keep + words[:6]) if (keep or words) else "[MOCK] no data"
    return {"result": result, "trace": "[mock] no tool calls (pipeline dry-run)",
            "meta": {"mock": True}, "ms": random.randint(30, 90)}


# ───────────────────────── 判分 ─────────────────────────

def load_official_prompt():
    try:
        src = open(JUDGE_PROMPT, "r", encoding="utf-8-sig").read()
        m = re.search(r'system_prompt_template\s*=\s*"""(.*?)"""', src, re.S)
        if m:
            return m.group(1)
    except Exception:
        pass
    return ""


def judge_offline(scenario, result):
    """启发式（仅干跑）：数字命中率 + 关键词命中率 + 长度/实体检查。"""
    exp = scenario.get("characteristic_form") or ""
    a = (result or "").lower()
    exp_nums = set(re.findall(r"\d[\d,\.]*", exp))
    got_nums = set(re.findall(r"\d[\d,\.]*", a))
    num_hit = (len(exp_nums & got_nums) / len(exp_nums)) if exp_nums else None

    def kws(s):
        return {w for w in re.findall(r"[a-z][a-z\-]{3,}", s.lower()) if w not in STOP}

    ek, ak = kws(exp), kws(a)
    kw_hit = (len(ek & ak) / len(ek)) if ek else None

    y1 = 1.0 if len(a) >= 20 else 0.0
    parts = [x for x in (num_hit, kw_hit) if x is not None]
    y2 = min(1.0, sum(parts) / len(parts)) if parts else 0.0
    entity_hit = 1.0 if re.search(r"chiller|ahu|asset|sensor|work order|site", a) else 0.0
    y3 = min(1.0, 0.5 * y2 + 0.5 * entity_hit)

    return {
        "task_completion": y1 >= 1.0,
        "data_retrieval_accuracy": y2 >= 0.5,
        "generalized_result_verification": y3 >= 0.5,
        "agent_sequence_correct": None,      # 启发式不判序列
        "clarity_and_justification": None,
        "hallucinations": None,
        "y1": round(y1, 3), "y2": round(y2, 3), "y3": round(y3, 3),
        "correct": bool(y2 >= 0.5 and y3 >= 0.5),
        "method": "offline-heuristic",
    }


def judge_openai(prompt_tpl, scenario, answer_obj, base, model, key, repeats, timeout):
    if not prompt_tpl:
        raise RuntimeError("官方判分 prompt 未找到：" + JUDGE_PROMPT)
    prompt = prompt_tpl.format(
        question=scenario.get("text", ""),
        characteristic_answer=scenario.get("characteristic_form", ""),
        agent_think=answer_obj.get("trace", ""),
        agent_response=answer_obj.get("result", ""),
    )
    url = base.rstrip("/") + "/chat/completions"
    verdicts = []
    for _ in range(max(1, repeats)):
        body = json.dumps({
            "model": model, "temperature": 0.3,
            "messages": [{"role": "system", "content": prompt}],
            "response_format": {"type": "json_object"},
        }, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=body, method="POST", headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + key,
        })
        with urllib.request.urlopen(req, timeout=timeout) as r:
            jo = json.loads(r.read().decode("utf-8", "replace"))
        txt = jo["choices"][0]["message"]["content"]
        m = re.search(r"\{.*\}", txt, re.S)
        verdicts.append(json.loads(m.group(0)) if m else {"raw": txt})

    keys = ["task_completion", "data_retrieval_accuracy", "generalized_result_verification",
            "agent_sequence_correct", "clarity_and_justification", "hallucinations"]
    agg = {}
    for k in keys:
        vals = [bool(v.get(k)) for v in verdicts if isinstance(v.get(k), bool)]
        agg[k] = (sum(vals) / len(vals)) if vals else None
    correct = all(agg.get(k) is True for k in keys[:5]) and agg.get("hallucinations") is False
    agg.update({"correct": bool(correct), "method": "official-6bool", "repeats": len(verdicts),
                "raw": verdicts})
    return agg


# ───────────────────────── 主流程 ─────────────────────────

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenarios", default=SCENARIOS)
    ap.add_argument("--types", default="IoT,FMSR", help="逗号分隔；空=全部")
    ap.add_argument("--ids", default="", help="逗号分隔的场景 id；给了就只跑这些")
    ap.add_argument("--max-per-type", type=int, default=0)
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--agent", choices=["mock", "http"], default="mock")
    ap.add_argument("--agent-url", default="http://127.0.0.1:8088")
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--judge", choices=["offline", "openai"], default="offline")
    ap.add_argument("--judge-base", default="https://api.openai.com/v1")
    ap.add_argument("--judge-model", default="llama-4-maverick")
    ap.add_argument("--judge-key-env", default="AOB_JUDGE_KEY")
    ap.add_argument("--judge-repeats", type=int, default=5)
    ap.add_argument("--out", default="")
    ap.add_argument("--mode", default="", help="实验臂：flat=只给数据源裸查工具；留空=平台完整工具面（含语义/本体）")
    args = ap.parse_args()

    types = [t for t in (args.types or "").split(",") if t]
    ids = [i for i in (args.ids or "").split(",") if i]
    rows = select(load_scenarios(args.scenarios), types, ids, args.max_per_type)
    if not rows:
        print("没有匹配的场景"); return 2

    started = now()
    tag = "dryrun" if (args.agent == "mock" or args.judge == "offline") else "run"
    run_id = "%s%s_%s" % (tag, ("_" + args.mode) if args.mode else "", started.strftime("%Y%m%d_%H%M%S"))
    outdir = args.out or os.path.join(RESULTS, run_id)
    os.makedirs(outdir, exist_ok=True)

    prompt_tpl = load_official_prompt() if args.judge == "openai" else ""
    key = os.environ.get(args.judge_key_env, "") if args.judge == "openai" else ""
    if args.judge == "openai" and not key:
        print("缺少判官密钥：请设置环境变量 " + args.judge_key_env); return 2

    answers, grades, traces = [], [], []
    per = []

    print("run=%s  场景=%d  类型=%s  runs=%d  agent=%s  judge=%s"
          % (run_id, len(rows), ",".join(types) or "ALL", args.runs, args.agent, args.judge))

    for run_idx in range(1, args.runs + 1):
        for sc in rows:
            sid = str(sc.get("id"))
            payload = {"scenario_id": sid, "text": sc.get("text", ""),
                       "metadata": {k: sc.get(k) for k in ("type", "category", "deterministic", "entity")}}
            if args.mode:
                payload["mode"] = args.mode
            t0 = time.time()
            err = ""
            try:
                res = (call_mock_agent(sc) if args.agent == "mock"
                       else call_http_agent(args.agent_url, payload, args.timeout))
            except Exception as e:
                res = {"result": "", "trace": "", "meta": {}, "ms": int((time.time() - t0) * 1000)}
                err = "%s: %s" % (type(e).__name__, e)

            ans_obj = {"trace": res.get("trace", ""), "result": res.get("result", "")}
            answers.append({"scenario_id": sid, "run": run_idx,
                            "answer": json.dumps(ans_obj, ensure_ascii=False)})
            traces.append({"scenario_id": sid, "run": run_idx, "request": payload,
                           "response": res, "ms": res.get("ms", 0), "error": err})

            try:
                g = (judge_offline(sc, ans_obj["result"]) if args.judge == "offline"
                     else judge_openai(prompt_tpl, sc, ans_obj, args.judge_base, args.judge_model,
                                       key, args.judge_repeats, 180))
            except Exception as e:
                g = {"correct": False, "method": "judge-error", "error": "%s: %s" % (type(e).__name__, e)}

            g.update({"scenario_id": sid, "run": run_idx, "type": sc.get("type"),
                      "category": sc.get("category"), "ms": res.get("ms", 0), "agent_error": err})
            grades.append(g)
            per.append(g)
            print("  run%d  %-4s %-8s correct=%-5s y2=%-5s %5dms %s"
                  % (run_idx, sid, sc.get("type"), g.get("correct"),
                     g.get("y2", g.get("data_retrieval_accuracy")), res.get("ms", 0), err[:40]))

    # ── 汇总 ──
    def rate(items, key_name):
        vals = [1 if x.get(key_name) else 0 for x in items if x.get(key_name) is not None]
        return round(sum(vals) / len(vals), 4) if vals else None

    by_type = {}
    for g in per:
        t = g.get("type") or "?"
        by_type.setdefault(t, []).append(g)

    summary = {
        "run_id": run_id, "mode": args.mode,
        "agent": args.agent, "agent_url": args.agent_url if args.agent == "http" else "",
        "judge": args.judge, "judge_model": args.judge_model if args.judge == "openai" else "offline-heuristic",
        "judge_repeats": args.judge_repeats if args.judge == "openai" else 0,
        "runs": args.runs, "scenarios": len(rows), "calls": len(per),
        "started": iso(started), "ended": iso(now()),
        "overall": {
            "pass1": rate(per, "correct"),
            "task_completion": rate(per, "task_completion"),
            "data_retrieval": rate(per, "data_retrieval_accuracy"),
            "result_verification": rate(per, "generalized_result_verification"),
            "avg_ms": round(sum(g.get("ms", 0) for g in per) / max(1, len(per))),
            "errors": sum(1 for g in per if g.get("agent_error")),
        },
        "by_type": {t: {
            "n": len(v),
            "pass1": rate(v, "correct"),
            "task_completion": rate(v, "task_completion"),
            "data_retrieval": rate(v, "data_retrieval_accuracy"),
            "result_verification": rate(v, "generalized_result_verification"),
            "avg_ms": round(sum(x.get("ms", 0) for x in v) / max(1, len(v))),
        } for t, v in sorted(by_type.items())},
        "disclaimer": ("DRY-RUN：agent=mock/judge=offline，仅供管线验证，禁止对外引用"
                       if args.agent == "mock" or args.judge == "offline" else ""),
    }

    manifest = {
        "run_id": run_id,
        "dataset": {"path": os.path.abspath(args.scenarios), "sha256": sha256_file(args.scenarios),
                    "rows_total": len(load_scenarios(args.scenarios)), "rows_used": len(rows),
                    "types": types},
        "agent": {"mode": args.agent, "arm": args.mode, "url": args.agent_url if args.agent == "http" else "",
                  "image_digest": os.environ.get("AOB_AGENT_IMAGE_DIGEST", "")},
        "judge": {"mode": args.judge, "model": args.judge_model, "repeats": args.judge_repeats,
                  "temperature": 0.3, "prompt_file": os.path.relpath(JUDGE_PROMPT, ROOT)},
        "env": {"python": platform.python_version(), "platform": platform.platform(),
                "runner": os.path.abspath(__file__)},
        "started": iso(started), "ended": iso(now()),
        "commands": " ".join([sys.executable, os.path.relpath(__file__, ROOT)] + sys.argv[1:]),
    }

    def dump(name, rows_):
        path = os.path.join(outdir, name)
        with open(path, "w", encoding="utf-8") as f:
            for r in rows_:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        return path

    dump("answers.jsonl", answers)
    dump("grades.jsonl", grades)
    dump("traces.jsonl", traces)
    json.dump(summary, open(os.path.join(outdir, "summary.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    json.dump(manifest, open(os.path.join(outdir, "manifest.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    readme = ["# %s" % run_id, "",
              "- agent: `%s`  臂: `%s`  judge: `%s`" % (args.agent, args.mode or "full", args.judge),
              "- 场景: %d 条 × %d 轮 = %d 次调用" % (len(rows), args.runs, len(per)),
              "- Pass^1 = %s" % summary["overall"]["pass1"],
              "- 数据集 sha256: `%s`" % manifest["dataset"]["sha256"][:16],
              "",
              "复现命令：", "", "```", manifest["commands"], "```", ""]
    if summary["disclaimer"]:
        readme += ["> ⚠ " + summary["disclaimer"], ""]
    open(os.path.join(outdir, "README.md"), "w", encoding="utf-8").write("\n".join(readme))

    print("\n=== %s ===" % run_id)
    print(json.dumps(summary["overall"], ensure_ascii=False))
    for t, v in summary["by_type"].items():
        print("  %-10s n=%-3d pass1=%s" % (t, v["n"], v["pass1"]))
    print("输出目录: " + outdir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
