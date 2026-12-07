# M0 解析资格验证记录

状态：全库盘点与六页 P0/P1 真实执行已完成；人工质量核验与 P2 执行待完成。本文区分脚本执行、自动候选盘点和人工质量核验；成功提取文本不能证明表格数值/行列/期间/单位正确。

## 实施范围与数据流

- `scripts/inventory_pages.py` 读取获取清单，重新计算每份 PDF 的 SHA-256，逐页记录字数、中文字符数、数字 token、图像面积、绘图元素、页面尺寸和旋转。
- `possible_scan`、`numeric_dense`、表格等仅为自动候选标签，不是人工 ground truth。图像面积为各图像 bbox 面积之和，重叠时可大于页面面积；它不是精确扫描覆盖比例。
- 预先按文档选困难单页，再选不重叠邻页组，15 份文档时默认 20 组共 25 页。同一公司/报告年度的全部选页与不同 PDF 版本作为 dependency_family 保持同 split，约 3:1 的 Dev/held-out 分组在资格验证结果出现前确定；邻页不自动被认定为跨页表。
- `scripts/qualify_parsers.py` 仅对 Dev 组取 5–10 页进行资格验证，拒绝用 held-out 补足样本。P0 保留页文本及原生词坐标；最小 P1 用 pdfplumber 提取线框表格、原始行列及坐标，尚不自动判定多级表头/单位/跨页连续性。
- P2 使用 CPU Docling、原生 PDF 文本、关闭 OCR，打开表格结构识别；每页独立进程和超时，保留真实输出/日志。首次 P2 失败后余页记录未尝试，修复实际根因后才重跑。该超时是运行保护，不是性能合格门槛。

所有 PDF、文本、表格、图像及 Docling 原始输出只留在被 Git 排除的 `data/`、`artifacts/`。`evidence/m0/` 只保存来源身份、计数、配置、耗时和错误等摘要。

## 坐标与可信度

内部页索引为 0-based，印刷页码未知时保持空值。P0 坐标明确标为 PyMuPDF 原生未旋转左上角点坐标；P1 标为 pdfplumber 左上角点坐标。表格 bbox 仅在已声明页面宽高内合法时除以宽高，得到 `[x0/W,y0/H,x1/W,y1/H]`；越界不伪造归一化框。归一化不等于已经完成 CropBox/旋转/PDF.js 的正确转换，所有框仍为 `unreviewed`。后续可信高亮必须独立验证。

## 待人工核验

在原始 PDF 中确认选页代表性、真实扫描/混合页、表格/标题/阅读顺序、数字正负号、小数点、单位、行列关联、多级表头、邻页连续性和坐标。为真实文本转写、表格单元格/关系及定位建立金标准后，才能计算 CER、表格关联准确率等质量指标。当前没有人工审核、CER、表格准确率或正式解析器优胜结论。

## 复现

```bash
uv sync --group models --group parsing
uv run --no-sync python scripts/inventory_pages.py \
  --output artifacts/m0/inventory-<run-id> \
  --evidence evidence/m0/inventory-<run-id>.json
uv run --no-sync python scripts/qualify_parsers.py \
  --groups artifacts/m0/inventory-<run-id>/parsing-groups.draft.jsonl \
  --output artifacts/m0/parsers-<run-id> \
  --evidence evidence/m0/parsers-<run-id>.json --limit 6 --docling
uv run --no-sync pytest tests/test_parsing.py -q
```

输出目录和证据文件禁止覆盖，复现需新建 Run ID。未安装锁定依赖时执行的系统 Python 探查单独标识，不能当作独立 uv 环境验收证据。

## 真实初步盘点（系统环境，独立 uv 验收之外）

运行时间：2026-12-07T03:27:46Z。`python3 scripts/inventory_pages.py --output artifacts/m0/inventory-system-python --evidence evidence/m0/inventory-system-python.json`，退出 0。系统 Python 3.12.3 / PyMuPDF 1.27.2.3，15/15 文档 SHA-256 匹配，合计 4,016 页。候选计数：numeric_dense 2,621、possible_ruled_table 2,675、possible_borderless_table 240、possible_scan 9；标签可重叠。20 组共 25 页，15 Dev 组/5 held-out 组，人工核验 0 页。

9 个 possible_scan 候选均来自广汽报告，含三份封面及少量低文字高图像面积页，不能据此宣称存在 9 页扫描财务表。当前自动 benchmark 候选主要针对数字密集/表格；是否需要补充真正 OCR 难页仍待用户核验。锁定 Python 3.11 环境建立后应使用新 Run ID 复核环境差异并执行 P0/P1/P2 资格验证。

盘点选择协议 v2 增加 company+report_year 依赖族，防止同年度不同 PDF 版本进入不同 split。系统 Python 初步记录是 v1 历史运行，后续锁定环境运行使用 v2；不覆盖历史产物。Docling 仅 enum.value 严格等于 `success` 才算执行成功，`partial_success` 作为失败保留。

## v2 完整版本清单预盘点

随后官方目录发现第二份比亚迪 2025 PDF 候选；更正/替代关系保持未知，两份都保留。2026-12-07T03:32:54Z 使用系统 Python 对完整 16 版本重新运行 v2，退出 0，16/16 哈希匹配，共 4,284 页。候选计数 numeric_dense 2,793、possible_ruled_table 2,853、possible_borderless_table 254、possible_scan 9。21 组共 26 页，18 Dev 组/3 held-out 组；同一 company+report_year 的各页/版本固定同 split。证据 `evidence/m0/inventory-system-python-v2.json`，本地候选 `artifacts/m0/inventory-system-python-v2/parsing-groups.draft.jsonl`。历史 v1 没有被覆盖。

## Python 3.11 顶层依赖固定子集实测

完整项目 CUDA 依赖仍下载时，用独立 uv runner 执行 CPU 检查：Python 3.11.17、PyMuPDF 1.28.2、pdfplumber 0.11.11、Pydantic 2.14.4、pytest 9.2.0、Ruff 0.17.6，顶层版本来自 `uv.lock`。这是单独的顶层固定子集环境，不能描述为完整 `uv sync` 环境；所有 20 个实际安装分发包及解释器记录于 `evidence/m0/pinned-subset-distributions.json`。

- 全部当前 pytest：退出 0，27 passed、3 subtests passed，0.64 秒，证据 `evidence/m0/pytest-pinned-subset.json`。均为隔离/合成契约，不证明真实模型或财务准确率。
- 同一参数 runner 重跑 v2 全库盘点：退出 0，16 版本/4,284 页/26 候选页，计数与系统预盘点一致。证据 `evidence/m0/inventory-pinned-subset-v2.json`，本地候选 `artifacts/m0/inventory-pinned-subset-v2/parsing-groups.draft.jsonl`。
- 六页 Dev（包含完整相邻两页组）分别执行 P0 与最小 P1：12/12 执行成功，状态全部 `executed_needs_human_review`；P0 提取阶段总计 0.1979 秒，P1 总计 1.2640 秒，P1 检出 7 个表。进程累计峰值 RSS 约 118.27 MiB，不是每个解析器单独隔离的峰值，也不含 Docling。证据 `evidence/m0/parsers-pinned-subset-p0-p1.json`。

当前真实输出暴露的限制：广汽 2024 报告 0-based 页 274–275 的 P1 输出分别是 12 列表格；前页有两层表头，后页从数据行开始，`header_path` 和 `cross_page_link` 保持空值。原始单元格被保留，但此原型没有实现已验证的跨页表头继承，不能直接把后页数字当成已核验财务事实。此为实际产物检查，仍不代替用户逐项对照 PDF 的人工 gold 核验；没有计算 CER 或行列关联准确率。

```bash
uv run --cache-dir /tmp/rar-evaluation-uv-cache --isolated --no-project \
  --python .venv/bin/python --with pydantic==2.14.4 --with pytest==9.2.0 \
  --with ruff==0.17.6 --with pymupdf==1.28.2 --with pdfplumber==0.11.11 \
  python -m pytest -q
```

同一 runner 前缀之后替换为 inventory/qualification 脚本命令即可复现。原始证据保留当时解释器路径，临时 runner 路径不是稳定安装接口。

## P2 替代环境只读预检

完整环境下载期间，只读评估 `/tmp/rar-m0-existing-runtime` 的可行性：已有系统 PyTorch 2.12.0 / Transformers 4.57.6，尚无 Docling/torchvision。[PyTorch 官方版本配对](https://pytorch.org/get-started/previous-versions/) 给出 2.12.0 + torchvision 0.27.0（含 cu130）。以三者显式约束对 Docling 2.156.0 执行 `uv pip install --dry-run`，解析成功，但计划安装 104 包/下载 98 包，包含重复 PyTorch 和整套 CUDA 13 依赖，因此没有实际安装，也没有使用 `--no-deps` 绕过解析器。原始计划保存在本机 `/tmp/rar-docling-dry-run.log`。P2 仍待完整项目环境就绪后执行，不能把依赖解析成功记为解析资格验证通过。

自动 company+report_year 依赖族只保证同年度版本不跨 split；跨年度重复披露、共同附注/表格或近似模板是否应合并，仍由人工审核依赖组时确认。不能把这个自动 split 称为已经完成的独立解析 benchmark 冻结。
