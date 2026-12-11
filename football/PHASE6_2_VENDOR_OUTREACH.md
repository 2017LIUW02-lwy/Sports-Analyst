# Phase 6.2 供应商联系准备

**状态（2026-12-11）**：本文件整理了官方联系入口、公开条款发现和两份可直接粘贴到联系表单的英文询问。尚未提交表单、未发送邮件、未取得许可、未调用供应商 API，也未新增任何比赛数据。正式盲测仍为 **BLOCKED**。

## 1. 本轮新增的官方证据

### Stats Perform / Opta

- 官方价格与许可 FAQ 表示，其产品和方案主要面向组织客户，而非个人用户；同时说明可以按赛事、国家或数据级别定制许可。因此，个人研究者并非已被明确拒绝，但不能假设可直接购买标准个人套餐。应要求销售团队确认是否能为日本个人研究者提供英超赛程专用许可、评估许可或一次性研究授权。
- 官方联系入口要求填写联系表单，以便销售团队分配合适联系人；日文联系页面也可用。
- 官方页面：
  - https://www.statsperform.com/contact/
  - https://www.statsperform.com/ja/contact/
  - https://www.statsperform.com/faqs/stats-perform-faqs-pricing-licensing/

### Football DataCo（FDC）

- FDC 官方 About Us 页面称其管理英格兰和苏格兰职业足球联赛的数据权利，并负责官方赛事及表现数据的保护、商业化及许可分发。
- 官方 Contact 页面提供联系表单和电话 **+44 (0) 20 8157 9121**；页面未列出适用于一般数据授权询问的公开邮箱，因此不要把媒体认证邮箱误当作数据授权邮箱。
- 官方页面：
  - https://www.football-dataco.com/
  - https://www.football-dataco.com/contact

### 必须重点澄清的 FDC 条款

Stats Perform 当前公开的 FDC Key Supply Terms 页面包含以下内容：

1. 第 4 条限制 Football Data / Fixture Lists 的非编辑用途，并另行限制与 fantasy/prediction competitions、Betting Use 等相关的用途。
2. 第 14 条将许可用途与 FDC Permitted Use 关联；定义部分将 FDC Permitted Use 描述为新闻报道、分析或讨论赛事的 editorial purposes。
3. “Non-Editorial Basis”的例子包括需要付费参加的预测竞赛；另有非投注 fantasy/prediction games 的特定许可定义及条件。
4. 第 15 条提到欧盟成员国境内对 Fixture Lists 的特定处理安排。这不能直接推导出日本境内也享有相同安排。
5. 条款还提及 DataCo 可能引入 Direct Licensing Scheme，或在欧盟以外地区任命 Exclusive Sublicensee。

**本项目的个人内部概率预测、参数拟合、机器学习、历史回测和前瞻评估是否属于许可用途，公开页面没有给出明确答案。** 不应自行将其归类为 editorial，也不应推断一律禁止。必须要求 Stats Perform 和 FDC 以书面形式针对具体使用场景回答，并在必要时写入合同或许可附件。

条款原文：https://www.statsperform.com/legal/fdcterms/

## 2. 给 Stats Perform / Opta 的联系表单内容

**官方入口**：https://www.statsperform.com/contact/  
可选择日文页面：https://www.statsperform.com/ja/contact/

建议主题：**Premier League fixture-only licence for private research in Japan**

将以下内容粘贴到 Message / Enquiry 字段：

---

Hello Stats Perform team,

I am an individual researcher based in Japan. I am building a private, non-commercial football forecasting research system and would like to enquire about a licence for Premier League fixture-list data for the 2026/27 and 2027/28 seasons.

I understand from your public pricing FAQ that your solutions are generally designed for organisations, while customised licensing may be available by competition or data level. Could you confirm whether an individual researcher in Japan can obtain a fixture-only licence, a small research licence, or a limited evaluation trial? If an individual licence is not available, please advise whether there is an authorised route for this use.

The required schedule fields are stable match IDs, home and away team IDs, scheduled kickoff in UTC, source timezone, match status, actual kickoff evidence, and a timestamped history of fixture amendments, postponements, cancellations, rescheduling and ID changes.

Before any data access or payment, I need written clarification on the following:

1. Does the proposed licence cover the Premier League fixture lists for both seasons, including future fixtures and subsequent amendments? Which entity grants the underlying rights, and does the licence cover use in Japan?
2. May I retain the raw API responses, normalized fixture records, timestamped historical snapshots and local backups for private internal research? What retention and post-termination rules apply?
3. Does the licence expressly permit private statistical model fitting, parameter estimation, machine-learning training, historical backtesting and prospective evaluation of match-outcome probabilities?
4. The published FDC Key Supply Terms refer to editorial permitted use and restrict certain non-editorial, prediction-competition and betting-related uses. Would my private, non-commercial research model and personal match-probability analysis be permitted? Please distinguish internal research from a public prediction product, paid competition, betting operator or use of predictions to inform personal wagers.
5. May the data be stored in a private Google Drive account for access across my own devices, with code in a private GitHub repository? Please specify any hosting, region, access-control or cross-border processing restrictions.
6. Please provide the relevant product name or feed code, data dictionary, sample schema, update cadence, API quotas, trial terms, pricing and minimum commitment.

The system is for my own private research. I do not intend to redistribute raw data or present the system as an official Premier League or Opta product. I will not access or retain data until the applicable permissions are clear.

Thank you for your guidance.

---

## 3. 给 Football DataCo 的联系表单内容

**官方入口**：https://www.football-dataco.com/contact  
官方页面列出的电话：**+44 (0) 20 8157 9121**。建议优先使用表单，必要时电话询问应由哪个部门处理数据授权问题。

建议 Enquiry type 选择最接近 **Data licensing / Rights / Other** 的选项；若没有对应选项，选 Other 并在正文说明。

将以下内容粘贴到 Message 字段：

---

Hello Football DataCo team,

I am an individual researcher based in Japan developing a private, non-commercial football forecasting research system. I am seeking guidance on the rights and authorised supply route for Premier League fixture lists for the 2026/27 and 2027/28 seasons.

Your website explains that Football DataCo manages data rights for professional football leagues in England and Scotland and oversees the licensing and distribution of official event and performance data.

Could you please clarify:

1. Does Football DataCo directly license Premier League fixture lists and fixture amendments to individual researchers in Japan, or must I obtain them from an authorised supplier?
2. Is Stats Perform / Opta currently authorised to license the relevant Premier League fixture-list data for use and storage in Japan? If an exclusive sublicensee or another direct licensing route applies outside the EU, please identify the correct licensing party.
3. Do the relevant rights cover stable match IDs, scheduled UTC kickoff, actual kickoff evidence, match status, postponements, rescheduling, cancellations, ID changes and timestamped amendment history?
4. Would a licence be available for private, non-commercial internal research, including statistical model fitting, machine-learning training, historical backtesting and prospective evaluation of match-outcome probabilities? If any of these uses are restricted, please identify the relevant terms.
5. May an individual researcher retain raw responses, normalized records, dated snapshots and backups in Japan, including a private Google Drive account used only for personal access across devices?
6. Could you provide the applicable licence terms, authorised supplier details, pricing or minimum requirements, and the correct contact for an individual research enquiry?

The project is private and non-commercial. I do not intend to redistribute raw fixture data or claim official endorsement. I would like to confirm the rights before accessing or retaining any data.

Thank you for your assistance.

---

## 4. 收到回复后的准入判断

| 供应商回复 | 项目处理 |
|---|---|
| 明确允许日本个人内部存储、模型拟合、回测和前瞻评估 | 进入合同/许可逐条审查，再设计小规模试采 |
| 允许查看或 API 查询，但不允许保存原始响应或历史快照 | 不满足本项目的可审计要求；询问能否增加留存授权 |
| 允许内部研究，但不明确 ML 或参数拟合 | 继续暂停真实数据拟合，要求补充书面解释 |
| 只允许 editorial 或公开内容用途 | 不默认适用于私人模型；要求明确的书面例外或另寻数据源 |
| 不向个人授权 | 询问是否有个人研究例外、机构赞助/学校渠道或授权经销商 |
| 回复含糊、只给营销介绍或 API 文档 | 不视为授权通过 |

## 5. 当前项目状态

- 两个官方联系入口和公开条款已核查。
- 两份联系表单正文已准备。
- **表单尚未提交**；需要用户填写真实姓名和可接收回复的邮箱。
- 没有假设任何公开邮箱为许可部门地址。
- 未发送邮件、未提交表单、未购买服务、未访问受限数据。
- 正式盲测仍为 **BLOCKED**；正式登记和预测数不变。

收到回复后，先审查许可范围，再决定是否进入本地最小化试采。不得因拿到 API Key 或成功返回数据就自动视为获得模型训练、历史留存或跨设备云存储许可。
