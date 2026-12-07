# Project State — implementation

正式设计v1.0保持不变；这里只记录实施状态。

| 阶段 | 状态 |
|---|---|
| M0 Environment & Data | IN_PROGRESS — 未通过；35条Dev与26页解析专项仍待人工审核，运行时实测已完成，P2结构质量仍有明确缺陷 |
| M1–M6 | NOT_STARTED — 不进入后续阶段 |

分支 `codex/m0-environment-data` → `main`（Handoff基线a68f7f3）。
用户指定公开远端 `https://github.com/Wionerlol/rag-annual-report.git`；
[PR #1](https://github.com/Wionerlol/rag-annual-report/pull/1)保持Draft，不自动合并。

本轮新增：

- 用户已启动Windows Ollama。真实8K/16K配置、JSON/工具流程及卸载通过；没有改安装或模型。
- 完整锁定环境同步、CUDA与六模型18前向用例均通过；Ollama/Torch实际资源协调及占用拒绝通过。
- 旧接续脚本已退出且无终态；恢复安装退出143后使用同URL/同哈希分段恢复，保留失败证据。
- P0/P1/P2在6开发页18次执行完成；P2存在续页表头和相邻字段拼接错误，不宣称金融结构质量合格。
- 比亚迪2025 A股版作为默认主来源，港股包装关联保留、不默认重复索引；未建索引。
- v3本地审核候选材料、逐题/逐页审核工具、四类真值导出与哈希审核契约；进程独占和异步切页回归通过。
- 项目最终72项测试、3个子测试、Ruff与格式检查通过；真实服务只读浏览器复核通过，人工gold仍为0。
- 用户明确选择源码AGPL-3.0-or-later，依赖兼容性与资产权利分别核查。
- 当前公开证据中的17处本机元数据已最小化，完整原始记录私有保留；旧Git历史未清除。

必须人工/后续解决：

- 用[审核入口说明](review-tool.md)核验35条Dev和26页解析专项；未审核候选不是gold。
- 原始/派生语料再分发尚无授权；不公开PDF、截图、正文、抽取数据或权重。
- 语义候选充分性、重述/期间/口径仲裁及更正链仍需核验。
- 全WSL Ollama拓扑未测；本轮保持现有Windows环境，无付费API调用。

以 [M0-REPORT.md](M0-REPORT.md) 的验收矩阵、真实证据、失败与未决项为准。
M0尚不从0/7变为1/7；任何后续阶段需用户复盘后明确推进。
