# RAG Annual Report

真实金融年报研究产品与可复现 RAG 技术实验，共享原生 Python Core。
当前仅实施 **M0 — Environment & Data**；没有实现问答、检索、Web 产品或 M1–M6。
正式设计入口为 [AGENTS.md](AGENTS.md)，进度与未决项见
[STATUS](docs/implementation/STATUS.md) 和 [M0 报告](docs/implementation/M0-REPORT.md)。

## 环境与复现

WSL2/Linux，Python 3.11，uv。默认无远程推理、不产生付费 API 调用。
首次安装会下载 CUDA 依赖与模型；原始报告、模型和解析内容留在本机。

```bash
uv sync --frozen --group models --group parsing
uv run --no-sync python scripts/probe_environment.py
uv run --no-sync python scripts/audit_licenses.py
uv run --no-sync ruff check .
uv run --no-sync pytest -q
```

仅执行数据/契约工具可以先 `uv sync --frozen`，不必安装模型与 Docling 分组。
模型分组锁定 PyTorch 2.9.1/cu128；这是明确选取的稳定验证构建，不声称为最新版本。
官方安装来源：[PyTorch 历史构建](https://pytorch.org/get-started/previous-versions/)。
不能只凭 `cuda.is_available()` 声称 Blackwell 支持，须执行实际算子和各模型前向。

```bash
uv run --no-sync python scripts/download_models.py E0 E1 E2 RR1 RR2 RR3
uv run --no-sync python scripts/monitor_run.py --label cuda -- \
  .venv/bin/python scripts/qualify_models.py cuda
uv run --no-sync python scripts/monitor_run.py --label E0 -- \
  .venv/bin/python scripts/qualify_models.py E0
# 其他模型分别以 E1/E2/RR1/RR2/RR3 运行；顺序加载，避免GPU争用。
uv run --no-sync python -m scripts.resource_coordination_real --windows
```

`configs/models-m0.json` 固定上游权重 revision；下载脚本记录文件哈希。
模型测试输入为合成句子，只证明被测试的前向/长度/批处理，不代表金融质量。
较长输入的显式截断会记录；没有测试官方最大窗口时不声称支持该最大长度。
`monitor_run.py` 保存真实退出码、输出及 GPU 显存曲线。

Windows Ollama 保留原安装与模型路径。下面的脚本**不会启动服务或修改配置**；
需现有服务由用户启动，或另获临时启动许可。`--windows` 用 Windows curl 访问其本机端口。

```bash
uv run --no-sync python scripts/qualify_ollama.py --windows --metadata-only
uv run --no-sync python scripts/monitor_run.py --label ollama -- \
  .venv/bin/python scripts/qualify_ollama.py --windows --model qwen3.5:9b
```

完整测试使用合成输入、8K/16K配置、结构化输出和工具参数生成；`keep_alive=0`
释放测试模型。WSL 文件锁只约束合作进程，不能锁住 Windows 或第三方 GPU 工作负载。

## 数据与审核

官方年报获取见 [语料记录](docs/implementation/corpus-notes.md)，
解析资格验证见 [解析记录](docs/implementation/parsing-notes.md)。文件按 SHA-256 保存，
更正/不同版本新增保留；没有核实的版本关系不猜测。数据页码内部为 0-based，
PDF 阅读器页数为 1-based，印刷页码另存。

[标注协议](docs/implementation/annotation-protocol.md) 描述35条 Dev 草案、真实候选页、
四类 Ground Truth、人工审核及150条独立 test 的分批冻结方式。
自动候选不是 gold；不得替用户填入审核人/完成状态。正式 test 不在 M0 批量制作。

```bash
uv run --no-sync python -m evaluation --help
uv run --no-sync python -m evaluation validate evaluation/dev-drafts.jsonl
```

数据与模型资格验证可能需要联网下载，但不调用托管模型推理。
许可证与公开发布约束见 [LICENSES](docs/implementation/LICENSES.md)。源码按用户决定采用 AGPL-3.0-or-later；详见 LICENSE。
该许可不覆盖第三方年报、模型和派生原文；公开可下载不自动授予再分发权。

## 长下载后的自动验证

`scripts/continue_m0_validation.py` 可等待指定的安装/下载进程，随后只用项目 `.venv`
运行依赖导入、环境与许可清单、CPU测试、Docling及六模型前向。它不启动Ollama、不改配置、
不填写人工审核、不发布或进入M1。等待上限默认7200秒，仅为作业等待上限，不是模型质量阈值。
每次运行在 `artifacts/m0/continuation-*/progress.json` 保存最近状态（不代表进程仍存活），结束后写
`evidence/m0/continuation-*.json`；未满足依赖/权重条件或任何命令失败均不能宣称自动验证通过。

旧接续进程已退出且未留下终态，具体原因未知；本轮按真实进程、下载标记和导入结果补齐未完成项。
重跑前同时检查进程与运行记录，不凭旧progress重复启动安装或GPU测试。

## M0 人工审核入口

先阅读 [本地审核工具说明](docs/implementation/review-tool.md)，使用
`artifacts/annotation/m0-review-ready-v3/` 的35题和26页候选材料。
工具提供原始PDF/页图、表单编辑、草稿、不确定及单项人工确认；导出沿用evaluation数据契约。
所有原文、截图和审核结果仅写入本机被忽略目录，不上传；当前机器候选不能计作gold。
准备方式见 [候选材料说明](docs/implementation/candidate-preparation.md)。

若大wheel下载中断，先确认旧安装已退出。`scripts/download_locked_wheel.py` 可按原始
`uv.lock` URL、字节长度和SHA-256分段恢复指定x86_64 wheel，保存已完成分段；不改版本、
不自动安装。详见 `evidence/m0/project-environment-sync.json` 的本轮实际恢复与安装命令。
校验通过的本地wheel通过命名精确版本/`--find-links`安装后，再执行原冻结同步。
这只是网络恢复路径；普通环境仍优先使用标准 `uv sync --frozen`。
