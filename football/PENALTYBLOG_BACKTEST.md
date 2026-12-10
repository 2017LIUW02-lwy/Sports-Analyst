# 英超 Penaltyblog 历史回测

使用项目虚拟环境中的 Python 3.12.14 与 Penaltyblog 1.13.2。输入是校验过的足球 SQLite 数据库，重建方法见 [数据字典](DATA_DICTIONARY.md)。回测前需确认数据提供方允许用历史记录拟合所选模型。

```bash
MPLCONFIGDIR="$(mktemp -d)" /workspace/.sports-analyst/venv/bin/python -B football/tests/test_backtest_penaltyblog.py -v
```

从仓库根目录运行以下命令，将占位路径和哈希替换为实际值。输出目录必须尚不存在且位于仓库之外。加上 `--audit-only` 仅生成资格审计及描述性基准，跳过模型拟合与参数搜索。

```bash
MPLCONFIGDIR="$(mktemp -d)" /workspace/.sports-analyst/venv/bin/python -B football/backtest_penaltyblog.py \
  --database /path/to/football-history.sqlite3 \
  --expected-sha256 REPLACE_WITH_VERIFIED_SHA256 \
  --output-dir /tmp/football-backtest-new-run
```

- 以 2021–22 至 2023–24 作为初始历史，2024–25 作为验证集，2025–26 作为独立测试集。滚动窗口为 `[比赛日期 - 1095 天, 比赛日期)`。同日比赛全部排除在训练窗外，较早日期的验证和测试赛果随后可进入窗口。原始日期与时间保留，时区待确认。
- 每日训练至少 200 场，双方各有至少 10 次历史出场。三模型共用按此判定的比赛集合。若模型出现失败，记录受影响的场次与原因，覆盖率和共同样本另行报告。
- 使用原版 `fit()`、`predict().home_draw_away` 和 `dixon_coles_weights()`。每个模型、衰减系数和比赛日只拟合一次。用完整验证预测的 Log Loss 最小值选参，同分时优先选择较小的 `xi`。测试阶段使用已选参数。
- `AvgH/AvgD/AvgA` 是可用的平均赔率基准，具体报价时间未知。`AvgCH/AvgCD/AvgCA` 是晚时点收盘市场参考，两者均按倒数比例去水。基准频率使用当天历史窗的未加权胜平负计数。
- Brier 使用三类平方误差的和。校准按胜、平、负分别使用十个等宽区间，报告区间平均预测概率、实际频率、样本量和按样本量加权的 ECE。Log Loss 将实际结果的概率以 `1e-15` 为下限。按单独可用样本和共同比赛 ID 分别汇报。
- 正式运行生成 `report.json`、`predictions.csv`、`parameter-search.json`。逐场结果仅保存在获准的私人目录，仓库只保留代码、测试和文档。
