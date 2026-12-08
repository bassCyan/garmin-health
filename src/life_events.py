"""生活事件模板：生成每周 CSV 模板，用户每周花 2 分钟填写。

CSV 格式：date,event_type,start_time,end_time,note
event_type 从 EVENT_TYPES 里选（支持中文）。
"""
import csv
from datetime import date, timedelta
from pathlib import Path

from . import db

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
TEMPLATE_PATH = DATA_DIR / "life_events.csv"

EVENT_TYPES = [
    "喝酒", "喝奶茶", "晚睡", "高强度学习", "运动", "小聚会",
    "大聚会", "没打游戏", "其他",
]


def generate_template(week_start: date | None = None):
    """生成本周模板 CSV（若已存在则不覆盖）。"""
    DATA_DIR.mkdir(exist_ok=True)
    if TEMPLATE_PATH.exists():
        print(f"[info] 模板已存在：{TEMPLATE_PATH}")
        return TEMPLATE_PATH

    ws = week_start or (date.today() - timedelta(days=date.today().weekday()))
    we = ws + timedelta(days=6)
    with open(TEMPLATE_PATH, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["date", "event_type", "start_time", "end_time", "note"])
        writer.writerow([f"# 周报周期：{ws.isoformat()} ~ {we.isoformat()}，事件类型可选：{'/'.join(EVENT_TYPES)}", "", "", "", ""])
        d = ws
        while d <= we:
            writer.writerow([d.isoformat(), "", "", "", ""])
            d += timedelta(days=1)
    print(f"[ok] 已生成模板：{TEMPLATE_PATH}")
    return TEMPLATE_PATH


def import_template(path: Path | None = None) -> int:
    """把填好的 CSV 导入 life_events 表。跳过注释行、空行。"""
    p = path or TEMPLATE_PATH
    if not p.exists():
        print(f"[warn] 模板文件不存在：{p}")
        return 0
    count = 0
    with open(p, encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        for row in reader:
            if not row or len(row) < 2:
                continue
            if row[0].startswith("#") or row[0] == "date":
                continue
            d, etype = row[0].strip(), row[1].strip()
            if not d or not etype or etype not in EVENT_TYPES:
                continue
            start = row[2].strip() if len(row) > 2 else ""
            end = row[3].strip() if len(row) > 3 else ""
            note = row[4].strip() if len(row) > 4 else ""
            db.add_life_event(d, etype, start, end, note)
            count += 1
    print(f"[ok] 导入 {count} 条生活记录")
    return count
