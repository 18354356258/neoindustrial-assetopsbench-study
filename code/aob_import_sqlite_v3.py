# -*- coding: utf-8 -*-
"""NeoAOB v3：真扁平数据源 —— 由 aob.db 去掉「预整理/派生」表，只留原始表。

删除（Flat 臂看不到；Semantic 臂通过语义树同获等价信息）：
  sites, assets, sensors, sensor_readings, failure_sensor_mapping, _dataset_notes
保留（原始/接近原始）：
  chiller6_readings(宽表=原始 CSV), work_orders, events, failure_modes, failure_codes,
  primary_failure_codes, meters, components, collection_components,
  alert_events, alert_rule, alert_rule_failure_code_mapping, alert_rule_meter_mapping,
  anomaly_events, anomaly_failure_mapping
产物：60_运行环境/data/aob/aob_v3.db
"""
import os
import sqlite3

BASE = r"F:\WEB\NeoAOB"
DB = os.path.join(BASE, "60_运行环境", "data", "aob", "aob.db")
V3 = os.path.join(BASE, "60_运行环境", "data", "aob", "aob_v3.db")
DROP = ["sites", "assets", "sensors", "sensor_readings", "failure_sensor_mapping", "_dataset_notes"]

if os.path.exists(V3):
    os.remove(V3)
con = sqlite3.connect(DB)
con.execute("VACUUM INTO ?", (V3,))
con.close()

con = sqlite3.connect(V3)
for t in DROP:
    try:
        con.execute('DROP TABLE IF EXISTS "%s"' % t)
        print("dropped", t)
    except Exception as e:
        print("drop fail", t, e)
con.commit()
tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
print("tables(%d): %s" % (len(tables), ", ".join(tables)))
for t in ("chiller6_readings", "work_orders", "failure_modes"):
    print(" ", t, con.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0])
con.execute("VACUUM")
con.close()
print("v3 db:", V3, "%.1f MB" % (os.path.getsize(V3) / 1048576))
