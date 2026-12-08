"""报告层：把分析结果整理成结构化文本 → DeepSeek API → 中文 Markdown 周报。

统计已在 analyze.py 算好，这里只发数据给 LLM 做叙事，避免 LLM 算错数。
"""
import json
from pathlib import Path

import requests

from .garmin_fetch import load_config

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.json"


def _fmt_day(rows: list[dict]) -> str:
    lines = []
    for r in rows:
        parts = [
            r.get("date"),
            f"静息心率{r.get('resting_hr')}",
            f"HRV{r.get('hrv_avg')}",
            f"睡眠{r.get('sleep_hours')}h/深睡{r.get('deep_sleep_hours')}h/评分{r.get('sleep_score')}",
            f"压力{r.get('stress_avg')}",
            f"电量{r.get('body_battery_low')}-{r.get('body_battery_high')}",
            f"血氧{r.get('spo2_avg')}%",
            f"步数{r.get('steps')}",
            f"训练准备度{r.get('training_readiness')}",
        ]
        lines.append(" | ".join(parts))
    return "\n".join(lines)


def build_prompt(analysis: dict) -> str:
    """组装给 DeepSeek 的结构化 prompt。"""
    w = analysis
    section = []

    section.append("【每日数据】")
    section.append(_fmt_day(w["week_rows"]))

    section.append("\n【基线】近28天均值/标准差：")
    if w["baseline"]:
        for k, b in w["baseline"].items():
            section.append(f"- {k}: {b['mean']} ± {b['std']} (n={b['n']})")
    else:
        section.append("- 基线样本不足")

    section.append("\n【异常】偏离基线>2σ：")
    section.append("\n".join(f"- {a['note']}" for a in w["anomalies"]) if w["anomalies"] else "- 无")

    section.append("\n【趋势】本周均值 vs 基线：")
    section.append("\n".join(f"- {t['metric_cn']} {t['direction']} {t['pct']}%（{t['week_avg']} vs 基线 {t['baseline']}）" for t in w["trends"]) if w["trends"] else "- 无明显变化")

    section.append("\n【生活记录】")
    if w["events"]:
        section.append("\n".join(f"- {e['date']} {e['event_type']} {e.get('start_time') or ''}-{e.get('end_time') or ''} {e.get('note') or ''}" for e in w["events"]))
    else:
        section.append("- 本周未记录")

    section.append("\n【生活事件关联分析】")
    if w["correlations"]:
        section.append("\n".join(f"- {c['note']}" for c in w["correlations"]))
    else:
        section.append("- 样本不足或无显著关联")

    habits = load_config().get("habits", [])
    habit_note = f"\n用户常态习惯（每天都做，不作为异常关注）：{ '、'.join(habits) if habits else '无' }。\n"

    prompt = (
        "你是一位运动健康数据分析师。请根据以下数据写一份**中文周报**，用 Markdown 格式。\n"
        "周报需包含：\n"
        "1. 本周身体状态摘要（2-3句）\n"
        "2. 关键趋势（较基线上升/下降最明显的指标）\n"
        "3. 异常提醒（如有）\n"
        "4. 生活事件关联（如果有，指出哪些日常行为与HRV/睡眠/压力相关，并注明'相关不等于因果'）\n"
        "5. 2-3条可执行的建议\n"
        "语气：客观、温和、不说教。开头标注：'本报告为数据统计观察，非医疗建议。'\n"
        "不要编造数据中没有的结论。\n"
        + habit_note
        + "数据如下：\n" + "\n".join(section)
    )
    return prompt


def generate_report(analysis: dict) -> str:
    cfg = load_config()
    ds = cfg["deepseek"]
    prompt = build_prompt(analysis)

    resp = requests.post(
        f"{ds['base_url'].rstrip('/')}/chat/completions",
        headers={
            "Authorization": f"Bearer {ds['api_key']}",
            "Content-Type": "application/json",
        },
        json={
            "model": ds.get("model", "deepseek-chat"),
            "messages": [
                {"role": "system", "content": "你是运动健康数据分析助手，用简洁中文输出。"},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.7,
            "max_tokens": 1500,
        },
        timeout=120,
    )
    resp.raise_for_status()
    data = resp.json()
    return data["choices"][0]["message"]["content"].strip()


def build_md(analysis: dict, narrative: str) -> str:
    """组合最终 Markdown 周报（头部 + LLM 叙事）。"""
    header = (
        f"# Garmin 健康周报\n\n"
        f"**周期**：{analysis['week_start']} ~ {analysis['week_end']}\n\n"
        f"> 本报告为数据统计观察，非医疗建议。\n\n---\n\n"
    )
    return header + narrative
