"""JS 规则一致性测试：真实执行工作流导出中的 Code 节点 JS，与 Python 同口径对比。

不依赖 n8n 服务，直接用 Node vm 执行 workflow JSON 中的 jsCode（stub $ / $input）。
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import notify  # noqa: E402
import rules  # noqa: E402

WF = ROOT / "workflows" / "supplyflow-procurement-reminder.json"
RUN_DAY = "2026-12-30"
TODAY = date(2026, 12, 30)

RECORDS = [
    ("PO-9001", "明日到货件", "甲（模拟）", str(TODAY + timedelta(days=1)), "处理中"),
    ("PO-9002", "今日到货件", "乙（模拟）", str(TODAY), "处理中"),
    ("PO-9003", "逾期件", "甲（模拟）", str(TODAY - timedelta(days=1)), "处理中"),
    ("PO-9004", "正常件", "乙（模拟）", str(TODAY + timedelta(days=5)), "待处理"),
    ("PO-9005", "已完成件", "甲（模拟）", str(TODAY - timedelta(days=2)), "已完成"),
    ("PO-9006", "已取消件", "乙（模拟）", str(TODAY + timedelta(days=3)), "已取消"),
    ("PO-9007", "缺日期件", "甲（模拟）", None, "处理中"),
    ("PO-9008", "缺负责人件", "", str(TODAY + timedelta(days=2)), "待处理"),
    ("PO-9009", "坏日期件", "乙（模拟）", "2026/12/31", "处理中"),
    ("PO-9010", "非法状态件", "甲（模拟）", str(TODAY), "草稿"),
    ("PO-9011", "时间戳日期件", "丙（模拟）", int(datetime(2026, 12, 30, 0, 0).timestamp() * 1000), "处理中"),
]


def _mock_feishu_response() -> dict:
    return {"code": 0, "data": {"items": [
        {"record_id": f"rec{i}", "fields": {"任务编号": no, "采购事项": title,
                                             "负责人": owner or [],
                                             "预计到货日期": d, "任务状态": st}}
        for i, (no, title, owner, d, st) in enumerate(RECORDS)
    ]}}


def _py_results() -> list[dict]:
    def conv(d):
        # 毫秒时间戳 → 本地时区 YYYY-MM-DD（与 run_feishu.field_val 同规则，覆盖 bitable v1 真实读回形态）
        if isinstance(d, (int, float)) and d > 10**11:
            return datetime.fromtimestamp(d / 1000).strftime("%Y-%m-%d")
        return d
    tasks = [{"task_no": no, "title": t, "owner": o, "expected_date": conv(d), "status": s}
             for no, t, o, d, s in RECORDS]
    return rules.classify_all(tasks, TODAY)


def _run_js(node_name_hint: str, stub: dict) -> any:
    harness = r'''
const fs = require("fs"), vm = require("vm");
const [wfPath, nodeName, stubPath] = process.argv.slice(1); // node -e 无脚本名，参数从 1 开始
const wf = JSON.parse(fs.readFileSync(wfPath, "utf8"));
const node = wf.nodes.find(n => n.name.includes(nodeName));
if (!node) throw new Error("node not found: " + nodeName);
const stub = JSON.parse(fs.readFileSync(stubPath, "utf8"));
const sandbox = {
  $: (name) => {
    const v = stub.select[name];
    if (v === undefined) throw new Error("no stub: " + name);
    // n8n 的 $() 混合 API：item 是属性（.item.json），first()/all() 是方法
    return { item: v.item, first: () => v.first, all: () => v.all };
  },
  $input: { first: () => stub.input.first, all: () => stub.input.all, item: stub.input.item },
  require: (mod) => { if (mod === "fs") return require("fs"); throw new Error("module not allowed: " + mod); },
  console,
};
const fn = "(function(){\n" + node.parameters.jsCode + "\n})()";
const out = vm.runInNewContext(fn, sandbox, { timeout: 5000 });
console.log(JSON.stringify(out));
'''
    stub_file = ROOT / "runtime" / "js_stub_tmp.json"
    try:
        stub_file.parent.mkdir(exist_ok=True)
    except FileExistsError:
        pass
    stub_file.write_text(json.dumps(stub), encoding="utf-8")
    r = subprocess.run(["node", "-e", harness, str(WF), node_name_hint, str(stub_file)],
                       capture_output=True, text=True, timeout=30)
    try:
        stub_file.unlink()
    except OSError:
        pass
    assert r.returncode == 0, f"JS 执行失败: {r.stderr[:400]}"
    return json.loads(r.stdout.strip().splitlines()[-1])


def _norm(items: list[dict]) -> dict:
    return {i["task_no"]: {k: i.get(k) for k in
                           ("event", "notify", "expected_date", "owner", "status", "anomaly_reason")}
            for i in items}


def test_14a_classify_parity_python_vs_workflow_js():
    """双实现一致性：业务/风险分类与异常处理逐字段一致。"""
    stub = {
        "select": {"运行配置（来自环境变量，不硬编码凭据）": {"item": {"json": {"runDay": RUN_DAY}}}},
        "input": {"first": {"json": _mock_feishu_response()}},
    }
    js = _run_js("规则分类", stub)
    js_norm = _norm([x["json"] for x in js])
    py_norm = _norm(_py_results())
    assert js_norm.keys() == py_norm.keys(), "两侧处理的任务集合不一致"
    for k in py_norm:
        assert js_norm[k] == py_norm[k], f"任务 {k} 分类不一致:\nPY={py_norm[k]}\nJS={js_norm[k]}"


def test_14b_dedup_group_parity_python_vs_workflow_js():
    """双实现一致性：去重 + 通知分组与 Python 同口径。"""
    results = _py_results()
    # 共享状态文件模拟：甲的逾期事件当天已发送（去重节点经 fs 直读，须真实落盘）
    overdue_key = ""
    for r in results:
        if r["event"] == rules.EVENT_OVERDUE:
            overdue_key = rules.event_key(r["task_no"], r["event"], r["expected_date"])
    state_stub = ROOT / "runtime" / "js_parity_state_stub.jsonl"
    try:
        state_stub.parent.mkdir(exist_ok=True)
    except FileExistsError:
        pass
    state_stub.write_text(json.dumps({"event_key": overdue_key, "status": "sent",
                                      "sent_day": RUN_DAY, "sent_at": RUN_DAY + "T00:00:00+08:00"},
                                     ensure_ascii=False) + "\n", encoding="utf-8")
    stub = {
        "select": {
            "运行配置（来自环境变量，不硬编码凭据）": {"item": {"json": {"runDay": RUN_DAY,
                                                    "notifyStatePath": str(state_stub)}}},
        },
        "input": {"all": [{"json": r} for r in results]},
    }
    js = _run_js("去重与按负责人分组", stub)
    js_data = js[0]["json"] if isinstance(js, list) else js
    # Python 侧期望：直接调用生产 dedup（与 JS 节点应为同口径），状态文件隔离到临时目录
    state_file = ROOT / "runtime" / "js_parity_state_tmp.jsonl"
    try:
        state_file.parent.mkdir(exist_ok=True)
    except FileExistsError:
        pass
    state_file.write_text(json.dumps({"event_key": overdue_key, "status": "sent",
                                      "sent_day": RUN_DAY, "sent_at": RUN_DAY + "T00:00:00+08:00"},
                                     ensure_ascii=False) + "\n", encoding="utf-8")
    orig_state = notify.STATE
    notify.STATE = state_file
    try:
        py_pending, py_skipped = notify.dedup(rules.build_notifications(results), RUN_DAY)
    finally:
        notify.STATE = orig_state
        try:
            state_file.unlink()
        except OSError:
            pass
    skipped_py = sorted({n for s in py_skipped for n in s["task_nos"]})
    js_groups = {g["owner"]: sorted(g["task_nos"]) for g in js_data["groups"]}
    py_groups = {m["owner"]: sorted(m["task_nos"]) for m in py_pending}
    assert js_data["skipped_task_nos"] == skipped_py, \
        f"去重跳过不一致: JS={js_data['skipped_task_nos']} PY={skipped_py}"
    for owner, nos in py_groups.items():
        assert js_groups.get(owner) == nos, f"分组不一致 [{owner}]: JS={js_groups.get(owner)} PY={nos}"
    assert len(js_data["groups"]) == len(py_groups), "分组数量不一致"
    try:
        state_stub.unlink()
    except OSError:
        pass
