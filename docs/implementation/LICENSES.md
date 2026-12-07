# M0 许可证核查记录（2026-12-07）

这是来源核查与发布约束登记，不是已经取得再分发许可，也不替代法律判断。
仓库许可证尚未由用户选择。用户已指定公开GitHub仓库并授权同步源码及运行元数据；
这不代表软件发行、模型或语料再分发许可已经解决。源码依赖、模型权重与语料权利分开核查。

| 对象 | 上游声明 / 官方来源 | 当前处理 |
|---|---|---|
| PyMuPDF | [AGPLv3 或商业许可](https://pymupdf.io/licensing) | 本地资格验证保留设计 P0/P1；发布前确认 AGPL 合规方案或商业许可，不能以私有仓库自动豁免 |
| pdfplumber | [MIT](https://github.com/jsvine/pdfplumber) | 保留版权和许可声明；依赖单独登记 |
| Docling | [MIT 源码](https://github.com/docling-project/docling) | MIT 不自动覆盖下载的模型；需核查实际布局/TableFormer/OCR 资产 |
| E0 bge-small-zh-v1.5 | [MIT](https://huggingface.co/BAAI/bge-small-zh-v1.5) | revision 见 configs/models-m0.json |
| E1 bge-m3 | [MIT](https://huggingface.co/BAAI/bge-m3) | 同上 |
| E2 Qwen3-Embedding-0.6B | [Apache-2.0](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B) | 保留适用 LICENSE/NOTICE |
| RR1 bge-reranker-base | [MIT](https://huggingface.co/BAAI/bge-reranker-base) | 权重与运行库分开核查 |
| RR2 bge-reranker-v2-m3 | [Apache-2.0](https://huggingface.co/BAAI/bge-reranker-v2-m3) | 保留适用 LICENSE/NOTICE |
| RR3 Qwen3-Reranker-0.6B | [Apache-2.0](https://huggingface.co/Qwen/Qwen3-Reranker-0.6B) | 保留适用 LICENSE/NOTICE |
| Ollama Qwen3.5 9B | [模型包 Apache-2.0](https://ollama.com/library/qwen3.5:9b) | 需读取实机 digest、量化及随包许可证；标签本身可变 |
| 年报 PDF / 解析文本、图片、表格 / 标注摘录 | [巨潮披露渠道](https://www.cninfo.com.cn/)；公司/交易所官方披露 | 未找到覆盖本项目全部报告与派生数据的再分发授权，不把公开可下载当作开放许可证 |

`uv.lock` 固定软件包；安装后生成的 `evidence/m0/licenses-installed.json` 保存包元数据中的
license/classifier 信息。这只是传递依赖清单，不是逐条法律审计结论。未知/多许可证、
下载模型和原生二进制随附 NOTICE 仍需在发布范围确定后复核。

默认不提交 `data/`、`artifacts/`、模型缓存、PDF、权重和 `.env`。可提交自行编写代码、
必要配置、来源 URL/哈希与不含原文的运行摘要。带报告原文的标注、渲染页及解析结果
留在本机；在权利范围明确之前不发布这些产物。需要共享时先确认具体范围。

后续决定：用户选择仓库许可证；确认是否采用 AGPL 合规发布或替代依赖/商业许可；
确认语料及派生数据发布权利。未解决这些问题不阻止保存真实本地研究失败记录，
但不能宣称 IV-05 发布许可已经全部通过。

实机补充：`scripts/inspect_ollama_manifest.py`只读检查了现有Windows模型目录，
`qwen3.5:9b`配置声明9.0B/Q4_K_M；manifest SHA-256为
`85879493124988ce76ff36a6ac583504cc8d893727db6a0c4f9992a079e6ca49`。
随包license小文件哈希匹配且识别到Apache2.0文本；模型大文件只核对长度，未宣称全量哈希或推理成功。
未启动服务或修改模型目录。详见 `evidence/m0/ollama-installed-*.json`。
