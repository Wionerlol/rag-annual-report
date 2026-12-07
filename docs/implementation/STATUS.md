# Project State — implementation

正式设计 v1.0 保持不变；本文件记录实施观察，不覆盖原设计依据。

| 阶段 | 状态 |
|---|---|
| M0 Environment & Data | IN_PROGRESS — 有真实本机/语料证据；人工标注、模型及解析器资格验证待完成 |
| M1–M6 | NOT_STARTED — 未获当前阶段推进授权 |

基线：新目录没有 Git。建立 `main` 保存用户提供的 v1.0（`a68f7f3`），
开发分支 `codex/m0-environment-data`。用户于2026-12-07指定并授权同步
`https://github.com/Wionerlol/rag-annual-report.git`，已关联为 `origin`。
该远端为公开仓库；同步设计、代码和已检查的运行元数据，原始PDF、模型、解析产物与密钥不入库。
`main`保留设计基线，M0实现通过功能分支PR审查，不自动合并。

主要待决项：

- 用户逐项核验 Dev 与 Parsing 标注（自动草案不能替代）。
- Windows Ollama 未运行；已请求临时启动许可，或由用户自行启动。没有修改现有配置。
- 两份比亚迪2025官方文件的身份/版本关系待确认，不能自动覆盖或视为等价。
- 原始/派生语料再分发授权、PyMuPDF发布许可路线、仓库许可证尚未确定。
- WSL当前约15GiB RAM，与整机32GB规格不同；模型/解析器按实际资源验证。
- 付费API预算/模型/地区/数据权限未确定；本阶段不调用。

详细真实运行、失败和未完成条件在 [M0-REPORT.md](M0-REPORT.md)。
M0未通过前不标记0/7变为1/7；M0复盘后再由用户决定是否进入M1。
