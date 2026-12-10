# 市场基准许可与全场次覆盖研究

## 市场数据许可

项目已有 Football-Data.co.uk 的五份私人英超 CSV 及上传校验记录。项目来源清单记录了个人投注或学术研究用途、限制自动下载频率，以及商业或 AI 数据训练用途的限制。自动化市场比较、AI 辅助分析和统计拟合的授权范围尚未核实。此次仅查看目录元数据和旧来源记录。

待取得授权后，按联赛、赛季、原始日期、有序主客队与人工审定的别名作精确连接。对无法连接的日期、别名、冲突和重复分别计数。先在 Phase 3 的 1,100 场共同测试样本内报告市场与模型成绩，再另列全 1,140 场市场覆盖。保留原始模型概率。对完整、有限且大于 1 的十进制赔率三元组进行比例去水。AvgH/D/A 作为非收盘市场平均快照，非开盘即时报价。AvgCH/CD/CA 作为较晚时点的收盘市场参考。文件没有逐场精确采集时刻，市场与模型也不视为独立信号。禁止用测试集优化市场概率。

## 扩展历史和日期核验

只使用原固定 OpenFootball football.json 提交 `e0819dc1af0f2e38c95e7c402529725d16316b71` 和 OpenFootball england 的 CC0 提交 `c889666310d4b0197d5e74a3a2d0946b78473fbc`。用 `phase4_data.py` 从 Git 对象读取，写入来源 URL、提交、SHA-256、原始场次和双循环质量统计。球队名以与 Phase 2 相同的规则标准化。2016/17 和 2017/18 英冠 JSON 缺失，使用同项目的完整 CC0 文本。英冠季后赛仅按源标记排除。2019/20 JSON 日期存在年份错误。先逐一确认两份来源的有序主客队键及全场比分完全相同，再使用有正确星期和年的文本日期，保留 JSON 原日期与修正清单。

新增测试季为 2015/16 至 2022/23。每轮验证为前一赛季，选参只用验证季最接近前 60% 合格场次的整日边界内比赛。固定 1,095 天窗口、至少 200 场和双方各至少 10 次英超出场。同日结果排除。三个模型从预设网格 `0, .00385, .0075` 以验证 Log Loss 各自选参，Elo 使用既有网格。此为八季历史扩展方案，直接报告原始概率。Phase 3 的九项网格、温度及三季输出保留原状。

## 低样本方法

0、3、5、10 场门槛用同一原始 Elo 评价，分别报告新增比赛和每个门槛的可覆盖样本。未出场球队的 Elo 初始为 1500。进球模型仍要求双方各至少 10 场。以下方案均只用预测日以前的数据。

- 联赛均值先验为 1500。新晋升球队通过上季英冠参赛、上季未参加英超及当前英超赛程的已知身份识别。
- 晋升先验格点为 1500 减 70、120 或 170 分。英冠转移以同级常规赛 Elo 和 1500 的差乘 .25 或 .5，再减晋升偏移，避免把两个级别的同数值直接等同。英冠 Elo 固定 K=20、主场=50、平局权重=.6，同日批量更新。
- 低样本 Elo 向适用先验收缩，权重通过 5 或 10 场等效历史与实有英超出场次数计算。历史达到 10 场时沿用原 Elo。每轮各先验族及回退路线只在验证前段低样本比赛上以 Log Loss 选择。验证前段无低样本时按预设顺序使用频率基准。
- 原三轮验证严格复用 Phase 3 原始进球模型概率。在历史不足的场次专用一条已锁定的回退路线，输出 `low_sample` 标记。既有预测完全保留，逐场只使用一个预测器。更早的独立扩展另行报告完整样本、稀疏样本和配对周区块区间。

## 运行

从仓库根目录运行，传入包含已固定 Git 对象的两个 OpenFootball 本地仓库。输出目录必须是仓库外新目录。私有逐场数据和数据库均不进入 Git。

```bash
python_bin=/workspace/.sports-analyst/venv/bin/python
out=$(mktemp -d /tmp/football-phase4.XXXXXXXX)
MPLCONFIGDIR="$out/matplotlib" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 "$python_bin" -B \
  football/backtest_phase4_extended.py --json-repository /path/to/football.json \
  --companion-repository /path/to/england --output "$out/extended" --workers 3
"$python_bin" -B football/backtest_phase4_coverage.py --json-repository /path/to/football.json \
  --companion-repository /path/to/england --baseline-db /path/to/openfootball.sqlite3 \
  --phase3-predictions /path/to/phase3/predictions.csv --output "$out/coverage"
MPLCONFIGDIR="$out/matplotlib" OPENBLAS_NUM_THREADS=1 "$python_bin" -B -m unittest discover -s football/tests -v
```
