# 英超三轮滚动回测

从 [OpenFootball 导入说明](OPENFOOTBALL.md) 重建五季数据库，或者使用已核对 SHA-256 的数据库。使用项目虚拟环境、Python 3.12.14 和 Penaltyblog 1.13.2。输出目录必须是仓库之外的新目录。

```bash
project_python=/workspace/.sports-analyst/venv/bin/python
run_dir=$(mktemp -d /tmp/rolling-origin.XXXXXXXX)
MPLCONFIGDIR="$run_dir/matplotlib" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  "$project_python" -B football/backtest_rolling_origin.py \
    --database /path/to/openfootball.sqlite3 --expected-sha256 REPLACE_WITH_VERIFIED_SHA256 \
    --output-dir "$run_dir/results" --workers 3
"$project_python" -B -m unittest discover -s football/tests -v
```

1. 三轮验证季／测试季依次为 2022/23／2023/24、2023/24／2024/25、2024/25／2025/26。使用 `[预测日 − 1095 天, 预测日)` 的结果，至少 200 场，双方各至少 10 次出场。已结束的较早测试日可以进入后续预测日的训练窗。保留源日期和时间，不做时区转换。
2. 在验证合格场次累计数最接近 60% 的日期边界切分，保证同日比赛全部在同一阶段。同距时取较早边界。前段按 Log Loss 在预设九个 `xi` 中分别选参，Elo 在既有网格内选参。完整预测覆盖是选参条件。后段复用已选配置产生校准预测。
3. 五种预测方法分别在验证后段使用有界优化拟合单个温度，范围 `[0.25, 4.0]`。对数输入以 `1e-15` 为下限，比较优化点、边界及恒等变换。锁定参数后才预测测试赛季。CSV 保存逐场原始概率与校准概率，选参阶段的校准列留空。验证后段校准分数属于拟合样本内结果。
4. 报告每季及汇总共同比赛 ID 上的 Accuracy、Log Loss、三类平方误差之和 Brier，以及 H/D/A 各自十个等宽分箱的 ECE。覆盖率的分母为符合资格的场次。另提供原始场次、资格排除和模型失败。
5. 每项配对差定义为首个预测器减第二个预测器。以 ISO 周为块作 10,000 次有放回重抽样，汇总按测试赛季分层并按比赛数加权。95% 区间采用分位数，双侧 p 值来自以观测差居中的零假设重抽样分布。每个测试季或汇总、每个概率版本及每个指标，分别对三组模型互比和三组模型对 Elo 共六项检验作 Holm 校正。区间本身为单项区间。
6. 研究结果使用相同的历史快照，不处理赔率。早期测试季在后续轮次可以作为更早的验证或训练数据，因此跨季结果代表滚动起点，不视为三个相互独立的随机样本。

`report.json` 含各阶段场次、逐日截止和指标。`fold-*-search.json` 与 `fold-*-parameters.json` 保存候选结果、失败原因、选定配置和温度。`paired-bootstrap.json` 保存所有配对差、区间及 Holm 结果。`predictions.csv` 仅保存在私人输出位置。

## 2026/27 数据审查

先确定 OpenFootball `football.json` 默认分支最新提交，再提取固定提交的 `2026-27/en.1.json`。另取 `openfootball/england` 已固定版本的赛季文件作同项目交叉核对。将两份文件与相应 SHA 交给 `audit_openfootball_current.py --fixtures … --json-commit … --companion … --companion-commit … --as-of YYYY-MM-DD --output …`。比分是否完成及是否为 0–0 必须以源记录状态判断，未确认的过去比赛保持缺失。此审查与模型数据载入完全分开。
