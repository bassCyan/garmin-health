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
    """组装给 DeepSeek 的结构化 prompt。

    只喂已经算好的结论，不喂原始数据——LLM 没有算错的机会。
    """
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

    section.append("\n【统计偏离】（已做 Benjamini-Hochberg 多重比较校正）")
    n_dev, n_tests = w.get("deviation_total", 0), w.get("test_total", 0)
    if w["anomalies"]:
        section.append(
            f"本周做了 {n_tests} 次检验，其中 {n_dev} 项偏离基线 >2σ，"
            f"校正后保留 {len(w['anomalies'])} 项："
        )
        section.append("\n".join(f"- {a['note']}" for a in w["anomalies"]))
    elif n_dev:
        section.append(
            f"本周做了 {n_tests} 次检验，有 {n_dev} 项偏离基线 >2σ，"
            f"但均未通过校正，视为偶然波动，不值得关注。"
        )
    else:
        section.append(f"本周做了 {n_tests} 次检验，无偏离。")

    section.append("\n【趋势】本周均值 vs 基线：")
    section.append("\n".join(f"- {t['metric_cn']} {t['direction']} {abs(t['pct'])}%（{t['week_avg']} vs 基线 {t['baseline']}）" for t in w["trends"]) if w["trends"] else "- 无明显变化")

    section.append("\n【状态最差的一天】")
    wd = w.get("worst_day")
    section.append(f"- {wd['note']}" if wd else "- 本周无明显低谷")

    section.append("\n【工作日 vs 周末】近28天对比（效应量≥0.5才列出）：")
    section.append(
        "\n".join(f"- {c['note']}" for c in w["weekday_weekend"])
        if w.get("weekday_weekend") else "- 差异不显著或样本不足"
    )

    prompt = (
        "你是一位运动健康数据分析师。请根据以下**已经计算好**的统计结果写一份中文周报，用 Markdown 格式。\n"
        "周报需包含：\n"
        "1. 本周身体状态摘要（2-3句）\n"
        "2. 关键趋势（较基线变化最明显的指标）\n"
        "3. 本周最需要恢复的一天（若有，说明当天哪几项指标同时走弱）\n"
        "4. 作息节律（工作日与周末的差异说明了什么，例如是否存在'周末补觉'）\n"
        "5. 统计偏离（如有，说明这是统计意义上的偏离，不是健康诊断）\n"
        "6. 2-3条可执行的建议\n"
        "语气：客观、温和、不说教。开头标注：'本报告为数据统计观察，非医疗建议。'\n"
        "严格只使用上面给出的数字，不要自行推算或编造数据中没有的结论。\n"
        "不要用'超标''异常''警告'这类医疗口吻，用'偏离''高于/低于你的平时水平'。\n"
        "数据如下：\n" + "\n".join(section)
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
