# CONTEXT — 项目状态、背景与技术储备

> RAG-ANNUAL-REPORT · Final Design / Codex Handoff v1.0 · 2026-12-07 (UTC+8)
> 基于 RAR-v0.16-20261206-01、Gemini 一次独立审查及用户确认的修订与 UD-01–04。尚未实施或实测。

## 1. Final Project State（v1.0）

| 维度 | 当前状态 |
|---|---|
| Goal / Motivation | CONFIRMED：全链路学习、真实金融研究价值、受控可复现实验及个人技术掌握 |
| Product Vision | CONFIRMED：对话驱动研究桌面 + 文档管理 + 实验室，非普通聊天套壳/投资终端 |
| Corpus | CONFIRMED 计划：五家A股整车公司2023–2025，15份完整年报，保留更正与历史版本；尚未全部获取核验 |
| Evaluation Assets | CONFIRMED 计划：35左右Dev、150 Test分批冻结、25左右解析页、独立产品场景、40–50原子Judge校准点；尚未正式标注或实测 |
| Architecture | CONFIRMED：模块化单体、三条流水线、统一 RAG Core、Snapshot/Profile、结构化状态及证据事实计算 |
| Reliability | CONFIRMED：候选事实→字段验证→版本/口径仲裁→可用槽位→受控计算→结构化回答/引用→局部校验；不保证未知错误被完全消除 |
| Product UI | CONFIRMED 核心行为及三个独立模块，复杂 PDF 渲染分级；具体正式视觉稿 OPEN |
| Stack | CONFIRMED 选型方向：WSL/Python3.11/uv、FastAPI/Pydantic、Vue/TS/ECharts/PDF.js、SQLite/文件、FAISS CPU/BM25S/Jieba、PyTorch/Ollama；版本、模型最终胜出及实机配置 OPEN |
| Experiment Design | CONFIRMED：P/C/E/R/Metadata/Q/RR/G，G4a/b、F0–F7适用组、D1、原生/框架、本地/API对照；不做全组合；未产生真实结果 |
| Independent Review | COMPLETE：Gemini 一次审查 v0.16；GPT 完成10项 Finding 协调；用户确认全部修订及UD-01–04；无需第二轮 |
| Handoff | v1.0 本七份文档，正式实施入口 AGENTS.md |
| Implementation | NOT STARTED，M0–M6 = 0/7；没有已完成代码、模型测试、应用、评测成绩或部署。 |

## 2. 选型背景与环境

用户此前收集并评估了十个 AI 工程实践候选项目。已明确确认优先实施项目六（上市公司年报 RAG），无需重做候选项目排序。选型理由：真实公开金融文档便于界定，解析、检索与生成可以独立测量；与用户既有金融全栈、OCR/VLM、多模态研究和 Agent 经验互补；具备可复现和求职讲解价值；可为后续金融投研类项目提供独立文档信息能力。其余项目及实施顺序尚未正式确认。

原始 Notion 资料（追溯用，本文已包含必要信息）：

- AI 项目候选库及综合分析：https://app.notion.com/p/42b391b64f098177b130f2d5c185fbc0
- 项目六原始介绍：https://app.notion.com/p/42b391b64f0981afaebeed2a68689739

原始项目介绍以 5 家公司 × 3 年真实年报为例，提出 PyMuPDF/pdfplumber/OCR、固定/语义/层级分块、BGE/API Embedding、FAISS、BM25、RRF、Cross-Encoder、引用拒答、RAGAS、原生与 LangChain 比较。原文中的约 85 MB、10,353 个向量、查询耗时、代码行数等为原资料描述，**不是本项目约束、承诺或实测成绩**。本项目允许依据实际问题调整技术路线。

- 人工智能、数据分析、软件工程复合背景；有金融机构 Vue/TypeScript/ECharts 全栈、OCR/VLM 企业自动化、多模态深度学习研究、Agent 开发经验。
- 主要环境：Windows 11 + WSL 2 Ubuntu，RTX 5080 Laptop GPU（16 GB 显存），32 GB RAM。不是独占 GPU 集群；Windows 与 WSL 的 GPU 使用可能相互竞争。
- 用 Codex 执行工程开发与测试；用 Git/GitHub 管理版本。已有 Python/uv、本地 Ollama/Qwen 及 PostgreSQL/pgvector 使用经验，但本项目依赖独立资格验证。
- 不预设已有商业 API 额度，不允许未经确认产生大量付费调用；不要求购买新硬件或云资源。
- 本地单用户、桌面浏览器优先。当前不要求多用户权限、远程 SaaS 部署或企业规模并发。

用户有金融机构全栈、OCR/VLM 自动化、多模态研究和 Agent 实践；该项目用来补足真实金融文档 RAG 的系统化实践，既能独立展示，又可能在后续金融研究/ChatBI/多Agent项目中复用。此前十项目评分只是定性评估，不重新选型或把其他项目当依赖。保持 WSL 单机、16GB GPU/32GB RAM 约束；用户已有 Windows Ollama，不应自动迁移或破坏原环境。Codex 实施与实验后由用户及 GPT 复盘；仅经实际验证的成果才进入个人经历。

## 3. 尚未解决的事项（不是新增需求）

原审查 OQ-01–15 已逐项转化为最终契约或明确实施验证。下表记录残余风险和处理责任；所有数值/工时/资源估算不是实际验证结果。

| 原 OQ | 最终设计状态 | 剩余实施事项 / 处理方式 |
|---|---|---|
| OQ-01 历史版本 | 默认仲裁已定（DEC-22） | 核对真实披露、替代/重述链、实际口径和 as-of 示例；不明则冲突/降级 |
| OQ-02 Fact 核验 | 已定字段及验证契约（DEC-21） | 构建最小受控指标词典、IR 映射、字段规则及专项测试；不声称校验消除所有幻觉 |
| OQ-03 证据覆盖 | 已定有限槽位状态（DEC-24） | 实现文本/多证据需求满足规则、实际验证及有界补查；不读取 gold |
| OQ-04 锚点与评测 | 已定三层 Recall（DEC-23） | 选择实际规范化坐标系、页面/区域/语义匹配规则，冻结容差及人工复核协议 |
| OQ-05 状态/版本 | 已定有限动作、历史焦点、固定快照 | 实现可恢复状态、跨进程事务/并发/取消/重试、来源复用及冲突测试 |
| OQ-06 实验耦合 | 已定 P/C 兼容、C2冻结、F2组合 | 开发集选择实际参数、适用组及预算，明确不可运行的组合 |
| OQ-07 标注 | UD-01 保留150分批 | M0实测标注效率，LLM辅助+用户逐条核验；若人力不足明确阻碍，规模变更需用户批准 |
| OQ-08 评分阈值 | GTSR、三层Recall、Judge边界、初始目标已定，UD-04 | 按Dev冻结评分分母、容差、校准、各状态成功条件、实际性能及质量目标；正式test前用户确认 |
| OQ-09 在线验证 | G4a/G4b、有界局部修复已定 | 在Dev比较质量/延迟，确定语义验证默认策略、预算与修复次数；重要结论无法核验则降级 |
| OQ-10 API | UD-02 允许有限研究用途 | 具体供应商/模型版本、地区、账户、费用、允许发送的数据与预算需用户明确授权；未授权默认本地，不发请求或虚构对照 |
| OQ-11 本地运行时 | F-006 DEFER | M0 实测Blackwell、Windows/WSL拓扑、实际上下文/VRAM/延迟；无固定未测水位，兼容性问题用已登记候选 |
| OQ-12 许可 | 仍OPEN | M0核查软件/模型/原始和派生数据许可，公开前解决；私有开发不等于可再分发；最终仓库许可证由用户决定 |
| OQ-13 UI | UD-03 已确认三个入口与完整映射、渲染降级 | M4 实现视觉细节、响应/长表格、真实PDF坐标/交互验证；专业用户可用性尚未访谈，条件允许可试用 |
| OQ-14 持久化 | 已定不可变产物、原子发布、双状态 | 实际schema、文件/数据库一致性、跨进程资源协调、恢复/保留策略与最小安全细化；IV-07 |
| OQ-15 工作量 | 保留核心范围、分阶段交付、储备隔离 | 实测任务成本；只简化不损害意图的渲染/实现细节；若出现重大产品取舍回用户，不自行删核心实验/功能 |

设计层面没有仍需另一次 Reviewer 放行的事项；实际可行性、事实验证质量、性能和用户体验仍需实施证据。技术资格验证无法完成时可以先提供部分成果，说明影响、替代方案和是否影响后续阶段。没有独立评测分数可预填 README 或简历。

## 4. Advanced Alternatives（技术储备）

| 方向 | 高级替代/扩展 | 触发条件或研究价值 |
|---|---|---|
| Parsing | MinerU、PaddleOCR、区域级 VLM、解析器质量路由 | 困难中文表格/扫描页真实失败；P2 资格验证失败或 OCR 专项需求时可评估已登记候选，不盲目全量多模型 |
| Chunking | LLM Contextual Retrieval、Late Chunking | 元数据补充不足、跨段上下文损失；需验证生成上下文保真与长序列成本 |
| Embedding | 金融领域微调、Hard Negative Mining、MRL/可变维度 | 已定位领域混淆、资源或规模瓶颈；训练与正式评测隔离 |
| Indexing | HNSW、IVF、PQ/量化索引、pgvector | 大规模/性能瓶颈；区分 ANN 召回与业务证据召回 |
| Sparse/Multi-vector | BGE-M3 Sparse、SPLADE、ColBERT/Late Interaction、Weighted RRF/归一化融合 | BM25/Dense 特定失效；明确多向量存储和排序成本 |
| Query / Retrieval | HyDE、Multi-hop、Adaptive/Agentic RAG、GraphRAG | 复杂依赖型证据或稳定召回缺口；HyDE 假设文本不是证据 |
| Reranking | MMR、LLM Listwise（RankGPT 类）、Layerwise/Cascade、蒸馏、领域微调 | 重复证据、精排质量/延迟瓶颈；不可用多样性替代业务覆盖 |
| Generation | Self-RAG、CRAG、Chain-of-Verification、NLI 进阶研究、Program-of-Thoughts、Constrained Decoding | 有界纠正与结构化输出基础不足时专项研究；G4b 的 NLI/LLM 语义验证候选已纳入核心对照；不默认实现完整论文或训练专用模型 |
| Evaluation | TEDS/GriTS、Synthetic Test Generation、Metamorphic Testing、Adversarial Evaluation、Judge Calibration、Selective Prediction、自动回归/反事实评估 | 扩展专项诊断；基础人工校准、错误归因和风险/覆盖原则仍保留，不因列为储备而取消基础要求 |
| Engineering | PostgreSQL/pgvector、Elasticsearch/OpenSearch、Parquet、对象存储、Docker、MLflow/W&B/LangSmith、vLLM/SGLang、LangGraph | 本地文件/SQLite/精确搜索已不足或有明确独立研究价值 |
| Product | 双 PDF 完整并排阅读、研究笔记/收藏、上传与任务页面、扩展多行业 | 首版验证后，用户确认新增范围 |

高级技术按需进入新实验，必须先说明解决的问题、预期收益、成本和验收方式。不得因技术名出现在本文就自动纳入开发。已有核心行为（如基础有限纠正、人工 Judge 校准、来源核验）与高级研究算法（如完整复现 Self-RAG、自动化校准平台）应明确区分。

补充：动态子语料 BM25 IDF/avgdl 仅高级研究，不属于首版；E3/RR4 为资源允许的可选对照。Docling 为 P2 首选候选，MinerU/PaddleOCR 可在资格验证发现真实瓶颈后评估，不默认所有解析器全量运行。NLI 若用于 G4b 属该对照的候选实现，不能将整个 Self-RAG/CRAG/CoVe 论文复现当必做任务。首版避免微服务、Kubernetes、分布式调度、通用知识平台、实时行情、自动研报、盈利/股价预测和交易；不得默认为扩展投入新硬件或付费。

## 5. 前期资料与研究参考

- 项目原始与组合选型资料：本文件第 2 节的两份 Notion 页面（可能需要用户账户权限，当前交付已转述必要内容）。
- 产品参考：AlphaSense Generative Search / Generative Grid（https://help.alpha-sense.com/）、NotebookLM（https://support.google.com/gemininotebook/）。
- 文档与检索：Docling（https://github.com/docling-project/docling）、MinerU（https://github.com/opendatalab/MinerU）、PaddleOCR（https://github.com/PaddlePaddle/PaddleOCR）、FAISS（https://github.com/facebookresearch/faiss）、PDF.js（https://mozilla.github.io/pdf.js/）。
- 模型卡：E0–E2、RR1–RR3 的 Hugging Face 模型 ID 见 SPEC 第 4.3、4.5 节；Ollama 模型与 API 参照 https://ollama.com/library 和 https://docs.ollama.com/ 。
- 研究参考关键词：FinQA（金融数值推理）、ALCE（引用生成评估）、RAGAS、RRF、ColBERT、HyDE、Late Chunking、Self-RAG、Corrective RAG、LLM-as-a-Judge。其思想已在正文说明，引用这些技术不意味着强制复现论文。

上述参考保留原讨论背景；不强制访问 Notion，也不把来源中的旧参数、代码行数、性能当实测或要求。实现时按实际可用版本核验文档/模型卡；本次定稿没有新实机运行。真实业务例子需重新核对原始PDF，历史教学案例不得直接污染 held-out。

## 6. 审查历史及归档完整性

归档只为追溯独立设计审查，不属于现行规范（包含过期的“待审查”状态及 Reviewer 被拒绝的建议）。无需依赖原聊天或访问 Notion 即可执行当前七份文件。若档案和现行规范冲突，按 AGENTS 的优先级，以用户确认的 v1.0 决定为准。

- `review-history/Review-Package-v0.16.md`：冻结的原始审查输入 `RAR-v0.16-20261206-01`。
- `review-history/Gemini-Review-Report-v0.16.md`：用户提交的外部一次审查全文，10 Findings、7 IV、4 UD；GPT 独立协调及用户最终选择见 DECISIONS。
- 用户最终批准：UD-01=B、UD-02=A（预算另行确认）、UD-03=C、UD-04=A，并确认本轮全部审查修改、要求进入正式 Handoff。

原文件 SHA-256：

| 档案 | SHA-256 |
|---|---|
| Review Package v0.16 | `7d10d2e793bfb2dc66f5a290ab56a34ae20ee21afe36d885854bd4177d31da9d` |
| Gemini Review Report v0.16 | `958eb01ad08bdb7ce5e2b9564988c9e1b566ae2466106abdd51e45796c2170e3` |


## 7. Codex 记录的建议组织（实现默认值，不是新的产品功能）

建议实施时创建独立 `docs/implementation/`，逐阶段保存状态与报告；`configs/` 管理已冻结实验配置，`artifacts/` 或本地数据目录管理版本化实际产物，`tests/` 管理单元/契约/集成/端到端测试。可根据仓库结构调整。保留原始设计文件，若发生批准的设计变更，追加决定及版本记录，不直接抹去历史。归档、源码和本地数据路径不能被误认为都可公开发布。未确认许可的文档和模型不入公开仓库。
