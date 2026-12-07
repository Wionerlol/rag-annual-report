# M0 corpus acquisition evidence

2026-12-07；范围仅五家A股整车公司2023–2025完整中文年报。

15个公司年度组合已从巨潮官方静态披露域下载，另保留一份比亚迪2025港股海外监管公告封装文件，共16份、110,975,037字节。可复现入口：

```bash
python3 scripts/acquire_reports.py --timeout 45
python3 -m unittest discover -s tests -p test_acquisition.py -v
```

系统需提供`curl`。运行采用明确来源列表，不调用第三方金融API或付费模型。首次urllib传输取得比亚迪2023后，在下一请求socket连接阶段长时间等待；主动SIGINT结束，退出130。curl完整PDF探测成功后改用curl，最终剩余14份下载退出0。该连接故障及退出不算通过，已记本地`data/acquisition-transport-events.jsonl`。最终脚本没有自动重试或模型/API fallback。

原始文件保存在`data/raw/<company>-<year>-<sha256>.pdf`，`data/registry.jsonl`追加登记。已存在且哈希一致的记录直接复用；缺失/损坏已登记原文会报错，不能静默重下覆盖。新原文通过临时文件及同文件系统原子link发布，目标已存在时核对内容。SHA-256定义不可变字节身份，不代表披露内容真实、解析无误或可再分发。

初始15份元数据及复跑证据保留；最新可提交元数据副本见`evidence/m0/corpus-manifest-v2.jsonl`，复跑记录见`acquisition-resume-v2.log`，计数见`acquisition-summary-v2.json`。16份均重新核对哈希、字节数、PDF magic及EOF，复跑全部EXISTS、退出0。3项合成传输测试通过，覆盖HTML、截断、长度错误及既存损坏文件不得覆盖；它们不证明真实年报内容完整。标题、公司、财务报告章节、实际页数及结构难点由独立解析盘点继续核验，当前登记状态不会冒充人工审核。

## 披露日期与版本边界

`publisher_path_date`是官方文件路径日期，不能拿路径或HTTP Last-Modified当作已确认最早披露时间。原始`data/registry.jsonl`保留获取时日期待核验状态，后续精确公告记录核验在独立audit及最新manifest中补充。`version_relation=unknown`表示尚未逐份核验更正链，不表示没有更正。尚不能在历史as-of或正式版本仲裁中把这些元数据视为完整。

已取得的官方事件证据保存在`evidence/m0/disclosure-source-assertions.jsonl`：

- [广汽官方A股目录](https://www.gacgroup.com/cn/invest/notice?type=0)列2025报告2026-03-27，2024报告2025-03-29。前者不同于巨潮文件路径2026-03-28。
- [上汽官方发布文章](https://www.saicmotor.com/m/xwzx/xwk/2026/64094.shtml)记录2025报告于2026-04-01发布，不同于巨潮路径04-02。
- [长城官方股东大会材料](https://static.cninfo.com.cn/finalpage/2024-04-20/1219692222.PDF)第5–8页指向2024-03-28在上交所披露2023年报，不同于巨潮路径03-29。

这些是官方报告事件/目录证据，尚未将各目录PDF与巨潮副本做哈希等同性校验，也没有穷尽更早披露及更正记录。因此保留不确定状态，不把相邻日期差自动解释为更正。比亚迪2024搜索还发现官方路径2025-03-24/1222882857.PDF；未取得、未比较其内容及版本关系，不擅自认定替代关系。待补充来源版本审计。

后续已实现`--audit-disclosures <new-output-path>`：官方`topSearch/query`解析股票orgId，再查询`hisAnnouncement/query`并匹配确切announcementId及adjunctUrl。`disclosure-audit-v2.jsonl`对16份中的15份匹配成功，最新manifest对其补充巨潮目录披露日期；这仍不声明最早跨平台披露时间或完整更正链。该次审计退出1，因为Handoff所给比亚迪2025的1225046995未在该公司年度查询找到，保留失败。官方当前目录列1225045351（2026-03-28），已另行下载为第16份，不覆盖Handoff来源，也不擅自选择正式版本。原始响应在本地data/disclosure-queries按运行时间分目录保存，提交audit保存响应哈希、查询参数及状态。后续已取得封装关系证据，见下节；原始审计未命中的历史记录保留，不把该结果改写为成功。


## 比亚迪2025封装文件与A股原文

`evidence/m0/byd2025-wrapper-comparison.json`记录主线实际检查：Handoff的1225046995有269页，首页为港股海外监管公告，说明包含深交所发布的年度报告全文；目录1225045351有268页。PyMuPDF默认`get_text()`逐页比较，封装文件页索引1–268与A股原文页索引0–267的268页提取文本全部精确相等。故此处分类为官方海外监管公告封装原年报，而非更正、重述或替代。两份原文分别保留独立SHA-256身份；引用必须使用实际文件及对应页偏移，不能互换页索引。

该证据只说明特定PyMuPDF提取文本的逐页相等，未证明PDF字节、图像、版面、所有视觉元素完全等同，也未完成人工审核；不能以此把整个更正链记为已验证。封装首页未进入相等比较。其他文档更正关系仍待审计。

复现辅助脚本`inspect_reports.py`打开全部登记PDF，核对哈希/字节、报告年度及公司等开头文本提示，再执行上述偏移比较；仅输出元数据和检查布尔值，不将原文写入可提交证据：

```bash
python3 scripts/inspect_reports.py --output evidence/m0/report-inspection-NEW.json
```

实际复现使用系统Python3.12.3及PyMuPDF1.27.2.3，输出`evidence/m0/report-inspection-reproduced-v2.json`，退出0：16份打开及完整性检查通过、268/268页提取文本相等，首页两项监管公告/深交所关键字均命中。项目独立uv环境完成依赖安装后可用`uv run python`替代系统命令重跑。

输出文件须为新路径，历史证据不会被覆盖。自动开头文本提示和文本等同性仍不替代完整内容核验或人工标签。简称精确子串检查对三份广汽报告返回false，因为开头使用“广州汽车集团股份有限公司”；该字段只是检查提示，未据此声称公司错误或资格通过。

## 发布约束

原文、解析文本、表格、截图和模型权重不纳入提交；公开可访问不等于获得再分发许可。元数据中明确`redistribution_status=not_authorized`，现阶段不授予语料或派生内容发布权。许可核查由主线汇总，人工标注与财务事实核验仍需原文审阅。
