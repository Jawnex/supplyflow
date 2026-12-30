"""核心业务规则：采购任务分类判断（确定性，供离线脚本与 n8n 工作流共用同一逻辑口径）。

风险分类互斥优先级：异常 > 逾期 > 今日到货 > 临期 > 无事件。
已完成/已取消任务不产生提醒事件。
"""
from __future__ import annotations

from datetime import date

DUE_SOON_DAYS = 2  # 临期窗口：预计到货在 [明天, 明天+DUE_SOON_DAYS-1]

EVENT_COMPLETED = "COMPLETED"
EVENT_CANCELLED = "CANCELLED"
EVENT_NORMAL = "NORMAL"          # 正常待到货，无需提醒
EVENT_MISSING_DATE = "MISSING_DATE"
EVENT_MISSING_OWNER = "MISSING_OWNER"
EVENT_BAD_DATE = "BAD_DATE"
EVENT_OVERDUE = "OVERDUE"
EVENT_ARRIVING_TODAY = "ARRIVING_TODAY"
EVENT_DUE_SOON = "DUE_SOON"

ANOMALIES = (EVENT_MISSING_DATE, EVENT_MISSING_OWNER, EVENT_BAD_DATE)


def event_key(task_no: str, event: str, expected_date: str | None) -> str:
    """稳定业务事件键：任务 + 事件类型 + 事件内容（预计到货日）。内容变化才重新通知。"""
    return f"{task_no}|{event}|{expected_date or 'NA'}"


def classify(task: dict, today: date) -> dict:
    """对单条任务做确定性分类，返回事件结果 dict（不修改输入）。"""
    task_no = str(task.get("task_no", "")).strip()
    status = str(task.get("status", "")).strip()
    owner = str(task.get("owner") or "").strip()
    raw_date = task.get("expected_date")

    result = {
        "task_no": task_no, "title": task.get("title", ""), "owner": owner,
        "status": status, "expected_date": None, "event": EVENT_NORMAL,
        "days_left": None, "notify": False, "anomaly_reason": "",
    }

    if status == "已完成":
        result["event"] = EVENT_COMPLETED
        return result
    if status == "已取消":
        result["event"] = EVENT_CANCELLED
        return result
    if status not in ("待处理", "处理中"):
        # 状态字段格式错误按数据异常处理
        result["event"] = EVENT_BAD_DATE
        result["anomaly_reason"] = f"非法任务状态: {status}"
        result["notify"] = True
        return result

    # 数据异常检查（互斥，日期异常优先于负责人缺失按顺序检出）
    parsed = None
    if raw_date is None or str(raw_date).strip() == "":
        result["event"] = EVENT_MISSING_DATE
        result["anomaly_reason"] = "预计到货日期缺失"
        result["notify"] = True
        return result
    from common import parse_date
    parsed = parse_date(raw_date)
    if parsed is None:
        result["event"] = EVENT_BAD_DATE
        result["anomaly_reason"] = f"日期格式非法: {raw_date}（需 YYYY-MM-DD）"
        result["notify"] = True
        return result
    result["expected_date"] = parsed
    if not owner:
        result["event"] = EVENT_MISSING_OWNER
        result["anomaly_reason"] = "负责人缺失"
        result["notify"] = True
        return result

    # 正常业务风险判断
    d = date.fromisoformat(parsed)
    days_left = (d - today).days
    result["days_left"] = days_left
    if days_left < 0:
        result["event"] = EVENT_OVERDUE
        result["notify"] = True
    elif days_left == 0:
        result["event"] = EVENT_ARRIVING_TODAY
        result["notify"] = True
    elif days_left <= DUE_SOON_DAYS:
        result["event"] = EVENT_DUE_SOON
        result["notify"] = True
    return result


def classify_all(tasks: list[dict], today: date) -> list[dict]:
    """逐条分类。单条异常不阻断批次：异常也作为结构化结果返回。"""
    return [classify(t, today) for t in tasks]


def reminder_line(r: dict) -> str:
    """单任务提醒行文案（供 build_notifications 与 dedup 重建 content 共用）。"""
    label = {
        EVENT_OVERDUE: "已逾期",
        EVENT_ARRIVING_TODAY: "今日到货",
        EVENT_DUE_SOON: "临期（%s 到货）" % (r["expected_date"] or ""),
    }.get(r["event"], r["anomaly_reason"] or "数据异常")
    date_part = f"，预计 {r['expected_date']}" if r["expected_date"] else ""
    return f"- [{r['task_no']}] {r['title']}（{r['status']}）{label}{date_part}"


def build_notifications(results: list[dict]) -> list[dict]:
    """从分类结果生成按负责人分组的通知消息列表。"""
    to_notify = [r for r in results if r["notify"]]
    groups: dict[str, list[dict]] = {}
    for r in to_notify:
        key = r["owner"] or "（负责人缺失，待人工认领）"
        groups.setdefault(key, []).append(r)
    messages = []
    for owner, items in groups.items():
        messages.append({
            "owner": owner,
            "content": f"【SupplyFlow 采购提醒｜{owner}】\n"
                       + "\n".join(reminder_line(r) for r in items),
            "event_keys": [event_key(r["task_no"], r["event"], r["expected_date"]) for r in items],
            "task_nos": [r["task_no"] for r in items],
            "items": items,
        })
    return messages
