"""通知通道适配与去重：webhook(真实飞书测试机器人) | local(离线模拟输出到本地文件)。

- 去重：基于稳定业务事件键 + 演示当天窗口，持久化于 runtime/notify_state.jsonl。
- 同一事件键当天已 sent -> 跳过；事件内容变化（新键）-> 重新通知。
- 发送失败不标记 sent；429/5xx 有限重试（默认 3 次）。
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from common import RUNTIME, append_jsonl, now_iso, read_jsonl, today

STATE = RUNTIME / "notify_state.jsonl"
SENT_DIR = RUNTIME / "sent_notifications"
MAX_RETRY = 3
RETRY_BACKOFF = [1, 2, 4]


def load_sent_keys() -> dict[str, dict]:
    """返回 {event_key: {status, sent_at, run_id}}，仅取 status=sent 记录（同键保留最新）。"""
    sent: dict[str, dict] = {}
    for rec in read_jsonl(STATE):
        if rec.get("status") == "sent":
            sent[rec["event_key"]] = rec
    return sent


def window_active(rec: dict, run_day: str) -> bool:
    """去重窗口：同一演示日。跨日重新提醒（演示可重复）。"""
    return rec.get("sent_day") == run_day


def dedup(messages: list[dict], run_day: str) -> tuple[list[dict], list[dict]]:
    """返回 (待发送, 去重跳过)。按单任务事件键粒度跳过（与 n8n 去重节点同口径）。

    组内部分键已发送时，仅发送新鲜键子集（content/task_nos 同步剔除），
    跳过的键计入 skipped。全组已发送则整组跳过。
    """
    sent = load_sent_keys()
    pending, skipped = [], []
    for msg in messages:
        kept_items, dropped_nos = [], []
        for i, r in enumerate(msg["items"]):
            rec = sent.get(msg["event_keys"][i])
            if rec and window_active(rec, run_day):
                dropped_nos.append(r["task_no"])
            else:
                kept_items.append(r)
        if dropped_nos:
            skipped.append({"owner": msg["owner"], "task_nos": dropped_nos,
                            "reason": "当天已发送相同事件，去重跳过"})
        if not kept_items:
            continue  # 整组均为已发送事件
        import rules
        pending.append({
            "owner": msg["owner"],
            "content": f"【SupplyFlow 采购提醒｜{msg['owner']}】\n"
                       + "\n".join(rules.reminder_line(r) for r in kept_items),
            "event_keys": [msg["event_keys"][i] for i, r in enumerate(msg["items"]) if r in kept_items],
            "task_nos": [r["task_no"] for r in kept_items],
            "items": kept_items,
        })
    return pending, skipped


def _post_webhook(url: str, payload: dict, fault: str | None, transport=None) -> dict:
    """真实/故障注入的 webhook 发送。fault: none|429|502|429_once|502_once。transport 供测试桩注入。"""
    import httpx
    attempts = []
    once_seen = {"429": False, "502": False}
    client = (httpx.Client(transport=transport, timeout=10) if transport
              else httpx.Client(timeout=10))
    with client:
        for i in range(MAX_RETRY):
            status = 200
            if fault == "429" or (fault == "429_once" and not once_seen["429"]):
                status = 429
                if fault == "429_once":
                    once_seen["429"] = True
            elif fault == "502" or (fault == "502_once" and not once_seen["502"]):
                status = 502
                if fault == "502_once":
                    once_seen["502"] = True
            biz_code = 0
            if status == 200:
                try:
                    r = client.post(url, json=payload)
                    status = r.status_code
                    body = r.text[:200]
                    # 飞书 webhook 业务失败时 HTTP 仍为 200（如关键词不符 code=19024，2026-12-30 实测），
                    # 必须校验业务码，否则假阳性 sent 会污染去重状态
                    try:
                        biz_code = int(json.loads(r.text).get("code", 0))
                    except Exception:
                        biz_code = 0
                except Exception as e:  # 网络异常视为失败可重试
                    status = 0
                    body = str(e)[:200]
            else:
                body = f"fault-injected {status}"
            attempts.append({"attempt": i + 1, "status": status})
            if status == 200 and biz_code == 0:
                return {"ok": True, "attempts": attempts}
            if status == 200 and biz_code != 0:
                # 业务失败不可重试（关键词/参数问题重试无意义），如实标记
                return {"ok": False, "attempts": attempts,
                        "last_status": status, "biz_code": biz_code, "body": body}
            if status in (429, 502) and i < MAX_RETRY - 1:
                time.sleep(RETRY_BACKOFF[i])
    return {"ok": False, "attempts": attempts, "last_status": status}


def send(pending: list[dict], run_id: str, run_day: str,
         channel: str, webhook_url: str = "", fault: str | None = None,
         transport=None) -> list[dict]:
    """发送通知并写持久化状态。返回每条发送结果（含 attempts / 去重键）。transport 供测试桩注入。"""
    results = []
    try:
        SENT_DIR.mkdir(exist_ok=True)
    except FileExistsError:
        pass
    for msg in pending:
        if channel == "webhook" and webhook_url:
            res = _post_webhook(webhook_url, {"msg_type": "text", "content": {"text": msg["content"]}},
                                fault, transport)
            status = "sent" if res["ok"] else "failed"
        else:
            # 离线模拟：写入本地文件，不进行任何外部调用
            out = SENT_DIR / f"{run_id}_{msg['owner'].replace('/', '_')[:24]}.md"
            out.write_text(f"# 模拟通知（offline，{run_day}）\n\n{msg['content']}\n", encoding="utf-8")
            status = "sent"
            if fault:  # 离线故障注入：模拟重试耗尽
                status = "failed"
            res = {"ok": status == "sent", "attempts": [{"attempt": 1,
                    "status": 200 if status == "sent" else 502}], "mode": "local"}
        sent_at = now_iso()
        for k in msg["event_keys"]:
            rec = {"run_id": run_id, "event_key": k, "owner": msg["owner"],
                   "task_nos": msg["task_nos"], "status": status,
                   "channel": channel, "sent_at": sent_at, "sent_day": run_day,
                   "attempts": res["attempts"]}
            if "biz_code" in res:  # webhook 业务失败码（如 19024 关键词不符），如实留痕
                rec["biz_code"] = res["biz_code"]
            append_jsonl(STATE, rec)
        results.append({"owner": msg["owner"], "task_nos": msg["task_nos"], "status": status,
                        "attempts": res["attempts"], "channel": channel})
    return results


def reset_state() -> None:
    if STATE.exists():
        STATE.unlink()
    if SENT_DIR.exists():
        import shutil
        shutil.rmtree(SENT_DIR)
