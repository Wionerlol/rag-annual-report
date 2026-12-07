# M0 — Environment & Data 阶段记录

2026-12-07；正式设计 v1.0；本轮仅 M0。
**验收结论：IN_PROGRESS，尚未通过。PR #1 保持 Draft，不合并，不进入 M1。**
35条Dev与26页解析专项的人审完成数为0；运行成功、候选填充和截图不等于质量正确。

## Implemented Features

- 独立Python3.11/uv环境及锁文件、六模型固定revision下载、真实CUDA/模型/解析器资格验证入口。
- 16份官方PDF版本覆盖5家公司2023–2025年15个组合；不可变哈希、披露版本及包装关联登记。
- 35条Dev候选、26页/21组解析专项和150条正式test抽样隔离协议；本阶段未制作150条test。
- 本地审核工具：逐题/逐组查看原始PDF页、编辑四类真值、保存草稿/不确定/人工确认，
  追加历史、内容哈希绑定、导出既有evaluation契约；无远程模型调用。
- 公开内容审计、原始运行记录私有备份与公开副本最小化；模型/依赖许可清单。

未实施检索、在线金融事实服务、正式Web产品或M1–M6。金融研究与RAG实验两条主线保持不变。

## Architecture & Code Changes

`scripts/` 是离线资格验证，不是生产Core。`evaluation/` 独立保存四类Ground Truth、
源锚点、审核和隔离规则。`evaluation/review_server.py` 是仅绑定127.0.0.1的本地标注辅助工具，
不是Vue产品；采用会话令牌、同源校验、哈希核对的文档ID读取、追加审核日志与失效检查。

`configs/models-m0.json` 固定模型revision；`uv.lock` 固定依赖。
`data/`、`models/`、`artifacts/` 均忽略。含原文的候选、截图和解析输出仅留本机；
`evidence/m0/` 保存可公开的计数、版本、哈希、耗时、退出码和失败。

功能分支 `codex/m0-environment-data`，目标 `main`（设计基线a68f7f3）。
远端为用户指定的公开仓库；现有 [Draft PR #1](https://github.com/Wionerlol/rag-annual-report/pull/1)。

## Technical Decisions

1. 保留Windows Ollama，由用户启动服务；Windows curl访问其localhost，不改变安装、模型或绑定。
   本轮服务API报告0.40.21；较早客户端检查为0.40.19，分别保留，不推断升级原因。
2. 项目目标为Python3.11/PyTorch2.9.1+cu128；旧系统Python3.12/torch2.12+cu130只作初步证据，
   不替代项目锁定环境验收。按实际WSL约15GiB RAM、GPU16303MiB验证，不按整机32GB假定。
3. 比亚迪2025 A股268页文件为默认主来源；269页港股监管包装文件保留、不默认重复索引。
   268/268页文本按偏移1相等，不证明视觉/字节等价或财务重述。见DECISIONS的M0-SOURCE-01。
4. P2先CPU/native-text及准确表格模型；下载与解析计时分开。OCR、完整跨页重建与人工质量另记。
5. 同公司年度的包装近重复属于同一依赖家族；独立解析组不用于解析器选型/调参。
6. 用户本轮明确选择源码AGPL-3.0-or-later；依赖、模型、原始语料及派生内容权利分别核验。
   未授权付费API，不fallback远程服务，不自行替换模型/精度。

## Tests & Acceptance Evidence

以下路径以 `evidence/m0/` 为基准；PASS仅指该行定义的检查，不等于M0或金融质量通过。

| 项目 | 状态与真实范围 | 证据 |
|---|---|---|
| 旧长作业 | 已检查：旧continue/install/download进程均不在；旧progress停留waiting且无终态，退出原因未知。6模型下载已完成，未重复下载；只接续缺失环境安装 | `resume-observation.json`、`download-E0/E1/E2/RR1/RR2/RR3-*.json` |
| IV-01 系统初步 | PASS，系统Python3.12.3/torch2.12.0+cu130矩阵乘法及E0 CPU/GPU；不是项目验收 | `model-cuda-cuda-20261207T033102Z.json`、`model-E0-*.json` |
| IV-01 项目锁定环境 | PASS，Python3.11.17、torch2.9.1+cu128、transformers4.57.6导入；冻结同步退出0。模型前向另记 | `project-environment-sync.json`、`uv-sync-final.log` |
| IV-01 六模型/算子 | PASS，项目环境CUDA矩阵CPU参考通过；六模型各单条/批量4/显式长度截断三例，18例输出有限。E0/RR1测试上限512，其余1024；不声称官方最大窗口已资格验证 | `models-project-summary-20261207T091127785627Z.json`、`model-*-cuda-20261207T091*.json`及对应GPU曲线 |
| IV-02 Ollama | PASS，真实Windows API、qwen3.5:9b/Q4_K_M；8K/16K配置、JSON、工具参数与验证后结果回传、显式卸载 | `ollama-20261207T083038Z.json`、`ollama-windows-real-20261207T083038Z.json/.log` |
| IV-02 上下文范围 | 实际prompt_eval_count为2559/5079，驻留配置8192/16384；不声称满窗口召回或金融正确率。测试后/api/ps为空 | 同上 |
| IV-02 资源协调 | PASS，被测合作进程真实Ollama→卸载→Torch，互斥区不重叠；Torch排队7.63秒；真实驻留占用负例在进入CUDA前拒绝，退出3符合预期，最终模型卸载。不是任意外部程序排他保证 | `resource-coordination-real-20261207T091158839489Z.json`（18个整卡显存样本） |
| IV-03 获取/身份 | 16版本/15组合、110975037字节；下载哈希/PDF检查及幂等复跑通过。人工完整性与适用口径仍需核验 | `acquisition-summary-v2.json`、`corpus-manifest-v2.jsonl`、`report-inspection-reproduced-v2.json` |
| IV-03 主来源 | 15个默认来源均对应保留的官方目录公告ID与URL；包装关联保留且不默认重复索引。未建索引 | `corpus-selection-v1.json`、`primary-catalog-validation.json`、`byd2025-wrapper-comparison.json` |
| IV-04 难点/解析 | 执行完成、质量未通过：4284页盘点；6真实开发页P0/P1/P2共18执行，P2 CPU69.207秒/7表格；发现续页首行误作表头、年龄/职务及日期/持股列拼接 | `parsers-project-real.json`、`parsers-agent-observations.json`；本机 `artifacts/m0/runtime/parsers-project/comparison.html` |
| 审核工具 | PASS，13项聚焦测试及双进程/乱序响应回归；Node/Chromium合成编辑、精确小数、草稿/单项确认/不确定通过；真实56记录只读、PDF页图加载，无代填审核 | `review-tool-validation.json`、`review-service-upgrade.json`、`review-service-browser-final.json`；本机 `artifacts/m0/review-browser-check/` |
| Dev准备/人工审核 | 35条待审核；19题含51数值候选，5现金流题10条件计算；13语义题部分证据、3行为题。gold=0 | `candidate-preparation-v3.json`；本机 `artifacts/annotation/m0-review-ready-v3/` |
| Parsing人工审核 | 26页/21组待审核；预填P0文本必须人工纠错，不作为独立gold评分P0 | 同上 `parsing-groups.jsonl` |
| 正式test协议 | 已建立150条分布、按组隔离、M1–M2分批核验与M2末冻结协议；本轮无正式test调优或成绩 | `docs/implementation/annotation-protocol.md` |
| IV-05 许可/发布 | 源码AGPL-3.0-or-later已落实，lock检查通过；133实际分发包/通知文件及六模型卡、Docling9资产文件已登记。MPL/LGPL/GCC例外/NVIDIA二进制条款单列，语料/权重/二进制不随源码发布 | `docs/implementation/LICENSES.md`、`model-license-inventory-project-notices.json`、`model-license-inventory-docling-assets-complete.json`、`project-license-provenance.json` |
| 公开内容审计 | 当前待发布树规则扫描0命中；模型/原文/截图/真实数值种子及审核结果留本机。旧历史17份元数据记录仍在，不声称历史清除 | `publication-audit-final.json`、`publication-history-audit.json`、两个minimization manifest |
| IV-06/07 | NOT_STARTED：完整FAISS/BM25/SQLite/恢复验收在M1 | 既有ACCEPTANCE范围不变 |

项目锁定环境执行 `.venv/bin/ruff check .`、`.venv/bin/ruff format --check .` 与
`.venv/bin/python -m pytest -q`：72 passed、3 subtests passed、0 skipped，全部退出0。
证据为 `project-code-validation-v3.json` 与 `project-{ruff,format,pytest}-validation-v3.log`。
这些是CPU契约/单元/集成检查；不等同GPU或真实外部服务检查。旧30项与轻量环境60项结果仍保留，
但不替代本轮完整锁定环境的验证。后续若有代码修复须另存新验证记录。

## Experiment Results

没有RAG质量分数、模型排名、Judge评价或正式test成绩。

- 项目Python3.11/torch2.9.1+cu128算子及六模型全部通过；sm_120编译支持存在且实际算子可执行，
  CPU参考最大绝对误差0.00018310546875。18条合成模型前向不是检索/重排质量评价。
- Ollama本轮合成检查4项通过，总监测83.48秒，真实退出0；显存曲线在对应monitor JSON。
  8K/16K驻留模型显存约5.46/5.73GiB，数值来自/api/ps，整卡曲线另计。
- 三版标注材料均保留。v3提供明确期间/原单位/原PDF锚点与截图；计算为Decimal条件计算，
  未通过口径核验前不进入生产确定性计算，不替代人工。
- 长城比较期存在原报告与后续调整列差异，明确待仲裁，不静默认定最新数字。
  dev030广汽风险证据候选仍有缺口；候选检索未命中不等于报告未披露。
- 解析候选标准文本来自P0，属于待纠错输入；人审之前不得据此宣称P0准确率。
- 核心库9个扫描启发式候选主要为封面、章节照片/分隔页，未确立真实OCR财务页；
  另登记官方中央财经大学教育基金会2024财务报告第7页扫描表，原生文本为0且图像横置，
  仅作外部解析专项，不加入15份语料或35/26标注集。见 `ocr-gap-observation.json`。
  三个native模式实际均返回0字符，P2仍检测出1表格，构成明确负例；见
  `external-native-negative.json`。OCR模式仍未实测，不能因存在候选就声称OCR资格通过。

## Representative Failure Cases

- 旧自动接续作业留下waiting状态但进程已不在；不能把progress文件当作存活证明。
  本轮检查真实PID/导入/文件，并只补未完成工作，保留未知退出原因。
- 早期Ollama服务未启动导致连接失败；用户启动后本轮成功，历史失败仍保留。
- 港股包装公告不在对应A股公告目录精确匹配中；查明包装关系后保留两份身份，不覆盖历史源。
- 依赖下载、缓存锁等待与HF传输中断属于环境问题，不能混写为模型不兼容。
  本轮单流安装退出143，终止原因未知（`uv-sync-resume-terminated.json`）；确认原进程退出后，
  以同一官方URL的非重叠8MiB分段恢复缺失wheel，整体SHA与锁文件一致后才安装，
  冻结同步退出0。没有换版本/精度，失败与成功分别保留。
- 内部代码自查发现审核目录多进程写入缺少互斥、异步切页可能显示过期原图；
  已加生命周期文件锁与记录/页图请求序号，真实双进程与合成浏览器逆序响应回归通过。
  实际审核服务已备份后升级，原地址/口令与已保存文件内容保持不变；没有代填真人确认。
- 初版语义候选将境外股东人数当作海外经营信息；v3移除并按管理层披露重新选取，
  展示了“关键词命中/字符串存在”不足以证明答案相关或财务正确。
- 发布自查发现新准备脚本内嵌真实财务数值表；提交前已移入私有种子文件，
  公共测试改用合成值。种子哈希与本地复现计数保留，不将抽取数据夹带为源码公开。
- 公开历史中17个文件含本机路径/主机名/过宽系统包清单。当前副本已最小化，
  完整原始字节保留私有备份，manifest记录双哈希。既有Git历史仍保留，未重写/force-push。
  本轮另外9份运行公开副本已最小化，双哈希见 `publication-minimization-applied-v2.json`；
  当前公开文件哈希汇总见 `runtime-acceptance-public-summary.json`，原始运行SHA仍保留。
  当时规则未检出凭据/PDF/权重/报告正文负载；这不是未知秘密绝对不存在的证明。

## Known Limitations / 人工操作与未决项

1. 使用 [审核工具说明](review-tool.md) 的v3入口，逐题核对原PDF、期间/单位/合并口径、重述、
   必要答案、AND/OR证据及计算。完整检查后由用户填写姓名、备注与勾选确认；有疑问选“不确定”。
   审核导出文件可直接用 `python -m evaluation validate` 检验；不得由代理代填真人审核。
2. 解析专项逐页/跨页组核对文本、表头、数值行列、单位、页码与结构。
   先打开本机 `artifacts/m0/runtime/parsers-project/comparison.html` 对照6开发页；
   P2目前只通过可执行性检查，已发现结构错误，未经人工质量核验不能用于可信金融结构。
   原解析器候选保留，不擅自切换MinerU/PaddleOCR，也不提前做M2实验。
3. 许可未知项必须记录；未取得年报/派生内容再分发授权前仅在本机保留，不上传截图或原文。
4. 全部WSL Ollama拓扑未测，本轮不迁移；共享锁不控制任意外部程序，外部占用检测仍有竞争窗口。
5. 语义候选并非完整归纳；更正链与最早跨平台披露尚未穷尽核实，不把机器初检变成人工认证。
6. 公开历史中的非凭据本机元数据仍存在；当前脱敏不撤销旧公开，未获历史重写授权。

## Learning Walkthrough

1. **数据身份**：`acquire_reports.py`临时下载→PDF/长度检查→SHA-256不可覆盖保存→追加登记。
   `select_corpus.py`选择默认15来源但保留包装身份。公司+年份不是文档版本唯一键。
2. **解析与事实**：`inventory_pages.py`启发式选困难页，`qualify_parsers.py`固定开发样本输出
   P0/P1/P2及原页对照。表格检测不能证明年度列、单位、合并口径正确；跨页续表须核对组内全部页。
3. **模型资格**：`qualify_models.py`验证资产哈希、真实前向/批量/截断与有限输出，记录版本、
   dtype、耗时、显存。BGE用CLS，Qwen embedding用最后有效token，再作 `v/||v||₂`；
   Qwen reranker比较yes/no logits。算子兼容与金融检索质量分开，后者留到授权阶段。
4. **资源协调**：`qualify_ollama.py`通过Windows本机API验证配置，`resource_coordination_real.py`
   用独立子进程flock串行GPU工作并在Torch入口检查Ollama驻留，卸载后再进入；
   外部占用负例应拒绝执行而非偷偷降精度。此探针不是M1生产调度器。
5. **真值与审核**：`prepare_candidates.py`只准备建议；`contracts.py`表示Answer/Evidence/
   Reasoning/Behavior，证据外层OR、每条路径内AND。`review_server.py`在明确人工操作后
   将规范化内容哈希与审核版本绑定，内容变更使旧审核失效；追加日志保留历史。
   Decimal条件同比为 `(本期-基期)/基期*100`，必须先人工确认可比性与零/负基期处理。
6. **证据与许可**：公开运行摘要与私有原始日志分离，脱敏manifest保存前后哈希；
   下载完成、执行成功、质量正确、人工核验、再分发许可是五种不同结论。
   按README锁定环境复现，按review-tool逐项审核，不使用正式test调参，不调用付费API。
