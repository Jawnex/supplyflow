"""合成采购任务与库存样本生成。日期按演示当天动态生成，保证每次演示一致且真实。"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import FIXTURES, ensure_dirs  # noqa: E402


def _d(offset: int) -> str:
    return (datetime.now() + timedelta(days=offset)).strftime("%Y-%m-%d")


def build_tasks() -> list[dict]:
    """8 条采购任务，覆盖任务书要求的全部场景。负责人为模拟业务角色。"""
    return [
        {"task_no": "PO-2026-001", "title": "铝合金型材 6063 采购", "owner": "张采购（模拟角色）",
         "expected_date": _d(1), "status": "处理中", "priority": "高", "note": "明日到货场景"},
        {"task_no": "PO-2026-002", "title": "不锈钢紧固件采购", "owner": "李采购（模拟角色）",
         "expected_date": _d(0), "status": "处理中", "priority": "高", "note": "今日到货场景"},
        {"task_no": "PO-2026-003", "title": "包装纸箱采购", "owner": "张采购（模拟角色）",
         "expected_date": _d(-2), "status": "处理中", "priority": "中", "note": "已逾期场景"},
        {"task_no": "PO-2026-004", "title": "电子连接器采购", "owner": "王采购（模拟角色）",
         "expected_date": _d(5), "status": "待处理", "priority": "中", "note": "正常待到货场景"},
        {"task_no": "PO-2026-005", "title": "办公耗材采购", "owner": "李采购（模拟角色）",
         "expected_date": _d(-1), "status": "已完成", "priority": "低", "note": "已完成不提醒"},
        {"task_no": "PO-2026-006", "title": "劳保手套采购", "owner": "王采购（模拟角色）",
         "expected_date": _d(3), "status": "已取消", "priority": "低", "note": "已取消不提醒"},
        {"task_no": "PO-2026-007", "title": "传感器模组采购", "owner": "张采购（模拟角色）",
         "expected_date": None, "status": "处理中", "priority": "高", "note": "预计到货日期缺失"},
        {"task_no": "PO-2026-008", "title": "亚克力板材采购", "owner": "",
         "expected_date": _d(2), "status": "待处理", "priority": "中", "note": "负责人缺失（临期边界场景）"},
    ]


def build_inventory() -> list[dict]:
    return [
        {"sku": "SKU-A01", "name": "铝合金型材 6063", "on_hand": 120, "safety_stock": 200,
         "daily_usage": 25, "lead_time_days": 7, "in_transit": 0},
        {"sku": "SKU-B02", "name": "不锈钢紧固件", "on_hand": 500, "safety_stock": 300,
         "daily_usage": 20, "lead_time_days": 5, "in_transit": 100},
        {"sku": "SKU-C03", "name": "包装纸箱", "on_hand": 80, "safety_stock": 150,
         "daily_usage": 30, "lead_time_days": 3, "in_transit": 0},
        {"sku": "SKU-D04", "name": "电子连接器", "on_hand": 400, "safety_stock": 200,
         "daily_usage": 15, "lead_time_days": 10, "in_transit": 50},
        {"sku": "SKU-E05", "name": "劳保手套", "on_hand": None, "safety_stock": 100,
         "daily_usage": 10, "lead_time_days": 4, "in_transit": 0, "note": "当前库存缺失，边界场景"},
    ]


def main() -> None:
    ap = argparse.ArgumentParser(description="生成合成演示数据（日期动态对齐演示当天）")
    ap.add_argument("--force", action="store_true", help="覆盖已有 fixtures")
    args = ap.parse_args()
    ensure_dirs()
    tasks_file = FIXTURES / "procurement_tasks.json"
    inv_file = FIXTURES / "inventory.json"
    if tasks_file.exists() and not args.force:
        print(f"[skip] {tasks_file.name} 已存在（--force 覆盖）")
        return
    meta = {"generated_on": datetime.now().strftime("%Y-%m-%d"),
            "note": "全部为合成数据，负责人为模拟业务角色，无真实供应商/客户信息"}
    tasks_file.write_text(json.dumps({"meta": meta, "items": build_tasks()},
                                     ensure_ascii=False, indent=2), encoding="utf-8")
    inv_file.write_text(json.dumps({"meta": meta, "items": build_inventory()},
                                   ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[ok] 采购任务 8 条 + 库存样本 5 条 -> {tasks_file.parent}")


if __name__ == "__main__":
    main()
