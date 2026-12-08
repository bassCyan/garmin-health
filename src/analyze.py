"""分析层：基线、异常检测、趋势、生活事件关联。

统计全部在 Python 里算，DeepSeek 只负责叙事。相关≠因果，输出会注明。
"""
import math
from datetime import date, timedelta
from statistics import mean, stdev

from . import db

# 关注的指标及中文名（用于报告）
METRICS = [
    ("resting_hr", "静息心率"),
    ("hrv_avg", "HRV(心率变异性)"),
    ("sleep_hours", "睡眠时长"),
    ("deep_sleep_hours", "深睡时长"),
    ("stress_avg", "平均压力"),
    ("body_battery_high", "身体电量(峰值)"),
    ("body_battery_low", "身体电量(谷值)"),
    ("spo2_avg", "血氧"),
    ("steps", "步数"),
    ("training_readiness", "训练准备度"),
]

# 注意：并非所有指标"越高越好"，标注方向
BETTER_HIGHER = {
    "hrv_avg", "sleep_hours", "deep_sleep_hours", "body_battery_high",
    "spo2_avg", "steps", "training_readiness", "sleep_score",
}
BETTER_LOWER = {"resting_hr", "stress_avg"}


def _num(x):
    return None if x is None else float(x)


def compute_baseline(rows: list[dict]) -> dict:
    """对每项指标算 均值 ± 标准差（有足够样本时）。"""
    base = {}
    for key, _ in METRICS:
        vals = [_num(r.get(key)) for r in rows]
        vals = [v for v in vals if v is not None]
        if len(vals) >= 3:
            avg = mean(vals)
            sd = stdev(vals) if len(vals) >= 2 else 0.0
            base[key] = {"mean": round(avg, 2), "std": round(sd, 2), "n": len(vals)}
    return base


def detect_anomalies(week_rows: list[dict], baseline: dict, z_threshold: float = 2.0) -> list[dict]:
    """偏离基线 > 2σ 的日期-指标组合。"""
    out = []
    for r in week_rows:
        d = r["date"]
        for key, cn in METRICS:
            b = baseline.get(key)
            if not b or b.get("n", 0) < 7:
                continue  # 基线样本太少不算异常
            v = _num(r.get(key))
            if v is None or b["std"] == 0:
                continue
            z = (v - b["mean"]) / b["std"]
            if abs(z) > z_threshold:
                direction = "高" if z > 0 else "低"
                out.append({
                    "date": d, "metric": key, "metric_cn": cn,
                    "value": round(v, 1), "baseline": b["mean"],
                    "z": round(z, 2), "direction": direction,
                    "note": f"{cn} {direction}（{round(v,1)} vs 基线 {b['mean']}，偏离 {round(abs(z),1)}σ）",
                })
    return out


def compute_trends(week_rows: list[dict], baseline: dict) -> list[dict]:
    """本周均值 vs 基线，输出方向与幅度。"""
    trends = []
    for key, cn in METRICS:
        vals = [_num(r.get(key)) for r in week_rows]
        vals = [v for v in vals if v is not None]
        b = baseline.get(key)
        if not vals or not b:
            continue
        week_avg = mean(vals)
        if b["mean"] == 0:
            continue
        pct = (week_avg - b["mean"]) / b["mean"] * 100
        direction = "上升" if pct > 0 else "下降"
        if abs(pct) < 1:
            continue
        trends.append({
            "metric": key, "metric_cn": cn,
            "week_avg": round(week_avg, 2), "baseline": b["mean"],
            "pct": round(pct, 1), "direction": direction,
        })
    return trends


def _cohen_d(g1: list, g2: list) -> float:
    """简易效应量。"""
    if len(g1) < 2 or len(g2) < 2:
        return 0.0
    sp = math.sqrt(((len(g1) - 1) * stdev(g1) ** 2 + (len(g2) - 1) * stdev(g2) ** 2) / (len(g1) + len(g2) - 2))
    if sp == 0:
        return 0.0
    return (mean(g1) - mean(g2)) / sp


# 用户常态行为：几乎每天都有，不算"事件"，关联分析忽略（从 config 读取）
DEFAULT_HABITS = ["咖啡", "打游戏"]


def correlate_life_events(metrics: list[dict], events: list[dict], min_n: int = 4) -> list[dict]:
    """生活事件关联：有某类事件的日子 vs 没有，对比 HRV/睡眠/静息心率。

    仅当有事件的日子数 >= min_n 才输出结论。n 太小只提示需积累。
    常态事件（每天都有，如咖啡/打游戏）不参与对比。
    """
    # 有事件的日子（去重，可能一天多条）
    event_days = {}
    for e in events:
        event_days.setdefault(e["date"], []).append(e["event_type"])
    has_event = {d: sorted(set(types)) for d, types in event_days.items()}
    no_event_days = [r["date"] for r in metrics if r["date"] not in has_event]

    # 常态事件（几乎每天都有）不参与对比，避免无意义的"天天打游戏 vs 不打"
    from .garmin_fetch import load_config
    try:
        habits = load_config().get("habits", []) or DEFAULT_HABITS
    except Exception:
        habits = DEFAULT_HABITS

    out = []
    for etype in sorted({t for types in has_event.values() for t in types}):
        if etype in habits:
            continue
        event_rows = [r for r in metrics if etype in has_event.get(r["date"], [])]
        if len(event_rows) < min_n:
            out.append({
                "event_type": etype, "n": len(event_rows),
                "insufficient": True,
                "note": f"「{etype}」样本仅 {len(event_rows)} 天，需再积累（≥{min_n} 天才对比）。",
            })
            continue
        for key in ["hrv_avg", "sleep_hours", "deep_sleep_hours", "resting_hr", "stress_avg"]:
            cn = dict(METRICS).get(key, key)
            g1 = [_num(r.get(key)) for r in event_rows if _num(r.get(key)) is not None]
            g2 = [_num(r.get(key)) for r in metrics if r["date"] in no_event_days and _num(r.get(key)) is not None]
            if not g1 or not g2:
                continue
            d_cohen = _cohen_d(g1, g2)
            if abs(d_cohen) < 0.3:
                continue  # 差异太小不写
            diff = mean(g1) - mean(g2)
            out.append({
                "event_type": etype, "n": len(event_rows), "metric": key, "metric_cn": cn,
                "with_avg": round(mean(g1), 2), "without_avg": round(mean(g2), 2),
                "diff": round(diff, 2), "cohen_d": round(d_cohen, 2),
                "note": f"有「{etype}」的日子 {cn} 平均 {round(mean(g1),1)} vs 无事件日 {round(mean(g2),1)}，"
                        f"差异 {round(diff,1)}（效应量 {round(d_cohen,2)}）。注：相关≠因果。",
            })
    return out


def build_analysis(week_start: date, week_end: date, baseline_days: int = 28) -> dict:
    """汇总一周分析：基线(前 baseline_days 天)、本周、异常、趋势、关联。"""
    week_start_s = week_start.isoformat()
    week_end_s = week_end.isoformat()
    base_start_s = (week_start - timedelta(days=baseline_days)).isoformat()

    week_rows = db.get_daily_metrics(week_start_s, week_end_s)
    base_rows = db.get_daily_metrics(base_start_s, (week_start - timedelta(days=1)).isoformat())
    events = db.get_life_events(week_start_s, week_end_s)

    baseline = compute_baseline(base_rows)
    anomalies = detect_anomalies(week_rows, baseline)
    trends = compute_trends(week_rows, baseline)
    corr = correlate_life_events(week_rows, events)

    return {
        "week_start": week_start_s,
        "week_end": week_end_s,
        "week_rows": week_rows,
        "baseline": baseline,
        "anomalies": anomalies,
        "trends": trends,
        "correlations": corr,
        "events": events,
    }
