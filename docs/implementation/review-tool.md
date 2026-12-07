# M0 本地人工审核入口

`evaluation.review_server`是M0离线标注辅助工具，不是正式Vue产品。它读取已准备的Dev候选和解析页组，
将Answer、Evidence（原始锚点及AND/OR路径）、Reasoning、Behavior渲染为可逐项编辑的表单。
自动候选值和提取文本始终需要回到原始PDF核验；初次启动不产生任何人工确认。

使用项目锁定环境启动（端口被占用时换端口，不要重复启动已存在的审核服务）：

```bash
.venv/bin/python -m evaluation.review_server \
  --questions artifacts/annotation/m0-review-ready-v3/questions.jsonl \
  --parsing artifacts/annotation/m0-review-ready-v3/parsing-groups.jsonl \
  --registry artifacts/annotation/m0-review-ready-v3/source-registry.jsonl \
  --materials artifacts/annotation/m0-review-ready-v3/review-materials.jsonl \
  --work-dir artifacts/annotation/m0-human-review-v1 \
  --port 8765
```

打开终端打印的完整`http://127.0.0.1:8765/#token=...`地址。该会话口令由每次启动随机生成，
仅在本机浏览器会话中使用，不写入Git、报告、截图或共享链接。仅监听127.0.0.1；不绑定公网、
不修改Ollama、不发起模型或付费API请求。运行`Ctrl+C`停止。

审核步骤：

1. 选择一条Dev题或一组解析页，查看候选答案、数值上下文和计算候选。点击锚点或手动选择PDF版本、
   PDF页序号打开原始页截图；完整PDF另开。PDF实际索引从0开始，界面页序号从1开始。
2. 表单中确认/修改必要答案项、数值、单位、期间与口径、容差、原始锚点、证据组合、公式和行为。
   数组通过增加/删除项目编辑，文本列表每项一行；无需手写JSONL。可留空的字段有独立填写开关。
   Decimal容差保留文本，避免浏览器浮点舍入。
3. 没核验完点“保存草案”；争议点“标记不确定”并写原因。这两个操作不会生成human审核。
4. 完成后填写自己的审核人姓名、审核说明，逐一勾选问题与四类真值、已对照原始PDF以及本人确认，
   再点“确认当前一项”。服务只接受当前打开版本，不提供批量确认。记录墙钟经过时间，
   包括停留和编辑；它不等于有效标注工作时间。
5. 解析页组需在“人工标准文本”中核验自动预填的全文，并完善结构断言。自动提取本身不能当作CER独立真值。
   确认后导出的解析记录符合`ParsingPageGroup`；Dev记录符合`Question`。

保存与导入：

- 每次保存追加完整版本到工作目录`review-history.jsonl`；改动后增加版本，旧内容和审核保留。
- 当前结果导出为`questions-reviewed.jsonl`和`parsing-reviewed.jsonl`，也可从界面下载。
- 重启时使用相同输入文件和工作目录，重放哈希绑定的日志；输入内容变化时拒绝混用旧日志。
- 同时打开多个标签时，旧标签的内容哈希过期会拒绝保存；刷新到最新记录后再编辑。
- 原始输入和截图不覆盖；审核结果同样是受限派生内容，保留在Git排除的`artifacts/`。

```bash
.venv/bin/python -m evaluation validate artifacts/annotation/m0-human-review-v1/questions-reviewed.jsonl \
  --registry artifacts/annotation/m0-review-ready-v3/source-registry.jsonl
.venv/bin/python -m evaluation validate artifacts/annotation/m0-human-review-v1/parsing-reviewed.jsonl \
  --kind parsing --registry artifacts/annotation/m0-review-ready-v3/source-registry.jsonl
```

仅当需要核查全部已审核时增加`--require-gold`，它会拒绝仍是草案/不确定的记录。
工具只允许Dev问题输入，拒绝held-out问题；解析独立组仅供人工标注，不能据此调优解析器。
服务以登记的文档版本ID打开PDF并复核SHA-256，API不接受任意文件路径。
页面只展示数据文本，不执行文档内容；写入要求本机Host、同源Origin和当前会话口令。

程序只能保存用户显式作出的人工声明，不能证明用户实际看过PDF。当前候选材料不因工具测试或服务启动而变成gold。

验证记录：10项独立契约/HTTP测试通过，包含显式确认、过期标签、审核历史重放、文件哈希、
Host/Origin/口令及held-out题隔离；Ruff和Node语法检查通过。使用已安装的Chromium148进行
合成样本浏览器验证，完成表单编辑、Decimal精确保留、保存草案、显式确认和解析不确定状态。
真实语料只做只读浏览器核验：56条记录/组可加载，原始PDF截图可显示，无JavaScript错误，未写入人工确认。
截图与浏览器结果留在`artifacts/m0/review-browser-check/`，不把合成确认当作真实gold。

初期服务使用固定顶层依赖的独立uv环境，相关记录保留于`evidence/m0/review-tool-validation.json`，
不能追溯称为项目锁定环境验收。随后主Agent已备份审核目录、平稳停止旧服务，并在项目`.venv`中
重新启动最终后端，保留原端口、私有口令、输入材料和工作目录：

```bash
.venv/bin/python artifacts/annotation/m0-review-session/run_project_server.py
```

该本地启动器从`artifacts/annotation/m0-review-session/url.txt`读取现有私有口令，不在命令行或公开证据中展开；
服务运行中不要重复执行。需要重新创建全新会话时可使用本文开头的通用`evaluation.review_server`命令。
升级备份位于`artifacts/annotation/review-upgrade-backups/20261207T091724Z`；实际项目运行时、
第二写入者拒绝及文件未变证据见`evidence/m0/review-service-upgrade.json`。
用户刷新后重新打开当前题目获取新的确认票据。最终只读浏览器复核见
`evidence/m0/review-service-browser-final.json`：56条记录可加载，原始截图及显示的确切版本/页码一致，
JavaScript错误为0，真实审核POST为0。此次复核不替用户作出人工核验。

并发及页面定位补强：工作目录由进程整个生命周期持有非阻塞文件锁，第二个服务在读取日志/生成导出前即被拒绝，
不会改动原有审核历史和导出。正常关闭、初始化失败或端口绑定失败都会释放锁；不要删除`.writer.lock`文件，
它的存在不代表仍有服务持锁。页面对异步记录和截图请求使用递增版本，晚到响应会被丢弃；
导航、加载失败或来源选择改变会清空旧截图及显示身份。截图加载期间或失败时不能确认原文核验。

新增回归证据：13项后端/契约测试通过，包含独立子进程竞争同一工作目录、失败初始化和关闭后的重新打开。
合成浏览器测试有意倒置记录与原始页响应顺序，验证晚到结果不覆盖当前记录，失败清空旧截图，
同时禁用人工确认。可选复现工具为`tests/review_browser_fixture.py`和`tests/review_browser_races.cjs`：

```bash
# 使用具备pytest、Pydantic及PyMuPDF的验证解释器启动纯合成服务；输出含临时口令，留在本机。
python tests/review_browser_fixture.py --manifest /tmp/rar-review-synthetic-manifest.json
# 另一个终端，使用已经安装的Playwright。RAR_PLAYWRIGHT_MODULE可指定其本地模块目录。
node tests/review_browser_races.cjs /tmp/rar-review-synthetic-manifest.json artifacts/m0/review-browser-check/race-result.json
```

这些工具只创建合成记录，不读取或确认真实语料。真实审核服务升级前，应先由主Agent备份工作目录并协调用户保存草案，
然后在同一地址/私有口令下重放日志，用户重新加载当前题目获取新的确认票据。
