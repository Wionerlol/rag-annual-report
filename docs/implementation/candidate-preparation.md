# M0 本地候选材料

`evaluation.prepare_candidates` 将已有35条开发题及26页解析专项转为本地审核材料。
不创建人工审核，不把候选值变为gold。原文与截图只写入gitignored `artifacts/`。

```bash
python -m evaluation.prepare_candidates \
  --registry artifacts/annotation/m0-import-v2/source-registry.jsonl \
  --parsing artifacts/annotation/m0-import-v2/parsing-groups.jsonl \
  --output artifacts/annotation/m0-enriched
```

输出questions.jsonl和parsing-groups.jsonl直接遵守evaluation契约。review-materials.jsonl
保存原始PDF版本、0-based页索引、1-based阅读器页、PNG路径和指标附近的原始数字行。
每页截图来自相同哈希原PDF。港股包装文件保留在来源注册表，默认候选检索选择A股原版，
避免重复证据。解析独立页仅生成审核材料，不用于选取/调优解析器。

当前准备能力与限制：

- 财务题提供指标附近的原始数值、表头、单位上下文；未确认年度/统计口径前，数值保留
  在numeric_candidates，避免生成错误allowed_values。用户可在审核工具中修订数值字段。
- 经营与风险题提供可回查的原文摘录候选，不声称已经完成充分归纳或所有必要项覆盖。
- 计算题给出同比公式候选及零负基期注意项，但没有从扁平文本猜测操作数期间，结果保持未知。
- 利润歧义、硬资料冲突、预测越界三题已提供候选行为及成功条件，仍需人工确认。
- 解析expected_text来自P0提取，属于待纠错候选。不能用未修正的P0文本当独立标准给P0评分。
- 全部记录为needs_human_review、无reviewer、无人审时间，无gold；人工必须查看原始PDF并修改
  必要项、口径、推理及独立标准文本后再确认。

输出目录必须不存在，避免覆盖既有审核产物。summary保存输入哈希及真实准备计数。

## v2 实际数值及推理补全

```bash
python -m evaluation.prepare_candidates \
  --from-v1 artifacts/annotation/m0-enriched \
  --curated-values artifacts/annotation/m0-curated-values.json \
  --output artifacts/annotation/m0-enriched-reviewed-candidates
```

v2在原始PDF页中逐一复核代理定位的数值串，再填入明确数据年度、原始单位、候选精度和来源。
当前35题中19题含51个数值候选；5个三年现金流题含10条条件Decimal差额/同比计算。
13题提供精简的可归因原文句子候选；3题提供歧义/资料冲突/越界的行为候选。
这些计数是准备量，不是完整标注验收通过量：数值题的合并范围、比较期重述仲裁，
语义题的综合充分性与必要项覆盖仍需人工确认。没有人工review或gold。

真实候选数值与页码表仅保存在gitignored `artifacts/annotation/m0-curated-values.json`，
公开代码不嵌入原始报告派生数值。v2必须提供此私人种子，程序使用CuratedValues契约校验，
并在输出summary中记录schema与种子SHA-256。公开种子哈希可以绑定来源，但无法重建受限值。
测试仅使用明确合成数值，如123456.78元，不作为实际报告数据。

数据年度与报告年度分开：某年财务值可能来自后续年报比较列。调整比较期与原报告不一致时
保留待仲裁状态，不能直接确认默认最新视角gold。每次运行重新检查种子数值串、页码及PDF哈希。

v2所有数值页另生成PNG。review-materials记录具体操作数、差额、同比和待确认可比性；
财务计算只是独立标注候选的条件计算，不是已验证生产CalculationService。

## v3 语义候选修订

```bash
python -m evaluation.prepare_candidates \
  --from-v2 artifacts/annotation/m0-enriched-reviewed-candidates \
  --output artifacts/annotation/m0-review-ready-v3
```

v3按经营变化、海外业务、海外风险、合营经营压力、转型分别筛选原文句子，排除持股结构、
沪港通税收及会计折算噪声；直接事实题Reasoning明确N/A，清除旧版“数值未进入allowed_values”备注。
原始句子保留PDF提取文本中的空白，以便回查，来源仍是精确文档版本和实际页。
这些语义候选仍是部分证据，不是完整问题归纳答案。review-materials的
missing_company_candidate_evidence明确列出当前规则未找到候选的公司；例如海外风险综合题
广汽证据还需人工补查，不能断言未披露。已有数值与计算候选保持，人工审核仍为0。
