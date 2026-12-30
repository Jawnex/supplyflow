"""SupplyFlow 演示验收测试（对应任务书 13 项验收）。第 13 项真实飞书接驳标记为阻塞跳过。"""
from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from conftest import n8n_workflow_count  # noqa: E402

import notify  # noqa: E402
import report as report_mod  # noqa: E402
import rules  # noqa: E402
import run_offline  # noqa: E402

TODAY = date(2026, 12, 29)


def d(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).strftime("%Y-%m-%d")


def task(no, offset=None, status="处理中", owner="张三（模拟）", title="测试物料采购"):
    return {"task_no": no, "title": title, "owner": owner,
            "expected_date": d(offset) if offset is not None else None,
            "status": status, "priority": "中", "note": ""}


# ---------- 验收 1/2：独立 n8n ----------

def test_01_n8n_isolated_instance_starts(n8n_isolated):
    """验收 1：独立 n8n 实例能够启动（当前环境阻塞，静态验证 + 本人终端真实启动步骤）。"""
    assert n8n_isolated["static_ok"], "n8n_ctl.sh 语法错误"
    if n8n_isolated.get("blocked"):
        pytest.skip(f"阻塞（环境）：{n8n_isolated['reason']}｜脚本与配置已就绪并通过静态验证")


def test_02_existing_n8n_workspace_untouched(n8n_isolated):
    """验收 2：不影响现有 n8n 工作区（隔离 user folder，~/.n8n 工作流数量不变）。"""
    wf = n8n_isolated["workflow"]
    assert wf["active"] is False, "演示工作流必须默认不激活"
    assert wf["id"] == "supplyflow-procurement-reminder-demo"
    assert n8n_workflow_count(Path.home() / ".n8n") == n8n_isolated["before_main"], \
        "~/.n8n 工作流数量发生变化，隔离失败"


# ---------- 验收 3：合成数据 ----------

def test_03_fixtures_init(isolated, tasks_file):
    """验收 3：合成数据一键初始化。"""
    data = json.loads(tasks_file.read_text(encoding="utf-8"))
    assert len(data["items"]) == 8
    events = sorted({t["note"] for t in data["items"]})
    assert any("缺失" in n for n in events), "必须覆盖日期缺失场景"


# ---------- 规则判断（验收 4-7）----------

def test_04_normal_record_processed(isolated):
    r = rules.classify(task("T1", 5), TODAY)
    assert r["event"] == rules.EVENT_NORMAL and not r["notify"]


def test_05_completed_cancelled_excluded(isolated):
    assert rules.classify(task("T1", -1, status="已完成"), TODAY)["event"] == rules.EVENT_COMPLETED
    assert rules.classify(task("T2", 3, status="已取消"), TODAY)["event"] == rules.EVENT_CANCELLED


def test_06_due_and_overdue_rules(isolated):
    assert rules.classify(task("T1", -2), TODAY)["event"] == rules.EVENT_OVERDUE
    assert rules.classify(task("T2", 0), TODAY)["event"] == rules.EVENT_ARRIVING_TODAY
    assert rules.classify(task("T3", 2), TODAY)["event"] == rules.EVENT_DUE_SOON
    assert rules.classify(task("T4", 3), TODAY)["event"] == rules.EVENT_NORMAL


def test_07_missing_fields_detected(isolated):
    r1 = rules.classify(task("T1", None), TODAY)
    assert r1["event"] == rules.EVENT_MISSING_DATE and r1["notify"]
    r2 = rules.classify(task("T2", 1, owner=""), TODAY)
    assert r2["event"] == rules.EVENT_MISSING_OWNER and r2["notify"]
    r3 = rules.classify(task("T3", 1, status="异常状态"), TODAY)
    assert r3["event"] == rules.EVENT_BAD_DATE and r3["notify"]
    r4 = rules.classify(task("T4", 1), TODAY) | {}
    r4 = rules.classify({**task("T4"), "expected_date": "2026/12/30"}, TODAY)
    assert r4["event"] == rules.EVENT_BAD_DATE


# ---------- 验收 8：去重 ----------

def _send_once(isolated, task_id, tasks, fault=None):
    return run_offline.run(task_id, fault=fault, tasks_override=tasks)


def test_08_duplicate_execution_no_repeat(isolated, tasks_file):
    tasks = json.loads(tasks_file.read_text(encoding="utf-8"))["items"]
    r1 = _send_once(isolated, "D1", tasks)
    sent1 = sum(1 for s in r1["send_results"] if s["status"] == "sent")
    r2 = _send_once(isolated, "D2", tasks)
    sent2 = sum(1 for s in r2["send_results"] if s["status"] == "sent")
    skipped2 = len(r2["skipped"])
    assert sent1 >= 2, "首轮应有按负责人分组的发送"
    assert sent2 == 0 and skipped2 >= 1, "同日重复执行必须去重跳过"


def test_08b_event_change_renotifies(isolated, tasks_file):
    tasks = json.loads(tasks_file.read_text(encoding="utf-8"))["items"]
    _send_once(isolated, "E1", tasks)
    # 修改逾期任务日期（事件内容变化）-> 新事件键 -> 重新通知
    changed = json.loads(json.dumps(tasks))
    for t in changed:
        if t["task_no"] == "PO-2026-003":
            t["expected_date"] = d(1)
    r2 = _send_once(isolated, "E2", changed)
    assert any("PO-2026-003" in s["task_nos"] for s in r2["send_results"] if s["status"] == "sent")


# ---------- 验收 9：有限重试 ----------

def test_09_retry_on_temporary_failure(isolated, tasks_file):
    import httpx

    def handler(request: httpx.Request) -> httpx.Response:
        # 测试桩：前 1 次返回 502，之后返回 200（不对任何真实服务发起请求）
        state = getattr(handler, "_calls", 0)
        handler._calls = state + 1
        return httpx.Response(502 if state == 0 else 200, json={"ErrCode": 0})

    handler._calls = 0
    transport = httpx.MockTransport(handler)
    res_once = notify._post_webhook("http://stub.local/hook", {}, fault=None, transport=transport)
    assert res_once["ok"] and [a["status"] for a in res_once["attempts"]] == [502, 200], \
        "502 一次应触发有限重试后成功"

    def always_fail(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"code": 99991400})

    res_ex = notify._post_webhook("http://stub.local/hook", {}, fault=None,
                                  transport=httpx.MockTransport(always_fail))
    assert not res_ex["ok"] and len(res_ex["attempts"]) == 3, "持续 429 应重试 3 次后放弃且不标记成功"


# ---------- 验收 10：状态变化影响下一轮 ----------

def test_10_status_change_affects_next_run(isolated):
    t = task("T1", -2)
    r1 = rules.classify(t, TODAY)
    assert r1["event"] == rules.EVENT_OVERDUE and r1["notify"]
    t2 = {**t, "status": "已完成"}
    r2 = rules.classify(t2, TODAY)
    assert r2["event"] == rules.EVENT_COMPLETED and not r2["notify"]


# ---------- 验收 11/12：汇报一致性与离线全流程 ----------

def test_11_12_offline_full_flow_report_consistent(isolated, tasks_file):
    tasks = json.loads(tasks_file.read_text(encoding="utf-8"))["items"]
    run = _send_once(isolated, "R1", tasks)
    # 报告构建
    stats = report_mod.build("R1", run["results"], run["send_results"], run["skipped"],
                             run["source"])
    md = report_mod.render_md("R1", stats)
    (isolated["reports"] / "supplyflow_report_R1.md").write_text(md, encoding="utf-8")
    # 三维度一致性
    b = stats["dimension_1_business"]
    assert b["total"] == len(tasks) == 8
    assert b["已完成"] + b["已取消"] + b["待处理"] + b["处理中"] == 8
    rk = stats["dimension_2_risk"]
    notify_events = [r["event"] for r in run["results"] if r["notify"]]
    assert rk["今日到货"] + rk["临期"] + rk["逾期"] + rk["数据异常"] == len(notify_events)
    e = stats["dimension_3_execution"]
    assert e["sent"] == sum(1 for s in run["send_results"] if s["status"] == "sent")
    assert e["dedup_skipped"] == len(run["skipped"])
    assert "离线模拟" in stats["dimension_3_execution"]["source"], "离线模式必须如实标识"
    assert "非真实飞书" in stats["dimension_3_execution"]["source"]
    assert "维度一" in md and "维度二" in md and "维度三" in md


# ---------- 验收 13：真实飞书接驳（阻塞标记）----------

def test_13_webhook_biz_code(isolated):
    """验收 13（2026-12-30 重写）：飞书 webhook 业务失败时 HTTP 仍为 200（关键词不符 code=19024 实测），
    必须校验业务码——否则假阳性 sent 会污染共享去重状态。用 transport 桩模拟两种业务响应。"""
    import httpx

    class StubTransport(httpx.BaseTransport):
        """返回固定 JSON 响应的传输桩。"""
        def __init__(self, payload: dict):
            self.payload = payload

        def handle_request(self, request):
            body = json.dumps(self.payload).encode()
            return httpx.Response(200, content=body,
                                  headers={"content-type": "application/json"},
                                  request=request)

    msg = {"owner": "张三（模拟）", "content": "【SupplyFlow 采购提醒｜张三（模拟）】\n- [T-1] x",
           "event_keys": ["T-1|OVERDUE|2026-12-28"], "task_nos": ["T-1"], "items": []}

    # 场景 A：HTTP 200 但业务码 19024（关键词不符）→ 必须 failed 且不写 sent 状态
    notify.STATE = isolated["runtime"] / "notify_state.jsonl"
    res = notify.send([msg], "BIZ-FAIL", "2026-12-30", "webhook",
                      "https://hook.example", transport=StubTransport({"code": 19024, "msg": "Key Words Not Found"}))
    assert res[0]["status"] == "failed", "业务码非 0 不得判 sent（假阳性回归）"
    state = isolated["runtime"] / "notify_state.jsonl"
    if state.exists():
        assert not any(json.loads(l)["status"] == "sent" for l in state.read_text().splitlines() if l.strip()), \
            "业务失败不得写入 sent 去重状态"

    # 场景 B：HTTP 200 且业务码 0 → sent
    state.unlink(missing_ok=True)
    res2 = notify.send([msg], "BIZ-OK", "2026-12-30", "webhook",
                       "https://hook.example", transport=StubTransport({"StatusCode": 0, "code": 0, "msg": "success"}))
    assert res2[0]["status"] == "sent"
    assert any(json.loads(l)["status"] == "sent" and json.loads(l)["event_key"] == "T-1|OVERDUE|2026-12-28"
               for l in state.read_text().splitlines() if l.strip())


# ---------- 库存补货 P1 ----------

def test_reorder_module(isolated):
    import reorder
    cases = [
        {"sku": "S1", "name": "X", "on_hand": 120, "safety_stock": 200, "daily_usage": 25,
         "lead_time_days": 7, "in_transit": 0},
        {"sku": "S2", "name": "Y", "on_hand": 500, "safety_stock": 300, "daily_usage": 20,
         "lead_time_days": 5, "in_transit": 100},
        {"sku": "S3", "name": "Z", "on_hand": None, "safety_stock": 100, "daily_usage": 10,
         "lead_time_days": 4, "in_transit": 0},
    ]
    r = [reorder.suggest(c) for c in cases]
    assert r[0]["suggest_qty"] == 200 + 25 * 7 - 120, "补货点公式错误"
    assert r[1]["suggest_qty"] == 0, "库存充足不应建议补货"
    assert "缺失" in r[2]["anomaly"], "缺失字段应列为待补充"
