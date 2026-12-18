// NeoAOB P1-d：把 AssetOpsBench 域灌进平台语义层（semantic_node 树）。
// 目的：做「语义层开启 vs 裸工具」受控对照实验——语义臂的 Agent 能通过语义/本体工具查到这份树。
// 运行：set NEO_DATA_DIR=F:\WEB\NeoAOB\60_运行环境\data  → dotnet run
// 幂等：固定 id，重复运行 = 更新。
using NeoIndustrial.Core.Models;
using NeoIndustrial.Core.Services;
using NeoIndustrial.Core.Utils;

var dataRoot = Environment.GetEnvironmentVariable("NEO_DATA_DIR") ?? "";
if (string.IsNullOrWhiteSpace(dataRoot)) { Console.WriteLine("NEO_DATA_DIR 未设置"); return 2; }
Console.WriteLine("data root -> " + AppPaths.DataRoot);

var svc = SemanticService.Instance;

void Up(string id, string parent, string name, string kind, string code, string desc, Dictionary<string, string>? props = null)
{
    svc.SaveNode(new SemanticNode
    {
        Id = id, ParentId = parent, Name = name, Kind = kind, Code = code,
        Description = desc, Status = "Online",
        Properties = props ?? new Dictionary<string, string>()
    });
}

// ── 1) 站点（Workshop 类：semantic_list_workshops 按 Kind=='Workshop' 过滤）──
Up("aobws001", "", "MAIN site", "Workshop", "MAIN",
   "AssetOpsBench MAIN site — assets: Chiller 1/3/6/9/13, AHU 1/2",
   new() { ["site_id"] = "MAIN", ["source"] = "AssetOpsBench sample_data" });
Up("aobws002", "", "POKMAIN site", "Workshop", "POKMAIN",
   "AssetOpsBench POKMAIN site (same plant as MAIN)",
   new() { ["site_id"] = "POKMAIN", ["source"] = "AssetOpsBench sample_data" });

// ── 2) 设备（Equipment）──
void Equip(string id, string name, string code, string desc, Dictionary<string, string>? p = null)
    => Up(id, "aobws001", name, "Equipment", code, desc,
          p ?? new Dictionary<string, string> { ["asset_id"] = code, ["site"] = "MAIN" });

Equip("aobe001", "Chiller 1", "CWC04701", "Chiller 1 (alert_events/event 中出现)");
Equip("aobe002", "Chiller 3", "CHILLER-3", "Chiller 3（无读数）");
Equip("aobe003", "Chiller 6", "CHILLER-6", "Chiller 6 — 有 2020-06 读数（chiller6_readings）");
Equip("aobe004", "Chiller 9", "CHILLER-9", "Chiller 9（无读数；anomaly_events 有冷却负载）");
Equip("aobe005", "Chiller 13", "CWC04013", "Chiller 13（work_orders 450+ 条）");
Equip("aobe006", "AHU 1", "AHU-1", "AHU 1");
Equip("aobe007", "AHU 2", "AHU-2", "AHU 2");

// ── 3) Chiller 6 的测点（Variable）──
var cols = new (string Name, string Col)[]
{
    ("Chiller 6 Condenser Water Return To Tower Temperature", "condenser_water_return_to_tower_temperature"),
    ("Chiller 6 Chiller Efficiency", "chiller_efficiency"),
    ("Chiller 6 Tonnage", "tonnage"),
    ("Chiller 6 Supply Temperature", "supply_temperature"),
    ("Chiller 6 Return Temperature", "return_temperature"),
    ("Chiller 6 Condenser Water Flow", "condenser_water_flow"),
    ("Chiller 6 Schedule", "schedule"),
    ("Chiller 6 Power Input", "power_input"),
    ("Chiller 6 Chiller % Loaded", "chiller_percent_loaded"),
    ("Chiller 6 Liquid Refrigerant Evaporator Temperature", "liquid_refrigerant_evaporator_temperature"),
    ("Chiller 6 Setpoint Temperature", "setpoint_temperature"),
    ("Chiller 6 Run Status", "run_status"),
};
for (int i = 0; i < cols.Length; i++)
{
    var id = "aobv" + (i + 1).ToString("000");
    Up(id, "aobe003", cols[i].Name, "Variable", cols[i].Col,
       "Chiller 6 sensor " + cols[i].Col + " — column in chiller6_readings (2020-06, 15-min)",
       new() { ["column"] = cols[i].Col, ["table"] = "chiller6_readings", ["asset"] = "CHILLER-6" });
}


// ── 4) 故障模式语义节点（v3：从 aob.db 的 failure_modes 表读，公开数据）──
Up("aobfm000", "", "Failure Mode Library (Chiller FMEA)", "Custom", "FMEA-CHILLER",
   "Chiller failure modes from AssetOpsBench failure_mode.csv (16 Chiller rows). Query: semantic_list_nodes(kind='FailureMode') or keyword search.");
int fmN = 0;
try
{
    var dbPath = Path.Combine(dataRoot, "aob", "aob.db");
    using var con = new Microsoft.Data.Sqlite.SqliteConnection("Data Source=" + dbPath + ";Mode=ReadOnly");
    con.Open();
    using var cmd = con.CreateCommand();
    cmd.CommandText = "SELECT failure_mode, degradation_mechanism, influencing_factors FROM failure_modes WHERE equipment='Chiller' ORDER BY rowid";
    using var rd = cmd.ExecuteReader();
    while (rd.Read())
    {
        fmN++;
        var fm = rd.IsDBNull(0) ? "" : rd.GetString(0);
        var dm = rd.IsDBNull(1) ? "" : rd.GetString(1);
        var inf = rd.IsDBNull(2) ? "" : rd.GetString(2);
        Up("aobfm" + fmN.ToString("000"), "aobfm000", fm, "FailureMode", "FMEA-" + fmN.ToString("00"),
           "Chiller failure mode. Degradation mechanism: " + dm + (inf.Length > 0 ? "; Influencing factors: " + inf : ""),
           new() { ["equipment"] = "Chiller", ["degradation_mechanism"] = dm, ["influencing_factors"] = inf });
    }
}
catch (Exception ex) { Console.WriteLine("failure modes seed failed: " + ex.Message); }
Console.WriteLine("failure-mode nodes: " + fmN);

var all = svc.GetAllNodes();
Console.WriteLine("semantic_node total=" + all.Count);
foreach (var g in all.Where(n => n.Id.StartsWith("aob")).GroupBy(n => n.Kind))
    Console.WriteLine("  " + g.Key + ": " + g.Count());
return 0;
