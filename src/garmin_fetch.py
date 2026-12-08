"""Garmin 数据抓取层：登录 + 拉取每日身体数据入库。

依赖 garminconnect 0.3.x（原生 OAuth2，内部处理 Cloudflare）。国区账号 is_cn=True。
字段结构已按 0.3.11 实际返回确认：
- 心率: restingHeartRate
- HRV: hrvSummary.lastNightAvg / weeklyAvg / status
- 睡眠: dailySleepDTO.sleepTimeSeconds / deepSleepSeconds / sleepScores.overall.value
- 压力: avgStressLevel
- 身体电量: [{bodyBatteryValuesArray: [[ts,val]...]}]
- 血氧: averageSpO2
- 训练准备度: score（可能为空数组）
"""
import json
from datetime import date, timedelta
from pathlib import Path

from garminconnect import Garmin

from . import db

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.json"


def load_config() -> dict:
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return json.load(f)


def get_client():
    cfg = load_config()
    g = cfg["garmin"]
    client = Garmin(email=g["email"], password=g["password"], is_cn=g.get("is_cn", True))
    client.login()
    return client


def _safe(fn, *args, **kwargs):
    """容错调用：单指标接口失败不拖垮整体。"""
    try:
        return fn(*args, **kwargs)
    except Exception as e:
        print(f"  [warn] {fn.__name__} 失败: {e}")
        return None


def _num(v):
    return v if v is None else float(v)


def _parse_hrv(hrv_data):
    """HRV: {hrvSummary: {weeklyAvg, lastNightAvg, status, ...}}。"""
    if not isinstance(hrv_data, dict):
        return None, None
    summary = hrv_data.get("hrvSummary") or {}
    if not isinstance(summary, dict):
        return None, None
    avg = summary.get("lastNightAvg") or summary.get("weeklyAvg")
    status = summary.get("status")
    return _num(avg), status


def _parse_sleep(sleep_data):
    """睡眠：dailySleepDTO.sleepTimeSeconds / deepSleepSeconds / sleepScores.overall.value。"""
    if not isinstance(sleep_data, dict):
        return None, None, None, None
    dto = sleep_data.get("dailySleepDTO") or {}
    if not isinstance(dto, dict):
        return None, None, None, None
    sleep_secs = dto.get("sleepTimeSeconds")
    deep_secs = dto.get("deepSleepSeconds")
    total_h = sleep_secs / 3600.0 if isinstance(sleep_secs, (int, float)) else None
    deep_h = deep_secs / 3600.0 if isinstance(deep_secs, (int, float)) else None
    score = None
    scores = dto.get("sleepScores") or {}
    if isinstance(scores, dict):
        overall = scores.get("overall") or {}
        if isinstance(overall, dict) and overall.get("value") is not None:
            score = _num(overall.get("value"))
    return score, total_h, deep_h, None


def _parse_stress(stress_data):
    """压力：avgStressLevel。"""
    if not isinstance(stress_data, dict):
        return None
    v = stress_data.get("avgStressLevel")
    return _num(v) if v is not None else None


def _parse_body_battery(bb):
    """身体电量：列表，每项 bodyBatteryValuesArray=[[ts,val]...]。返回当日(最高,最低)。"""
    if not bb:
        return None, None
    entries = bb if isinstance(bb, list) else [bb]
    vals = []
    for e in entries:
        if isinstance(e, dict):
            arr = e.get("bodyBatteryValuesArray")
            if isinstance(arr, list):
                vals.extend(
                    x[1] for x in arr
                    if isinstance(x, (list, tuple)) and len(x) > 1 and x[1] is not None
                )
    if not vals:
        return None, None
    return max(vals), min(vals)


def _parse_spo2(spo2):
    """血氧：averageSpO2。"""
    if not isinstance(spo2, dict):
        return None
    v = spo2.get("averageSpO2")
    return _num(v) if v is not None else None


def _parse_training_readiness(tr):
    """训练准备度：可能返回 [] 或 {score}。"""
    if not tr:
        return None
    if isinstance(tr, list) and len(tr) > 0:
        tr = tr[0]
    if isinstance(tr, dict):
        v = tr.get("score") or tr.get("value")
        return _num(v) if v is not None else None
    return None


def fetch_day(client, d: date) -> dict:
    ds = d.isoformat()
    print(f"  拉取 {ds} ...")
    m = {"date": ds}

    hr = _safe(client.get_heart_rates, ds)
    if hr and isinstance(hr, dict):
        m["resting_hr"] = _num(hr.get("restingHeartRate"))

    hrv = _safe(client.get_hrv_data, ds)
    m["hrv_avg"], m["hrv_status"] = _parse_hrv(hrv)

    sleep = _safe(client.get_sleep_data, ds)
    score, total_h, deep_h, _ = _parse_sleep(sleep)
    m["sleep_score"] = score
    m["sleep_hours"] = total_h
    m["deep_sleep_hours"] = deep_h
    # 睡眠接口里也带静息心率，可补充
    if m["resting_hr"] is None and isinstance(sleep, dict) and sleep.get("restingHeartRate") is not None:
        m["resting_hr"] = _num(sleep.get("restingHeartRate"))

    stress = _safe(client.get_stress_data, ds)
    m["stress_avg"] = _parse_stress(stress)

    bb = _safe(client.get_body_battery, ds)
    m["body_battery_high"], m["body_battery_low"] = _parse_body_battery(bb)

    spo2 = _safe(client.get_spo2_data, ds)
    m["spo2_avg"] = _parse_spo2(spo2)

    tr = _safe(client.get_training_readiness, ds)
    m["training_readiness"] = _parse_training_readiness(tr)

    steps = _safe(client.get_daily_steps, ds, ds)
    if isinstance(steps, dict):
        m["steps"] = steps.get("totalSteps")
    elif isinstance(steps, list) and steps:
        m["steps"] = steps[0].get("totalSteps") if isinstance(steps[0], dict) else None

    return m


def fetch_range(start_date: date, end_date: date) -> list[dict]:
    client = get_client()
    results = []
    d = start_date
    while d <= end_date:
        m = fetch_day(client, d)
        db.upsert_daily_metric(m)
        results.append(m)
        d += timedelta(days=1)
    return results


def fetch_recent(days: int = 7) -> list[dict]:
    end = date.today()
    start = end - timedelta(days=days - 1)
    return fetch_range(start, end)


def test_connection() -> bool:
    """Step 0 连通性测试：登录并拉最近一天，返回是否成功。"""
    try:
        client = get_client()
        print("[ok] 登录成功")
    except Exception as e:
        print(f"[fail] 登录失败: {e}")
        return False
    try:
        m = fetch_day(client, date.today())
        db.upsert_daily_metric(m)
        print(f"[ok] 拉到最近一天并入库: {m.get('date')} "
              f"HR={m.get('resting_hr')} HRV={m.get('hrv_avg')} "
              f"睡眠={m.get('sleep_hours')}h 深睡={m.get('deep_sleep_hours')}h "
              f"压力={m.get('stress_avg')} 电量={m.get('body_battery_low')}-{m.get('body_battery_high')} "
              f"血氧={m.get('spo2_avg')} 步数={m.get('steps')}")
        return True
    except Exception as e:
        print(f"[fail] 拉数据失败: {e}")
        return False
