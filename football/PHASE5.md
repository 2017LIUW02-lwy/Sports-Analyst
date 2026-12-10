# Phase 5 赛前特征增量实验

[数据来源和许可](PHASE5_SOURCES.md) 说明了准入和暂停理由。Phase 4 样本审计按年份逐个比较五种归档预测方法的 ID，分别核对较早八季、原三季和扩展历史 Elo 的门槛覆盖。差异 JSON 保留完整 ID、源日期、主客队和两组窗口出场数。两种口径的历史成绩不合并。

## 方法

- 以 Phase 4 的八季共同预测档案为固定输入。使用 2015/16 起的历史归档，独立测试 2018/19–2022/23 五季。前一季单独选择正则强度。每轮在验证首日和测试首日前分别刷新最长 1,095 天的二层训练窗口，测试季冻结系数。原 Elo、Poisson 的逐日滚动基准与原始概率保持不变，Bivariate Poisson 为同样本对照。此前 Phase 4 已公布这些赛季的基准表现，未来仍需预注册新留出样本。
- A 对每队计算最近五场、十场的场均进球、失球、积分、对手实力调整后的净胜球，最近五场相对前五场的净胜球变化，以及同主客场最近五场的进失球。历史每场的调整使用该日赛前的 Elo，固定 K=20、主场优势 50、平局权重 .6。代理量为净胜球减 `2 × (P(H) − P(A))`，客队反号。
- C 使用距上一场联赛的日数（封顶 60 后做 `log1p`）、过去 14 和 28 天的联赛场次、相对上一场的主客切换、最近五场切换次数及连续客场（封顶五场）。所有实验使用主队减客队的差值。A、C 分开估计，不试组合。读取日期快照后才入账当天赛果。
- 每个基准各自以其对数概率为固定 offset，加上特征的两列线性项，通过 softmax 归一化。训练集内部标准化，无独立截距。保留基准模型计算，零系数时返回原概率。验证 Log Loss 从 `.001, .01, .1, 1` 选择 L2 强度，同分选更强收缩。没有概率融合或生产校准。
- 各组分别报告相同比赛 ID 的绝对指标和增量，含 Accuracy、Log Loss、三类 Brier、三个类别 ECE 与十个区间。按 ISO 周分块做 10,000 次配对 Bootstrap，汇总按赛季分层。每个赛季及汇总，对两个基准乘两个特征组四项比较按指标应用 Holm。开发阶段采用固定备选项，保留优化失败原因。

## 运行

使用现有的 Python 3.12.14 项目环境。输入为已审计的 Phase 4 扩展逐场预测及两个 OpenFootball 固定 Git 对象库。全部结果输出到仓库外。

```bash
python_bin=/workspace/.sports-analyst/venv/bin/python
dest=$(mktemp -d /tmp/phase5.XXXXXXXX)
for group in A C multiplicity
do
  OPENBLAS_NUM_THREADS=1 "$python_bin" -B football/backtest_phase5_features.py \
    --group "$group" --json-repository /path/to/football.json \
    --companion-repository /path/to/england \
    --baseline-predictions /path/to/phase4/extended-predictions.csv --output "$dest"
done
MPLCONFIGDIR="$dest/mpl" OPENBLAS_NUM_THREADS=1 "$python_bin" -B -m unittest discover -s football/tests -v
```

`audit_phase4_samples.py --help` 列出审计所需的原数据库、固定来源和三份已归档预测。报告保留完整比赛 ID 的逐项差异。私人逐场预测、数据库和原始来源文件留在仓库之外。
