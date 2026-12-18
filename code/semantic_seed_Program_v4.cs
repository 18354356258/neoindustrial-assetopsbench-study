// NeoAOB P1-d/f：把 AssetOpsBench 域灌进平台语义层（semantic_node 树 + 节点关系）。
// v2: 站点/设备/测点 21 节点；v3: + FailureMode 16（FMEA）；v4: + FailureCode 13 + 故障↔传感器/故障↔故障码 关系，
// 并把 schedule/run_status 移出 Variable（kind=StatusFlag）→ Variable 恰为 10 个测量测点；修 chiller_loaded 列名。
// 运行：NEO_DATA_DIR=F:\WEB\NeoAOB\60_运行环境\data  NEO_SEMANTIC_DB=... dotnet run
// 幂等：固定 id（关系 id 固定），重复运行 = 更新。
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

// ── 1) 站点（Workshop）──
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

// ── 3) Chiller 6 的列：10 个测量测点（Variable）+ 2 个状态列（StatusFlag）──
var cols = new (string Name, string Col, string Kind)[]
{
    ("Chiller 6 Condenser Water Return To Tower Temperature", "condenser_water_return_to_tower_temperature", "Variable"),
    ("Chiller 6 Chiller Efficiency", "chiller_efficiency", "Variable"),
    ("Chiller 6 Tonnage", "tonnage", "Variable"),
    ("Chiller 6 Supply Temperature", "supply_temperature", "Variable"),
    ("Chiller 6 Return Temperature", "return_temperature", "Variable"),
    ("Chiller 6 Condenser Water Flow", "condenser_water_flow", "Variable"),
    ("Chiller 6 Schedule", "schedule", "StatusFlag"),
    ("Chiller 6 Power Input", "power_input", "Variable"),
    ("Chiller 6 Chiller % Loaded", "chiller_loaded", "Variable"),
    ("Chiller 6 Liquid Refrigerant Evaporator Temperature", "liquid_refrigerant_evaporator_temperature", "Variable"),
    ("Chiller 6 Setpoint Temperature", "setpoint_temperature", "Variable"),
    ("Chiller 6 Run Status", "run_status", "StatusFlag"),
};
var varIdByCol = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
for (int i = 0; i < cols.Length; i++)
{
    var id = "aobv" + (i + 1).ToString("000");
    varIdByCol[cols[i].Col] = id;
    var isVar = cols[i].Kind == "Variable";
    Up(id, "aobe003", cols[i].Name, cols[i].Kind, cols[i].Col,
       (isVar ? "Chiller 6 sensor " : "Chiller 6 status column ") + cols[i].Col + " — column in chiller6_readings (2020-06, 15-min)",
       new() { ["column"] = cols[i].Col, ["table"] = "chiller6_readings", ["asset"] = "CHILLER-6",
               ["is_sensor"] = isVar ? "true" : "false" });
}

// 连接 aob.db（v2 库，含 failure_sensor_mapping 等派生表）读取公开表
var dbPath = Path.Combine(dataRoot, "aob", "aob.db");

// ── 4) 故障模式（FailureMode 16，FMEA）──
Up("aobfm000", "", "Failure Mode Library (Chiller FMEA)", "Custom", "FMEA-CHILLER",
   "Chiller failure modes from AssetOpsBench failure_mode.csv (16 Chiller rows). Query: semantic_list_nodes(kind='FailureMode') or keyword search.");
var fmIds = new List<(string Id, string Name)>();
int fmN = 0;
try
{
    using var con = new Microsoft.Data.Sqlite.SqliteConnection("Data Source=" + dbPath + ";Mode=ReadOnly");
    con.Open();
    using (var cmd = con.CreateCommand())
    {
        cmd.CommandText = "SELECT failure_mode, degradation_mechanism, influencing_factors FROM failure_modes WHERE equipment='Chiller' ORDER BY rowid";
        using var rd = cmd.ExecuteReader();
        while (rd.Read())
        {
            fmN++;
            var fm = rd.IsDBNull(0) ? "" : rd.GetString(0);
            var dm = rd.IsDBNull(1) ? "" : rd.GetString(1);
            var inf = rd.IsDBNull(2) ? "" : rd.GetString(2);
            var id = "aobfm" + fmN.ToString("000");
            fmIds.Add((id, fm));
            Up(id, "aobfm000", fm, "FailureMode", "FMEA-" + fmN.ToString("00"),
               "Chiller failure mode. Degradation mechanism: " + dm + (inf.Length > 0 ? "; Influencing factors: " + inf : ""),
               new() { ["equipment"] = "Chiller", ["degradation_mechanism"] = dm, ["influencing_factors"] = inf });
        }
    }
}
catch (Exception ex) { Console.WriteLine("failure modes seed failed: " + ex.Message); }
Console.WriteLine("failure-mode nodes: " + fmN);

// ── 5) 故障码（FailureCode 13）+ 故障↔传感器 / 故障模式↔故障码 关系（v4）──
Up("aobfc000", "", "Failure Code Library (Alert Rules)", "Custom", "FC-LIB",
   "Primary failure codes from AssetOpsBench alert_rule_failure_code_mapping (13). Each FailureCode node is linked (node_relation) to the Chiller-6 sensor variables that its alert rules monitor. Query: semantic_list_nodes(kind='FailureCode') / find_related(node_id).");

var codeIds = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
int fcN = 0;
int relSensor = 0;
int relMode = 0;
try
{
    using var con = new Microsoft.Data.Sqlite.SqliteConnection("Data Source=" + dbPath + ";Mode=ReadOnly");
    con.Open();

    // 5.1 (primary_code -> description) + (primary_code,sensor) 对
    var codes = new List<(string Code, string Desc)>();
    var pairs = new List<(string Code, string Sensor)>();
    using (var cmd = con.CreateCommand())
    {
        cmd.CommandText = "SELECT primary_code, primary_code_description, sensor FROM failure_sensor_mapping ORDER BY primary_code, sensor";
        using var rd = cmd.ExecuteReader();
        while (rd.Read())
        {
            var c = rd.IsDBNull(0) ? "" : rd.GetString(0);
            var d = rd.IsDBNull(1) ? "" : rd.GetString(1);
            var s = rd.IsDBNull(2) ? "" : rd.GetString(2);
            if (c.Length == 0) continue;
            if (!codes.Any(x => string.Equals(x.Code, c, StringComparison.OrdinalIgnoreCase))) codes.Add((c, d));
            pairs.Add((c, s));
        }
    }
    foreach (var (code, desc) in codes)
    {
        fcN++;
        var id = "aobfc" + fcN.ToString("000");
        codeIds[code] = id;
        var sens = pairs.Where(p => string.Equals(p.Code, code, StringComparison.OrdinalIgnoreCase))
                        .Select(p => p.Sensor).Distinct(StringComparer.OrdinalIgnoreCase).ToList();
        Up(id, "aobfc000", desc, "FailureCode", code,
           "Primary failure code " + code + " — " + desc + ". Alert-rule monitored sensors: " + string.Join("; ", sens),
           new() { ["primary_code"] = code, ["description"] = desc, ["monitored_sensors"] = string.Join("; ", sens) });
    }

    // 5.2 故障码 ↔ Chiller6 测点（按 meter 名归一化匹配到我们已建模的传感器列）
    var meterToCol = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
    {
        ["condenser water return to tower temperature"] = "condenser_water_return_to_tower_temperature",
        ["chiller efficiency"] = "chiller_efficiency",
        ["chiller % loaded"] = "chiller_loaded",
        ["condenser water flow"] = "condenser_water_flow",
        ["liquid refrigerant evaporator temperature"] = "liquid_refrigerant_evaporator_temperature",
        ["power input"] = "power_input",
        ["return temperature"] = "return_temperature",
        ["tonnage"] = "tonnage",
        ["supply temperature"] = "supply_temperature",
    };
    int rIdx = 0;
    foreach (var (code, sensor) in pairs)
    {
        var key = System.Text.RegularExpressions.Regex.Replace(sensor.Trim().ToLowerInvariant(), @"\s+", " ");
        if (!meterToCol.TryGetValue(key, out var col)) continue;
        if (!varIdByCol.TryGetValue(col, out var vid)) continue;
        if (!codeIds.TryGetValue(code, out var cid)) continue;
        rIdx++;
        svc.SaveNodeRelation(new SemanticEquipmentRelation
        {
            Id = "aobfr" + rIdx.ToString("000"),
            SourceNodeId = cid, TargetNodeId = vid,
            RelationType = "monitored_by_sensor",
            Description = "Failure code " + code + " is monitored by Chiller 6 sensor " + col + " (alert rule mapping, meter '" + sensor + "')",
        });
        relSensor++;
    }

    // 5.3 FailureMode ↔ FailureCode（名称 token 匹配，候选关系；透明标注）
    var stop = new HashSet<string>(StringComparer.OrdinalIgnoreCase) { "of", "the", "and", "or", "to", "in", "on", "a", "an", "failure", "issues", "water", "side" };
    string[] Tok(string s) => System.Text.RegularExpressions.Regex.Split(s.ToLowerInvariant(), @"[^a-z0-9]+")
        .Where(t => t.Length >= 3 && !stop.Contains(t)).ToArray();
    int mIdx = 0;
    foreach (var (mid, mname) in fmIds)
    {
        var mt = Tok(mname);
        foreach (var (code, desc) in codes)
        {
            var ct = Tok(desc);
            var common = mt.Intersect(ct, StringComparer.OrdinalIgnoreCase).ToList();
            if (common.Count == 0) continue;
            if (!codeIds.TryGetValue(code, out var cid)) continue;
            mIdx++;
            svc.SaveNodeRelation(new SemanticEquipmentRelation
            {
                Id = "aobmr" + mIdx.ToString("000"),
                SourceNodeId = mid, TargetNodeId = cid,
                RelationType = "candidate_maps_to",
                Description = "Candidate link by name-token match (" + string.Join(",", common) + "): FMEA mode '" + mname + "' ~ failure code " + code + " (" + desc + ")",
            });
            relMode++;
        }
    }
}
catch (Exception ex) { Console.WriteLine("failure codes seed failed: " + ex.Message); }
Console.WriteLine("failure-code nodes: " + fcN + " | code-sensor relations: " + relSensor + " | mode-code candidate relations: " + relMode);

var all = svc.GetAllNodes();
Console.WriteLine("semantic_node total=" + all.Count);
foreach (var g in all.Where(n => n.Id.StartsWith("aob")).GroupBy(n => n.Kind))
    Console.WriteLine("  " + g.Key + ": " + g.Count());
Console.WriteLine("node_relation total=" + svc.GetAllNodeRelations().Count);
return 0;
