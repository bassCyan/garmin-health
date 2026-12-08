"""每日定时任务入口：拉取昨天数据入库。

供 Windows 任务计划每天调用：F:/python/python.exe run_daily.py
"""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from src import db, garmin_fetch


def main():
    db.init_db()
    # 拉昨天（如果今天早上跑，昨天的数据已同步）
    end = date.today() - timedelta(days=1)
    # 回退最近 3 天补漏（偶尔昨晚没同步完整）
    start = end - timedelta(days=2)
    print(f"每日同步 {start} ~ {end} ...")
    rows = garmin_fetch.fetch_range(start, end)
    print(f"[ok] 入库 {len(rows)} 天数据")


if __name__ == "__main__":
    main()
