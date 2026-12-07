# M0 许可证与源码发布约束

2026-12-07，用户明确授权本项目**自有源码**采用 `AGPL-3.0-or-later`。
根目录 `LICENSE` 是从 [GNU 官方原文](https://www.gnu.org/licenses/agpl-3.0.txt)取得的完整、未修改 AGPLv3 文本；
SHA-256及来源见 `evidence/m0/project-license-provenance.json`。没有虚构项目版权持有人。
软件依赖、模型权重、年报及派生数据保留其各自许可，不能因本仓库采用AGPL而被重新授权。
本次公开同步范围为项目源码、配置、设计文档和已经检查的运行元数据；不打包CUDA、依赖wheel、模型、PDF或带原文的标注。

## 软件兼容性核查

兼容判断针对当前使用/组合方式与核查到的条款，不等于承诺所有未来版本或发行方式已经获准。
[GNU兼容性FAQ](https://www.gnu.org/licenses/gpl-faq.html#AllCompatibility)说明其GPLv3兼容矩阵同样适用于AGPLv3；
[Apache基金会](https://apache.org/licenses/GPL-compatibility.html)确认Apache-2.0软件可以纳入GPLv3作品，且须保留其适用通知。
据此，MIT/BSD/Apache-2.0的常规代码依赖可以在履行原通知等条件下用于当前AGPLv3源码路线。
仅安装在同一系统上的独立软件与“复制/链接形成组合”应分别判断，不能把所有进程都一概改为AGPL。

| 范围 | 核查到的许可 / 官方依据 | 对当前源码路线的处理与剩余约束 |
|---|---|---|
| PyMuPDF / MuPDF | [AGPLv3或商业许可](https://pymupdf.io/licensing) | 采用AGPL路径，保留原通知/producer metadata并履行对应源码及网络交互义务；不采购或宣称商业授权。项目自有代码选择“or later”不改变依赖自己的版本选择，当前组合按兼容的AGPLv3执行。 |
| pdfplumber / pdfminer.six | [pdfplumber MIT原文](https://github.com/jsvine/pdfplumber/blob/stable/LICENSE.txt)；安装分发许可清单补充精确版本 | 保留版权、许可和免责通知；解析结果的语料权利另查。 |
| Docling代码、Transformers、Sentence Transformers等Apache/MIT层 | [Docling源码](https://github.com/docling-project/docling)、[Transformers LICENSE](https://github.com/huggingface/transformers/blob/main/LICENSE) | 与源码AGPLv3路线的常规兼容判断成立，但Docling模型资产和原生传递库不由其顶层源码许可覆盖。 |
| PyTorch2.9.1 / Torchvision | [PyTorch2.9.1 LICENSE](https://github.com/pytorch/pytorch/blob/v2.9.1/LICENSE)中的BSD条款；实际wheel附带第三方通知另存 | PyTorch自有代码的BSD条款允许组合并保留通知。CUDA wheel的NVIDIA及其他原生组件必须另查，不能将整个wheel一概称BSD。 |
| NumPy/SciPy/Pandas及常规MIT/BSD传递库 | 实际安装元数据及wheel LICENSE/NOTICE清单 | 按包内精确通知记录；尤其SciPy/NumPy的BLAS等附带组件不能只看Python包顶层名称。没有在本仓库再分发这些二进制。 |
| Rtree / Shapely及原生组件 | [Rtree当前MIT原文](https://github.com/Toblerity/rtree/blob/main/LICENSE.txt)；安装版本附带libspatialindex/GEOS通知待对照 | 不沿用“Rtree必为LGPL”的旧假设；Shapely自有代码与GEOS、rtree与libspatialindex分别核查。原生LGPL组件若再分发需履行其通知、源码/替换等适用义务，不代表项目源码必须放弃AGPL。 |
| certifi等MPL2组件 | [Mozilla MPL2 FAQ](https://www.mozilla.org/en-US/MPL/2.0/FAQ/#other-common-questions) | MPL2文件级义务及Secondary License条件需保留；不能仅按字符串“MPL”自动判不兼容。未改写/重许可certifi。 |
| Ollama运行时 | [官方MIT原文](https://github.com/ollama/ollama/blob/main/LICENSE) | 现有Windows服务作为独立本地进程使用，运行时与Qwen权重许可分开；不打包其安装器或本机配置。 |
| pypdfium2 / PDFium | 安装wheel附带通知为准；[上游项目](https://github.com/pypdfium2-team/pypdfium2) | Python绑定、PDFium和其中第三方组件分开登记，不用顶层双许可替代完整原生通知。 |
| NVIDIA CUDA12.8、cuDNN、cuBLAS等 | [CUDA12.8.1 EULA](https://docs.nvidia.com/cuda/archive/12.8.1/eula/index.html)，尤其1.1.2/1.1.6及CUDA Supplement；实际wheel许可仍须按版本读取 | EULA允许开发/测试OSI开源应用，但对可分发组件、二进制分发和附加条款有独立要求，**不是AGPL兼容性一揽子授权**。当前只发布自有源码和安装说明，不捆绑NVIDIA二进制；未来容器/整包/可执行发行的CUDA组合兼容与再分发仍需单独审核，不自动主张System Library例外或添加未经授权例外。 |

项目AGPL路线已决定；尚不能将“源码许可证已设置”改写为“所有依赖和二进制发行已获法律放行”。
若将来公开提供网络服务，需要按实际部署代码提供AGPL所要求的对应源码入口；若重新分发依赖或容器，
须把实际依赖LICENSE/NOTICE与对应源码/重链接等义务纳入发行流程。当前M0本地审核工具保持本机访问。

## 实际模型与资产

六个候选的固定revision见 `configs/models-m0.json`，实际下载检查见
`evidence/m0/model-license-inventory-initial.json`。六份模型卡哈希均与下载标记一致；
下载目录未附独立LICENSE/NOTICE全文，不能据此省略将来权重发行时的完整条款/通知。

| 模型 | 下载模型卡声明 | 精确官方来源 |
|---|---|---|
| E0 bge-small-zh-v1.5 | MIT | [模型卡](https://huggingface.co/BAAI/bge-small-zh-v1.5) |
| E1 bge-m3 | MIT | [模型卡](https://huggingface.co/BAAI/bge-m3) |
| E2 Qwen3-Embedding-0.6B | Apache-2.0 | [模型卡](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B) |
| RR1 bge-reranker-base | MIT | [模型卡](https://huggingface.co/BAAI/bge-reranker-base) |
| RR2 bge-reranker-v2-m3 | Apache-2.0 | [模型卡](https://huggingface.co/BAAI/bge-reranker-v2-m3) |
| RR3 Qwen3-Reranker-0.6B | Apache-2.0 | [模型卡](https://huggingface.co/Qwen/Qwen3-Reranker-0.6B) |

P2实际原生文本/CPU预取目标是布局模型`docling-project/docling-layout-heron`
（revision `8f39ad3c0b4c58e9c2d2c84a38465abf757272d8`，下载模型卡声明Apache-2.0），
以及TableFormer的`docling-project/docling-models` v2.3.0
（解析为revision `fc0f2d45e2218ea24bce5045f58a389aed16dc23`，官方repo元数据声明CDLA-Permissive-2.0）。
两份实际下载的README模型卡现已到位，均与对应repo元数据声明一致，精确卡SHA-256见
`evidence/m0/model-license-inventory-docling-cards.json`；官方repo文件列表未列独立LICENSE/NOTICE。
布局/表格下载完成清单现已到位：`models/docling-native/assets-manifest.json`（本机），
公开摘要 `evidence/m0/model-license-inventory-docling-assets-complete.json` 复算9个实际文件SHA-256全部匹配，
其中包括2个权重以及模型卡/配置。下载/哈希成功不等于P2解析质量通过，也不以卡头声明代替将来再分发须附的完整条款。
没有调用OCR、VLM或远程付费模型；不能以这组资产代替未运行的OCR资格验证。

现有Windows Ollama `qwen3.5:9b`配置是9.0B/Q4_K_M；manifest SHA-256
`85879493124988ce76ff36a6ac583504cc8d893727db6a0c4f9992a079e6ca49`。
随包license小文件哈希匹配且检测到Apache2.0文本，详见 `evidence/m0/ollama-installed-*.json`。
现有服务API实测版本0.40.21，8K/16K配置、结构化输出、工具参数与受控结果回传的合成测试通过，
证据 `evidence/m0/ollama-20261207T083038Z.json`；客户端此前报告0.40.19保留为历史观察。
没有借验证升级、迁移或修改用户既有Ollama配置；推理测试成功不扩展模型发行授权。

## 年报及派生内容

[巨潮资讯](https://www.cninfo.com.cn/)和公司/交易所来源可以支持真实性核查，不能自动建立再分发许可。
尚未取得覆盖15个公司年度组合、额外包装文件及派生文本/表格/图片/标注的统一再分发授权。
项目AGPL只适用于用户授权的自有源码，不授予这些语料权利。
原始PDF、模型、带原文的标注与截图保存在被Git忽略的 `data/`、`models/`、`artifacts/`。
公开仓库默认仅提交来源URL、文件哈希和不含报告正文的运行摘要。

## 安装清单、公开审计与待补证据

`scripts/audit_publication.py --mode licenses`只读取项目安装目录中的分发元数据，不扫描全系统。
初次输出 `model-license-inventory-initial.json` 的依赖count=0，表示当时独立环境尚未安装完成；
不能用空清单宣称依赖许可通过。完整同步后须写新观察，保留实际版本、许可声明、分类器和包内通知文件名。
旧 `scripts/audit_licenses.py` 的元数据清单也只是声明登记，并非逐条法律结论。

初始公开树/可达Git历史未命中凭据或二进制语料/模型规则，但发现17个文件含本机路径、主机名或过宽系统包清单。
主代理已依据 `publication-minimization-applied-v1.json` 对当前树应用最小化，完整原始字节保留在忽略目录，
测量、版本和状态保留。历史暴露仍存在，当前树脱敏不等于删除历史；没有自行重写或force-push。
最终公开树扫描、许可证清单与模型资产结果需以本轮全部新产物到齐后的实际证据为准。

## 完整项目环境同步后的实际核查（本轮最终观察）

完整`uv sync --frozen --group models --group parsing`成功后，读取项目Python3.11环境，
新证据为 `evidence/m0/model-license-inventory-project-notices.json`：**133个实际安装分发包**，
每包记录精确版本、声明和通知文件路径；通知文件额外记录SHA-256、字节数及关键词标记，不复制本机路径或完整条款。
`model-license-inventory-project-installed.json`保留较早的同轮元数据观察；初始count=0记录仍作为历史事实保留。

元数据初筛计数：114项声明为常规宽松许可，4项进入copyleft/混合通知复核，15项NVIDIA命名包单独核查，
无完全缺失许可声明的分发包。**该计数是声明分类，不是133项逐个获得发行放行**；有些包的原生附带组件
只出现在LICENSE/NOTICE中，不能因顶层声明宽松就跳过。关键词标记也可能来自许可正文对其他许可证的引用，
不能把出现“AGPL/GPL”字符串一律认定为该包包含相应许可代码。

| 实际安装/通知观察 | 结论与处理 |
|---|---|
| PyMuPDF1.28.2 `COPYING` | 明示GNU AFFERO GPL3.0或Artifex商业路线；本项目采用已授权AGPLv3源码路线，未取得商业许可。 |
| Docling2.156.0、docling-core2.109.0、docling-ibm-models4.0.5、docling-parse7.28.0 | 这些安装元数据均为MIT；顶层docling包装分发没有列独立通知文件，其核心/模型库/解析器分发有通知记录。不把代码MIT扩展为模型许可。 |
| certifi2026.11.20、tqdm4.70.1 | 分别MPL-2.0、MPL-2.0 AND MIT；保留各自MPL文件及MIT部分通知，按Mozilla文件级/Secondary License契约处理，不标为宽松许可无义务。 |
| NumPy2.4.6、SciPy1.17.1 | 实际wheel通知列出动态链接libgfortran，条款为`GPL-3.0-or-later WITH GCC-exception-3.1`；不能只写BSD或把包含GCC例外的运行库误记为不带例外的GPL。若发行二进制需保留这些通知/适用源码义务，当前仓库不打包wheel。 |
| Shapely2.2.0、Rtree1.4.1 | Shapely自有代码BSD-3-Clause，但wheel另含GEOS LGPLv2.1通知；Rtree安装声明MIT。未来捆绑GEOS等原生库时另履行LGPL义务。 |
| opencv-python-headless5.1.0.95 | 实际`LICENSE-3RD-PARTY.txt`明确其wheel包含FFmpeg并附LGPLv2.1条款；不能仅用OpenCV顶层Apache声明覆盖所有二进制。 |
| pypdfium2 5.15.2 | 37个通知文件，包括绑定BSD/Apache、PDFium及构建/第三方组件（部分构建目标含GCC Runtime Exception）；列举通知不代表本平台必加载每种构建目标。保留精确wheel级清单，未来发行按实际组件核对。 |
| NVIDIA命名包15项 | 12项元数据为Proprietary/LicenseRef-NVIDIA；NCCL2.27.5元数据和附带通知为BSD-3-Clause；NVTX12.8.90声明Apache2并有附加适用说明；NVSHMEM3.3.20元数据虽为BSD-3-Clause，其实际随包通知含NVIDIA SDK许可协议，不能仅凭顶层元数据宣布全部BSD。完整CUDA/SDK发行边界仍单独约束。 |

六候选模型卡以及实际Docling原生资产的完整清单也已包含在同一最终观察：布局和TableFormer两个repo的
9个实际下载文件（含2个权重）复算SHA-256全部匹配下载manifest，模型revision与官方repo元数据一致。
没有下载OCR资产。许可证确认不能替代本阶段人工解析质量核验。

项目元数据已设置 `license = "AGPL-3.0-or-later"`、`license-files = ["LICENSE"]`；
`uv lock --check`成功，`uv.lock`内容未因许可元数据改变。该操作不改变依赖、模型精度或安装环境。
当前源码许可证路线已落实；未决发布项具体为：NVIDIA及其他原生二进制/容器的组合与分发、
模型权重完整条款/NOTICE随包义务，以及年报和派生内容再分发授权。没有用笼统“尚待所有许可”替代已核查结果。
