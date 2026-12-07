# M0 runtime and parser qualification

本记录只描述实际运行资格验证，不能替代人工 gold、检索质量或金融产品验收。
项目锁定环境已同步并完成以下实际检查；P2结构质量与人工标注仍未通过。

## 复现入口

```bash
uv sync --frozen --group models --group parsing
.venv/bin/python scripts/monitor_run.py --label cuda-project -- .venv/bin/python scripts/qualify_models.py cuda
# 对 E0 E1 E2 RR1 RR2 RR3 逐个执行，避免 GPU 争用。
.venv/bin/python scripts/monitor_run.py --label E0-project -- .venv/bin/python scripts/qualify_models.py E0
```

模型检查固定 `configs/models-m0.json` revision，并对本机模型资产重新验证 SHA-256。
每个模型分别记录 float16 CUDA 前向、批量1/4与长输入显式截断、维度/有限值、耗时及内存。
E0/RR1测至512token，其余测至1024token；这不证明模型官方最大窗口可在该设备运行。
系统Python3.12/PyTorch2.12与项目Python3.11/PyTorch2.9.1/cu128的结果分开保存。

## Docling下载与推理分离

```bash
# 只下载模型，不运行推理；可使用有 huggingface_hub 的下载环境。
python3 scripts/qualify_parsers.py --prefetch-docling models/docling-native
.venv/bin/python scripts/qualify_parsers.py \
  --groups artifacts/m0/inventory-pinned-subset-v2/parsing-groups.draft.jsonl \
  --output artifacts/m0/runtime/parsers-project \
  --evidence evidence/m0/parsers-project-real.json --docling \
  --docling-assets models/docling-native --timeout 300
```

选取6个真实开发页，包括完整相邻页组；独立解析测试页不用于资格调优。
下载单独计时，随后使用本机固定 revision/哈希资产运行CPU推理。页面300秒只是工程作业
上限，超时不能自动解释为解析质量差，更不使用任意每页5秒作为唯一资格标准。

实际默认资产为Docling2.156.0源码中的Heron layout与TableFormer accurate：

- layout: `docling-project/docling-layout-heron`，resolved revision
  `8f39ad3c0b4c58e9c2d2c84a38465abf757272d8`，实际下载README声明Apache2.0。
- TableFormer: `docling-project/docling-models` `v2.3.0`，resolved revision
  `fc0f2d45e2218ea24bce5045f58a389aed16dc23`，实际下载README声明CDLA-Permissive2.0。

实际权重、README与配置文件哈希位于本机 `models/docling-native/assets-manifest.json`。
初次Heron下载/解析准备耗时1071.86秒，不能把该下载时间计成单页模型推理时间。
首次requests仓库查询2分钟无输出后中断，改为bounded curl元数据查询；保留原日志。

每页输出的 `comparison.html` 与 `*-original.png` 包含原始年报文本/图像，仅留本机。
页面并列展示原始渲染与P0/P1/P2输出，可检查数字、负号、年份、多级表头、单位、行列、
坐标与跨页上下文。成功状态仅表示执行完成；所有输出保持待人工核验。
P1原型不恢复语义多级表头或跨页继承；当前P2也逐页处理，相邻页关系需明确检查。

## 安装传输诊断

恢复时原长作业已不在运行，进度文件未终止，原因未知。六模型下载成功，但项目依赖为空。
恢复同一个 `uv.lock`，未重复启动已有安装。最后待下载依赖是
nvidia-cusparse-cu12 12.5.8.93 x86_64，wheel288,216,466字节。
小范围HTTP64KiB读取wheel中央目录，实际 `libcusparse.so.12` 解压大小387,990,224字节；
进程TCP连接有持续接收、临时文件持续增长，属于慢传输而不是静止锁。
未切换Torch版本、精度或使用远程API。无IP/主机名的观测元数据见
`evidence/m0/installation-transport-observation.json`。

## OCR边界

本轮native-text P2配置 `do_ocr=False`，不下载OCR资产，不宣称OCR资格通过。
另外的官方扫描页只作为单独负面覆盖观察，不能进入核心语料或开发/held-out26页分区，
也不能用native-text成功返回空文本来声称中文扫描识别成功。

## 本轮实际结果（项目锁定环境）

恢复下载后完整 `uv sync --frozen --group models --group parsing` 成功，实际
Python3.11.17 / Torch2.9.1+cu128 / CUDA12.8 / Transformers4.57.6。
`evidence/m0/runtime-acceptance-public-summary.json` 汇总逐模型公开证据及其SHA，另保留
原始运行记录SHA。原始记录私有备份与公开最小化副本通过minimization manifest关联；
旧 `runtime-acceptance-summary.json` 的SHA对应原始运行记录。

| 检查 | 结果 | 测试长度 | Torch峰值allocated MiB |
|---|---|---:|---:|
| CUDA真实算子 | PASS，CPU参考容差内 | 512×512矩阵 | 11.12 |
| E0 | PASS，3个批量/长度用例 | 512 | 60.4 |
| E1 | PASS，3个批量/长度用例 | 1024 | 1114.3 |
| E2 | PASS，3个批量/长度用例 | 1024 | 1293.7 |
| RR1 | PASS，3个批量/长度用例 | 512 | 555.4 |
| RR2 | PASS，3个批量/长度用例 | 1024 | 1114.2 |
| RR3 | PASS，3个批量/长度用例 | 1024 | 1685.5 |

以上显存是单个Torch进程分配器峰值，不等于整机显存总占用或生产容量承诺。
各模型同时运行CPU Docling时仍成功，不把这次资源条件当作所有并发拓扑已验收。
18个模型用例均使用合成文本；只证明这些输入范围内真实前向、批处理和有限输出。

P0/P1/P2对6个开发页共18次执行全部完成，P2 CPU合计69.207秒（单页初始化包含在内，
首次模型下载排除），检测7表格。公开摘要为 `evidence/m0/parsers-project-real.json`。
原文截图与完整输出对照入口：`artifacts/m0/runtime/parsers-project/comparison.html`。

Agent查看全部6页原文渲染并对照实际IR，记录在
`evidence/m0/parsers-agent-observations.json`，**不构成人工gold或逐格准确率**：

- GAC2024 p274：P2保留多级表头的跨度、独立单位文字及检查行的带符号数字；单位尚未绑定表格事实。
- GAC2024 p275：原文是无重复表头的续页，P2把首个数据行的12格标成列标题；缺少已验证跨页继承。
- GAC2024 p273：续页首行数值也被P2标为列标题，不能把非空表格当作足够证据。
- 长安2025 p34：P2保留13列表头，但首个数据行将年龄与职务拼进同一年龄列单元格，关联不完整。
- 上汽2023 p139：P2检测两张资产表，保留元/人民币文字、报告年度和所检查行的对应数值；未作全页人工判分。
- 长安2024 p37：原文续表的日期、持股与空变动列在P2中出现相邻字段拼接，导出列数不足以独立恢复原始口径。

因此P2“可执行”通过，**金融结构质量资格不能宣称通过**；P1也仍是最小原型。
这里保留负面结果，后续需要人工标准及M2结构恢复对照，不能自动把候选删掉或改用其他解析器。

额外官方扫描样本p6（内部索引）已单独运行native P0/P1/P2：三者输出文本均0字符，
P2虽检测1表格，仍没有识别文字。证据：`evidence/m0/external-native-negative.json`；
本机图像与输出在 `artifacts/m0/runtime/external-native-negative/comparison.html`。
该样本不进入核心15组合、35Dev或26页解析分区，不宣称OCR资格通过。
