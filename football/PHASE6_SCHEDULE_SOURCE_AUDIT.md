# Phase 6.1b 英超赛程来源准入审计

2026-12-11 UTC 实测。沿用 `football-phase6-v1`，冻结时间 `2026-12-11T06:53:43Z`，协议 SHA-256 `c579587e41180a85f7db9dd505c2dcf56c335b53f616b71b6469af9d375b2901`。正式登记仍为 **0 场**，目标 **380 场**。本轮未写入台账。

[机器可读审计](phase6_schedule_source_audit.json)保存逐次 UTC 请求时间、地址、HTTP 层、失败原因、原始响应字节数及 SHA-256。服务端未响应时保留 `null`；文档快照的哈希独立登记。

## OpenLigaDB 实测及许可

2026-12-11 **09:10:09 UTC** 从当前实例向 `/getmatchdata/pl/2026` 发出 HTTPS GET。云代理在 CONNECT 阶段返回 **403**，curl 退出码 **56**。未收到 OpenLigaDB 的 HTTP 响应、数据或 JSON，因此无法确认该赛季是否存在、是否完整，也无法计算场次、UTC、时区、完赛标志、更新时间、主客队、ID、轮次或异常率。Swagger 根页与提供方官网也遇到同样限制。[实测端点](https://api.openligadb.de/getmatchdata/pl/2026)

OpenLigaDB 官方 GitHub 文档描述了按联赛／赛季查询、唯一比赛 ID、主客队、结果和比赛结束信息。官方示例的测试桩展示 `matchDateTimeUTC`、`timeZoneID`、`matchIsFinished`、`lastUpdateDateTime` 和 `group`，可见 UTC 为带 `Z` 的时间，时区可能为 Windows 标识，而更新时间也可能没有偏移。该测试桩只证明字段形式。提供方文档说明社区可建联赛并由联赛管理员维护赛程，结果也可被其他注册用户编辑。`getlastchangedate` 有助降低重复轮询，尚未验证逐场修改历史、历史时间点查询或英超状态更新 SLA。[提供方 API 文档](https://github.com/OpenLigaDB/OpenLigaDB-Samples/blob/284851ff5d0790ef88148b0630cc4a9d3febdced/README.md)

已核对 ODbL 1.0 正文，仍需从 OpenLigaDB 确认该许可证实际涵盖本端点及数据范围，并审查当前 API 条款、调用限制与第三方权利。官方 GitHub 示例库的 Apache 2.0 是代码许可。若提供方确认 ODbL 适用，§3.1 允许内部复制、持久化、修改和重用，§4.5(c) 将机构内部使用的衍生库排除在公共同许可义务之外。公开转交数据库时按 §4.2 保留许可和署名，公开使用产出按 §4.3 归因。公开使用衍生库时按 §4.4 同许可，并在适用时按 §4.6 提供机器可读的衍生库或修改内容。来源、捕获时间、原始字节哈希与修改清单应一并保存。[ODbL 1.0 正文副本](https://github.com/spdx/license-list-data/blob/cc4fe1ac462bd3ad3c81a07234baf7d9541ee871/json/details/ODbL-1.0.json)

## 来源对比

| 来源 | 准确性与状态 | UTC、更新及历史 | 许可与本轮准入 |
|---|---|---|---|
| OpenLigaDB | 社区维护。未取得 2026/27 响应，不能验证 `pl` 身份、结构或状态。二元完赛字段也无法单独区分未开赛、进行中与延期。 | 现有样例有 UTC 和更新时间字段，无本季完整率、延迟、变更历史或快照实测。 | 作为持久化候选，待核实 ODbL 覆盖和 API 条款。正式盲测还须官方独立核验。 |
| football-data.org | 定价、覆盖、v4 文档和 PL 元数据连通探测均被代理拒绝。实际免费英超范围与状态未证实。 | UTC 字段、免费频率上限、延迟、修订与历史快照能力未证实。所查 GitHub 客户端只说明旧版 v2 的认证用法。 | 持久化、内部统计建模和 AI 使用权限未确认。未提供凭证，未下载或导入赛程。 |
| 英超官方 | 官方事实核验首选。比赛页、资料页和条款页仅做连通探测，均失败。未核实完整赛历、修订公告全集、Circular 8 或 Circular 9。 | 官方开赛时刻和状态、改期公告与截至审计日的版本次序仍待核验。 | 仅在许可允许范围内人工核验。无书面授权前不抓取官方赛程或建立其数据库，本次未采集网页赛程。 |
| OpenFootball CC0 | 已有 2026/27 社区日历可供排期，含过去缺失比分。 | Git 快照可固定源字节，未来行没有核实的时区、官方未开赛状态和完整改期历史。 | CC0 可留档作候选排期；未达到正式盲测准入标准。 |

来源入口见 [football-data.org 定价](https://www.football-data.org/pricing)、[API 政策](https://docs.football-data.org/general/v4/policies.html)、[英超比赛页](https://www.premierleague.com/en/matches)及[英超条款](https://www.premierleague.com/en/terms-and-conditions)。

## 380 场可行性

- **官方可确认的 2026/27 剩余场次未知。** Phase 6 已保存的 OpenFootball CC0 快照中共有 380 条，当时筛出了冻结后日期的 **240 条**（2026-12-12 至 2027-05-30）。本轮重新核对该源哈希和快照，GitHub 默认分支仍是同一提交。过去日期无比分的 **90 场**维持排除。该估计不是 OpenLigaDB 测量，也不是正式可登记数。
- **已核验连续登记 0 场，距正式 380 场尚缺 380 场。** 即使 240 条候选最终全数合格，理论上仍至少缺 **140 场**。本轮未核实 2027/28 的权威发布，检查的 OpenFootball 固定树也无该季英超文件，所以暂时无法锁定跨季的连续集合。
- 先取得当前实例可正常访问的源及许可凭据。对 OpenLigaDB 实际结果验收比赛身份、重复、时区和状态，然后用允许查阅的官方公告（尤其 Circular 8、9）逐场人工核对首批改期与开赛证据。若社区源经许可仅适合持久化，其数据仍留在候选层。正式登记必须使用原协议要求的权威来源。发现冻结后最早一段比赛已开赛且没有合规登记时，保留缺口，不追补为赛前预测。若另起连续实验，独立预注册新冻结。[候选快照](https://github.com/openfootball/football.json/blob/3b8066e9c5825a84536185b8f11482cee3c7cb97/2026-27/en.1.json)

## 后续获准快照的复测工具

`audit_openligadb_schedule.py` 是离线验收，只读获准保存的 JSON，不访问站点也不写台账。哈希针对原始字节，字段给出存在和有效两类分母，区分明确 UTC 和无偏移时间。检测重复 ID、重复有序对、轮次、同一英国日期球队冲突、可能过期的状态和 UTC／本地时区不一致。过去时间加未完成标记保留为歧义，不能回填为未开赛或确认为延期。

```bash
/workspace/.sports-analyst/venv/bin/python -B football/audit_openligadb_schedule.py \
  --response /path/to/authorized-response.json --freeze 2026-12-11T06:53:43Z \
  --captured VERIFIED_CAPTURE_UTC
```
