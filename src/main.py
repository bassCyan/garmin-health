"""CLI 入口。

用法（在 garmin-health 目录下，用 F:/python/python.exe）：
    python -m src.main test          # Step0 连通性测试：登录+拉一天
    python -m src.main fetch [N]     # 拉最近 N 天数据入库（默认 7）
    python -m src.main template      # 生成每周生活记录 CSV 模板
    python -m src.main import        # 导入已填好的生活记录 CSV
    python -m src.main report        # 分析并生成周报（存 data/weekly_report.md + 入库）
    python -m src.main send          # 发测试邮件
    python -m src.main all           # 一键：fetch + report + send
"""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import analyze, db, emailer, garmin_fetch, life_events, report

REPORT_PATH = Path(__file__).resolve().parent.parent / "data" / "weekly_report.md"


def cmd_test():
    db.init_db()
    ok = garmin_fetch.test_connection()
    sys.exit(0 if ok else 1)


def cmd_fetch(n: int):
    db.init_db()
    rows = garmin_fetch.fetch_recent(n)
    print(f"[ok] 入库 {len(rows)} 天")


def cmd_template():
    life_events.generate_template()


def cmd_import():
    life_events.import_template()


def cmd_report():
    db.init_db()
    # 本周一到今天（或周一~周日，若已过周日则用本周）
    today = date.today()
    ws = today - timedelta(days=today.weekday())
    we = ws + timedelta(days=6)
    analysis = analyze.build_analysis(ws, we)
    narrative = report.generate_report(analysis)
    md = report.build_md(analysis, narrative)
    REPORT_PATH.parent.mkdir(exist_ok=True)
    REPORT_PATH.write_text(md, encoding="utf-8")
    db.save_report(ws.isoformat(), md)
    print(f"[ok] 周报已生成：{REPORT_PATH}")
    return md


def cmd_send():
    db.init_db()
    if REPORT_PATH.exists():
        md = REPORT_PATH.read_text(encoding="utf-8")
    else:
        print("[warn] 无周报文件，先生成周报：python -m src.main report")
        return
    emailer.send_report(f"Garmin 健康周报 {date.today().isoformat()}", md)


def cmd_all():
    cmd_fetch(7)
    md = cmd_report()
    emailer.send_report(f"Garmin 健康周报 {date.today().isoformat()}", md)


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return
    cmd = args[0]
    if cmd == "test":
        cmd_test()
    elif cmd == "fetch":
        n = int(args[1]) if len(args) > 1 and args[1].isdigit() else 7
        cmd_fetch(n)
    elif cmd == "template":
        cmd_template()
    elif cmd == "import":
        cmd_import()
    elif cmd == "report":
        cmd_report()
    elif cmd == "send":
        cmd_send()
    elif cmd == "all":
        cmd_all()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
