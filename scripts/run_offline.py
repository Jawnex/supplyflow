"""离线备用主流程：本地 JSON 台账 -> 规则分类 -> 模拟通知 -> 执行记录 -> 结果落盘。

一键运行，离线可用，不调用任何外部服务。真实飞书接驳见 run_feishu.py（需本人授权后配置 .env）。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import FIXTURES, RUNTIME, ensure_dirs, load_env, now_iso, today  # noqa: E402
import notify  # noqa: E402
import rules  # noqa: E402


def run(task_id: str, fault: str | None = None, tasks_override: list[dict] | None = None,
        skip_dedup_reset: bool = False) -> dict:
    ensure_dirs()
    env = load_env()
    run_day = today()
    tasks_file = FIXTURES / "procurement_tasks.json"
    if not tasks_file.exists():
        raise SystemExit("[err] fixtures 不存在，请先运行 generate_fixtures.py")
    tasks = tasks_override or json.loads(tasks_file.read_text(encoding="utf-8"))["items"]

    results = rules.classify_all(tasks, date.fromisoformat(run_day))
    messages = rules.build_notifications(results)
    if not skip_dedup_reset:
        pending, skipped = notify.dedup(messages, run_day)
        channel = env.get("SUPPLYFLOW_NOTIFY_CHANNEL", "local")
        send_results = notify.send(pending, task_id, run_day, channel,
                                   env.get("SUPPLYFLOW_NOTIFY_WEBHOOK", ""), fault)
    else:
        pending, skipped, send_results = messages, [], []

    run_record = {
        "task_id": task_id, "run_at": now_iso(), "run_day": run_day,
        "source": "offline_json_fixtures（离线模拟，非真实飞书）" if fault != "webhook_probe" else "offline",
        "results": results, "messages": messages, "pending": pending,
        "skipped": skipped, "send_results": send_results,
    }
    out = RUNTIME / f"run_{task_id}.json"
    out.write_text(json.dumps(run_record, ensure_ascii=False, indent=2), encoding="utf-8")
    n_notify = sum(1 for r in results if r["notify"])
    print(f"[ok] run={task_id} 任务 {len(tasks)} 条｜需提醒 {n_notify}｜发送 {len(send_results)}"
          f"｜去重跳过 {len(skipped)}")
    return run_record


def main() -> None:
    ap = argparse.ArgumentParser(description="SupplyFlow 离线演示主流程")
    ap.add_argument("--task-id", required=True)
    ap.add_argument("--fault", default=None, choices=["429", "502", "429_once", "502_once"],
                    help="本地故障注入（模拟 API 临时异常，仅用于重试验证）")
    args = ap.parse_args()
    run(args.task_id, args.fault)


if __name__ == "__main__":
    main()
