# M0 公开仓库审计与证据最小化

2026-12-07，本轮检查只读取 Git 已跟踪当前树、可达历史对象及已下载模型卡，不发远程推理请求。
初始结果保存在 `evidence/m0/publication-audit-v2.json` 和
`evidence/m0/publication-history-audit.json`：17 个文件包含本机元数据候选。
检测类别包括临时运行路径、Windows 模型路径、两个环境记录的主机标识及系统级无关包清单。
本轮规则未命中凭据、原始 PDF/模型二进制或报告正文负载；这是指定规则和扫描范围的结果，
不能证明所有未知形式的秘密或受限内容均不存在。

`publication-history-audit.json` 检查当时 `git rev-list --objects --all` 可达的 blob，
记录 Git 对象 ID、文件名及规则名，不复制命中的私密原文。旧提交中的上述本机元数据已经进入
公开仓库历史；后续当前树删减不能撤销此前公开。当前没有执行历史重写、force-push 或删除，
没有凭据命中也不等于“历史完全清洁”。远端不可达对象、fork、缓存和已下载副本不在范围内。

## 可重跑命令

```bash
python scripts/audit_publication.py --output evidence/m0/publication-audit-NEW.json
python scripts/audit_publication.py --mode history --output evidence/m0/publication-history-NEW.json
python scripts/audit_publication.py --mode licenses --output evidence/m0/model-license-inventory-NEW.json
```

发布审计存在任何候选就退出 1，许可证清单收集退出 0 不代表发布许可通过。
输出采用新文件排他创建，不能覆盖旧观察。报告只含文件名、规则、计数和哈希，不打印匹配值。
扫描会检查明确排除目录/文件、PDF/GGUF 文件头、常见凭据格式、证据中的原文负载键、
本机路径、主机输出和过宽的系统包清单。结构化原文负载检查也覆盖evaluation下的JSON/JSONL审核导出，
evidence内PNG/JPEG等图像必须另行审核来源权利。源码里的路径示例不按本机证据处理。

## 当前树证据最小化工具（显式选择执行）

`scripts/sanitize_public_evidence.py` 仅接受 `evidence/` 内 JSON、JSONL、log 的受控相对路径。
默认只预览拟议操作；必须加 `--apply` 才写文件。禁止越界路径和符号链接。

```bash
python scripts/sanitize_public_evidence.py evidence/m0/EXAMPLE.json \
  --manifest evidence/m0/publication-minimization-preview-NEW.json
python scripts/sanitize_public_evidence.py evidence/m0/EXAMPLE.json --apply \
  --manifest evidence/m0/publication-minimization-applied-NEW.json
```

应用前将**完整原始字节**保存到被 Git 忽略的
`artifacts/publication-originals/<原文件SHA-256>/<文件名>`，再用临时文件原子替换当前公开文件。
边车 manifest 记录公开文件路径、原始/脱敏 SHA-256、操作类别及私有备份位置，不保存被替换值。

具体变化：本机用户目录替换为 `<USER_HOME>`，临时/Windows 路径替换为通用标记；
`uname -a` / `hostname` 的主机名替换为 `<HOSTNAME>`；大于100项的系统包清单仅保留
项目诊断相关包。实际测量数值、版本、退出状态、错误类型和其他来源信息保留。
首次测试发现主机名替换会重复记录同一操作，已修复并用幂等性测试确认；原始失败未被当成通过。
工具不判断哪些财务摘录可以公开，也不删除报告正文、模型或秘密以冒充已解决授权。
涉及此类内容仍应由主代理核对来源、记录暴露范围并按用户指令处理。

## 已下载模型与安装依赖

`evidence/m0/model-license-inventory-initial.json` 记录 E0–E2、RR1–RR3 的实际下载目录：
6个 `download-complete.json` 的模型身份与配置一致，6份 README 模型卡 SHA-256 与下载标记匹配。
卡中 E0/E1/RR1 声明 MIT，E2/RR2/RR3 声明 Apache-2.0，均附确切 revision 的官方模型卡链接。
当前下载目录没有独立 LICENSE/NOTICE/COPYING 文件，因此清单明确标记全文条款本地未附。
模型卡声明不能代替正式分发时保留完整适用许可与 NOTICE，也不证明训练数据或语料权利。
未上传模型权重。

许可证模式只读取项目 `.venv/lib/python3.11/site-packages` 分发元数据，不扫全系统包。
初次观察项目目录尚无安装分发元数据（count=0），明确记为 `project_environment_not_installed`，
不能将此空清单当作安装依赖许可已审核。主环境同步后应以新输出再次运行，记录实际版本、
SPDX/旧式声明、分类器和包内通知文件名。Docling 实际下载的布局/表格/OCR 模型还需按其真实
repo/revision 和独立条款记录；Docling 源码 MIT 不自动覆盖这些资产。

## 验证

独立 uv 环境使用 Python3.11 和 pytest9.2.0：`pytest -q tests/test_publication.py`，11项通过。
测试覆盖凭据结果不回显、受限二进制/目录、机器元数据和报告负载识别、模型卡哈希、
测量/版本保留、原字节备份、重复执行、路径越界和符号链接拒绝。
Ruff check/format 对本任务文件通过。主代理已显式执行17个文件的当前树脱敏，记录于
`evidence/m0/publication-minimization-applied-v1.json`，原始字节按哈希保留在忽略目录。
此前可达Git历史中的本机元数据未被重写或删除；最终新增运行产物的扫描由主代理统一执行。

## 最终公开副本与审计边界

完整环境/模型/解析及浏览器运行后，另外9份记录进行了本机路径最小化，
manifest为`evidence/m0/publication-minimization-applied-v2.json`；原始字节仍在私有备份。
`runtime-acceptance-public-summary.json`同时给出原始运行SHA与当前公开文件SHA，避免将脱敏误作测量变化。
最终扫描曾将许可证JSON中“License:”后的序列化换行误判成Windows路径；已改为检查解码后的字符串，
回归同时验证真实Windows路径仍被识别。许可证原文未为通过扫描而删改。

源码自查还发现候选准备脚本内嵌的真实数值表；在提交前迁入私有种子，公开测试仅保留合成数值。
规则扫描不能替代这类人工代码审查，也不构成未知秘密绝对不存在的保证。
