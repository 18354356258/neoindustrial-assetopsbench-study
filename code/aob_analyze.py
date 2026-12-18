# -*- coding: utf-8 -*-
"""NeoAOB 结果速览：读 50_结果/{run}，输出定性统计 + 工具使用 + 可疑点。

用法：python aob_analyze.py 50_结果\\dryrun_...
"""
import io
import json
import os
import re
import sys
from collections import Counter


def load_jsonl(p):
    return [json.loads(l) for l in io.open(p, encoding="utf-8") if l.strip()]


def main():
    run = sys.argv[1] if len(sys.argv) > 1 else ""
    if not run:
        print("用法: aob_analyze.py <run_dir>"); return 2
    if not os.path.isabs(run):
        run = os.path.join(r"F:\WEB\NeoAOB", run)
    summ = json.load(io.open(os.path.join(run, "summary.json"), encoding="utf-8"))
    ans = load_jsonl(os.path.join(run, "answers.jsonl"))
    gr = load_jsonl(os.path.join(run, "grades.jsonl"))
    tr = load_jsonl(os.path.join(run, "traces.jsonl"))

    print("run:", summ.get("run_id"), "| agent:", summ.get("agent"), "| judge:", summ.get("judge"))
    print("overall:", json.dumps(summ.get("overall"), ensure_ascii=False))
    for t, v in (summ.get("by_type") or {}).items():
        print("  %-6s n=%-3d pass1=%s" % (t, v["n"], v["pass1"]))

    # 每条答案的正文长度 / 是否声明无数据 / 是否给出表格
    kinds = Counter()
    tool_counter = Counter()
    nodata = 0
    total = 0
    for a in ans:
        total += 1
        inner = json.loads(a["answer"])
        res = inner.get("result") or ""
        if re.search(r"(没有|无|not available|no data|not found|查不到|没有找到).{0,20}(数据|记录|信息|站点|传感器|sensor|record)", res, re.I) \
           or re.search(r"(当前实例|该数据源|数据中)\s*(没有|无)", res):
            nodata += 1
        if "|" in res and "---" in res:
            kinds["table"] += 1
        if re.search(r"\d", res):
            kinds["with_number"] += 1
    for t in tr:
        resp = t.get("response") or {}
        for name in (resp.get("meta") or {}).get("tools") or []:
            tool_counter[name] += 1

    print("\nanswers=%d  nodata-ish=%d  table=%d  with_number=%d" % (
        total, nodata, kinds["table"], kinds["with_number"]))
    print("top tools:", tool_counter.most_common(12))
    errs = [g for g in gr if g.get("agent_error")]
    if errs:
        print("\nagent errors (%d):" % len(errs))
        for g in errs:
            print("  id=%s %s" % (g.get("scenario_id"), (g.get("agent_error") or "")[:120]))
    # 每条一行
    print("\nid   type  grade-correct  chars  ms  tools")
    for g, a in zip(sorted(gr, key=lambda x: (x.get("type") or "", str(x.get("scenario_id")))),
                    [None] * len(gr)):
        pass
    gm = {str(g.get("scenario_id")): g for g in gr}
    for a in sorted(ans, key=lambda x: str(x.get("scenario_id"))):
        sid = str(a.get("scenario_id"))
        g = gm.get(sid, {})
        inner = json.loads(a["answer"])
        print("%-4s %-5s %-14s %5d %6s" % (sid, g.get("type"), g.get("correct"),
                                           len(inner.get("result") or ""), g.get("ms")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
