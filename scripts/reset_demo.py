"""SupplyFlow 演示一键重置：仅清理本项目生成的运行时与报告，重新生成合成数据。

不影响任何非本项目创建的数据；不触碰真实飞书环境。
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = ROOT / "runtime"
REPORTS = ROOT / "reports"


def main() -> None:
    for target in (RUNTIME, REPORTS):
        if target.exists():
            shutil.rmtree(target)
        try:
            target.mkdir(exist_ok=True)
        except FileExistsError:
            pass
    subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_fixtures.py"),
                    "--force"], check=True)
    print("[ok] 已重置：runtime/ reports/ 清空，合成数据已按今日日期重新生成")


if __name__ == "__main__":
    main()
