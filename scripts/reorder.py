"""P1 可选扩展：库存补货规则计算（独立重建，通用规则口径）。

补货点 = 安全库存 + 日均消耗 × 采购周期 - 在途数量
建议补货量 = 补货点 - 当前库存（>0 才建议；数据缺失列入待补充清单）
不自动执行采购，仅输出建议与计算依据。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import FIXTURES, RUNTIME, ensure_dirs, today  # noqa: E402


def suggest(item: dict) -> dict:
    sku, name = item.get("sku", ""), item.get("name", "")
    base = {"sku": sku, "name": name, "suggest_qty": 0, "basis": "", "anomaly": ""}
    on_hand, safety, usage, lead, transit = (item.get("on_hand"), item.get("safety_stock"),
                                             item.get("daily_usage"), item.get("lead_time_days"),
                                             item.get("in_transit") or 0)
    missing = [k for k, v in (("on_hand", on_hand), ("safety_stock", safety),
                              ("daily_usage", usage), ("lead_time_days", lead)) if v is None]
    if missing:
        base["anomaly"] = f"字段缺失: {','.join(missing)}，待人工补充后再计算"
        base["basis"] = "无法计算"
        return base
    reorder_point = safety + usage * lead - transit
    qty = max(0, reorder_point - on_hand)
    base["suggest_qty"] = qty
    base["basis"] = (f"补货点 {reorder_point}（安全库存 {safety} + 日均 {usage}×周期 {lead} 天"
                     f" - 在途 {transit}）- 当前库存 {on_hand}")
    return base


def main() -> None:
    ensure_dirs()
    task_id = sys.argv[1] if len(sys.argv) > 1 else "ADHOC"
    src = FIXTURES / "inventory.json"
    items = json.loads(src.read_text(encoding="utf-8"))["items"]
    results = [suggest(i) for i in items]
    out = RUNTIME / f"reorder_{task_id}.json"
    out.write_text(json.dumps({"task_id": task_id, "run_day": today(),
                               "note": "仅输出建议，不自动执行采购", "items": results},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    for r in results:
        tag = f" 建议补 {r['suggest_qty']}" if r["suggest_qty"] else (" 异常" if r["anomaly"] else " 无需补货")
        print(f"  {r['sku']} {r['name']}:{tag}")
    print(f"[ok] {out.name}")


if __name__ == "__main__":
    main()
