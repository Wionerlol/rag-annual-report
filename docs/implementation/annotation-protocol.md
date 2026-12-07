# M0 标注与隔离协议

状态：实施协议 v1；35 条问题草案已准备，人工 gold 为 0。依照
`ACCEPTANCE.md` §1–2、UD-01、DEC-23/30。规模和题型分布没有改变。

## 已实现的数据契约

`evaluation/contracts.py` 定义问题、原始来源锚点、四类真值、人工审核和解析页组。
`evaluation/dev-drafts.jsonl` 是 35 条**未经核验的问题草案**，不是答案、gold 或
实测成绩。问题可能在核验后因资料不足而需要修订；不能先假定全部可答。

每条问题记录公司、数据期间、报告政策、合法口径、题型、难度标签、共同依赖组、
标注状态和版本。`ground_truth` 由四部分组成：

1. `answer`：必要回答项、合法值/单位/精度和容差、语义结论；不能只记录模型答出的部分。
2. `anchors` + `evidence`：精确 PDF 版本与 SHA-256、实际 0-based 页、原文值/摘录、
   表头/单位/期间/范围关键上下文。每项需求的 `alternatives` 为 OR，每条路径内锚点为 AND。
3. `reasoning`：计算题保存描述性公式、全部操作数原始锚点及单位转换/舍入；非计算题显式 N/A。
4. `behavior`：五态之一、成功条件、歧义/缺失真实原因及允许部分回答。没有检索成功不能当作“年报未披露”。

锚点不包含 parser Cell/Chunk ID。bbox 仅接受明确坐标系的可信归一化矩形：
原始 CropBox、未旋转、左上为原点，x/y 分别除以页面宽/高。无法可靠变换时使用页级定位，
不填写假框。跨页表格使用多个锚点，不把相邻页自动当成同表。印刷页码只作辅助。

## 人工审核工作流

1. 自动工具可定位候选页、输出原文/表格和字段草案。所有候选保持 `draft` 或
   `needs_human_review`，不得将原始模型输出直接升为 gold。原文摘录与派生表格保存在
   被 Git 排除的本地 `artifacts/annotation/`；公开前另核验再分发约束。
2. 人工打开清单中**相同哈希**的 PDF，对照公司、指标行、期间列、单位、合并/母公司、
   地区/业务口径、正负号、精度、附注、披露时间及更正关系。每个必要回答项核对四类真值。
   对同值但不同指标/年份/范围的数字不能只做子串匹配。
3. 计算题逐项核对原始操作数与公式，明确直接披露与计算是否都是合法路径。单位转换、
   百分比/百分点、零负基期、调整比较期等分别处理，数值容差按披露精度先定。
4. 歧义或争议标为 `uncertain`；补证、澄清或替换样本。没有充分证据时不猜测来源或标准答案。
5. 确认后增加人工 `reviews`：`actor_type=human`、实际确认人、带时区的审核时间、
   `record_version`、五项检查字段（question 与四类真值）、真实审核用时和说明。
   使用 `Question.content_hash()` 得到被审核内容哈希；审核人确认该内容后才设置 `gold`。
   Agent 不得代填人为确认。内容或版本修改后旧审核不再适用，需新增审核记录。
6. 对解析页组记录真实期望文本和结构断言（行列/表头/单位/负号/跨页/定位），人工确认后
   填审核人、时间、用时、`reviewed_content_sha256=group.content_hash()`，再设 `gold`。
   自动抽取文本不能作为 CER 的独立真值；未人工转录时不得报告 CER 或表格准确率。

程序能检查审核记录完整性和内容一致性，**不能证明填写者真的是人或实际看过 PDF**。
这一事实由用户确认与审核流程负责，不把 JSON 校验当成人工验收。审核用时有记录后，
再报告实际每题/每页耗时分布与剩余工作量；目前没有人为测时数据。

验证命令（不调用模型，不生成答案）：

```bash
uv run python -m evaluation validate evaluation/dev-drafts.jsonl
uv run python -m evaluation validate artifacts/annotation/dev-reviewed.jsonl --registry data/registry.jsonl --require-gold
uv run python -m evaluation validate artifacts/annotation/parsing-groups.jsonl --kind parsing --registry data/registry.jsonl
```

本轮已生成实际 PDF 候选审核队列：
`artifacts/annotation/m0-catalog-verified/dev-review-queue.jsonl`，35 题中 34 题有候选页，
共 177 个页引用（16 份原始文件，保留比亚迪 2025 年两种文件版本，未推断替代关系）；
股价预测这一范围外问题不生成财务证据。队列包含真实文件哈希、
原始文本、0-based 页索引与 PDF 阅读器的 1-based 页序号。所有候选均未审核，gold 仍为 0。
关键词定位只用于找页，不表示它是正确表格或该年度数值。初次运行使用现有系统 Python 3.12
和 PyMuPDF 1.27.2.3（独立 uv 环境仍在下载安装），这次输出不能冒称已由锁定环境复现。
锁定环境就绪后可用新目录重跑，不覆盖旧记录：

```bash
uv run python -m evaluation.prepare_review_queue --output artifacts/annotation/m0-review-queue-rerun
```

该次运行输入 `evidence/m0/corpus-manifest-v2.jsonl`，其 SHA-256 已写入队列 summary；
需要复现相同输入时加 `--registry evidence/m0/corpus-manifest-v2.jsonl`。
更早的 `artifacts/annotation/m0-initial/` 仍保留 15 份文件初次队列（156 页引用），
不可将后来的来源核实状态追溯标为当时已经核实。

库存盘点与标注契约之间使用显式导入工具，保留原始盘点记录与依赖家族：

```bash
uv run python -m evaluation.prepare_annotations --registry evidence/m0/corpus-manifest-v2.jsonl --inventory artifacts/m0/inventory-system-python-v2/parsing-groups.draft.jsonl --output artifacts/annotation/m0-import-v2
uv run python -m evaluation validate artifacts/annotation/m0-import-v2/parsing-groups.jsonl --kind parsing --registry artifacts/annotation/m0-import-v2/source-registry.jsonl
```

实际初次导入使用系统 Python/PyMuPDF，成功导入 21 组、26 页引用，全部 `needs_human_review`。
导入将 `dev/heldout` 显式映射为 `parsing_dev/parsing_test`，保留候选难点和原始库存记录；
以公司×报告年度作为最低 `dependency_family`，同一家族（含同年不同原文版本）不可跨 split，
即使两组页号不同也不能划到两边。人工仍需补查跨年度共享表格/模板依赖。
来源 join 不修改 acquisition registry：重新核对每份 PDF 的 SHA-256，再从真实文件读取页数，
写入新 `source-registry.jsonl`，保留目录已核实的披露日期或原有未知状态。
原始 registry 的 `page_count=null` 不能直接用于 gold 页码资格验证；人工审核使用该新 registry。
输出目录必须不存在，避免覆盖历史。输入清单、库存记录的哈希与解释器相关信息记录于产物。

`--registry` 校验文件版本/哈希与 PDF 页数；`--require-gold` 和 `freeze` 必须指定 registry。
验证时报告真实记录数与各状态分母；0 条不能通过。主线 acquisition 的未知更正关系仍须保留未知，
registry 通过不代表默认版本仲裁已经人工核实。

## 开发与独立解析测试

目标约 25 页/必要邻页组，在真实页盘点后选取，覆盖多级表头、跨页长表、单位/负号、
附注、阅读顺序、复杂集团/业务范围。没有扫描/OCR 难例时如实报告，并考虑单独真实专项文档。
不伪造扫描页，不自动扩大问答语料。

先按原始证据及相邻连续表格形成完整依赖组，后划分 `parsing_dev` / `parsing_test`。
合理默认：约 15 页开发、10 页独立测试，实际按不可拆分的页组接近该比例；总规模约 25。
开发组用于资格验证和调优；独立组用于冻结后的模块比较。被本轮资格验证看过的页只能进开发组。
共同表头、连续表格和必要邻页属于一个组，不能拆开。相同原文页跨 split 会被校验拒绝；
同一表格但不同页的潜在泄漏仍需人工分组检查，不能只依赖页号。

## 正式 150 条 test 的预先抽样与冻结

M0 不创建正式题目。M1–M2 独立构造，可分三批 50 条人工核验，建议批次配额：

| 题型 | 第一批 | 第二批 | 第三批 | 总数 |
|---|---:|---:|---:|---:|
| 精确数值/事实 | 12 | 12 | 11 | 35 |
| 经营理解 | 10 | 10 | 10 | 30 |
| 跨年度/计算 | 8 | 8 | 9 | 25 |
| 跨公司比较 | 7 | 7 | 6 | 20 |
| 综合证据/风险 | 7 | 6 | 7 | 20 |
| 歧义/不足 | 6 | 7 | 7 | 20 |

批次数量是实施默认值；最终总数与分布为确认要求。抽样先建立公司×数据年度×章节/证据主题
候选框，记录所有候选与排除原因。五家公司和三个年度都覆盖；不为凑均匀而伪造缺失信息。
在每题型内按固定 seed `20261207` 对候选**依赖组**排序抽样，固定候选清单与 seed；
不能从系统表现或成功答案挑题。难度标签可重叠，覆盖跨页、跨表、重述、单位转换、不可比、
证据不足。若某类实际不存在，记录事实并请用户决定替换原则。

共同证据、计算操作数、模板和改写属于同一依赖组；与 Dev 共用这些内容的组从正式候选中排除。
当前 35 条草案将各公司的研发题/跨公司研发比较归到共同组，海外经营及综合风险归到共同组，
避免仅改变公司对/问法就把同一证据误当独立。实际 PDF 检查后还需补查跨组共享情况。
跨年共同表格也要按整个证据组分配，不以报告年度强行切开。

标注者不查看候选系统输出，标准答案从原始 PDF 独立构造；正式题存本地独立目录
`artifacts/annotation/held-out/`，不进入 normal RAG/索引/Prompt/Playground。个人项目采用
流程与接口隔离，不声称开发者物理上看不到。35 条 Dev 及 Handoff 已公开教学案例不得进入 test。

M2 末合并三批，连同 Dev 一起检查依赖组交叉，完整 150 条人工核验后冻结：

```bash
uv run python -m evaluation freeze artifacts/annotation/dev-reviewed.jsonl artifacts/annotation/held-out/test-reviewed.jsonl --registry data/registry.jsonl --output artifacts/annotation/freeze-m2-v1.json
```

冻结命令拒绝未审核样本、错误分布、哈希/页码不符与跨 split 依赖；输出使用独占创建模式，
不覆盖旧清单。manifest 记录输入文件哈希、registry 哈希、时间和记录数，**不自动发布知识快照**。
manifest 绑定文件完整内容，运行前必须重新比对哈希；文件可被人为修改，因此冻结是审计协议。
M5 前另冻结模型、代码、配置、Judge、容差、rubric、正式组及质量目标，不能在看 test 结果后降标准。
正式测试后调优使用新独立样本或标为探索性，并保留原始结果。

## 当前未完成事项

- 35 条候选题的真实 PDF 四类真值、逐项人工核验与审核时间。
- 约 25 页解析组的最终选择、独立划分、人工文本转录和结构真值。
- M1–M2 的 150 条独立问题制作与审核；M2 末冻结；M5 前评分细则与阈值冻结。
- 目前无准确率、Recall、CER、Judge 校准或真实人工审核效率成绩。
