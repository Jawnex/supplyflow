"""SupplyFlow 演示测试夹具：隔离临时目录，不污染演示运行时，不触碰真实飞书。"""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import common  # noqa: E402
import notify  # noqa: E402
import report as report_mod  # noqa: E402
import run_offline  # noqa: E402


@pytest.fixture()
def isolated(tmp_path, monkeypatch):
    """将全部模块路径重定向到临时目录。"""
    fixtures = tmp_path / "fixtures"
    runtime = tmp_path / "runtime"
    reports = tmp_path / "reports"
    for d in (fixtures, runtime, reports):
        d.mkdir()
    monkeypatch.setattr(common, "FIXTURES", fixtures)
    monkeypatch.setattr(common, "RUNTIME", runtime)
    monkeypatch.setattr(common, "REPORTS", reports)
    monkeypatch.setattr(notify, "STATE", runtime / "notify_state.jsonl")
    monkeypatch.setattr(notify, "SENT_DIR", runtime / "sent_notifications")
    monkeypatch.setattr(report_mod, "REPORTS", reports)
    monkeypatch.setattr(report_mod, "RUNTIME", runtime)
    monkeypatch.setattr(run_offline, "FIXTURES", fixtures)
    monkeypatch.setattr(run_offline, "RUNTIME", runtime)
    return {"fixtures": fixtures, "runtime": runtime, "reports": reports}


@pytest.fixture()
def tasks_file(isolated):
    """动态生成当日 fixtures（与演示同口径）。"""
    import subprocess as sp
    gen = ROOT / "scripts" / "generate_fixtures.py"
    sp.run([sys.executable, str(gen)], check=True, capture_output=True,
           cwd=str(ROOT))  # 生成到真实 fixtures（脚本从 common 读路径）
    # 复制进隔离目录并按隔离路径重算日期
    sys.path.insert(0, str(ROOT / "scripts"))
    import generate_fixtures as gf
    data = {"meta": {"generated_on": common.today()}, "items": gf.build_tasks()}
    f = isolated["fixtures"] / "procurement_tasks.json"
    f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return f


N8N_BIN = Path.home() / ".nvm/versions/node/v20.20.2/bin/n8n"
N8N_TEST_PORT = 5679


def n8n_workflow_count(user_folder: Path) -> int:
    db = user_folder / "database.sqlite"
    if not db.exists():
        return -1
    try:
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        n = c.execute("SELECT COUNT(*) FROM workflow_entity").fetchone()[0]
        c.close()
        return n
    except sqlite3.Error:
        return -1


@pytest.fixture(scope="session")
def n8n_isolated():
    """验收 1/2：独立 n8n 实例启动验证。

    当前 Agent 会话环境中 n8n 任意子命令静默挂起（沙箱内外均复现，进程零输出、
    user folder 零写入），疑似启动联网检查被阻断。按任务书要求如实标记阻塞，
    改为静态验证：启停脚本语法、工作流 JSON 有效性、隔离配置与默认不激活。
    本人在自己终端运行 scripts/n8n_ctl.sh start 即可完成真实启动验收。
    """
    import subprocess
    # 静态验证
    ctl = ROOT / "scripts" / "n8n_ctl.sh"
    r = subprocess.run(["bash", "-n", str(ctl)], capture_output=True)
    wf = json.loads((ROOT / "workflows" / "supplyflow-procurement-reminder.json")
                    .read_text(encoding="utf-8"))
    before_main = n8n_workflow_count(Path.home() / ".n8n")
    return {"static_ok": r.returncode == 0, "workflow": wf,
            "before_main": before_main,
            "blocked": True,
            "reason": "n8n 启动在本 Agent 会话环境静默挂起（沙箱内外均复现），"
                      "需本人在终端运行 n8n_ctl.sh start 完成真实启动验收"}
