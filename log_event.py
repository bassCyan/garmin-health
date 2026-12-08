"""生活记录小工具：一行命令记录"和平时不一样"的日子。

用法（在 garmin-health 目录下）：
  F:/python/python.exe log_event.py 喝酒 --date 昨天
  F:/python/python.exe log_event.py 晚睡 --date 2026-08-20 --note "两点睡"
  F:/python/python.exe log_event.py 运动 --date 今天 --note "跑步5km"
  F:/python/python.exe log_event.py --list          # 看已记录的内容
  F:/python/python.exe log_event.py --clear         # 清空全部记录（慎用）

事件类型（跟平时不一样的才记）：
  喝酒 / 喝奶茶 / 晚睡 / 高强度学习 / 运动 / 小聚会 / 大聚会 / 没打游戏 / 其他

--date 支持：今天 / 昨天 / 前天 / YYYY-MM-DD（默认今天）
"""
import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from src import db

EVENT_TYPES = [
    "喝酒", "喝奶茶", "晚睡", "高强度学习", "运动", "小聚会",
    "大聚会", "没打游戏", "其他",
]


def parse_date(s: str) -> str:
    today = date.today()
    s = s.strip()
    if s in ("今天", "today", "", "0"):
        return today.isoformat()
    if s in ("昨天", "yesterday", "1"):
        return (today - timedelta(days=1)).isoformat()
    if s in ("前天", "2"):
        return (today - timedelta(days=2)).isoformat()
    return s  # 直接当 YYYY-MM-DD


def run_interactive():
    """双击 .bat 进入的菜单模式：按数字选事件，循环记录直到退出。"""
    db.init_db()
    print("=" * 46)
    print("  生活记录（只记和平时不一样的日子）")
    print("=" * 46)
    print("  你的常态：每天咖啡、基本每晚打游戏 —— 这些不用记")
    print()
    while True:
        print("发生什么了？（输入数字，输 q 退出）")
        for i, et in enumerate(EVENT_TYPES, 1):
            print(f"   {i:>2}. {et}")
        choice = input(">> ").strip()
        if choice.lower() in ("q", "quit", "exit"):
            print("已退出。")
            return
        if not choice.isdigit() or not (1 <= int(choice) <= len(EVENT_TYPES)):
            print("  输入无效，请输入上面菜单的数字。")
            continue
        et = EVENT_TYPES[int(choice) - 1]

        print("是哪天？（0=今天 1=昨天 2=前天，或直接输日期 2026-08-20）")
        ds = parse_date(input(">> ").strip())

        print("备注（可留空）：")
        note = input(">> ").strip()

        db.add_life_event(ds, et, "", "", note)
        print(f"  [ok] 已记录：{ds} {et} {note}")
        print()


def main():
    parser = argparse.ArgumentParser(description="记录生活事件（只记和平时不一样的日子）")
    parser.add_argument("event_type", nargs="?", help=f"事件类型：{'/'.join(EVENT_TYPES)}")
    parser.add_argument("--date", default="今天", help="日期：今天/昨天/前天/YYYY-MM-DD")
    parser.add_argument("--note", default="", help="备注")
    parser.add_argument("--start", default="", help="开始时间，如 22:00")
    parser.add_argument("--end", default="", help="结束时间，如 00:30")
    parser.add_argument("--list", action="store_true", help="查看已记录")
    parser.add_argument("--clear", action="store_true", help="清空全部记录")
    parser.add_argument("--interactive", action="store_true", help="菜单模式（双击 .bat 用）")
    args = parser.parse_args()

    if args.interactive:
        run_interactive()
        return

    db.init_db()

    if args.list:
        rows = db.get_life_events("2020-01-01", "2099-12-31")
        if not rows:
            print("（暂无记录）")
            return
        for r in rows:
            print(f"  {r['date']}  {r['event_type']}  {r['start_time']}-{r['end_time']}  {r['note']}")
        return

    if args.clear:
        from src.db import get_conn
        with get_conn() as conn:
            conn.execute("DELETE FROM life_events")
        print("[ok] 已清空全部生活记录")
        return

    if not args.event_type:
        run_interactive()  # 没给参数时也进菜单，而不是闪退
        return

    et = args.event_type
    if et not in EVENT_TYPES:
        print(f"[warn] 类型不在预设里，已存为「其他」: {et}")
        et = "其他"

    ds = parse_date(args.date)
    db.add_life_event(ds, et, args.start, args.end, args.note)
    print(f"[ok] 已记录: {ds} {et} {args.start}-{args.end} {args.note}".strip())


if __name__ == "__main__":
    main()
