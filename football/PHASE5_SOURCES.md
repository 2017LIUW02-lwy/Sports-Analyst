# Phase 5 数据和研究来源

| 来源及锁定版本 | 许可、覆盖和更新 | 裁定 |
|---|---|---|
| [OpenFootball football.json](https://github.com/openfootball/football.json/tree/e0819dc1af0f2e38c95e7c402529725d16316b71) 与 [OpenFootball england](https://github.com/openfootball/england/tree/c889666310d4b0197d5e74a3a2d0946b78473fbc) | 均为 CC0 1.0。复用 Phase 4 验收的 2010/11–2025/26 英超已完赛记录及 2019/20 同项目文本日期校核。Git 更新与本次固定数据版本隔离。 | A、C 接入，仅用预测日之前的英超比分与赛程。 |
| [StatsBomb Open Data](https://github.com/statsbomb/open-data/tree/4b73468fc5b0f1950f9f66fada70ad3a4f9327cb) 及 [数据使用协议](https://github.com/statsbomb/open-data/blob/4b73468fc5b0f1950f9f66fada70ad3a4f9327cb/LICENSE.pdf) | 官方 GitHub API 导出快照，数据协议准许研究及分析，限制商业利用及再分发，要求发布归因及 Logo，并请用户登记联系信息。英超目录列出 2003/04（38 场，均涉及 Arsenal）及 2015/16（380 场，与 CC0 英超赛程精确匹配，其中 361 场在 Phase 4 共同预测档案中）。目录有更新时刻，但非原始赛前发布快照。 | B 未入模。没有跨本次五个测试季的连续同源 xG。D 未入模，事件、赛后阵容与比赛时间无法证明实际公告在预测截止前。此次仅读取许可及赛季比赛索引。 |
| [SoccerData](https://github.com/probberechts/soccerdata/tree/b507432742119ba3897533895c92ac3a4f2b9259) | 软件 Apache 2.0，README 要求遵守各目标网站条款。提供 Understat、FBref 等适配器，未取得这些网站数据的独立许可和历史发布快照。 | 评估工具候选。未调用抓取器，未引入 xG。 |
| [FPL 社区档案](https://github.com/vaastav/Fantasy-Premier-League/tree/7ca01d3821a68ced454cd1f2195be40ed697629b) | 仓库 MIT 文本指向软件。原始 FPL 数据许可尚未核实，英超官方条款页在云网络返回 CONNECT 403。README 明示相关游戏周数据由赛后抓取，`xP` 可能存在前视偏差，历史伤停、首发与赛前发布时间没有在所查文档中得到保证。 | D 暂停。未下载球员数据或把赛后实际阵容当作赛前特征。 |
| [Penaltyblog 1.13.2](https://github.com/martineastwood/penaltyblog/tree/622b91fcc00411fec4a34c2b79e53a390f036da0) 与 [Dixon–Coles 论文](https://doi.org/10.1111/1467-9876.00065) | 已核查 Penaltyblog 上游 MIT 和固定标签。学术方法仅作参考。 | 复用已有原版 Poisson、Bivariate Poisson 概率和 Elo 档案。进球模型内部保持原样。 |
| [KU Leuven socceraction](https://github.com/ML-KULeuven/socceraction/tree/93a1242d46c104889205753accaabadb00c45c6d) | MIT 工具实现 xT、VAEP、Atomic-VAEP，依赖有合法使用权限的事件日志。 | 将来核实事件与球员数据后可评估球员行动价值。 |
| Football-Data.co.uk 私人赔率 | 延续 Phase 4 的许可暂停。 | 未读取赔率 CSV、未匹配、未计算市场基准。 |

A 的进攻和防守效率使用场均进球与失球代理，缺少射门和转化率数据。C 只计算英超内的比赛间隔及日程，缺少国内杯赛、欧战、旅行里程和球员出场分钟。赛程修正沿用 Phase 4。未确认预测日以前能获得的字段一律未用于建模。
