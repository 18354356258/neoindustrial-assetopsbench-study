# NeoAOB · Does an ontology layer change industrial agent behavior?

**A paired, controlled study on IBM AssetOpsBench (40 public scenarios), run against the NeoIndustrial platform — full reproducibility package.**

> 中文见下方 [中文摘要](#中文摘要)。This study is **not** an IBM certification and **not** an official leaderboard result; the judge is a non-official stand-in with the official rubric prompt (see [NOTICE](NOTICE)).

---

## What this is

[AssetOpsBench](https://arxiv.org/abs/2506.03828) (IBM Research) evaluates industrial agents on flat tool interfaces.
We asked: **how much of the agent's measured behavior depends on the presence of a typed semantic/ontology layer?**

Design: same model (deepseek-v4.1-flash), same 40 questions (IoT 20 + FMSR 20 from the official `scenarios` set),
same judge (official 6-boolean rubric prompt, non-official model Qwen3.8-Max, one pass per item), same adapted
SQLite data environment, same 420 s/question budget. The **only** variable is whether the platform's semantic layer
is visible to the agent (semantic/ontology tools + a business-context block vs. hard-denied + absent).

**Two stages, one lesson:**

| stage | flat arm's data layer | Semantic | Flat | Δ |
|---|---|---|---|---|
| **v2** (2026-12-17) | SQLite **with** typed reference tables we pre-built | 9/40 (22.5%) | 9/40 (22.5%) | **0** (RD 0.000, CI ±7.5pp) |
| **v3** (2026-12-18) | SQLite **raw tables only** (truly flat) + ontology extended with failure modes | **7/40 (17.5%)** | **6/40 (15.0%)** | +2.5pp overall |
| v3 · IoT subset | — | **4/20** | **1/20** | **+15pp** (RD +0.150, CI [0.000, 0.300], p = 0.25) |
| v3 · FMSR subset | — | 3/20 | 5/20 | −10pp (ontology lacked failure↔sensor mapping) |
| **v4** (2026-12-18) | raw tables + ontology with failure-code/sensor mapping (52 nodes, 27 relations) | **7/40** (IoT 3/20, FMSR 4/20) | 6/40 | +2.5pp overall (ns) |

**Findings (honest reading)**

1. The value of an ontology layer is **conditional on how untyped the default data layer is**. In v2 the "flat" arm
   could SQL-query our pre-typed reference tables — equivalent binding — so the ontology added nothing. Once the flat
   arm was made truly flat (v3), an **IoT +15pp directional signal** appeared (4/20 vs 1/20), consistent with the
   mechanism (entity binding site→asset→sensor provided by the tree instead of re-derived by probing).
2. Adding mapping semantics alone (v4: failure-code nodes + `monitored_by_sensor` relations) did **not** flip FMSR:
   the shared ceiling is the rubric's expected answer shape (7 canonical modes vs our 16-row FMEA), data coverage
   (only Chiller 6 / June 2020 in the public sample), and file-reference deliverables neither arm produced.
3. Overall differences are **not significant** at n = 20/arm with a single judge pass — we report effect sizes and
   CIs, not victory. All raw answers, judge verdicts, traces and manifests are included so anyone can recompute
   everything (`verify.py` → VERIFY PASS).

## Repository layout

```
docs/        method protocols (v2/v3), results (v2/v3/v4), reproduction steps, paper outline
code/        bridge (black-box endpoint), adapter, runner, judge wrapper, SQLite importers (v2/v3), semantic seed (v2/v4)
data/        scenarios (sha256-listed), official judge prompt, sample_data, aob.db (v2), aob_v3.db (v3)
results/     8 runs: answers.jsonl (official {"trace","result"} format), judge verdicts (verbatim JSON),
             traces, manifests (dataset sha256, arm, commands)
charts/      six figure sets (v4 current; v2 in charts/v2_20261217)
verify.py    recomputes every headline number from the raw artifacts (→ VERIFY PASS)
make_charts.py, merge_retry.py, CHECKSUMS.sha256
```

## Reproduce

See [docs/02_复现步骤.md](docs/02_复现步骤.md) (Chinese, step-by-step; needs a Windows box with .NET 8 SDK, MySQL 8
for the semantic store, and an OpenAI-compatible judge endpoint). Short version:

```powershell
python code/aob_import_sqlite.py        # build aob.db (v2 env)
python code/aob_import_sqlite_v3.py     # build aob_v3.db (v3 truly-flat env)
python code/aob_register_datasource.py
# start the platform (isolated NEO_DATA_DIR) + MySQL(3307) + seed semantic tree (code/semantic_seed)
python code/aob_runner.py  --agent http --agent-url http://127.0.0.1:8088 --judge offline --types IoT,FMSR --max-per-type 20 --runs 1 --timeout 560 --mode semantic   # and --mode flat
python code/aob_judge.py    --run "results\<run>" --judge-model Qwen/Qwen3.8-Max --repeats 1
python verify.py            # → VERIFY PASS
```

## Attribution & limits

- Data/questions/rubric: IBM AssetOpsBench (Apache-2.0) — [dataset](https://huggingface.co/datasets/ibm-research/AssetOpsBench) · [paper](https://arxiv.org/abs/2506.03828) · [repo](https://github.com/IBM/AssetOpsBench). This study is **not** affiliated with or endorsed by IBM.
- Judge model is non-official; n = 20/arm; adapted environment covers Chiller 6 (June 2020) only; the NeoIndustrial
  platform core is closed-source (only glue code is here). Full list: [NOTICE](NOTICE) and [docs](docs/).

---

## 中文摘要

在 IBM AssetOpsBench 的 40 条公开场景（IoT 20 + FMSR 20）上做**配对受控实验**：同模型、同题集、同判官（官方 6 布尔
评分 prompt + 替身模型）、同数据环境，唯一变量是**平台语义/本体层对 Agent 是否可见**。

**两阶段结论**：① v2 的"裸工具"臂其实不裸（SQLite 里是我们预整理的类型化参考表，纯 SQL 就有等价实体绑定）→ 空结果
（9/40 = 9/40）；② v3 把参考表删掉、语义树补上故障模式后，**IoT 出现 +15pp 的方向性正信号**（4/20 vs 1/20，CI [0, 0.30]，
p=0.25 未显著）；③ v4 补"故障↔传感器"映射语义后 FMSR 未翻转（共同天花板：评分口径、数据覆盖、文件引用交付）。

**对基准设计的启示**：语义层的价值取决于默认数据层"有多扁"——建议 AssetOpsBench-Live 把数据层（扁平 vs 本体化）作为
显式评测轴、双口径报告。

**证据链**：8 个 run 的原始答案、判官逐条原文、轨迹、manifest（数据集 sha256/命令行/臂）全部入库；
`verify.py` 从原始产物重算全部主指标（→ VERIFY PASS）；`CHECKSUMS.sha256` 覆盖全部文件。
平台内核闭源，本仓库只含胶水代码与证据（见 [NOTICE](NOTICE)）。
