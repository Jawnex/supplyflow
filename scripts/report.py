"""三维度自动管理汇报：程序确定性统计，输出 JSON + Markdown。

维度一 业务状态：任务总数/已完成/已取消/待处理/处理中（来源：台账记录）。
维度二 运营风险：今日到货/临期/逾期/数据异常（互斥口径，来源：rules 分类结果）。
维度三 系统执行：本次执行 API/通知/去重/重试统计（来源：notify 发送结果与状态文件）。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import REPORTS, RUNTIME, now_iso, today  # noqa: E402

EVENT_ZH = {
    "OVERDUE": "已逾期", "ARRIVING_TODAY": "今日到货", "DUE_SOON": "临期",
    "MISSING_DATE": "日期缺失", "MISSING_OWNER": "负责人缺失", "BAD_DATE": "字段格式错误",
    "NORMAL": "正常待到货", "COMPLETED": "已完成", "CANCELLED": "已取消",
}
ANOMALIES = ("MISSING_DATE", "MISSING_OWNER", "BAD_DATE")


def build(task_id: str, results: list[dict], send_results: list[dict],
          skipped: list[dict], source: str, inventory_results: list[dict] | None = None) -> dict:
    run_day = today()
    # 维度一：业务状态（按台账记录状态计数）
    biz = {
        "total": len(results),
        "已完成": sum(1 for r in results if r["status"] == "已完成"),
        "已取消": sum(1 for r in results if r["status"] == "已取消"),
        "待处理": sum(1 for r in results if r["status"] == "待处理"),
        "处理中": sum(1 for r in results if r["status"] == "处理中"),
    }
    # 维度二：运营风险（互斥：异常 > 逾期 > 今日 > 临期）
    risk = {
        "今日到货": sum(1 for r in results if r["event"] == "ARRIVING_TODAY"),
        "临期": sum(1 for r in results if r["event"] == "DUE_SOON"),
        "逾期": sum(1 for r in results if r["event"] == "OVERDUE"),
        "数据异常": sum(1 for r in results if r["event"] in ANOMALIES),
    }
    risk["需人工跟进"] = risk["数据异常"] + risk["逾期"]
    risk_items = [{"task_no": r["task_no"], "title": r["title"], "owner": r["owner"] or "（缺失）",
                   "risk": EVENT_ZH[r["event"]], "detail": r["anomaly_reason"] or
                   (f"预计 {r['expected_date']}（剩余 {r['days_left']} 天）" if r["days_left"] is not None else "")}
                  for r in results if r["notify"]]
    # 维度三：系统执行
    attempts = [a for sr in send_results for a in sr["attempts"]]
    sys_exec = {
        "run_id": task_id, "source": source, "sent": sum(1 for s in send_results if s["status"] == "sent"),
        "send_failed": sum(1 for s in send_results if s["status"] == "failed"),
        "dedup_skipped": len(skipped), "api_attempts": len(attempts),
        "retries": max(0, len(attempts) - len(send_results)),
        "retry_exhausted": sum(1 for s in send_results if s["status"] == "failed"
                               and len(s["attempts"]) >= 3),
    }
    # 责任人分布（含模拟角色标识）
    owners = {}
    for r in results:
        if r["notify"]:
            owners[r["owner"] or "（缺失）"] = owners.get(r["owner"] or "（缺失）", 0) + 1

    stats = {
        "task_id": task_id, "generated_at": now_iso(), "run_day": run_day,
        "dimension_1_business": biz,
        "dimension_2_risk": risk,
        "risk_items": risk_items,
        "owner_distribution": owners,
        "dimension_3_execution": sys_exec,
        "definitions": {
            "维度一": "台账记录状态计数，来源=读取的采购任务台账全量记录",
            "维度二": "互斥口径：异常>逾期>今日到货>临期，来源=rules.classify 确定性分类",
            "维度三": "本次执行的通知发送/去重/重试统计，来源=notify 发送结果与 notify_state.jsonl",
        },
    }
    if inventory_results:
        stats["dimension_inventory_reorder"] = inventory_results
    return stats


def render_md(task_id: str, stats: dict) -> str:
    b, rk, e = stats["dimension_1_business"], stats["dimension_2_risk"], stats["dimension_3_execution"]
    lines = [
        f"# SupplyFlow 管理汇报｜{task_id}",
        "",
        f"> 生成时间：{stats['generated_at']}｜数据来源：{e['source']}｜统计日：{stats['run_day']}",
        "",
        "## 维度一：业务状态",
        f"- 采购任务总数 {b['total']}｜待处理 {b['待处理']}｜处理中 {b['处理中']}｜已完成 {b['已完成']}｜已取消 {b['已取消']}",
        "",
        "## 维度二：运营风险（互斥口径）",
        f"- 今日到货 {rk['今日到货']}｜临期 {rk['临期']}｜逾期 {rk['逾期']}｜数据异常 {rk['数据异常']}｜需人工跟进 {rk['需人工跟进']}",
        "",
        "| 任务 | 标题 | 负责人 | 风险 | 说明 |",
        "|---|---|---|---|---|",
    ]
    for it in stats["risk_items"]:
        lines.append(f"| {it['task_no']} | {it['title']} | {it['owner']} | {it['risk']} | {it['detail']} |")
    lines += ["", "## 维度三：系统执行",
              f"- 发送成功 {e['sent']}｜发送失败 {e['send_failed']}｜去重跳过 {e['dedup_skipped']}"
              f"｜API 尝试 {e['api_attempts']}｜重试 {e['retries']}｜重试耗尽 {e['retry_exhausted']}", ""]
    if stats.get("owner_distribution"):
        lines.append("## 负责人分布（待提醒事项）")
        lines += [f"- {k}: {v} 项" for k, v in stats["owner_distribution"].items()]
    if stats.get("dimension_inventory_reorder"):
        lines += ["", "## 库存补货建议（P1 可选模块）", "",
                  "| SKU | 物料 | 建议补货 | 依据 |", "|---|---|---|---|"]
        for s in stats["dimension_inventory_reorder"]:
            lines.append(f"| {s['sku']} | {s['name']} | {s['suggest_qty']} | {s['basis']} |")
    lines += ["", "---", "*本报告由程序基于实际读取数据与执行结果确定性生成；AI 总结需另行基于本报告内容生成，属 AI 辅助总结，未自动调用模型。*"]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--task-id", required=True)
    ap.add_argument("--input", default="", help="运行结果 JSON 路径（默认 runtime/run_<id>.json）")
    args = ap.parse_args()
    src = Path(args.input) if args.input else RUNTIME / f"run_{args.task_id}.json"
    run = json.loads(src.read_text(encoding="utf-8"))
    inv_file = RUNTIME / f"reorder_{args.task_id}.json"
    inv_data = json.loads(inv_file.read_text(encoding="utf-8")) if inv_file.exists() else None
    inv = inv_data["items"] if inv_data else None
    stats = build(args.task_id, run["results"], run["send_results"], run["skipped"],
                  run["source"], inv)
    md = render_md(args.task_id, stats)
    (REPORTS / f"supplyflow_stats_{args.task_id}.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    out_md = REPORTS / f"supplyflow_report_{args.task_id}.md"
    out_md.write_text(md, encoding="utf-8")
    print(f"[ok] {out_md.name} + {out_md.stem.replace('report', 'stats')}.json")


if __name__ == "__main__":
    main()
