# -*- coding: utf-8 -*-
"""NeoAOB P1-b：把 AssetOpsBench sample_data 导入一个 SQLite 库（评测用数据源）。

产物：F:\\WEB\\NeoAOB\\60_运行环境\\data\\aob\\aob.db
- 原样导入：17 个 CSV 对应表（列名 snake_case 化）
- 派生（为了能回答 IoT/FMSR 场景）：
    sites / assets / sensors / sensor_readings（长表）/ chiller6_readings（宽表）
    failure_sensor_mapping（alert_rule_meter_mapping × alert_rule_failure_code_mapping 连接）
- 派生表来源全部写在 10_数据/README.md 的“评测库说明”里；不改官方任何文件。
"""
import csv
import io
import os
import re
import sqlite3

BASE = r"F:\WEB\NeoAOB"
SRC = os.path.join(BASE, "10_数据", "sample_data")
DB = os.path.join(BASE, "60_运行环境", "data", "aob", "aob.db")


def snake(name):
    s = re.sub(r"[^0-9A-Za-z]+", "_", name.strip()).strip("_").lower()
    s = re.sub(r"_+", "_", s)
    return s or "col"


def read_csv(fn):
    with io.open(os.path.join(SRC, fn), encoding="utf-8-sig", newline="") as f:
        rd = csv.reader(f)
        rows = list(rd)
    if not rows:
        return [], []
    hdr = [snake(h) for h in rows[0]]
    return hdr, rows[1:]


def create_from_csv(conn, table, fn):
    hdr, rows = read_csv(fn)
    if not hdr:
        print("skip empty", fn)
        return
    cols = ", ".join('"%s" TEXT' % h for h in hdr)
    conn.execute('DROP TABLE IF EXISTS "%s"' % table)
    conn.execute('CREATE TABLE "%s" (%s)' % (table, cols))
    placeholders = ", ".join(["?"] * len(hdr))
    fixed, bad = [], 0
    for r in rows:
        if len(r) == len(hdr):
            fixed.append(r)
        elif len(r) > len(hdr):            # 未加引号的逗号：多余字段拼回最后一列
            fixed.append(r[:len(hdr) - 1] + [", ".join(r[len(hdr) - 1:])])
            bad += 1
        else:
            fixed.append(r + [""] * (len(hdr) - len(r)))
            bad += 1
    conn.executemany('INSERT INTO "%s" VALUES (%s)' % (table, placeholders), fixed)
    print("%-34s %6d rows  %2d cols%s" % (table, len(rows), len(hdr),
                                            ("  (修复 %d 行列数不齐)" % bad) if bad else ""))


def main():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    if os.path.exists(DB):
        os.remove(DB)
    conn = sqlite3.connect(DB)

    # 1) 原样导入
    maps = [
        ("alert_events", "alert_events.csv"),
        ("alert_rule", "alert_rule.csv"),
        ("alert_rule_failure_code_mapping", "alert_rule_failure_code_mapping.csv"),
        ("alert_rule_meter_mapping", "alert_rule_meter_mapping.csv"),
        ("work_orders", "all_wo_with_code_component_events.csv"),
        ("anomaly_events", "anomaly_events.csv"),
        ("anomaly_failure_mapping", "anomaly_to_failure_code_mapping.csv"),
        ("collection_components", "collection_component_mapping.csv"),
        ("components", "component.csv"),
        ("events", "event.csv"),
        ("failure_codes", "failure_codes.csv"),
        ("failure_modes", "failure_mode.csv"),
        ("meters", "meter.csv"),
        ("primary_failure_codes", "primary_failure_codes.csv"),
    ]
    for t, f in maps:
        create_from_csv(conn, t, f)

    # 2) Chiller 6 宽表（来自 chiller6_june2020_sensordata_couchdb.csv）
    with io.open(os.path.join(SRC, "chiller6_june2020_sensordata_couchdb.csv"), encoding="utf-8-sig", newline="") as f:
        rd = csv.reader(f)
        hdr = next(rd)
        rows = list(rd)
    # 去掉前缀 "Chiller 6 "，转 snake
    short = []
    for h in hdr:
        h2 = re.sub(r"^chiller\s*6\s+", "", h.strip(), flags=re.I)
        short.append(snake(h2))
    conn.execute("DROP TABLE IF EXISTS chiller6_readings")
    conn.execute("CREATE TABLE chiller6_readings (asset_id TEXT, timestamp TEXT, %s)"
                 % ", ".join('"%s" REAL' % c for c in short[2:]))
    for r in rows:
        vals = [r[0], r[1]]
        for v in r[2:]:
            vals.append(float(v) if v not in ("", None) else None)
        conn.execute("INSERT INTO chiller6_readings VALUES (%s)" % ",".join(["?"] * len(vals)), vals)
    print("%-34s %6d rows  %2d cols" % ("chiller6_readings", len(rows), len(hdr)))

    # 3) 派生参考表
    conn.execute("DROP TABLE IF EXISTS sites")
    conn.execute("CREATE TABLE sites (site_id TEXT, site_name TEXT, note TEXT)")
    conn.executemany("INSERT INTO sites VALUES (?,?,?)", [
        ("MAIN", "MAIN site", "AssetOpsBench 场景默认站点"),
        ("POKMAIN", "POKMAIN site", "FMSR 场景提到的站点（与 MAIN 同址）"),
    ])

    conn.execute("DROP TABLE IF EXISTS assets")
    conn.execute("CREATE TABLE assets (asset_id TEXT, asset_name TEXT, asset_type TEXT, site_id TEXT, equipment_code TEXT, note TEXT)")
    conn.executemany("INSERT INTO assets VALUES (?,?,?,?,?,?)", [
        ("CWC04701", "Chiller 1", "Chiller", "MAIN", "CWC04701", "alert_events / event 中出现"),
        ("CWC04013", "Chiller 13", "Chiller", "MAIN", "CWC04013", "work_orders 中出现"),
        ("CHILLER-3", "Chiller 3", "Chiller", "MAIN", "", "场景中出现，无读数"),
        ("CHILLER-6", "Chiller 6", "Chiller", "MAIN", "", "有 2020-06 读数（chiller6_readings）"),
        ("CHILLER-9", "Chiller 9", "Chiller", "MAIN", "", "场景中出现，仅 anomaly_events 有冷却负载"),
        ("AHU-1", "AHU 1", "Air Handling Unit", "MAIN", "", "场景中出现"),
        ("AHU-2", "AHU 2", "Air Handling Unit", "MAIN", "", "场景中出现"),
    ])

    conn.execute("DROP TABLE IF EXISTS sensors")
    conn.execute("CREATE TABLE sensors (sensor_id TEXT, asset_id TEXT, sensor_name TEXT, column_name TEXT)")
    sensor_rows = []
    for i, c in enumerate(short[2:], start=1):
        sensor_rows.append(("C6-%02d" % i, "Chiller 6", c, c))
    conn.executemany("INSERT INTO sensors VALUES (?,?,?,?)", sensor_rows)

    # 4) 长表 sensor_readings（asset_id, sensor_name, ts, value）
    conn.execute("DROP TABLE IF EXISTS sensor_readings")
    conn.execute("CREATE TABLE sensor_readings (asset_id TEXT, sensor_name TEXT, ts TEXT, value REAL)")
    long_rows = []
    for r in rows:
        ts = r[1]
        for j, v in enumerate(r[2:]):
            if v in ("", None):
                continue
            long_rows.append((r[0], short[2 + j], ts, float(v)))
    conn.executemany("INSERT INTO sensor_readings VALUES (?,?,?,?)", long_rows)
    print("%-34s %6d rows" % ("sensor_readings (long)", len(long_rows)))
    conn.execute("CREATE INDEX idx_sr_sensor_ts ON sensor_readings(sensor_name, ts)")

    # 5) failure_sensor_mapping（规则→传感器 × 规则→故障码）
    conn.execute("DROP TABLE IF EXISTS failure_sensor_mapping")
    conn.execute("CREATE TABLE failure_sensor_mapping AS "
                 "SELECT m.rule_id AS rule_id, m.rule_name AS rule_name, m.meter AS sensor, "
                 "       f.primary_code AS primary_code, f.primary_code_description AS primary_code_description "
                 "FROM alert_rule_meter_mapping m "
                 "JOIN alert_rule_failure_code_mapping f ON m.rule_id = f.rule_id")
    n_fsm = conn.execute("SELECT COUNT(*) FROM failure_sensor_mapping").fetchone()[0]
    print("%-34s %6d rows" % ("failure_sensor_mapping (derived)", n_fsm))

    # 6) 元信息表（给模型/人看：数据范围说明）
    conn.execute("DROP TABLE IF EXISTS _dataset_notes")
    conn.execute("CREATE TABLE _dataset_notes (topic TEXT, detail TEXT)")
    conn.executemany("INSERT INTO _dataset_notes VALUES (?,?)", [
        ("source", "IBM AssetOpsBench sample_data (Apache-2.0); NeoAOB P1-b import"),
        ("chiller6_period", "chiller6_readings / sensor_readings cover Chiller 6 from 2020-06-01 00:00 to 2020-06-30 23:45 (15-min)"),
        ("other_assets", "Chiller 3 / Chiller 9 / AHU 1 / AHU 2 have no sensor readings in sample_data (by design)"),
        ("work_orders", "work_orders from all_wo_with_code_component_events.csv (IBM Maximo style, 4.2K rows)"),
        ("failure_modes", "failure_modes from failure_mode.csv (Chiller 53 entries)"),
        ("sites", "sites: MAIN (default); POKMAIN also mentioned in scenarios"),
    ])
    conn.commit()
    conn.execute("VACUUM")
    conn.close()
    print("\nDB ->", DB, "%.1f MB" % (os.path.getsize(DB) / 1048576))


if __name__ == "__main__":
    main()
