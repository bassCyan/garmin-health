# Garmin Health Weekly

把佳明手表每天的身体数据自动存下来，**每周日生成一份中文健康周报发到邮箱**，并做「生活事件 ↔ 身体指标」的关联分析。

> Garmin Connect 能看单日数字，但看不了趋势、看不了异常、更看不了「我做的哪些事影响了我」。这个项目把数据攒起来自己算。

---

## 它能给你什么

一封每周日的邮件，包含：

| 模块 | 说明 |
|---|---|
| 本周摘要 | 2–3 句话概括这周身体状态 |
| 关键趋势 | 本周均值 vs 近 28 天基线，涨跌幅最大的几个指标 |
| 异常提醒 | 某天某指标偏离基线 **超过 2σ** 才会出现在这里 |
| 生活事件关联 | 喝酒 / 晚睡 / 运动……哪些日子跟你的 HRV、睡眠、静息心率有差异 |
| 建议 | 2–3 条可执行建议 |

监控指标：静息心率、HRV、睡眠时长、深睡时长、睡眠评分、平均压力、身体电量（峰/谷）、血氧、步数、训练准备度。

---

## 一个关键设计：**统计归 Python，叙事归大模型**

这是整个项目里最值得说的一点。

常见做法是把原始数据整个丢给 LLM 让它写报告——但 LLM 会算错均值、编造趋势。

所以这里的分工是：

- **`analyze.py`** 在 Python 里算完所有东西：28 天滑动基线、标准差、z-score 异常检测、环比趋势、Cohen's d 效应量。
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
     │              life_events 表 ◄── log_event.py（手动记一笔）
     ▼                    │
analyze.py ◄──────────────┘
     │  基线 / 异常 / 趋势 / 关联
     ▼
report.py ──► DeepSeek API ──► 中文 Markdown 周报
     │
     ▼
emailer.py ──► QQ 邮箱 SMTP ──► 你的收件箱
```

---

## 文件结构

```
garmin-health/
├── 记录生活.bat          # 双击入口：交互式记录生活事件（Windows）
├── log_event.py          # 生活事件命令行工具
├── run_daily.py          # 每日同步脚本（定时任务用）
├── run_weekly.py         # 每周完整流程：拉数 → 分析 → 周报 → 发信
├── config.example.json   # 配置模板，复制成 config.json 再填
├── requirements.txt
├── src/
│   ├── db.py             # SQLite 建表与读写
│   ├── garmin_fetch.py   # 登录 Garmin + 逐日拉取各指标
│   ├── analyze.py        # 基线、2σ 异常、趋势、生活事件关联
│   ├── report.py         # 分析结果 → DeepSeek → Markdown 周报
│   ├── emailer.py        # QQ 邮箱 SMTP，正文 HTML + .md 附件
│   ├── life_events.py    # 生活记录 CSV 模板的生成与导入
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
  // 你的常态行为。每天都有的事不算"事件"，分析时直接跳过
  "habits": ["咖啡", "打游戏", "学习"],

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

> ⚠️ `config.json` 是**明文密码**，已写进 `.gitignore`。别提交，别传给别人。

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

## 记录生活事件

这是唯一需要手动做的事，而且**只记"和平时不一样"的日子**。

常态（每天必喝咖啡、每晚打游戏之类）写进 `config.json` 的 `habits`，分析时会自动忽略——否则「天天都做的事」和「不做的日子」根本没法对比。

**双击 `记录生活.bat`**，按数字选事件类型，日期输 `0/1/2`（今天/昨天/前天），备注可跳过。

命令行版：

```bash
python log_event.py 喝酒 --date 昨天 --note "喝了两杯"
python log_event.py --list      # 看已记录
```

事件类型：喝酒 / 喝奶茶 / 晚睡 / 高强度学习 / 运动 / 小聚会 / 大聚会 / 没打游戏 / 其他

**关联分析只在该事件积累 ≥4 天后才输出结论**，效应量 Cohen's d < 0.3 的差异直接丢弃——样本太少的"发现"都是噪声。

---

## CLI 命令一览

```bash
python -m src.main test        # 连通性测试：登录 + 拉一天
python -m src.main fetch [N]   # 拉最近 N 天入库（默认 7）
python -m src.main template    # 生成本周生活记录 CSV 模板
python -m src.main import      # 导入已填好的 CSV
python -m src.main report      # 分析并生成周报
python -m src.main send        # 把最近一份周报发到邮箱
python -m src.main all         # 一键：fetch + report + send
```

---

## 已知限制

**1. 用的是社区逆向库，不是官方 API。**
Garmin 不提供个人开发者 API，`garminconnect` 靠逆向网页端接口工作。Garmin 改接口时会断，第一反应应该是升级库，而不是改代码。

**2. 国区账号要显式指定。**
`is_cn: true` 走 `connect.garmin.cn`，登录流程和国际站不同。0.3.6 之前的版本在国区有登录 bug。

**3. 相关不等于因果。**
「喝酒那几天 HRV 低 12%」只能说明两者同时出现，不能说明喝酒导致了它。报告里会明写这句，请不要当诊断用。

**4. 不是医疗建议。**
所有输出都是对数据的描述性统计。身体有问题请去医院。

**5. 数据量决定价值。**
前 3–4 周只有趋势，基线（28 天窗口）和生活事件样本都不够，看不到关联结论。这是正常的。

---

## License

MIT
