# Phase 6.1c 英超赛程授权调查

**结论（2026-12-11）**　优先向 Stats Perform / Opta 询问英超赛程的授权产品和报价，同时请 Football DataCo 确认权利链。Opta 是最值得验证的正式盲测候选，目前四家均未准入。没有获取许可回复或供应商赛程响应。正式盲测仍为 **BLOCKED**，已登记和已预测均为 **0**。

## 供应商判断

| 供应商 | 可查证的依据 | 需要核实的事项 | 当前角色 |
| --- | --- | --- | --- |
| Stats Perform / Opta | 公开产品、开发者和联系入口已探测，云代理拒绝连接。当前产品及客户条款未取得。 | 能否向日本个人研究者出售或授权独立的英超 Fixture Lists，还是必须订阅数据服务。要求对应产品的技术规范、报价和合同。 | 首选询价及正式候选。须通过权利、覆盖、时效及实际开赛证据验收。 |
| Football DataCo | 欧盟法院案号 C‑604/10 是涉及足球赛程数据库的法源入口。现行授权页和判决页本轮无法读取，案件背景不构成项目授权。 | 由谁授权英超 2026/27 和 2027/28 赛程、修订及实际开赛数据。DataCo 是否直接授予许可、提供接口或指定分销商。 | 优先核实权利链。仅在能提供或指向合规且可核验的赛程服务时，可作为正式方案的一环。 |
| OpenLigaDB | 维护者文档说明可按联赛与赛季获取赛程，联赛由社区创建，存在同联赛多个维护版本。公开示例包含比赛 ID、UTC、时区、更新时间和布尔完赛标记。 | `pl/2026` 实际覆盖、来源及第三方权利、ODbL 是否适用、现行 API 条款、状态细分、延迟和变更历史。 | 持久化候选。现有证据无法证明其是原协议允许的权威来源。 |
| football-data.org | 维护者的旧版 v2 客户端可读取。当前 v4 文档、覆盖、价格和使用条款页未取得。 | 英超免费与付费覆盖、完整赛程提前量、UTC 和状态字段、实际开赛证据、延迟、修订流、原始响应与快照权利。 | 备选。须证明套餐有合法权利链、权威来源及合格数据，再审查正式准入。 |

[Stats Perform 产品入口](https://www.statsperform.com/opta/) · [Stats Perform 联系入口](https://www.statsperform.com/contact/) · [C‑604/10 法源入口](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:62010CJ0604) · [OpenLigaDB 维护者文档](https://github.com/OpenLigaDB/OpenLigaDB-Samples/blob/284851ff5d0790ef88148b0630cc4a9d3febdced/README.md) · [football-data.org 旧版客户端](https://github.com/dfrt82/phplib-football-data/blob/e2d588d715e4d4f96e8410c5053082dfa559de6b/README.md)

### Stats Perform / Opta 核实清单

| 核查项 | 本轮结论及所需证据 |
| --- | --- |
| 英超 Fixture Lists 能否购买或申请 | 未确认。索取产品代码、英超授权主体、当前赛季与下一赛季覆盖，以及个人能否签约。媒体或联赛合作关系不能授予项目使用权。 |
| 赛程 API 和唯一比赛 ID | 未确认英超具体产品。索取赛季初始全量、更新接口、数据字典、唯一 ID 稳定性和更换 ID 的映射。 |
| UTC 和赛事状态 | 未确认约定字段。要求明确的计划 UTC、原始时区、实际开赛证据，以及延期、改期、取消、进行中和完赛语义。 |
| 历史修订 | 未确认历史接口及留存范围。询问官方修订时间、逐场修订流、查询历史版本的能力，及允许项目自行保留的快照范围。 |
| 内部研究及机器学习 | 私人非商业研究、内部 AI 辅助分析、ML 拟合、历史回测和前瞻评估均待分别书面确认。 |
| 原始数据和历史快照 | 原始字节、规范化副本、备份、历史快照、保留期限以及合同结束后的处理均待书面确认。 |
| 私有 GitHub 及其他托管 | 待明确许可覆盖的宿主、地区、访问人员、CI、备份及删除责任。本阶段数据计划采用日本本地加密存储。 |
| 日本地区与非商业价格 | 地域授权、跨境处理、个人签约、研究优惠、最低购买期及费用未知。要求合同附件和书面报价。 |
| 配额和时效 | 请求上限、突发限制、更新频率、改期及临场状态延迟、故障通知和支持级别未知。要求规格和可执行试用。 |

[Stats Perform 产品](https://www.statsperform.com/opta/) · [网站条款入口](https://www.statsperform.com/terms-and-conditions/) · [开发者入口](https://developer.statsperform.com/)

### OpenLigaDB 的 ODbL 条件

已核对归档的 ODbL 1.0 正文。若 OpenLigaDB 确认该许可证及授权链实际覆盖指定英超端点和所需数据，§3.1 涉及复制、提取、衍生与再利用。§4.5(c) 将内部使用排除在该项公共同许可义务之外。数据库向他人转交时按 §4.2 保留适用的许可及声明。公开产出按 §4.3 归因，公开使用衍生数据库时核查 §4.4、§4.6 的同许可与提供副本义务。私有托管、API 调用约束和个别内容的权利应另行核实。维护者示例库的 Apache 2.0 覆盖示例代码。[ODbL 正文](https://opendatacommons.org/licenses/odbl/1-0/) · [已读取的 SPDX 固定版本](https://github.com/spdx/license-list-data/blob/cc4fe1ac462bd3ad3c81a07234baf7d9541ee871/json/details/ODbL-1.0.json) · [示例库代码许可](https://github.com/OpenLigaDB/OpenLigaDB-Samples/blob/284851ff5d0790ef88148b0630cc4a9d3febdced/LICENSE)

示例的 `matchIsFinished` 只有两值，单独使用时无法验证未开赛、进行中或延期。`getlastchangedate` 是变更探测接口，逐场改期历史、状态变更时效以及英超覆盖仍待许可后验证。[API 示例和维护说明](https://github.com/OpenLigaDB/OpenLigaDB-Samples/blob/284851ff5d0790ef88148b0630cc4a9d3febdced/README.md)

## 访问证据与限制

当前 Codex 云端的受限出站策略已生效。下列 16 个入口均于 **2026-12-11T15:06:22Z** 通过配置好的云代理发出 HTTPS GET。每个请求都在 **CONNECT 403** 处终止，curl 退出码为 **56**。供应商源站 HTTP 状态、响应字节数和 SHA-256 均未取得。本轮探测使用公开文档和联系入口，未携带供应商凭证，也没有请求任何受保护的赛程数据。

| 探测对象 | 入口 |
| --- | --- |
| Stats Perform | [Opta](https://www.statsperform.com/opta/) · [联系](https://www.statsperform.com/contact/) · [网站条款](https://www.statsperform.com/terms-and-conditions/) · [Feeds 路径](https://www.statsperform.com/opta-feeds/) · [开发者入口](https://developer.statsperform.com/) |
| Football DataCo 与权利索引 | [待从官方目录核实的联系域名](https://www.football-dataco.com/) · [欧洲法院法源](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:62010CJ0604) |
| Premier League | [条款入口](https://www.premierleague.com/en/terms-and-conditions) · [赛事入口](https://www.premierleague.com/en/matches) |
| OpenLigaDB | [官网](https://www.openligadb.de/) · [API 文档根路径](https://api.openligadb.de/) · [ODbL 正文入口](https://opendatacommons.org/licenses/odbl/1-0/) |
| football-data.org | [条款](https://www.football-data.org/terms) · [覆盖](https://www.football-data.org/coverage) · [价格](https://www.football-data.org/pricing) · [v4 文档](https://docs.football-data.org/general/v4/index.html) |

从允许访问的 GitHub 路径重新取得了三份相应证据。OpenLigaDB README 原始字节 SHA-256 为 `a82f2355b413bdf95497d6965c267d74117192bb10af8dbdd2f58214140a3877`，ODbL SPDX 固定版本为 `9c38ed8624a3db96c65dcfd0c4564ba9c0abeddc31f577c238b653091d6ba0a2`，football-data.org v2 客户端 README 为 `b856dc7491bc7eb5acb5efec2059036ffa1a30e14974543d5b6131e62b79dc93`。这些证据未提供当前英超数据授权、配额或套餐。上轮英超 OpenLigaDB 端点在 `2026-12-11T09:10:09Z` 的请求也停在 CONNECT 403。[6.1b 请求记录](phase6_schedule_source_audit.json)

个人电脑的网络、当地访问能力和供应商服务端授权均尚未实际测试。云代理返回的 403 无法用于推断这些状态。按供应商正常渠道获得许可与凭证后，使用正常本地网络进行最小范围实测。[本地采集设计](PHASE6_SCHEDULE_CAPTURE.md)

## 380 场与下一赛季

以只读方式核对 2026/27 的 **240 条**现有记录，全部仍为 `unverified_candidate`，覆盖日期为 2026-12-12 至 2027-05-30。正式台账的赛程、修订和预测各为 0。正式缺口仍为 **380 场**。即使全部 240 条候选都满足协议，仍至少需要 **140 场**。从权威来源核实的实际剩余场次及冻结后连续序列尚无证据。

在 `2026-12-11T15:06:40Z` 完成 OpenFootball 默认分支树检查。两份公开树中均无 2027/28 英超赛程文件。官方入口在本轮连接失败，因此官方发布状态为 **未核实**。后续通过官方公告或获准数据源核对发布日期、覆盖范围和首个可用原始快照。供应商取得途径合法且赛程序列验证通过后，再按原协议独立审核。冻结后已开赛而缺证的比赛保留缺口，不能补成赛前登记。[OpenFootball football.json 固定树](https://github.com/openfootball/football.json/tree/3b8066e9c5825a84536185b8f11482cee3c7cb97) · [OpenFootball England 固定树](https://github.com/openfootball/england/tree/6e4993ec11ef5f5951ad0d6406f2c98eafa57c34) · [英超赛事入口](https://www.premierleague.com/en/matches)

跟踪从取得可访问的官方公告入口开始。手工核查时追加 UTC 核查时间、公告 URL、已核实的发布日期、当前覆盖与证据状态。若官方先公告赛程发布时间，将该时点列为下一次核查。发布后的首个获准全量快照作为起始版本，后续修订继续追加。当前只有上述一次核查记录。

## 用户需完成的步骤

1. 从 Stats Perform 官方联系渠道发送对应草稿，向 Football DataCo 核实当前权利链。使用自己的身份和日本地区用途，向供应商索取书面许可、适用条款、报价、产品规格及试用条件。
2. 收到回复后提供可用于审查的条款或许可摘要，去除账号、令牌、私密签名链接及不允许转交的合同信息。分别确认内部 ML、回测、前瞻评估、保留期限、快照、托管及地域范围。
3. 在允许进入试用且确定保存范围后，从日本本地使用获授端点和本人凭证完成一次小范围请求。把可披露的响应状态、UTC 时间、哈希及异常汇总交给项目审核。原始响应仅存放于许可明确覆盖的环境。

[四家供应商邮件草稿](PHASE6_DATA_LICENSE_INQUIRY.md) · [本地采集和快照设计](PHASE6_SCHEDULE_CAPTURE.md) · [冻结预注册](PHASE6_PREREGISTRATION.md)
