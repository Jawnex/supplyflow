"""S2：飞书测试 Base 初始化（经 lark-cli 复用本人已授权个人测试应用，user 身份）。

一次性初始化脚本：创建独立测试 Base + 三表 + 灌入合成数据，并把 Base 标识写入 demo/.env。
只操作本项目创建的 Base；不读取、不输出任何 App Secret / Access Token。

飞书 base v3 API（user_access_token 下 bitable v1 建 Base 已不可用，实测证据）：
- 建库  POST /open-apis/base/v3/bases                     响应 data.base.base_token
- 建表  POST /open-apis/base/v3/bases/{token}/tables      字段 type 为字符串（text/number/select/datetime），
                                                          select 的 options 放字段级；响应 data.table.id
- 写记录 POST .../tables/{tbl}/records/batch_create       body 为 {"fields":[列名],"rows":[[值...]]}，空值 null
- 读记录 GET  .../tables/{tbl}/records?limit=N            响应行式数组 data.data + data.fields + data.record_id_list
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"

from common import lark_api  # noqa: E402  # 统一经 lark-cli 通道（user 身份），Secret 不出本地配置

BASE_NAME = "SupplyFlow演示测试台"


def field(name: str, type_: str, options: list[str] | None = None) -> dict:
    f = {"name": name, "type": type_}
    if options:
        f["options"] = [{"name": o} for o in options]
    return f


TABLES = [
    {"name": "采购任务台账", "fields": [
        field("任务编号", "text"),
        field("采购事项", "text"),
        field("负责人", "text"),
        field("预计到货日期", "datetime"),
        field("任务状态", "select", ["待处理", "处理中", "已完成", "已取消"]),
        field("优先级", "select", ["高", "中", "低"]),
        field("备注", "text"),
    ]},
    {"name": "库存台账", "fields": [
        field("SKU", "text"),
        field("物料名称", "text"),
        field("当前库存", "number"),
        field("安全库存", "number"),
        field("日均消耗量", "number"),
        field("采购周期", "number"),
        field("在途数量", "number"),
    ]},
    {"name": "自动化执行记录", "fields": [
        field("执行编号", "text"),
        field("任务编号", "text"),
        field("事件类型", "text"),
        field("执行结果", "text"),
        field("通知状态", "text"),
        field("执行时间", "datetime"),
        field("异常原因", "text"),
    ]},
]


def call(method: str, path: str, data: dict) -> dict:
    return lark_api(method, path, data=data)


def to_batch(rows: list[dict]) -> dict:
    """dict 列表转 v3 行式批量写入结构；列名按首次出现顺序，缺失单元格补 null。"""
    fields = list(dict.fromkeys(k for r in rows for k in r))
    return {"fields": fields,
            "rows": [[r.get(k) for k in fields] for r in rows]}


def d(offset: int) -> str:
    return (datetime.now() + timedelta(days=offset)).strftime("%Y-%m-%d")


def build_tasks() -> list[dict]:
    return [
        {"任务编号": "PO-2026-001", "采购事项": "铝合金型材 6063 采购", "负责人": "张采购（模拟角色）",
         "预计到货日期": d(1), "任务状态": "处理中", "优先级": "高", "备注": "明日到货场景"},
        {"任务编号": "PO-2026-002", "采购事项": "不锈钢紧固件采购", "负责人": "李采购（模拟角色）",
         "预计到货日期": d(0), "任务状态": "处理中", "优先级": "高", "备注": "今日到货场景"},
        {"任务编号": "PO-2026-003", "采购事项": "包装纸箱采购", "负责人": "张采购（模拟角色）",
         "预计到货日期": d(-2), "任务状态": "处理中", "优先级": "中", "备注": "已逾期场景"},
        {"任务编号": "PO-2026-004", "采购事项": "电子连接器采购", "负责人": "王采购（模拟角色）",
         "预计到货日期": d(5), "任务状态": "待处理", "优先级": "中", "备注": "正常待到货场景"},
        {"任务编号": "PO-2026-005", "采购事项": "办公耗材采购", "负责人": "李采购（模拟角色）",
         "预计到货日期": d(-1), "任务状态": "已完成", "优先级": "低", "备注": "已完成不提醒"},
        {"任务编号": "PO-2026-006", "采购事项": "劳保手套采购", "负责人": "王采购（模拟角色）",
         "预计到货日期": d(3), "任务状态": "已取消", "优先级": "低", "备注": "已取消不提醒"},
        {"任务编号": "PO-2026-007", "采购事项": "传感器模组采购", "负责人": "张采购（模拟角色）",
         "任务状态": "处理中", "优先级": "高", "备注": "预计到货日期缺失"},
        {"任务编号": "PO-2026-008", "采购事项": "亚克力板材采购",
         "预计到货日期": d(2), "任务状态": "待处理", "优先级": "中", "备注": "负责人缺失"},
    ]


def build_inventory() -> list[dict]:
    return [
        {"SKU": "SKU-A01", "物料名称": "铝合金型材 6063", "当前库存": 120, "安全库存": 200,
         "日均消耗量": 25, "采购周期": 7, "在途数量": 0},
        {"SKU": "SKU-B02", "物料名称": "不锈钢紧固件", "当前库存": 500, "安全库存": 300,
         "日均消耗量": 20, "采购周期": 5, "在途数量": 100},
        {"SKU": "SKU-C03", "物料名称": "包装纸箱", "当前库存": 80, "安全库存": 150,
         "日均消耗量": 30, "采购周期": 3, "在途数量": 0},
        {"SKU": "SKU-D04", "物料名称": "电子连接器", "当前库存": 400, "安全库存": 200,
         "日均消耗量": 15, "采购周期": 10, "在途数量": 50},
        {"SKU": "SKU-E05", "物料名称": "劳保手套", "安全库存": 100,
         "日均消耗量": 10, "采购周期": 4, "在途数量": 0},
    ]


def update_env(updates: dict) -> None:
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    keys = list(updates)
    seen = set()
    out = []
    for line in lines:
        k = line.split("=", 1)[0].strip() if "=" in line and not line.startswith("#") else None
        if k in updates:
            out.append(f"{k}={updates[k]}")
            seen.add(k)
        else:
            out.append(line)
    for k in keys:
        if k not in seen:
            out.append(f"{k}={updates[k]}")
    ENV_FILE.write_text("\n".join(out) + "\n", encoding="utf-8")


def main() -> None:
    print("[S2-1] 创建独立测试 Base（user 身份，归本人云空间）...")
    base = call("POST", "/open-apis/base/v3/bases", {"name": BASE_NAME})
    app_token = base["base_token"]
    print(f"  base_token={app_token}")

    table_ids = {}
    for spec in TABLES:
        print(f"[S2-2] 建表 {spec['name']} ...")
        t = call("POST", f"/open-apis/base/v3/bases/{app_token}/tables",
                 {"name": spec["name"], "fields": spec["fields"]})
        table_ids[spec["name"]] = t["id"]
        print(f"  table_id={table_ids[spec['name']]}")

    print("[S2-3] 灌入合成数据 ...")
    call("POST", f"/open-apis/base/v3/bases/{app_token}/tables/{table_ids['采购任务台账']}/records/batch_create",
         to_batch(build_tasks()))
    call("POST", f"/open-apis/base/v3/bases/{app_token}/tables/{table_ids['库存台账']}/records/batch_create",
         to_batch(build_inventory()))
    print("  采购任务 8 条 + 库存样本 5 条 已写入")

    update_env({"FEISHU_TEST_BASE_APP_TOKEN": app_token,
                "FEISHU_TABLE_PROCUREMENT": table_ids["采购任务台账"],
                "FEISHU_TABLE_INVENTORY": table_ids["库存台账"],
                "FEISHU_TABLE_EXEC_LOG": table_ids["自动化执行记录"]})
    print(f"[S2-4] Base 标识已写入 {ENV_FILE.name}（不含任何 Secret）")
    print("[ok] S2 完成：仅操作本脚本创建的 Base")


if __name__ == "__main__":
    main()
