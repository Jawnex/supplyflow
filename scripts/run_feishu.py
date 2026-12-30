"""真实飞书测试环境接驳（方案 A · 路径甲：复用 lark-cli 已授权个人测试应用）。

未配置 .env 的 Base 标识时拒绝运行并输出授权清单，不产生任何外部调用。
能力：读取测试 Base 采购任务台账 -> 复用 rules 同一分类逻辑 -> 写执行记录回 Base ->
      发送通知（有群机器人 Webhook 走 webhook；未配置时降级本地模拟并如实标注）。
凭据边界：App Secret 仅存于 lark-cli 本地配置，本脚本与 .env 均不接触。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import RUNTIME, append_jsonl, ensure_dirs, lark_api, load_env, now_iso, today  # noqa: E402
import notify  # noqa: E402
import rules  # noqa: E402

AUTHORITY_HINT = """
[阻塞] 真实飞书接驳尚未就绪。需本人完成（详见 docs/authorization_checklist.md）：
1. lark-cli 已绑定个人测试应用（路径甲，已确认）
2. 应用开通 bitable:app 权限并发布版本（已确认 2026-12-30 生效）
3. 运行 scripts/provision_feishu.py 生成独立测试 Base（Base 标识写入 demo/.env）
4. 可选：创建测试群机器人并将 Webhook 填入 demo/.env 的 SUPPLYFLOW_NOTIFY_WEBHOOK
完成后无需修改代码，直接重跑本脚本。
"""


def field_val(fields: dict, key: str):
    """读回字段值归一：select 读回 [值] 数组取首元素；ISO datetime 取日期部分；
    兼容旧 v1 毫秒时间戳与 list[{text}] 包装。"""
    v = fields.get(key)
    if isinstance(v, list) and v:
        v = v[0]
        if isinstance(v, dict):
            v = v.get("text") or v.get("name")
    if isinstance(v, str) and len(v) >= 10 and v[4:5] == "-" and "T" in v:
        return v[:10]  # ISO datetime -> YYYY-MM-DD
    if isinstance(v, (int, float)) and v > 10**11:  # 飞书日期字段毫秒时间戳
        return datetime.fromtimestamp(v / 1000).strftime("%Y-%m-%d")
    return v


def to_batch(rows: list[dict]) -> dict:
    """dict 列表转 v3 行式批量写入结构。"""
    fields = list(dict.fromkeys(k for r in rows for k in r))
    return {"fields": fields,
            "rows": [[r.get(k) for k in fields] for r in rows]}


def fetch_records(env: dict) -> list[dict]:
    data = lark_api("GET",
                    f"/open-apis/base/v3/bases/{env['FEISHU_TEST_BASE_APP_TOKEN']}"
                    f"/tables/{env['FEISHU_TABLE_PROCUREMENT']}/records",
                    params={"limit": 100})
    names = data["fields"]
    rec_ids = data.get("record_id_list", [])
    tasks = []
    for rec_id, row in zip(rec_ids, data["data"]):
        f = dict(zip(names, row))
        tasks.append({"record_id": rec_id,
                      "task_no": field_val(f, "任务编号"),
                      "title": field_val(f, "采购事项"),
                      "owner": field_val(f, "负责人"),
                      "expected_date": field_val(f, "预计到货日期"),
                      "status": field_val(f, "任务状态"),
                      "priority": field_val(f, "优先级"),
                      "note": field_val(f, "备注")})
    return tasks


def write_exec_log(env: dict, rows: list[dict], run_id: str) -> bool:
    """写执行记录回 Base（执行记录表）。失败不阻塞主流程，降级为本地 JSONL。"""
    records = [{"执行编号": f"{run_id}-{i+1}", "任务编号": "、".join(r["task_nos"]),
                "事件类型": "NOTIFY", "执行结果": r["status"],
                "通知状态": r["status"],
                "执行时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "异常原因": "" if r["status"] == "sent"
                else f"发送失败，见本地执行记录(channel={r['channel']})"}
               for i, r in enumerate(rows)]
    try:
        lark_api("POST",
                 f"/open-apis/base/v3/bases/{env['FEISHU_TEST_BASE_APP_TOKEN']}"
                 f"/tables/{env['FEISHU_TABLE_EXEC_LOG']}/records/batch_create",
                 data=to_batch(records))
        return True
    except Exception as e:
        print(f"[warn] 执行记录写回失败: {e}")
        return False


def run(task_id: str, fault: str | None = None) -> dict:
    ensure_dirs()
    env = load_env()
    required = ("FEISHU_TEST_BASE_APP_TOKEN", "FEISHU_TABLE_PROCUREMENT")
    missing = [k for k in required if not env.get(k)]
    if missing:
        print(AUTHORITY_HINT)
        print(f"[err] .env 缺少配置项: {', '.join(missing)}")
        raise SystemExit(1)
    run_day = today()
    tasks = fetch_records(env)
    print(f"[ok] 从测试 Base 读取采购任务 {len(tasks)} 条")
    results = rules.classify_all(tasks, date.fromisoformat(run_day))
    messages = rules.build_notifications(results)
    pending, skipped = notify.dedup(messages, run_day)
    webhook = env.get("SUPPLYFLOW_NOTIFY_WEBHOOK", "")
    if webhook:
        send_results = notify.send(pending, task_id, run_day, "webhook", webhook, fault)
    else:
        print("[warn] 群机器人 Webhook 未配置（本人暂缓），通知降级为本地模拟记录（能力边界如实呈现）")
        send_results = notify.send(pending, task_id, run_day, "local")
    logged = write_exec_log(env, send_results, task_id) if send_results else True
    if not logged:
        append_jsonl(RUNTIME / "exec_log_local_fallback.jsonl",
                     {"run_id": task_id, "send_results": send_results, "at": now_iso()})
        print("[warn] Base 执行记录写回失败，已降级本地 JSONL（能力边界如实呈现）")
    run_record = {"task_id": task_id, "run_at": now_iso(), "run_day": run_day,
                  "source": "feishu_test_base（真实测试环境，lark-cli 通道）",
                  "results": results,
                  "messages": messages, "pending": pending, "skipped": skipped,
                  "send_results": send_results, "exec_log_written": logged}
    out = RUNTIME / f"run_{task_id}.json"
    out.write_text(json.dumps(run_record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[ok] run={task_id} 发送 {len(send_results)}｜去重跳过 {len(skipped)}｜执行记录写回={'是' if logged else '降级本地'}")
    return run_record


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--task-id", required=True)
    ap.add_argument("--fault", default=None, choices=["429", "502", "429_once", "502_once"])
    args = ap.parse_args()
    run(args.task_id, args.fault)
