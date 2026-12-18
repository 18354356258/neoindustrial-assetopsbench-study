# dryrun_semantic_20261217_161938

- agent: `http`  臂: `semantic`  judge: `offline`
- 场景: 20 条 × 1 轮 = 20 次调用
- Pass^1 = 0.45
- 数据集 sha256: `1e015de054b6e4f4`

复现命令：

```
C:\Users\CXJM164\AppData\Local\Programs\Python\Python313\python.exe 40_运行器\aob_runner.py --agent http --agent-url http://127.0.0.1:8088 --judge offline --types FMSR --max-per-type 20 --runs 1 --timeout 560 --mode semantic
```

> ⚠ DRY-RUN：agent=mock/judge=offline，仅供管线验证，禁止对外引用
