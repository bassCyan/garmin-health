"""每周定时任务入口：拉数据 + 生成周报 + 发邮件。

供 Windows 任务计划每周日调用：F:/python/python.exe run_weekly.py
"""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from src import analyze, db, emailer, garmin_fetch, report

REPORT_PATH = Path(__file__).resolve().parent / "data" / "weekly_report.md"


def main():
    db.init_db()

    # 1. 拉本周 + 补上周几天，保证数据完整
    today = date.today()
    ws = today - timedelta(days=today.weekday())  # 本周一
    fetch_start = ws - timedelta(days=6)           # 上周二起，覆盖基线
    print(f"同步 {fetch_start} ~ {today} ...")
    garmin_fetch.fetch_range(fetch_start, today)

    # 2. 分析 + 周报
    print("生成周报 ...")
    analysis = analyze.build_analysis(ws, ws + timedelta(days=6))
    narrative = report.generate_report(analysis)
    md = report.build_md(analysis, narrative)
    REPORT_PATH.parent.mkdir(exist_ok=True)
    REPORT_PATH.write_text(md, encoding="utf-8")
    db.save_report(ws.isoformat(), md)
    print(f"[ok] 周报已生成: {REPORT_PATH}")

    # 3. 发邮件
    print("发送邮件 ...")
    emailer.send_report(f"Garmin 健康周报 {ws.isoformat()} ~ {today.isoformat()}", md)


if __name__ == "__main__":
    main()
