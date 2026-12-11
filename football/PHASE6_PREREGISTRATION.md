# Phase 6 英超前瞻盲测预注册

冻结时间为 **2026-12-11T06:53:43Z**，以任务启动时的 UTC 时钟工具实测为准。基线为 Phase 5 远端提交 `91e4ecda550c2164354266b43382484b152e8253`。机器可读参数及来源见 [protocol.json](holdout/protocol.json)。冻结参数取自 Phase 3 第三轮的**验证集**选择，不重新搜索。Phase 5 未晋升的特征保持停用。

## 连续测试集

- 目标为冻结后连续 380 场实际开赛的男子英超，按实际 UTC 开赛时间及稳定比赛 ID 排序，必要时跨 2026/27 和 2027/28 赛季。延期按实际开赛排序，取消不占 380 场名额。按赛季与有序主客队生成稳定 ID，改期沿用该 ID。日期、时区和状态不从缺失比分推断。
- 正式候选须在开赛前由官方或经授权的权威来源证实。保存原始字节、来源 URL、源比赛 ID、许可凭据、抓取与登记时刻、带偏移的源开赛时间、IANA 时区及 SHA-256。候选和取证失败分开存档。若无法核验冻结后最早一段赛程，缺口必须公开留档，不能跳过这些比赛后宣称 380 场连续。
- 赛程、延期、重排、取消、实际开赛和完成状态用连续版本追加。记录权限和字段解释由录入者先核查。独立赛后核验实际开赛顺序与覆盖缺口，只有赛程连续性和前瞻时间戳均审计通过后才封队列。导出的实际开赛顺序仍是待审队列。工具不从部分赛程自动宣布最终样本。
- 预测必须在实际开赛前生成并登记，保存生成时刻、系统登记时刻、当时的赛程版本、模型版本、训练快照哈希及概率。若事后发现实际开赛早于登记，则保留预测和更正事件并标为迟到。正式评分取最后有效赛程版本中最早的合规预测。后续预测修订必须新开版本并记原因，模型变更另开新协议及实验，不替换 v1 概率。
- 盲测台账不接收赛果字段。正式赛果由独立赛后记录管理，最后按唯一比赛 ID 评估。未预测、迟到、未核验的比赛进入覆盖及缺口记录。配对指标只在模型都具备合规预测的同一比赛 ID 上计算。

## 冻结模型及评价

| 项目 | 锁定值 |
|---|---|
| Elo 主基准 | 初始 1500，K=40，主场优势 50，平局权重 0.9。每日按日期重放历史，同一日期按更新前快照计算，再合计日内变化。未见过球队初始 1500，低样本保留标记。 |
| 进球模型 | Penaltyblog 1.13.2 原版 `PoissonGoalsModel` 和 `BivariatePoissonGoalModel`，两者 `xi=0.005`，15 格归一化比分网格，读取原始 H/D/A。原实现与参数来源保留。 |
| 训练窗及隔离 | `[预测英国日期 − 1095 天, 预测英国日期)`，最少 200 场，进球模型双方各至少 10 场历史出场。仅使用在冻结时已取得证据的完整比分，排除所有冻结后赛果与已登记留出 ID。冻结日的历史比赛也排除，避免缺乏精确赛果发布时间时误入同日数据。允许固定规则重放或重拟合，本轮只建台账。 |
| 特征 | 比赛日期、球队 ID、主客身份和历史全场比分。 |
| 校准 | 无。报告原始概率。 |
| 主指标 | 三分类 Log Loss，真实结果概率下限 1e-15。辅指标为三类分量之和的 Brier、H/D/A argmax Accuracy 和主／平／客分别十个等宽概率区间的 ECE。配对区块 Bootstrap 以 ISO 周为块，10,000 次，两个对 Elo 的主比较用 Holm。 |

全程保留原始协议 SHA-256。固定时间截断限制因近期赛果缺失而下降的历史覆盖率，达到门槛前明确弃权。Elo 与进球模型均不使用留出赛果刷新主试验。另行开展在线更新研究须在新协议下预注册。

## 私人台账操作

以下示例中的目录位于仓库外。实际赛程录入必须先完成授权及逐场核验。

```bash
python=/workspace/.sports-analyst/venv/bin/python
dest=$(mktemp -d /tmp/football-holdout.XXXXXXXX)
"$python" -B football/holdout/registry.py --ledger "$dest/holdout.sqlite3" init \
  --protocol football/holdout/protocol.json
"$python" -B football/holdout/registry.py --ledger "$dest/holdout.sqlite3" export \
  --output "$dest/manifest.json"
```

`ingest --snapshot … --raw …` 接受经人工核验的规范化 JSON 以及所对应的原始证据文件。JSON 顶层字段为 `competition`、`provider`、`kind`、`url`、`permission_reference`、`captured_utc`、`raw_sha256`、`fixtures`。逐场字段为 `season`、`home_team_id`、`away_team_id`、`source_fixture_id`、`status`，及适用的 `kickoff_utc`、`source_local`、`source_timezone`、`actual_kickoff_utc`。源状态、授权及原始与规范化字段对应关系需离线核验。新增版本时填写 `reason`。

`forecast --record … --training …` 仅登记外部生成的概率。记录提供 `match_id`、`schedule_revision`、`model`、`model_version`、连续的 `version`、`generated_utc`、H/D/A `probabilities`、`protocol_sha256`、训练 JSON 的 `training_sha256` 及修订 `reason`。训练 JSON 的 `source` 含 `snapshot_sha256`、`permission_reference` 和 `evidence_captured_utc`。逐行 `results` 含 `match_id`、`season`、`home_team_id`、`away_team_id`、`match_date`、`available_utc`、`full_time`。维护者应保存并核实这些来源证据。软件不能认证预测确切生成环境，登记 UTC 和快照归档作为审计证据。SQLite 触发器阻止工作流中的修改、删除和替换，归档另存以便发现外部文件篡改。

实际登记前用 `screen_openfootball.py` 另存 CC0 候选清单。候选清单不提供推断的时区或已核验状态。导出格式定义见 [manifest.schema.json](holdout/manifest.schema.json)。
