# OpenFootball 英超历史回测

来源为 [OpenFootball football.json](https://github.com/openfootball/football.json/tree/e0819dc1af0f2e38c95e7c402529725d16316b71)，固定提交 `e0819dc1af0f2e38c95e7c402529725d16316b71`。该提交的 [CC0 1.0 Universal](https://github.com/openfootball/football.json/blob/e0819dc1af0f2e38c95e7c402529725d16316b71/LICENSE.md) 覆盖数据。导入器核对该提交五个 `<赛季>/en.1.json` 的原始字节 SHA-256。

## 重建与运行

以下命令从仓库根目录运行。工作目录位于项目仓库之外。

```bash
run_dir=$(mktemp -d /tmp/openfootball.XXXXXXXX)
source_sha=e0819dc1af0f2e38c95e7c402529725d16316b71
git init -q "$run_dir/upstream"
git -C "$run_dir/upstream" fetch --depth=1 https://github.com/openfootball/football.json.git "$source_sha"
test "$(git -C "$run_dir/upstream" rev-parse FETCH_HEAD)" = "$source_sha"
for season in 2021-22 2022-23 2023-24 2024-25 2025-26
do
  mkdir -p "$run_dir/raw/$season"
  git -C "$run_dir/upstream" show "$source_sha:$season/en.1.json" > "$run_dir/raw/$season/en.1.json"
done
project_python=/workspace/.sports-analyst/venv/bin/python
"$project_python" -B football/import_openfootball.py --raw-dir "$run_dir/raw" \
  --database "$run_dir/openfootball.sqlite3" --quality-report "$run_dir/import-quality.json"
db_sha=$(sha256sum "$run_dir/openfootball.sqlite3" | cut -d ' ' -f 1)
MPLCONFIGDIR="$run_dir/matplotlib" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  "$project_python" -B football/backtest_openfootball.py --database "$run_dir/openfootball.sqlite3" \
  --expected-sha256 "$db_sha" --output-dir "$run_dir/results" --workers 3
"$project_python" -B -m unittest discover -s football/tests -v
```

## 数据字典

| 对象 | 字段及约束 |
|---|---|
| `sources` | `season` 为主键。记录来源 `url`、`git_commit`、`sha256`、`byte_count`、`license` 和单季 `quality_json`。 |
| `teams` | `team_id` 为稳定标准化键，`display_name` 为首个登记的源拼写。以 NFKC 和 casefold 归一化，去除首尾 FC/AFC 标记，用连字符替代分隔字符。 |
| `team_names` | 原始 `source_name` 到 `team_id` 的映射。 |
| `fixtures` | `match_id` 为联赛、赛季及有序标准球队键的 SHA-256。保存源行号 `source_record`、源日期时间、ISO `match_date`、源球队名、球队键、可空的全场比分、`score_status`、`raw_json`。一个赛季同一有序主客队组合唯一。 |
| `scored_matches` | 视图，仅包含完整且合法的全场比分，附派生胜平负 `result`。比分支持 `score.ft` 和直接 `score` 数组。半场比分可缺失。 |

质量报告逐季列出原始场次、完整比分、缺失及非法比分、重复、球队数量和按球队数量推导的双循环场次。回测遇到异常来源、非法比分、重复赛程或不完整双循环时终止。源日期和时间保留原值，日期用于隔离训练窗，时区暂未确认。

## 回测约定

- Penaltyblog 1.13.2 复用已有原版模型接口。窗口为 `[预测日期 − 1095 天, 预测日期)`，至少 200 场历史比赛，双方各至少 10 次历史出场。验证季为 2024/25，独立测试季为 2025/26，前三季为初始历史。
- 四个 `xi` 候选仅在验证集按 Log Loss 选择。候选须预测完整验证样本，同分取较小参数。先写入已选参数，然后才运行独立测试。测试额外与预先指定的 `xi=0` 比较敏感性。
- 独立 Elo 基准使用初始评级 1500，也在 1095 天窗口内从头回放。K 值候选为 10、20、40，主场加成为 0、50、100 分，平局权重为 0.6、0.9。日内比赛基于同一评级快照，日末方可批量更新。若主客评级差加主场优势为 `d`，则 H/D/A 的相对权重为 `10^(d/400)`、`draw_weight × 10^(d/800)`、1。评级更新以真实得分减去 `P(H)+P(D)/2` 为主队残差，客队反向更新。Elo 参数仅按验证 Log Loss 选择。同分时按 K、主场优势、平局权重升序取首个配置。
- 频率基准使用同一训练窗口的未加权胜平负频率。结果报告各方可用样本和共同比赛 ID 样本，三类 Brier 采用平方误差之和，校准每类使用十个等宽区间。配对 Log Loss 差采用按 ISO 日历周有放回重抽的 95% 自助区间，仅用于比较当前样本的不确定性。
- 私人输出包括导入质量 JSON、逐场预测 CSV、参数搜索和锁定参数 JSON、完整结果 JSON。数据库与结果不进入 Git。
