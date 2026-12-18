# -*- coding: utf-8 -*-
"""NeoAOB P1-b：在隔离数据根登记 AssetOpsBench SQLite 数据源（只读、暴露给 MCP）。

写 F:\\WEB\\NeoAOB\\60_运行环境\\data\\datasources.json —— 只放这一个数据源，
不复制旧数据根里的 MySQL 业务源（10.71.65.30），避免评测时串到生产库。
"""
import io
import json
import os

BASE = r"F:\WEB\NeoAOB"
DATA = os.path.join(BASE, "60_运行环境", "data")
DB = os.path.join(DATA, "aob", "aob.db")

cfg = {
    "DataSources": [{
        "id": "aobdb001",
        "name": "AssetOpsBench 公开数据（Chiller 6）",
        "dbType": "SQLite",
        "server": "",
        "port": "",
        "database": "",
        "user": "",
        "password": "",
        "filePath": DB,
        "oracleConnectType": "service",
        "oracleRole": "",
        "schema": "",
        "folder": "",
        "tunnelId": "",
        "exposeToMcp": True,
        "mcpAlias": "",
        "permissionMode": "readonly",
        "maxRows": 1000,
        "notes": "NeoAOB P1-b：AssetOpsBench sample_data 导入（只读，公开数据）",
        "lastTestedAt": None,
        "tables": []
    }],
    "Folders": []
}

out = os.path.join(DATA, "datasources.json")
io.open(out, "w", encoding="utf-8").write(json.dumps(cfg, ensure_ascii=False, indent=2))
print("ok ->", out, " db exists:", os.path.exists(DB), os.path.getsize(DB))
