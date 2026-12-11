# Phase 6 足球数据来源与许可

审查时点为 2026-12-11。仅核查条款、文档、既有许可与允许获取的 CC0 快照。合同/API 软件授权、数据建模许可、AI 分析许可和再分发权分别核实。来源对训练开放也不代表具备赛前时点证据。

| 来源／目标字段 | 英超覆盖与字段证据 | 更新及历史时点 | 许可与准入 |
|---|---|---|---|
| [OpenFootball JSON](https://github.com/openfootball/football.json/tree/3b8066e9c5825a84536185b8f11482cee3c7cb97) 与 [OpenFootball England](https://github.com/openfootball/england/tree/207f0cd99b7bddc9149b3181c0e81c840ede0d3d) | 既有 2010/11–2025/26 比分、主客队和赛程已通过 Phase 4 质量审计。最新 JSON 提供 2026/27 日历，但过去仍有缺失赛果。两处快照为同一社区项目。 | Git 快照保存修改记录。当前行没有权威未开赛状态与明确时区。2027/28 英超文件未见于所查两处树。 | CC0 1.0，允许研究、统计建模、AI 分析及重用。历史固定快照获准继续作原基准来源，最新未来赛程可作候选。正式留出注册仍需权威核验。 |
| [英超官方比赛](https://www.premierleague.com/en/matches)及 [条款](https://www.premierleague.com/en/terms-and-conditions) | 首选赛程、官方比赛 ID、公告与实际开赛证据。当前云连接返回 CONNECT 403，字段、覆盖和使用权尚未核实。 | 现场赛事状态及延改公告的版本需独立保存，现未取得接口访问。 | 可以作为待核查的权威事实来源。自动获取、统计建模、AI、商业和再分发权限均未确认。未接入。 |
| [StatsBomb Open Data 数据协议](https://github.com/statsbomb/open-data/blob/4b73468fc5b0f1950f9f66fada70ad3a4f9327cb/LICENSE.pdf)及[文档](https://github.com/statsbomb/open-data/tree/4b73468fc5b0f1950f9f66fada70ad3a4f9327cb/doc) | Phase 5 确认公开英超 2015/16 380 场、2003/04 38 场。事件可提供 shot xG、首发、换人及位置，门将与分钟可从可用记录审核。缺少连续多季及独立的伤停流。 | API 导出的不定期 Git 快照。事件时间戳描述场内事件，不证明历史信息的赛前发布时刻。 | 允许协议范围内的研究分析，限制商业使用和原数据外传，公开分析需归因及 Logo。自动化 AI 和模型训练的适用范围仍需核实。保留候选，未下载事件或阵容。 |
| [Opta／Stats Perform](https://www.statsperform.com/opta/)及[条款](https://www.statsperform.com/terms-and-conditions/) | xG、阵容、门将、事件及分钟均是需核查的合同数据项。英超历史逐季覆盖、字段字典、伤停状态和 API 存档范围尚无本项目合同证据。云代理返回 CONNECT 403。 | 实时与历史更新细节、修正版本和赛前 as-of 档案须由供应商书面确认。 | 需要核对具体订阅及合同的建模、AI、商业和分发条款。未接入或下载。 |
| [Understat](https://understat.com/) | xG/xGA 候选。网站连接失败，未核实英超历史逐季覆盖和原始字段定义。 | 无已核实的历史发布时间或赛前重建机制。 | 统计建模、AI、商业、自动访问和再分发许可均未确认。未抓取。 |
| [FBref／Sports Reference 数据使用](https://www.sports-reference.com/data_use.html) | 历史 xG、门将、首发和分钟候选。条款页连接失败，当前各项统计来源和逐季可用性未核实。 | 赛后表格的时点版本、API 与更新保证未确认。 | 页面可见性不构成授权。数据及第三方条款未确认，未获取数据。 |
| [FPL 官方条款](https://fantasy.premierleague.com/help/terms)及 [社区档案说明](https://github.com/vaastav/Fantasy-Premier-League/tree/7ca01d3821a68ced454cd1f2195be40ed697629b) | 研究球员出场分钟、位置及伤停的候选。社区档案记录有历史游戏周数据，同时说明部分字段为赛后抓取。未核实官方逐季覆盖、历史伤停公告或可重建的首发发布时间。 | 当期 API 与社区事后归档具有不同时间语义，当前无法验证发布时点。 | 官方条款云访问 CONNECT 403。社区 MIT 软件许可不授予底层资料权利。未下载球员数据。 |
| [足总杯官方](https://www.thefa.com/competitions/thefacup/fixtures)、[UEFA 官方](https://www.uefa.com/uefachampionsleague/fixtures-results/)及 OpenFootball 杯赛文件 | 两官网访问 CONNECT 403。CC0 England 树中发现 2024/25 及较早的 FA Cup、EFL Cup 文件。CC0 JSON 树中发现 2024/25 欧冠文件。未完成各届覆盖、改期、赛制和球队 ID 对齐审计。 | 候选数据为赛事网页或社区快照。赛程变更可用性和多赛事时钟尚待审。 | CC0 杯赛可进入下一步质量审计，本次未纳入主试验。其他官网自动获取、统计建模、AI、商业与再分发范围待查。 |
| [football-data.org 覆盖说明](https://www.football-data.org/coverage) | 权威授权赛程替代渠道候选。覆盖页访问 CONNECT 403，未取得接口合同或字段证据。 | 未验证实时比赛状态、修订或历史时点保存。 | 未下载赛程数据，未准入。 |

Football-Data.co.uk 私人赔率保持此前许可暂停。本轮没有读取赔率文件、拟合模型或计算真实测试成绩。
