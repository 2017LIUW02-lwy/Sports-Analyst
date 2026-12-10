# 英超历史数据库

原始数据来自 Football-Data.co.uk，由私人 Google Drive 保存。导入清单记录 Drive 文件 ID、来源链接、上传校验报告、联赛、赛季、预期字节数、SHA-256、字段数和比赛数。当前版本支持英超 `E0`，每赛季每组有序主客队对应一场联赛比赛。

## 导入

新聊天需要访问私人数据目录的 Google Drive 授权。使用仓库中的 [导入登记清单](import-manifest.json) 和 [质量审计记录](quality-report.json) 重建数据库。

1. 在 Drive 中按清单的 `source_directory` 定位目录，进入每个 `season` 子目录，按 `filename` 查找对应文件。上传校验报告位于 `Sports-Analyst-Data/football/manifests/`，名称见 `verification_report_name`。
2. 对五份文件的 Drive 链接调用连接器的普通文本 `fetch`（`download_raw_file=false`）。将返回的完整 `content` 按 UTF-8 编码写入仓库之外的独立暂存目录，保留原有 BOM 与换行。遇到截断或哈希不符时停止导入。
3. 在暂存目录复制一份登记清单作为运行清单。用连接器查得的实际链接填写顶层 `verification_report`，在每条 `files` 记录中补充 `drive_file_id` 和 `drive_url`。仓库内的登记清单保留原始哈希和目录定位信息，私人 Drive 文件标识仅写入运行清单。
4. 在仓库根目录运行以下命令，将路径替换为当前暂存目录中的文件。导入器使用 Python 标准库和支持 STRICT 表、JSON 函数的 SQLite（建议 SQLite 3.38 或以上）。

```bash
/workspace/.sports-analyst/venv/bin/python football/import_history.py \
  --manifest /path/to/import-manifest.json \
  --csv-dir /path/to/verified-csv-directory \
  --database /path/to/football-history.sqlite3 > /path/to/quality-report.json
```

脚本从暂存文件读取原始字节并逐份校验 SHA-256 和字节数。校验和解析完成后，批次在一个 SQLite 写事务中导入。用相同清单重跑时会核对已存的元数据、字段定义和比赛记录，原样保留已导入的数据。重复赛程、文件冲突和校验失败会使导入失败。质量报告还列出各源字段的空值数量。统计或赔率字段中的空字符串沿用源记录。

## 表

| 表 | 键与字段 |
|---|---|
| `source_files` | `drive_file_id` 为主键。其余字段为 `provider`、`drive_url`、`verification_report`、`filename`、`sha256`、`byte_count`、`league`、`season`、`match_count`。 |
| `source_fields` | 主键为 `drive_file_id, ordinal`。按文件记录从 1 开始的原始列位置、精确列名 `name` 和类别 `category`，便于追踪赛季之间的列差异。 |
| `matches` | `match_id` 为主键，由联赛、赛季、去除首尾空白并统一大小写的有序主客队组成 JSON 后计算 SHA-256。保留 `league`、`season`、`source_date`、`source_time`、`match_date`、`home_team`、`away_team`、整数 `home_goals`、整数 `away_goals`、`result`、`drive_file_id`、`source_record` 和 `raw_values`。 |

`source_record` 是 CSV 表头后的逻辑记录序号，从 1 开始计数，包含被跳过的全空记录所占的序号。日期和时间保留源字符串，`match_date` 另存 ISO 日期用于排序。时区待确认。赛果使用 `H`（主胜）、`D`（平局）、`A`（客胜）。`raw_values` 是按源列顺序保存的 JSON 字符串数组，含核心字段、空字符串及赛季特有列。

## 查询视图

| 视图 | 内容 |
|---|---|
| `match_fields` | 展开每场比赛的完整原始字段，提供 `match_id`、`league`、`season`、`drive_file_id`、`source_record`、`ordinal`、`name`、`category`、`raw_value`。 |
| `match_statistics` | 半场比分与赛果（`HTHG`、`HTAG`、`HTR`）、裁判及主客队射门、射正、犯规、角球和红黄牌字段。 |
| `match_betting_markets` | 当前已验证的五份英超文件中的赔率和让球盘口。值以原始文本表示，字段是否存在由该赛季的 `source_fields` 决定。 |

```sql
SELECT season, COUNT(*) AS matches
FROM matches
GROUP BY season
ORDER BY season;

SELECT name, raw_value
FROM match_betting_markets
WHERE match_id = :match_id
ORDER BY ordinal;
```

数据库、暂存 CSV 和导入报告仅用于本次获准的数据建设。模型训练前须另行确认数据提供方的适用权限。

## 自动化测试

```bash
/workspace/.sports-analyst/venv/bin/python -B -m unittest discover -s football/tests -v
```

测试使用合成记录，覆盖重复导入、同字节数篡改、必需列缺失、记录列数不足、赛季特有字段、重复赛程和事务回滚。
