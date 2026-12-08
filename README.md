# Garmin Health Weekly

把佳明手表每天的身体数据自动存下来，**每周日生成一份中文健康周报发到邮箱**。

> Garmin Connect 能看单日数字，但看不了趋势、看不了异常、更看不了「我这周跟平时有什么不一样」。这个项目把数据攒起来自己算。

**设计原则：零输入。** 你不需要每天记录任何东西，装好、挂上定时任务，剩下的它自己跑。所有结论都从手表数据本身推出来。

---

## 它能给你什么

一封每周日的邮件：

| 模块 | 说明 |
|---|---|
| 本周摘要 | 2–3 句话概括这周身体状态 |
| 关键趋势 | 本周均值 vs 近 28 天基线，涨跌幅最大的几个指标 |
| **最需要恢复的一天** | 把各指标偏离基线的不良程度累加，指出本周状态最差的那天 |
| **作息节律** | 工作日 vs 周末对比，自动识别「周末补觉」「周末反而更累」这类模式 |
| 统计偏离 | 某天某指标偏离基线 **超过 2σ**，**且通过多重比较校正**才会出现在这里 |
| 建议 | 2–3 条可执行建议 |

监控指标（11 项）：静息心率、HRV、睡眠评分、睡眠时长、深睡时长、平均压力、身体电量（峰/谷）、血氧、步数、训练准备度。

> 训练准备度在 Forerunner 255 这类表款上恒为空，会自动跳过，不影响其余指标。

---

## 一个关键设计：**统计归 Python，叙事归大模型**

这是整个项目里最值得说的一点。

常见做法是把原始数据整个丢给 LLM 让它写报告——但 LLM 会算错均值、编造趋势。

所以这里的分工是：

- **`analyze.py`** 在 Python 里算完所有东西：28 天滑动基线、标准差、z-score 异常检测、环比趋势、Cohen's d 效应量、按星期几分组对比。
- **`report.py`** 只把**已经算好的数字**打包成 prompt 交给 DeepSeek，让它负责写成通顺的中文。

LLM 拿到的是「HRV 本周均值 48.2，基线 55.1，下降 12.5%」这样的结论，而不是一堆原始记录。它没有算错的机会，只有写得好看不好看的区别。

---

## 架构

```
Garmin Connect
     │  garminconnect（社区逆向 OAuth2）
     ▼
garmin_fetch.py ──► SQLite（data/garmin.db）
     │                    │
     │                    ▼
     │              analyze.py
     │   基线 / 2σ 异常 / 趋势 / 工作日vs周末 / 最差一天
     │                    │
     ▼                    ▼
     └────────────► report.py ──► DeepSeek API ──► 中文 Markdown 周报
                                                     │
                                                     ▼
                                          emailer.py ──► QQ 邮箱 SMTP
```

---

## 文件结构

```
garmin-health/
├── run_daily.py          # 每日同步脚本（定时任务用）
├── run_weekly.py         # 每周完整流程：拉数 → 分析 → 周报 → 发信
├── config.example.json   # 配置模板，复制成 config.json 再填
├── requirements.txt
├── src/
│   ├── db.py             # SQLite 建表与读写
│   ├── garmin_fetch.py   # 登录 Garmin + 逐日拉取各指标
│   ├── analyze.py        # 基线、2σ 异常、趋势、作息节律、最差一天
│   ├── report.py         # 分析结果 → DeepSeek → Markdown 周报
│   ├── emailer.py        # QQ 邮箱 SMTP，正文 HTML + .md 附件
│   └── main.py           # CLI 入口
└── data/                 # 自动创建，已 gitignore（含个人健康数据）
    ├── garmin.db
    └── weekly_report.md
```

---

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

需要 Python 3.10+（项目在 3.12 上开发）。

### 2. 配置

```bash
cp config.example.json config.json
```

然后填 `config.json`：

```jsonc
{
  "garmin": {
    "email": "你的佳明账号",
    "password": "你的佳明密码",
    "is_cn": true,          // 国区账号（connect.garmin.cn）填 true
    "auth_domain": "garmin.cn"
  },

  "deepseek": {
    "api_key": "sk-xxxx",   // https://platform.deepseek.com
    "base_url": "https://api.deepseek.com",
    "model": "deepseek-chat"
  },

  "email": {
    "smtp_host": "smtp.qq.com",
    "smtp_port": 465,
    "sender": "你的QQ邮箱",
    "auth_code": "QQ邮箱授权码",   // 不是登录密码，在 QQ 邮箱设置里生成
    "recipient": "收件邮箱"
  }
}
```

> ⚠️ `config.json` 是**明文密码**，已写进 `.gitignore`。别提交，打包发给别人前记得删掉。

### 3. 验证连通

```bash
python -m src.main test
```

能打印出今天的 HR / HRV / 睡眠 / 压力，就说明账号和数据链路都通了。

### 4. 手动跑一次

```bash
python -m src.main fetch 30    # 先拉 30 天，让基线有样本
python -m src.main report      # 生成周报，存 data/weekly_report.md
python -m src.main send        # 发到邮箱
```

### 5. 挂定时任务

**Windows（PowerShell，管理员）：**

```powershell
$py = "C:\path\to\python.exe"
$dir = "C:\path\to\garmin-health"

# 每天 08:00 同步数据
schtasks /create /tn "GarminHealth-DailySync" /tr "`"$py`" `"$dir\run_daily.py`"" /sc daily /st 08:00 /rl highest
# 每周日 20:00 生成并发送周报
schtasks /create /tn "GarminHealth-WeeklyReport" /tr "`"$py`" `"$dir\run_weekly.py`"" /sc weekly /d SUN /st 20:00 /rl highest
```

**Linux / macOS（crontab）：**

```cron
0 8 * * *   cd /path/to/garmin-health && python run_daily.py
0 20 * * 0  cd /path/to/garmin-health && python run_weekly.py
```

---

## CLI 命令一览

```bash
python -m src.main test        # 连通性测试：登录 + 拉一天
python -m src.main fetch [N]   # 拉最近 N 天入库（默认 7）
python -m src.main report      # 分析并生成周报
python -m src.main send        # 把最近一份周报发到邮箱
python -m src.main all         # 一键：fetch + report + send
```

---

## 分析是怎么做的

**基线**：每项指标取最近 28 天的均值 μ 和标准差 σ，作为"你的正常范围"。样本不足的指标自动跳过。

**统计偏离**：某天某项指标的 z-score `(v-μ)/σ` 绝对值 > 2 先算候选，再做 **Benjamini-Hochberg 多重比较校正**（q = 0.05）。

这一步不能省。每周要对「指标 × 天数」做几十次 z 检验，单次 2σ 的误报率约 4.55%，不校正的话**期望每周凭空冒出 3 个"偏离"**。BH 用总检验次数当分母收紧阈值——实测上周做了 49 次检验，5 个候选，校正后只剩 2 个。

另外，「偏离」是**统计意义**上的，不是健康意义上的。某天睡了 5 小时，睡眠时长当然会偏离基线，这不叫生病。

**趋势**：本周均值对比基线，变化 < 1% 直接忽略。

**工作日 vs 周末**：按日期里的星期分组，取最近 28 天。用 Cohen's d 衡量效应量，|d| < 0.5 不写进报告——样本够大但差异很小的情况不应该占篇幅。

**最需要恢复的一天**：把每天各指标的偏离统一成"越大越糟"的方向（HRV 降低 = 糟，压力升高 = 糟），累加超过 0.5σ 的项，得分最高的那天就是本周低谷。

---

## 已知限制

**1. 用的是社区逆向库，不是官方 API。**
Garmin 不提供个人开发者 API，`garminconnect` 靠逆向网页端接口工作。Garmin 改接口时会断，第一反应应该是升级库，而不是改代码。

**2. 国区账号要显式指定。**
`is_cn: true` 走 `connect.garmin.cn`，登录流程和国际站不同。

**3. 相关不等于因果。**
报告描述的是数据之间的共变关系，不能说明因果关系。睡不好和 HRV 低同时出现，不代表前者导致后者。

**4. 不是医疗建议。**
所有输出都是对数据的描述性统计。身体有问题请去医院。

**5. 数据量决定价值。**
前 3–4 周只有趋势，基线窗口和生活样本都不够，「工作日 vs 周末」这类对比也出不来。这是正常的。

**6. 手表不戴 = 没有数据。**
某天全部指标为空的行会被自动跳过，不影响统计，但当周样本会变少。

---

## License

MIT
