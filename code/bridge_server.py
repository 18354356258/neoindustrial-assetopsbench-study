# -*- coding: utf-8 -*-
"""aob-bridge：AssetOpsBench 黑盒被测 Agent 接口（平台内核不出门）。

契约（与 00_方案/01_方案总览.md 第 2 节一致）：
  GET  /health  → {"ok": true, "backend": "mock|cmd"}
  POST /answer  ← {"scenario_id","text","metadata"}
                → {"result","trace","meta"}

两种后端：
  mock  干跑用，直接回显题目（证明管线通，不含任何真实能力）
  cmd   把请求 JSON 写到子进程 stdin，读 stdout 的 JSON —— 用于接我们平台的适配器/CLI

注意：本服务只拿到 text/metadata，**拿不到 characteristic_form**（判分侧才有），
这是方案里"防泄漏"的一条硬约束，别为了调试把 cf 传进来。
"""
import argparse
import json
import os
import subprocess
import sys
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

BACKEND = "mock"
CMD = ""


def answer_mock(req):
    text = (req.get("text") or "").strip()
    return {
        "result": "[BRIDGE·mock] 收到题目：%s（未接入真实 Agent）" % text,
        "trace": "[mock] no tool calls",
        "meta": {"mock": True, "scenario_id": req.get("scenario_id")},
    }


def answer_cmd(req):
    if not CMD:
        raise RuntimeError("backend=cmd 但未设置 AOB_AGENT_CMD")
    t0 = time.time()
    p = subprocess.run(CMD, shell=True, input=json.dumps(req, ensure_ascii=False).encode("utf-8"),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=600)
    out = p.stdout.decode("utf-8", "replace").strip()
    err = p.stderr.decode("utf-8", "replace").strip()
    if p.returncode != 0:
        raise RuntimeError("agent cmd exit=%d err=%s" % (p.returncode, err[-400:]))
    try:
        jo = json.loads(out.splitlines()[-1] if out else "{}")
    except Exception:
        raise RuntimeError("agent 输出不是 JSON：%s" % out[-400:])
    jo.setdefault("result", "")
    jo.setdefault("trace", "")
    jo.setdefault("meta", {})
    jo["meta"]["ms"] = int((time.time() - t0) * 1000)
    return jo


class Handler(BaseHTTPRequestHandler):
    server_version = "aob-bridge/0.1"

    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.split("?")[0] == "/health":
            self._send(200, {"ok": True, "backend": BACKEND, "ts": int(time.time())})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path.split("?")[0] != "/answer":
            self._send(404, {"error": "not found"})
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            req = json.loads(self.rfile.read(n).decode("utf-8", "replace") or "{}")
            t0 = time.time()
            res = answer_mock(req) if BACKEND == "mock" else answer_cmd(req)
            res.setdefault("meta", {})
            res["meta"].setdefault("ms", int((time.time() - t0) * 1000))
            res["meta"]["bridge"] = BACKEND
            print("[answer] %s type=%s %sms" % (req.get("scenario_id"),
                                                (req.get("metadata") or {}).get("type"),
                                                res["meta"].get("ms")))
            self._send(200, res)
        except Exception as e:
            print("[error] " + traceback.format_exc())
            self._send(500, {"error": "%s: %s" % (type(e).__name__, e), "result": "", "trace": ""})

    def log_message(self, fmt, *args):
        return  # 静默，避免每请求两行噪音


def main():
    global BACKEND, CMD
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8088)
    ap.add_argument("--backend", default=os.environ.get("AOB_BACKEND", "mock"), choices=["mock", "cmd"])
    ap.add_argument("--cmd", default=os.environ.get("AOB_AGENT_CMD", ""))
    args = ap.parse_args()
    BACKEND, CMD = args.backend, args.cmd
    print("aob-bridge listening on http://%s:%d  backend=%s" % (args.host, args.port, BACKEND))
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
