# -*- coding: utf-8 -*-
"""NeoIndustrial 适配器：aob-bridge (backend=cmd) 与平台回环评测接口之间的薄层。

stdin  ← {"scenario_id","text","metadata"}（桥接传入）
stdout → 一行 JSON {"result","trace","meta"}
日志一律写 stderr（桥接按行读 stdout）。

环境变量 / 文件：
  AOB_EVAL_URL   默认 http://127.0.0.1:5160
  AOB_EVAL_TOKEN 回环令牌（缺省时从 ..\\60_运行环境\\data\\eval.token 读）
  AOB_TIMEOUT    单题超时秒（默认 300；传给平台 timeout_sec）
"""
import json
import os
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_TOKEN_FILE = os.path.join(ROOT, "60_运行环境", "data", "eval.token")


def log(msg):
    sys.stderr.write("[neo_adapter] " + msg + "\n")
    sys.stderr.flush()


def load_token():
    t = os.environ.get("AOB_EVAL_TOKEN", "").strip()
    if t:
        return t
    try:
        with open(DEFAULT_TOKEN_FILE, "r", encoding="utf-8") as f:
            return f.read().strip()
    except Exception as e:
        log("读取 eval.token 失败: %s" % e)
        return ""


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    raw = sys.stdin.buffer.read().decode("utf-8", "replace")
    req = json.loads(raw or "{}")
    base = os.environ.get("AOB_EVAL_URL", "http://127.0.0.1:5160").rstrip("/")
    timeout = int(os.environ.get("AOB_TIMEOUT", "300"))
    token = load_token()
    if not token:
        print(json.dumps({"result": "", "trace": "(adapter) 缺少 eval.token", "meta": {}}, ensure_ascii=False))
        return 0

    payload = {"scenario_id": str(req.get("scenario_id", "")), "text": req.get("text", ""),
               "timeout_sec": timeout}
    mode = req.get("mode") or os.environ.get("AOB_MODE", "")
    if mode:
        payload["mode"] = mode
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    r = urllib.request.Request(base + "/api/ai/aob/answer", data=body, method="POST", headers={
        "Content-Type": "application/json; charset=utf-8", "X-Eval-Token": token})
    t0 = time.time()
    try:
        with urllib.request.urlopen(r, timeout=timeout + 30) as resp:
            jo = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception as e:
        log("调用平台失败: %s" % e)
        print(json.dumps({"result": "", "trace": "(adapter) 平台调用失败: %s" % e,
                          "meta": {"ms": int((time.time() - t0) * 1000)}}, ensure_ascii=False))
        return 0

    out = {"result": jo.get("result", ""), "trace": jo.get("trace", ""),
           "meta": dict(jo.get("meta") or {})}
    out["meta"]["ok"] = jo.get("ok", False)
    out["meta"]["error"] = jo.get("error", "")
    if not out["meta"].get("ms"):
        out["meta"]["ms"] = int((time.time() - t0) * 1000)
    log("scenario=%s ok=%s chars=%d %dms" % (payload["scenario_id"], out["meta"]["ok"],
                                             len(out["result"]), out["meta"]["ms"]))
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
