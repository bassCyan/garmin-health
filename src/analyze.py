"""分析层：基线、异常检测、趋势、作息节律。

全部输入都来自 Garmin 自己的数据——不需要用户记录任何东西。
统计全部在 Python 里算，LLM 只负责叙事。相关≠因果，输出会注明。
"""
import math
from datetime import date, timedelta
from statistics import mean, stdev

from . import db

# 关注的指标及中文名（用于报告）
METRICS = [
    ("resting_hr", "静息心率"),
    ("hrv_avg", "HRV(心率变异性)"),
    ("sleep_score", "睡眠评分"),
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

UNIT = {
    "resting_hr": "bpm", "hrv_avg": "ms", "sleep_hours": "h",
    "sleep_score": "", "deep_sleep_hours": "h", "stress_avg": "",
    "body_battery_high": "", "body_battery_low": "", "spo2_avg": "%",
    "steps": "步", "training_readiness": "",
}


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


def _two_sided_p(z: float) -> float:
    """双侧 p 值：p = 1 - erf(|z| / √2)。z=2 时约 0.0455。"""
    return 1.0 - math.erf(abs(z) / math.sqrt(2.0))


def _bh_select(pvals: list[float], m_total: int, q: float = 0.05) -> set[int]:
    """Benjamini-Hochberg FDR 控制，返回通过校正的下标集合。

    每周要对「指标数 × 天数」做几十次 z 检验，单次 2σ 的误报率约 4.5%，
    不校正的话期望每周凭空冒出 3 个"偏离"。

    注意 m 必须是**总检验次数**，不是候选个数——只拿 PASS 阈值的那几个当分母，
    等于把被筛掉的检验从错误率里除名，阈值会松到形同没做校正。
    """
    if not pvals or m_total <= 0:
        return set()
    order = sorted(range(len(pvals)), key=lambda i: pvals[i])
    k_max = 0
    for rank, i in enumerate(order, 1):  # 候选本身就是 p 最小的若干个，rank 直接可用
        if pvals[i] <= rank / m_total * q:
            k_max = rank
    return set(order[:k_max])


def _z_candidates(week_rows: list[dict], baseline: dict,
                  z_threshold: float) -> tuple[list[dict], int]:
    """收集 |z| > threshold 的日期-指标组合，同时返回实际做过的检验总数。"""
    cands = []
    n_tests = 0
    for r in week_rows:
        d = r["date"]
        for key, cn in METRICS:
            b = baseline.get(key)
            if not b or b.get("n", 0) < 7:
                continue  # 基线样本太少不判定
            v = _num(r.get(key))
            if v is None or b["std"] == 0:
                continue
            n_tests += 1  # 这是一次真实的检验，不管结果显不显著
            z = (v - b["mean"]) / b["std"]
            if abs(z) > z_threshold:
                cands.append({
                    "date": d, "metric": key, "metric_cn": cn,
                    "value": round(v, 1), "baseline": b["mean"],
                    "z": round(z, 2), "p": _two_sided_p(z),
                })
    return cands, n_tests


def detect_anomalies(week_rows: list[dict], baseline: dict,
                     z_threshold: float = 2.0, q: float = 0.05) -> list[dict]:
    """偏离基线的日期-指标组合，已做 FDR 校正。

    注意：这里的"偏离"是统计意义上的，不是健康意义上的。
    指标多、天数多时偶然偏离本来就该出现，所以门槛必须随检验次数一起收紧。
    """
    cands, n_tests = _z_candidates(week_rows, baseline, z_threshold)
    keep = _bh_select([c["p"] for c in cands], n_tests, q)

    out = []
    for i, c in enumerate(cands):
        if i not in keep:
            continue
        direction = "高" if c["z"] > 0 else "低"
        out.append({
            "date": c["date"], "metric": c["metric"], "metric_cn": c["metric_cn"],
            "value": c["value"], "baseline": c["baseline"],
            "z": c["z"], "direction": direction,
            "note": f"{c['metric_cn']} {direction}"
                    f"（{c['value']} vs 基线 {c['baseline']}，偏离 {abs(c['z'])}σ）",
        })
    return out


def count_deviations(week_rows: list[dict], baseline: dict,
                     z_threshold: float = 2.0) -> tuple[int, int]:
    """校正前的候选数量与实际检验次数，用于说明「共 N 个偏离、做了 M 次检验」。"""
    cands, n_tests = _z_candidates(week_rows, baseline, z_threshold)
    return len(cands), n_tests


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


def weekday_vs_weekend(rows: list[dict], min_n: int = 3) -> list[dict]:
    """工作日 vs 周末对比。

    零输入：只用日期里的星期。作息在周末和工作日往往是两套系统，
    这个对比能直接指出"你周末其实在补觉"或"周末反而更累"。
    """
    wd, we = [], []
    for r in rows:
        try:
            dow = date.fromisoformat(r["date"]).weekday()
        except (ValueError, TypeError):
            continue
        (we if dow >= 5 else wd).append(r)

    if len(wd) < min_n or len(we) < min_n:
        return []

    out = []
    for key, cn in METRICS:
        g1 = [_num(r.get(key)) for r in wd]
        g2 = [_num(r.get(key)) for r in we]
        g1 = [v for v in g1 if v is not None]
        g2 = [v for v in g2 if v is not None]
        if len(g1) < min_n or len(g2) < min_n:
            continue
        d = _cohen_d(g2, g1)  # 正数 = 周末更高
        if abs(d) < 0.5:
            continue  # 差异不够大，不写进报告
        unit = UNIT.get(key, "")
        out.append({
            "metric": key, "metric_cn": cn,
            "weekday_avg": round(mean(g1), 2), "weekend_avg": round(mean(g2), 2),
            "diff": round(mean(g2) - mean(g1), 2), "cohen_d": round(d, 2),
            "note": f"{cn}：工作日平均 {round(mean(g1),1)}{unit}，"
                    f"周末 {round(mean(g2),1)}{unit}，"
                    f"周末{'更高' if d > 0 else '更低'} {round(abs(mean(g2)-mean(g1)),1)}{unit}"
                    f"（效应量 {round(abs(d),2)}）",
        })
    out.sort(key=lambda x: -abs(x["cohen_d"]))
    return out


def worst_recovery_day(week_rows: list[dict], baseline: dict) -> dict | None:
    """本周状态最差的一天：把各指标偏离基线的不良程度累加。

    零输入：不需要用户标记"今天累不累"，用数据自己判断。
    """
    best = None
    for r in week_rows:
        score, hits = 0.0, []
        for key, cn in METRICS:
            b = baseline.get(key)
            if not b or b.get("n", 0) < 7 or b["std"] == 0:
                continue
            v = _num(r.get(key))
            if v is None:
                continue
            z = (v - b["mean"]) / b["std"]
            # 统一成"越大越糟"
            if key in BETTER_HIGHER:
                bad = -z
            elif key in BETTER_LOWER:
                bad = z
            else:
                continue
            if bad > 0.5:
                score += bad
                hits.append(f"{cn} {round(v,1)}{UNIT.get(key,'')}（偏差 {round(bad,1)}σ）")
        if hits and (best is None or score > best["score"]):
            best = {
                "date": r["date"],
                "score": round(score, 2),
                "hits": hits,
                "note": f"{r['date']} 是本周状态最差的一天：" + "；".join(hits),
            }
    return best


def build_analysis(week_start: date, week_end: date, baseline_days: int = 28) -> dict:
    """汇总一周分析：基线(前 baseline_days 天)、本周、异常、趋势、作息节律。"""
    week_start_s = week_start.isoformat()
    week_end_s = week_end.isoformat()
    base_start_s = (week_start - timedelta(days=baseline_days)).isoformat()

    week_rows = db.get_daily_metrics(week_start_s, week_end_s)
    base_rows = db.get_daily_metrics(base_start_s, (week_start - timedelta(days=1)).isoformat())

    # 作息节律看的是滚动 28 天，单周周末只有 2 天，样本不够
    rhythm_start_s = (week_end - timedelta(days=baseline_days - 1)).isoformat()
    rhythm_rows = db.get_daily_metrics(rhythm_start_s, week_end_s)

    baseline = compute_baseline(base_rows)
    anomalies = detect_anomalies(week_rows, baseline)
    dev_total, test_total = count_deviations(week_rows, baseline)
    trends = compute_trends(week_rows, baseline)
    rhythm = weekday_vs_weekend(rhythm_rows)
    worst = worst_recovery_day(week_rows, baseline)

    return {
        "week_start": week_start_s,
        "week_end": week_end_s,
        "week_rows": week_rows,
        "baseline": baseline,
        "anomalies": anomalies,
        "deviation_total": dev_total,
        "test_total": test_total,
        "trends": trends,
        "weekday_weekend": rhythm,
        "worst_day": worst,
    }
