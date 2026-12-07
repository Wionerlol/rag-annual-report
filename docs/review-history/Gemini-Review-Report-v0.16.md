# Independent Design Review — RAG Annual Report

* Project: RAG-ANNUAL-REPORT
* Design Version: v0.16
* Review Snapshot: RAR-v0.16-20261206-01
* Reviewer: Gemini
* Scope: One-time design review



---

## 1. Overall assessment

### 对原始意图的符合程度

整体方案**高度忠实于项目原始意图**。设计没有滑向“复刻培训 Demo”或“堆砌 LangChain/Agent 黑盒组件”，而是紧紧围绕“系统学习 RAG 全链路”、“降低金融研究核验成本”与“控制变量实验证明技术取舍”三条核心主线展开。双主线（Research Workspace + Experiment Lab）共用底层核心（Modular Monolith）的架构设计，成功避免了在单人开发条件下维护两套系统的割裂感。

### 主要合理设计及应保留的原则

* **金融事实与生成解耦（DEC-08, DEC-14）：** 强制区分直接披露（`reported_fact`）、确定性计算（`calculated_fact`）、管理层陈述与分析推断；禁止 LLM 自由执行代码或杜撰页码，所有前端表格、图表与文本共享结构化事实源。这是金融 RAG 区别于通用聊天的核心壁垒。


* **动态研究范围模型（DEC-09）：** 将 `Available Universe`（硬边界）、`Research Focus`（会话级焦点）与 `Query Scope`（单轮解析结果）分离，既保留了自然语言多轮研究的流畅性，又防止了历史条件无脑累加导致的检索污染。


* **不可变产物与配置隔离（DEC-13）：** 将 `Knowledge Snapshot` 与 `Runtime Profile` 解耦，使得切换 Reranker、Prompt 或生成模型无需重建索引；同时严格隔离离线评测集（Gold）与在线问答路径。


* **务实的硬件与基线策略（DEC-06, DEC-16）：** 在单机 16GB VRAM 约束下，将向量检索（FAISS CPU Flat）与 BM25 放在 CPU 执行，把宝贵的显存留给生成模型与精排模型，且不盲目追求微调或分布式框架，工程取舍极为清醒。



### 最重要的风险及为何重要

1. **金融事实抽取与可比性校验的“信任断层”（P0）：** 方案规定由确定性程序执行计算并校验可比性，但用于计算的结构化 `FinancialFact`（包含指标口径、合并/母公司范围、币种、单位、重述状态）本身仍需从异构 IR/Chunk 中提取。若缺乏严格的抽取校验机制，本质上只是把“生成幻觉”前置为“抽取幻觉”，后续再精确的 `Decimal` 计算也只是“Garbage In, Precision Out”。


2. **个人资源下的评测数据构造与标注瓶颈（P1）：** 150 条 Held-out Test + 30–40 条 Dev + 20–30 页 Parsing Benchmark + 30 条 Judge 人工校准，且每条需标注 4 类 Ground Truth（含精确坐标、口径、AND/OR 证据组合、推理路径）。在无专业金融标注团队的条件下，M0 阶段极易因标注标准模糊或工作量失控导致进度阻塞，或变相退化为“LLM 生成 + 人工草草扫一眼”的伪人工标注。


3. **跨解析器/跨重述版本的证据锚点对齐与评测漂移（P1）：** P0（纯文本）与 P1/P2（结构化表格/坐标）产出的 IR 粒度完全不同；同时，跨年度年报中普遍存在“2024 年报披露的 2023 数据”与“2025 年报追溯调整后的 2023 比较期数据”并存的情况。若缺乏统一的规范化锚点（Canonical Anchor）与默认版本仲裁规则，将直接导致消融实验（如 F2 移除结构化处理）评分失真以及多轮对比时的口径打架。


4. **单 GPU 资源竞争与首版功能范围膨胀（P1/P2）：** M0–M4 涵盖了复杂版面恢复、多轮状态机、单元格/图表点级 PDF.js 高亮、三模块完整 Vue 前端及 8 个系列的控制变量实验。在单人业余/研究周期内，若不明确核心闭环与降级边界，前端交互细节与并发/显存协调极易吞噬本应用于 RAG 核心算法实验的时间。



### 当前方案是否足够明确以进入用户/GPT 最终定稿

**完全足够。** 方案的边界、契约概念和实验逻辑已经非常成熟，不存在根本性的方向错误。只需在定稿前补齐**默认口径仲裁规则、最小事实验证契约、简化版标注与评测对齐规范**，并锁定首版功能裁剪边界，即可直接生成 Codex Handoff 进入 M0 实施，无需再次进行外部审查。

---

## 2. Findings

### F-001 — 结构化财务事实（FinancialFact）抽取缺乏抗幻觉与确定性校验闭环

* **Severity:** P0
* **Category:** Finance / Generation
* **Reference:** 第 4.3 节（Financial Fact / Calculation）、第 7.3 节（FinancialFact、口径及计算）、OQ-02


* **Issue:** 设计要求通过确定性程序执行财务计算（`Decimal` 精度）和三态可比性判定（`Comparable / Incompatible / Unknown`），明确禁止 LLM 猜测单位、合并口径或重述状态。然而，系统不提前构建全量财务数据仓库，而是“按查询从 IR/实际证据提取必要财务事实”。设计中未定义**提取器（Extractor）本身如何保证不出错**——若提取器本身就是 LLM，则 LLM 依然可能将“研发费用”误提取为“研发投入”，或将“母公司口径”误标为“合并口径”，导致后续确定性计算和可比性校验建立在错误的结构化字段之上。


* **Scenario / Evidence:** 比亚迪或上汽年报中，合并利润表与母公司利润表往往相邻出现，且“研发费用”（费用化部分）与管理层讨论中的“研发投入总额”（含资本化）数值不同。若 LLM 在生成 `FinancialFact` JSON 时，从母公司表提取了净利润却在 `reporting_scope` 字段幻觉填入 `"合并口径"`，确定性校验程序将判定其与另一家公司的合并净利润 `Comparable` 并执行排名，直接违反核心信任原则。


* **Impact:** 破坏项目最核心的价值主张（“用户不必盲目信任 AI”），导致高置信度的错误财务计算，且在端到端评测中引发难以归因的静默数值错误。


* **Recommendation:**
1. **硬约束上下文溯源：** 要求 `FinancialFact` 必须绑定到具体的 IR 表格单元格（`TableCell`）或原文精确子串，提取时强制输出 `raw_exact_text`（如 `"10,000,000,000.00"`）与表格表头路径（`header_path`），由**确定性正则/规则引擎**核验 `raw_value`、`raw_unit` 是否真实存在于对应 `SourceAnchor` 的原文文本中（精确子串匹配）。
2. **口径显式继承而非模型推测：** `reporting_scope`（合并/母公司）和 `currency` 必须优先从所属表格的标题/表头/章节路径（IR 元数据）确定性继承；若 IR 单元格元数据缺失该属性，则 `reporting_scope` 必须强制标记为 `Unknown`，触发 `Incompatible/Unknown` 降级提示，严禁 LLM 靠常识补全。




* *代价/取舍：* 会提高部分非标准表格触发 `Unknown` 降级的概率，但完全杜绝了静默算错口径的风险，且符合金融研究宁缺毋滥的原则。


* **Suggested phase:** Design（定稿时明确校验契约）

---

### F-002 — 跨年度报告中的“历史数据重述/比较期列报”缺乏默认仲裁与展示规则

* **Severity:** P1
* **Category:** Finance / Data / Retrieval
* **Reference:** 第 2.2 节（历史数据重述）、第 6.4 节（数据年度与报告年度分离）、OQ-01


* **Issue:** 同一家公司 2023 年的某项财务指标（如每股收益、追溯调整后的营收/净利润），可能同时出现在《2023 年年报》（原始披露）、《2024 年年报》（比较期列报/重述）以及《2025 年年报》（三年比较数据）中。当前设计指出了 `data_year` 与 `report_year` 分离，但未规定在默认查询（未指定报告版本或历史截止日期）下，当多个报告期同时包含同一 `data_year` 指标时，检索与事实合并模块应**采用哪一份、是否需要触发口径冲突提示、以及如何影响检索过滤**。


* **Scenario / Evidence:** 第 2.2 节明确提到了“2024 年每股收益在后续报告中的调整列报”这一真实案例。当用户问“比亚迪 2023–2025 年净利润是多少”时，若 Retriever 不加区分地把 2023 年报中的 2023 数据和 2024 年报中的 2023 重述数据同时召回，系统可能出现两个相互矛盾的 `data_year=2023` 事实，导致计算模块无法确定操作数或产生重复行。


* **Impact:** 跨年度比较（AC-03）与同比计算（AC-07）出现多值冲突或静默使用未调整的旧口径，造成评测集标准答案与系统输出频繁出现口径对齐偏差。


* **Recommendation:** 在设计定稿时确立**三层默认版本仲裁规则（Default Version Resolution Policy）**：
1. **无历史截止日期（默认最新视角）：** 对同一 `(company, data_year, metric, scope)`，若存在多个 `report_year` 的披露，默认优先采信**最新报告期（`max(report_year)`）中经审计的比较期/重述数据**，但必须在输出中附注说明（如“引自 2024 年报重述数据，较 2023 年报原始披露调整了 X”）。
2. **指定 `as_of_date`（历史视角）：** 严格过滤 `disclosed_at <= as_of_date`，在此集合内取最新披露版本。


3. **检索策略配合：** Query Planner 在查询历史年度（如 2023）时，不应硬过滤 `report_year == 2023`，而应允许 `report_year >= 2023`（在时间窗内），交由 Evidence Assembly 层按上述规则去重并保留重述差异说明。


* **Suggested phase:** Design（定稿时写入业务规则）

---

### F-003 — 跨解析器（P0 vs P1/P2）的证据锚点与评测对齐机制不闭环，威胁消融实验公平性

* **Severity:** P1
* **Category:** Evaluation / Data
* **Reference:** 第 2.3 节（Evidence Ground Truth）、第 6.1 节（P 系列）、第 9.2 节（Retrieval 指标）、第 10.2 节（F2 消融）、OQ-04、OQ-06


* **Issue:** 方案规定 `Evidence Ground Truth` 不绑定 `Chunk ID`，允许换解析器后比较，且必须判定“真实语义、数值与行列关系，而不是只看页码是否相同”。但同时，基线 `P0`（PyMuPDF 纯文本）不具备结构化单元格（`TableCell`）与行列关系，仅具有页级文本和基础坐标。设计未明确规定当评测 `F0`（含 P0）或 `F2`（移除结构化文档处理）时，Retriever 召回的纯文本块如何与包含行列坐标的 `Evidence Ground Truth` 进行自动化匹配判定。


* **Scenario / Evidence:** 假设某测试题的标准证据是“2024 年报第 142 页研发费用表第 3 行第 4 列的 `123,456`”。P1 解析器保留了行列结构，能精确匹配；而 P0 解析器输出的是打乱换行顺序的纯文本流，甚至跨页表格在 P0 中变成了无表头的数字串。如果评测器要求匹配行列结构，P0 的 Retrieval Recall 会跌至接近 0（即便该数字就在召回的纯文本里）；如果评测器退化为只比对“页码 + 目标数值子串”，则无法惩罚 P0 丢弃表头/行列错位（张冠李戴）的严重错误。


* **Impact:** 直接影响 `F0 vs F1` 和 `F2（结构化处理消融）` 的检索指标（Recall@K, MRR）可信度，可能导致人为放大或缩小解析器的真实贡献。


* **Recommendation:** 定义分层双轨的**标准证据匹配契约（Evidence Matching Contract）**：
1. **标准证据记录双锚点：** 每条 `Evidence Ground Truth` 在标注时同时记录：① `page_locator`（`doc_version_id` + `pdf_page_index` + 归一化 `bbox`）；② `verification_tokens`（该证据必须包含的实体/指标关键锚定词 + 核心数值串，如 `["研发费用", "合计", "123,456"]`）。
2. **检索级匹配判定：** 候选 Chunk 命中标准证据的充要条件为：`doc_version_id` 一致 + 页面重叠（或 bbox IoU > 阈值） + 文本包含所有 `verification_tokens`。这样 P0 与 P1 可以在完全相同的客观尺度下计算 Retrieval Recall@K。


3. **结构完整性惩罚后移至下游：** P0 因丢失行列关系导致的“张冠李戴”错误，统一通过下游的 `Scope Error Rate`、`Numerical Accuracy` 和 `GTSR` 体现，不在检索召回率上做双重惩罚。




* **Suggested phase:** Design（定稿时固化评测协议）

---

### F-004 — 评测资产标注工作量与个人资源严重不匹配，存在 M0 阻塞或“伪人工标注”风险

* **Severity:** P1
* **Category:** Evaluation / Feasibility
* **Reference:** 第 2.3 节（评测资产）、第 9.4 节（Judge 校准）、第 11 节（M0 里程碑）、OQ-07


* **Issue:** M0 阶段要求准备 150 条 Held-out Test + 30–40 条 Dev + 20–30 页 Parsing Benchmark + 30 条 Judge 校准，且每条样本需人工回原始 PDF 核验四类 Ground Truth（答案、精确证据位置、计算公式与操作数、五分类行为）。按金融年报复杂度估算，严谨完成 190 条多维标注平均每条需 10–15 分钟，总计约 35–50 小时纯高强度人工核验，且需在 M0 全部完成或隔离。在无专业投研人员协助下，将所有标注压在 M0 极易导致开局受阻，或迫使开发者直接采纳 LLM 生成的标注而丧失基准可信度。


* **Scenario / Evidence:** 文档在 2.3 节和第 11 节已敏锐识别了“标注资源风险（OPEN）”并提示 Reviewer 检查。若在 M0 强行追求 150 条全量冻结，用户可能在尚未跑通 M1 Vanilla RAG 之前就耗尽耐心；反之，若用 LLM 批量生成 150 条问答并自动提取所在页作为 Gold，由于 LLM 自身在复杂表格上的提取错误率较高，评测集本身会包含 10%–20% 的噪声标签。


* **Impact:** M0 里程碑延期，或评测集噪声过大导致模型迭代方向失真。


* **Recommendation:** 采用**分阶段冻结与不对称标注策略（Phased Freeze & Asymmetric Annotation）**：
1. **M0 仅构建最小启动集：** M0 阶段仅完成 **20–30 页 Parsing Benchmark** 与 **35 条 Development Set** 的全人工核验，确保 M1/M2 能立即启动迭代，不被 150 条大集阻塞。


2. **Test Set 规模务实化与分批冻结：** 将 Held-out Test Set 调整为 **100–120 条**（每类 15–20 条，仍完全满足个人研究统计与分组分析需求），在 M2 结束、M3 调优前完成集中构造与**一次性版本冻结**（冻结前严禁用于任何参数/Prompt 调整）。


3. **结构化半自动辅助流水线：** 编写本地 CLI 标注辅助脚本——由开发者在 PDF 中框选/指定目标页与关键词，脚本自动截取原文片段并调用 LLM 生成 JSON 草案（含候选公式与归一化值），人工仅需执行“比对原始 PDF 截图与草案字段 -> 确认/修正”的二元核验，大幅降低手工录入 JSON 的机械耗时。


* **Suggested phase:** User decision / Design（调整 M0 交付范围与 Test Set 规模）

---

### F-005 — 多轮会话的状态继承（Query Planner）与“无证据缺口检测”缺乏确定性边界

* **Severity:** P1
* **Category:** Retrieval / Generation / Product
* **Reference:** 第 3.2 节（GOOD 多轮示例）、第 6.5 节（Context Selection）、第 7.1 节（Query Plan 与状态模型）、OQ-03、OQ-05


* **Issue:** 设计提出 Query Planner 维护 `Research Focus`（如轮次 1 比亚迪 -> 轮次 2 长城 -> 轮次 3 两家比较 -> 轮次 4 加入上汽并增加毛利率 -> 轮次 5 深入比亚迪 -> 轮次 6 回到三家比较），且 Context Selector 需根据 Query Plan 检查缺失的逻辑证据需求（如 2 公司×3 年×2 指标 = 12 项）。但在 9B 本地小模型（Qwen3.5-9B Q4_K_M）驱动下，如何稳定实现“状态栈的压入/弹出（轮次 5 到 6）”以及“确定性地判断已召回 Chunk 是否真正覆盖了这 12 项逻辑需求”，设计中缺少可落地的机制描述，极易演变为脆弱的 Prompt 魔法。


* **Scenario / Evidence:** 在轮次 6“回到刚才三家公司的比较”时，如果依赖 LLM 纯文本历史总结状态，9B 模型容易遗漏轮次 4 新增的“毛利率”指标或退回到轮次 3 的两家公司；而在检查 12 项覆盖度时，若让 LLM 阅读 10 个长 Chunk 去判断“还缺哪几项”，在 8K 上下文窗口下极易产生注意力分散或误判已覆盖，导致 `PARTIAL` 状态触发不准。
* **Impact:** 多轮研究的核心体验（AC-04）和跨对象比较完整性（AC-03）在本地 9B 模型上表现不稳定。


* **Recommendation:**
1. **显式轻量状态栈（Explicit Focus Stack）：** 后端用确定性数据结构维护 `focus_stack`（最大深度 3 层），Query Planner 的职责简化为输出有限的离散动作原语（`NEW_FOCUS` / `EXTEND_ENTITIES` / `EXTEND_METRICS` / `DRILL_DOWN` / `POP_FOCUS`），由后端 Python 代码确定性执行栈操作并持久化，不让 LLM 直接重写整个 JSON 状态对象。
2. **槽位矩阵驱动的确定性检索与覆盖（Slot-Matrix Retrieval）：** 对于多公司×多年度比较类问题，Query Planner 将其展开为明确的 `(company_id, data_year, metric)` 槽位列表。Retriever 按槽位分组执行子查询（保证每个槽位至少分配 Top-K_sub 配额），并通过检查槽位对应的抽取候选非空状态来确定性判定哪些槽位缺失，从而直接驱动有界补查或 `PARTIAL` 输出，避免让 LLM 凭感觉判断覆盖度。




* **Suggested phase:** Design（定稿时明确状态动作原语与槽位分发机制）

---

### F-006 — Windows + WSL 2 双端 GPU 显存竞争与本地 9B 模型并发/OOM 风险

* **Severity:** P1
* **Category:** Feasibility / Architecture
* **Reference:** 第 1.3 节（硬件资源）、第 8.1 节（GPU 与模型生命周期）、OQ-11、OQ-14


* **Issue:** 用户硬件为单张 RTX 5080 Laptop GPU（16 GB VRAM），且明确存在 Windows 11 宿主机（可能运行桌面应用或 Windows 版 Ollama）与 WSL 2 Ubuntu（运行 PyTorch Embedding/Reranker/Docling）共享同一物理 GPU 的情况。16 GB 显存在加载 Qwen3.5-9B Q4_K_M（权重约 6.6 GB + 8K/16K KV Cache 约 2–4 GB）后，剩余可用显存仅约 5–7 GB。若此时同时在 WSL 中加载 `bge-reranker-v2-m3`（约 2.2 GB）或运行批量 Embedding，极易触发 CUDA OOM 或严重的 PCIe 显存交换（Shared GPU Memory 降速 10 倍以上）。


* **Scenario / Evidence:** 第 8.1 节指出“共享资源协调不能只依赖单进程锁”，但未给出具体的运行拓扑与资源仲裁机制。若用户先在 Web UI 发起一次问答（触发 Ollama 加载 9B 模型），紧接着在终端运行 CLI 批量评估或离线解析，两者同时抢占显存将导致进程崩溃或极度卡顿。


* **Impact:** 系统稳定性下降（AC-14），性能基准测试（P50/P95 延迟）受后台显存交换严重污染，实验结果不可复现。


* **Recommendation:**
1. **单一运行时域原则：** 强制建议所有 AI 推理服务（包括 Ollama、PyTorch Embedding/Reranker、Docling）统一运行在 **WSL 2 内部**（避免跨 Windows/WSL 边界的双重显存管理开销），并通过系统级文件锁（`fcntl.flock`）实现 CLI 与 Web Backend 的**全局单任务 GPU 互斥队列**（正在跑离线批量实验时，Web UI 明确提示“GPU 忙于实验任务”并排队或拒绝，绝不硬挤显存）。
2. **动态模型驻留与轻量配置：** 在线模式下，Embedding 默认走 CPU；Reranker（如 `bge-reranker-base` 或 `0.6B`）实测常驻显存，若总占用超过 13 GB 安全水位线，则在推理前通过 Ollama API（`keep_alive=0`）显式卸载生成模型或把 Reranker 降级至 CPU/ONNX 量化运行。


* **Suggested phase:** Implementation validation（M0 阶段重点验证显存水位与互斥锁）

---

### F-007 — 首版产品功能与交互细节过度丰富，存在挤占 RAG 核心研发时间的风险

* **Severity:** P2
* **Category:** Product / Feasibility
* **Reference:** 第 3.2 节（Evidence Inspector）、第 3.3 节（Document Management）、第 12.1 节（AC-06, AC-10, AC-11）、OQ-13、OQ-15


* **Issue:** 首版要求同时交付三个完整 Vue 模块，其中包含：图表点/表格单元格/复合计算公式的多操作数交互式溯源、PDF.js 跨缩放/旋转/HiDPI 精确坐标框高亮、历史快照版本的原文并存查看、Document Inspector 的 IR/表格/父子 Chunk 对照视图，以及完整的 Experiment Lab Trace 可视化。对于单人项目，前端交互状态机与 PDF 坐标映射调试极易消耗超过 40% 的开发工时，而这些 UI 细节与“系统学习 RAG 全链路”的核心目标关联度较低。


* **Scenario / Evidence:** 第 8.3 节列出了“PDF.js 与各解析器坐标系的变换（原点、CropBox、旋转、缩放、HiDPI）”作为验证项。在真实年报中，跨页表格或扫描页的 bbox 往往存在偏移或缺失，为了在前端实现“点击图表点精准高亮 PDF 矩形框”，往往需要花费数天处理坐标归一化与异常降级，挤占 M2/M3 检索与金融可靠性实验时间。


* **Impact:** M4 阶段周期严重拉长，导致留给 M5 正式实验与 M6 深度复盘的时间被压缩。


* **Recommendation:** 对首版 UI 交互执行“核心价值保留，渲染复杂度降级”裁剪：
1. **Evidence Inspector 保留“事实-证据结构化映射”，简化 PDF 高亮：** 严格保留点击数值/计算项后在右侧展示“结构化还原表格（HTML Table）+ 精确原文摘录 + 公式/操作数明细 + 页码跳转”，但 PDF.js 交互首版**默认定位到精确页码（Page-level Jump）并高亮页眉提示**，仅对原生可信单框提供基础半透明高亮，不强求复杂多框合并渲染或 HiDPI 像素级对齐。
2. **合并后台视图：** 将 `Document Inspector` 与 `Experiment Lab` 合并为一个统一的 `Developer / Lab` 导航入口（内分 Data/Snapshot 与 Experiments 两个 Tab），减少前端路由与状态管理样板代码。


* **Suggested phase:** User decision（定稿时确认首版 UI 复杂度边界）

---

### F-008 — 在线“生成-验证-修正（G4）”循环的延迟与局部修复粒度未受控

* **Severity:** P2
* **Category:** Generation / Performance
* **Reference:** 第 6.6 节（Verification & Repair）、第 7.4 节（输出与验证）、OQ-09


* **Issue:** G4 策略包含 `Generate -> Verify -> Repair` 循环，且要求使用本地 9B 模型同时承担规划、提取、生成和在线语义验证。在单张 Laptop GPU 上，一次完整长上下文结构化生成（含多公司对比表格）耗时约 10–25 秒；若在线验证触发整篇重新生成（Full Regeneration）或额外补查，单轮响应时间可能飙升至 60 秒以上，且重生成可能引入新的幻觉（修复了 A 结论却破坏了 B 结论）。


* **Scenario / Evidence:** 一份包含 3 家公司、9 个数值的对比报告，其中 8 个数值完全正确，仅 1 个分析推断句缺乏证据支持。若系统把整份答案打回让 9B 模型重写，不仅延迟翻倍，还可能导致原本正确的 8 个数字在重写中出现格式错乱。
* **Impact:** 端到端延迟恶化，且 G4 消融实验可能出现“越修越错”或收益微弱但耗时翻倍的尴尬结论。


* **Recommendation:**
1. **确定性校验优先，拒绝在线重生成：** 在线阶段仅执行**零/低延迟的确定性校验**（引用 ID 存在性、数值与 `FinancialFact` 一致性、计算公式校验、范围越界检查），**首版默认不启用在线 LLM 语义验证器**（将其作为实验对照项，若需修复仅执行最多 1 次）。
2. **局部剥离/降级代替全文重写（Strip/Downgrade over Regenerate）：** 当某个 `AnswerClaim` 校验失败时，确定性程序直接将该条失败结论移除或降级标记为 `[证据不足，已过滤]`（针对非核心推断）或触发状态降级为 `PARTIAL`，绝不让 LLM 重新生成已通过校验的部分。


* **Suggested phase:** Design（定稿时简化 G4 修复策略）

---

### F-009 — 离线 LLM-as-a-Judge 校准样本量与同源模型偏差风险

* **Severity:** P2
* **Category:** Evaluation
* **Reference:** 第 2.3 节（Judge calibration 约 30 条）、第 9.4 节（RAGAS 与评委质量）、OQ-08


* **Issue:** 方案计划使用约 30 条分层抽样回答进行人工与 LLM Judge 一致性校准，且在远程 API 预算受限的情况下，可能使用本地模型或与生成模型同系列的 Qwen 模型担任 Judge。30 条样本跨越 6 个问题类别，每类仅 5 条，统计置信区间极宽；同时若 Judge 与 Generator 同源（如均使用 Qwen 系列），会存在明显的自我偏好（Self-Enhancement Bias），在评测 `Local vs Remote API` 对照组时产生系统性偏见。


* **Scenario / Evidence:** 在评测 `G0`（自由文本）与 `G3`（结构化引用）或 `Local Qwen` vs `Remote API` 时，若 Judge 模型对 Qwen 特有的句式和结构化输出格式给予更高评分，会导致 `Local vs Remote` 对比失真；而仅靠 30 条抽样难以在细分类别上检测出系统性误判。
* **Impact:** 语义理解类题目（经营原因分析、复杂证据综合，共占 50 题）的评分可信度受限。


* **Recommendation:**
1. **缩小 LLM Judge 职责边界：** 明确规定 LLM Judge **严禁参与任何数值、单位、引用存在性及行为状态（5 分类）的打分**（100% 由确定性脚本裁决），LLM Judge 仅对自然语言解释部分执行**原子事实核对（Atomic Claim Entailment，二值输出 Supported / Unsupported）**，不打主观综合分。


2. **异构评委隔离：** 若获得用户授权使用远程 API，优先将远程 API 额度分配给**离线冻结测试集的独立异构 Judge**（而非在线生成），避免与本地 Qwen 生成模型同源；人工校准集中重点核查“推理推断类”和“部分回答类”样本（建议扩充至 40–50 条二值判断点，工作量远低于整题打分）。


* **Suggested phase:** Design（定稿时明确 Judge 职责收缩原则）

---

### F-010 — 实验变量耦合：P0 与 C1–C3 的跨系列组合边界不清晰

* **Severity:** P3
* **Category:** Evaluation / Retrieval
* **Reference:** 第 6.1 节（P 系列）、第 6.2 节（C 系列）、第 10.1 节（实验矩阵）、OQ-06


* **Issue:** 10.1 节指出 C 系列实验“固定 IR、Embedding、检索与问题”，P 系列与 C 系列在端到端时明确交互。但 `C1`（章节感知分块）和 `C3`（小块检索+父块扩展）高度依赖 Parser 恢复出的章节树与表格结构。`P0`（PyMuPDF 纯文本）没有章节树与逻辑表格，意味着 `P0` 只能与 `C0`（固定窗口）组合，无法独立测试 `P0 + C1`。当前表格未明确标注这种结构性依赖，可能导致实验设计理解偏差。


* **Scenario / Evidence:** 尝试在 `P0` 输出的纯文本 IR 上运行 `C1` 章节切分时，由于缺少 `title/section_path` 元数据，代码要么报错，要么退化为正则匹配“第X节”，引入未经控制的正则解析变量，污染 `C1` 的纯分块收益评估。
* **Impact:** 局部实验矩阵出现无效组合或隐藏变量。


* **Recommendation:** 在第 10.1 节明确标注结构依赖约束：`C0` 为全解析器通用基线；`C1–C3` 仅在具备结构化 IR 的解析器（`P1` 或 `P2`）上开展控制变量对比；`F0`（Vanilla）固定为 `P0 + C0`，`F2`（移除结构化文档处理消融）明确定义为将 F1 的 `(P_best + C_best)` 整体替换为 `(P0 + C0)`。


* **Suggested phase:** Design（文档微调澄清）

---

## 3. Implementation validation items

以下事项无需在设计定稿前人工完成，由 Codex 在 **M0 / M1 实施初期**通过实机代码验证并输出报告：

| 验证项 | 验证目标与动作 | 需保存的证据 | 失败时的可接受替代 / 降级 |
| --- | --- | --- | --- |
| **IV-01: Blackwell GPU & 环境栈兼容性** | 在 WSL 2 中锁定 PyTorch + CUDA 12.8+，运行 `E0–E2` 与 `RR1–RR3` 真实前向推理（含 512/1024 长度），验证无 `sm_120` 算子报错 | `nvidia-smi`、依赖锁文件、各模型单次/Batch 推理耗时、峰值 VRAM 与截断率日志 | 若个别模型存在内核兼容问题，切换至已验证稳定的 `bge-m3` / `bge-reranker-v2-m3` 或 ONNX Runtime CPU 推理 |
| **IV-02: 单机 GPU 资源互斥与 Ollama 协同** | 测试 WSL 2 下 Ollama（`Qwen3.5-9B Q4_K_M`, 8K/16K 上下文）与 PyTorch Reranker 顺序/协同运行的显存峰值，验证文件锁互斥机制 | 连续执行“离线批量向量化 + 在线问答”的显存曲线与互斥排队日志 | 强制 Reranker 走 CPU 或推理前通过 Ollama API `keep_alive=0` 显式卸载生成模型；严格限制上下文窗口为 8K |
| **IV-03: 15 份年报真实获取与困难页盘点** | 从巨潮资讯网下载 5 家公司 × 3 年官方完整年报，计算 SHA-256，统计扫描页比例、无边框表格及跨页表格数量 | 语料清单 JSON/CSV、哈希记录、困难页面样张列表（供抽取 Parsing Benchmark） | 若 15 份年报扫描页过少无法测试 OCR 路径，按 2.1 节规则引入 2–3 页外部真实扫描财报作为独立解析专项，不混入问答库

 |
| **IV-04: Docling (P2) 中文财报解析资格验证** | 在 5–10 页代表性复杂中文财报页（合并表头、跨页表、密集数字）上运行 Docling，与 P1（pdfplumber 规则恢复）对比解析速度与表格还原度 | P1 vs P2 解析耗时、显存占用、还原 Markdown/JSON 表格对照样本 | 若 Docling 中文财报识别率不佳或单页耗时过高（如 >5s/页），保留其为对比数据，主线采用 `P1`（PyMuPDF/pypdfium2 + pdfplumber + 规则结构恢复）

 |
| **IV-05: 许可合规核查（PyMuPDF 与模型/语料）** | 检查 `PyMuPDF`（AGPL）、`Docling`（MIT）及选定模型权重许可证，确认私有开发与未来 GitHub 公开代码时的合规边界 | 依赖许可证扫描清单（`pip-licenses` 输出）及公开仓库排除列表（`.gitignore` 排除原始 PDF） | 若未来公开仓库需规避 AGPL，准备 `pypdfium2`（Apache/BSD）+ `pdfplumber`（MIT）作为无传染性许可证替代适配器

 |
| **IV-06: FAISS 子集预过滤与 BM25S 统计一致性** | 编写单元测试，对比 FAISS `IDSelectorBatch` 预过滤精确内积与 NumPy 暴力子集搜索结果；对比 BM25S 与原生 NumPy BM25 排名一致性 | `pytest` 数值精度对齐报告（误差 `< 1e-5`）与排序一致率记录 | 若 FAISS 特定版本 `IDSelector` 存在 Bug，由于数据规模仅数万向量，直接采用 NumPy 子集矩阵乘法（毫秒级完成），零精度损失 |
| **IV-07: SQLite WAL 写入与 Snapshot 原子发布** | 模拟构建新快照过程中途中断/异常退出，验证稳定版本指针不被破坏，以及浏览器刷新/断线后通过 Run ID 恢复进度与历史记录 | 故障注入测试用例与数据库状态恢复日志 | 若并发写入冲突频繁，应用层引入单写入者串行队列（Asyncio Queue）序列化所有 SQLite 写操作 |

---

## 4. User decisions (if any)

以下 4 项涉及工作量分配、外部预算与质量门槛的权衡，需由用户在定稿前明确拍板：

### UD-01 — 评测集规模与标注节奏取舍（关联 F-004, OQ-07）

* **背景：** 完整核验 150 条 Test + 40 条 Dev 的四维标注预计需 35–50 小时人工投入。


* **选项 A（推荐）：分批构建 + 适度精简。** M0 仅标注 35 条 Dev + 25 页 Parsing Benchmark 并立即启动 M1/M2；M2 末期集中构造 **100 条**高质量全人工核验 Held-out Test Set 并冻结（6 类问题每类 15–20 条）。
* **选项 B：维持原规模（150 条 Test + 35 条 Dev），但采用“脚本/LLM 预标注 + 人工逐条核对修订”模式，在 M0–M2 期间并行推进，M3 前统一冻结。**
* **选项 C：严格按原计划在 M0 一次性完成全部 190 条全手工标注后再进入 M1。**（风险：M0 周期过长，容易消耗开发热情）。

### UD-02 — 远程商业 API 预算与用途分配（关联 F-009, OQ-10）

* **背景：** 本地 9B 模型在复杂语义评判与多跳归纳上存在能力上限，而无限制调用商业 API（如 Qwen Plus）会产生费用。


* **选项 A（推荐）：零在线强制依赖，预算集中用于离线评测。** 首版默认全链路跑在本地 Ollama（Qwen3.5-9B），仅授权少量远程 API 预算（如 20–50 元人民币上限）用于两件事：① 冻结测试集上的 `Local vs Remote API` 单组对照（150/100 题一次）；② 作为独立异构的离线 LLM Judge 评估语义答案，避免同源模型自评偏差。


* **选项 B：纯本地零 API 方案。** 完全不使用任何商业 API，所有生成与评判均使用本地模型，省去全部外部费用，但需在报告中明确标注“同源模型评判偏差”为已知局限。



### UD-03 — 首版前端交互与 PDF.js 定位精细度（关联 F-007, OQ-13）

* **背景：** 精确的跨缩放/旋转/多框 PDF 坐标高亮与独立三模块前端工程量较大。


* **选项 A（推荐）：聚焦核验闭环，适度简化 UI。** 保留“点击数值/表格单元格 -> 右侧展示结构化表格还原 + 原文文本 + 公式明细 + PDF 页码精准跳转”，PDF 高亮降级为**页面级定位 + 单框基础高亮**（不强求跨页多框像素级对齐）；后台合并为统一的 `Data & Lab` 视图。
* **选项 B：严格保留完整三栏独立视图与单元格级多框像素高亮。** 体验最接近商业产品，但预计增加 1–2 周前端调试工时。

### UD-04 — 质量目标的定位确认（关联第 12.3 节, OQ-08）

* **背景：** 第 12.3 节列出了 GTSR ≥ 75%、Numerical Accuracy ≥ 90% 等初始目标。


* **确认事项：** 请确认这些数值在定稿中明确标记为“非强制性研究基准线（Target Benchmark）”**而非工程交付阻塞门禁——即若在本地 9B 模型下通过严谨消融实验测得 GTSR 为 68%（但显著高于 Vanilla 的 45%），项目依然视为**研究成功并正常进入 M6 交付与复盘，严禁为凑指标而削弱评测难度或篡改数据。



---

## 5. Scope control & priorities

### 首版必须保留的关键价值（Core Must-Haves）

1. **不可变语料版本与精确范围隔离：** 公司、报告年度、数据年度分离，硬过滤绝不越界，重述/更正版本有明确默认仲裁规则。


2. **结构化表格解析与父子/元数据分块：** 保留表格行列关系、单位、表头继承，解决跨页表与同业相似表述混淆。


3. **确定性财务事实校验与受控计算：** 原文子串锚定校验 + `Decimal` 确定性运算 + 三态可比性拦截，杜绝数值计算幻觉。


4. **声明级溯源与五态拒答机制：** `ANSWER / PARTIAL / CLARIFY / ABSTAIN / OUT_OF_SCOPE` 状态分明，每条核心结论/单元格可追溯至具体版本与页码。


5. **可复现的控制变量实验流水线：** 覆盖 `P / C / E / R / M / Q / RR / G` 核心消融与 `F0–F7` 对比，输出真实的失败归因报告（Error Attribution）。



### 可简化但不损害目标的内容（Simplifications）

1. **在线验证与修复（G4）：** 取消首版在线 LLM 语义验证重生成循环；仅保留确定性规则校验（引用合法性、数值一致性、公式校验），失败结论直接剥离或降级为 `PARTIAL`（见 F-008）。
2. **多轮状态管理：** 用确定性 3 层状态栈 + 离散动作原语替代 LLM 自由重写会话状态 JSON（见 F-005）。
3. **前端与 PDF 交互：** 合并 `Document Management` 与 `Experiment Lab` 入口；PDF 定位优先保证页级精准跳转与结构化表格对照，简化复杂多框像素高亮（见 F-007）。
4. **检索统计量：** BM25 统一使用全库固定 IDF 统计 + 允许子集过滤，不实现子语料动态重算 IDF（文档已倾向简化，应直接定稿排除）。

### 应继续保留为高级技术储备的内容（Strict Reserve — 首版禁止开发）

* **解析与索引：** MinerU、区域级 VLM 端到端解析、HNSW/IVF 量化索引、pgvector 迁移、BGE-M3 Multi-vector / ColBERT 延迟交互。


* **检索与生成：** HyDE 假设文档生成、多跳自由 Agent 循环、LangGraph 状态机、Self-RAG / CRAG 完整论文复现、领域模型微调 / Hard Negative Mining。


* **工程与产品：** 双 PDF 并排阅读、网页端文件上传与异步任务调度中心、定时爬虫监控新年报、多用户权限与 Docker/K8s 部署。



---

## 6. Review limitations

1. **非实机与非代码审查：** 本次审查严格基于 `RAR-v0.16-20261206-01` 设计文本进行静态逻辑与架构评估，未下载或查看 15 份目标上市公司（比亚迪、长城、上汽、广汽、长安）的真实 PDF 文件，未检查其实际扫描件比例、加密限制或特殊排版结构。


2. **硬件与模型表现未实测：** 关于 RTX 5080 Laptop（Blackwell `sm_120`）的 PyTorch/CUDA 算子兼容性、`Qwen3.5-9B Q4_K_M` 的中文金融 JSON 遵循能力与推理延迟、`Docling` 对中文财报复杂合并表头的实际还原率，均基于公开技术特性推断，须以 Codex 在 M0 阶段的实机验证报告为准。


3. **非正式法律与合规意见：** 对 `PyMuPDF`（AGPL-3.0）及上市公司年报数据再分发的许可提示仅为工程风险预警，不构成正式法律意见；若未来计划将代码与衍生数据集全面开源，需在 M6 前核验具体依赖条款。