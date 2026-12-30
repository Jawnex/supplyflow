"""SupplyFlow demo 通用工具：路径、配置加载、JSONL 读写、lark-cli 通道封装。

独立重建的脱敏演示实现，不复制任何历史企业代码。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures"
RUNTIME = ROOT / "runtime"
REPORTS = ROOT / "reports"

# 路径甲：所有飞书 API 调用经 lark-cli 通用通道，App Secret 仅存于 lark-cli 本地配置
LARK_CLI = shutil.which("lark-cli") or "/Users/jawnex/.nvm/versions/node/v20.20.2/bin/lark-cli"

VALID_STATUSES = ("待处理", "处理中", "已完成", "已取消")
ACTIVE_STATUSES = ("待处理", "处理中")

DATE_RE = None  # 延迟编译见 parse_date


def load_env() -> dict:
    env: dict = {}
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def ensure_dirs() -> None:
    for d in (FIXTURES, RUNTIME, REPORTS):
        try:
            d.mkdir(exist_ok=True)
        except FileExistsError:
            pass


def append_jsonl(path: Path, record: dict) -> None:
    with path.open("a", encoding="utf-8") as fp:
        fp.write(json.dumps(record, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def parse_date(value) -> str | None:
    """解析日期字段，返回 YYYY-MM-DD；无效返回 None（异常由 rules 判定）。"""
    import re
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
    if not m:
        return None
    try:
        datetime.strptime(s, "%Y-%m-%d")
    except ValueError:
        return None
    return s


def lark_api(method: str, path: str, params: dict | None = None,
             data: dict | None = None, identity: str = "user") -> dict:
    """经 lark-cli api 通用通道调用飞书开放平台，返回 data 层。

    默认 user 身份（路径甲最终形态：文件归本人，UI 可见可管理）。
    调用方不接触 App Secret / Access Token；错误如实上抛不吞掉。
    子进程环境清除 NODE_OPTIONS（WorkBuddy shim 曾导致 lark-cli token 落盘
    rename 报 EPERM，网络调用虽不受影响，统一清除以保证行为一致）。
    """
    args = [LARK_CLI, "api", method, path]
    if identity != "auto":
        args += ["--as", identity]
    if params:
        args += ["--params", json.dumps(params, ensure_ascii=False)]
    if data is not None:
        args += ["--data", json.dumps(data, ensure_ascii=False)]
    child_env = {k: v for k, v in os.environ.items() if k != "NODE_OPTIONS"}
    r = subprocess.run(args, capture_output=True, text=True, timeout=60, env=child_env)
    out = r.stdout.strip() or r.stderr.strip()
    if not out:
        raise RuntimeError(f"lark_api {method} {path} 无输出 (rc={r.returncode})")
    try:
        d = json.loads(out)  # lark-cli 输出为多行 pretty-print JSON，整体解析
    except json.JSONDecodeError:
        d = json.loads(out.splitlines()[0])
    if d.get("ok") is False:
        err = d.get("error", {})
        raise RuntimeError(
            f"lark_api {method} {path} 失败: {err.get('subtype')}: {err.get('message')}")
    return d.get("data", d)
