# SupplyFlow｜企业采购与库存协同自动化（真实飞书接驳演示工程）

> 基于 2026-07 个人实践（飞书多维表格 + n8n + Python 采购到货提醒、库存补货计算）**独立重建**的脱敏演示工程。不含任何前司代码、配置或业务数据；所有历史能力与新增能力的边界见 `docs/capability_mapping.md`。

## 一、项目背景与要解决的问题

企业采购流程里有一个高频痛点：**到货节点全靠人盯**。采购任务散落在表格里，哪些今天到货、哪些临期、哪些已经逾期、哪些数据本身就有问题（缺负责人 / 缺日期），没有人主动知道——等发现逾期时已经影响生产计划。

SupplyFlow 用「多维表格 + 自动化引擎」把这件事变成闭环：

| 问题 | 方案 |
|---|---|
| 到货节点无人盯 | 定时/手动触发工作流，自动读取台账按风险分类（今日到货 / 临期 / 逾期 / 数据异常，四类互斥） |
| 通知无差别轰炸 | 按负责人分组，一条结构化消息汇总其名下全部待办（任务编号、风险标签、预计日期） |
| 重复输入重复提醒 | 稳定事件键 + 当天窗口持久化去重，Python 与 n8n **跨入口共享同一去重状态** |
| 异常数据混进正常批次 | 缺日期 / 缺负责人 / 格式错误单条隔离，不阻断整批 |
| 自动化本身不可审计 | 每轮执行写回「自动化执行记录」表（结果 sent / failed / skipped + 异常原因），失败降级本地 JSONL 如实留痕 |
| 口径不可信的统计汇报 | 三维度管理汇报（业务 / 风险 / 系统执行）全部由程序基于真实数据生成，禁止 AI 编造 |

**明确边界**：不自动下单、不变更采购数量与审批状态；离线模式通知为本地文件模拟（明确标注）；补货计算仅输出建议（`reorder.py`，独立模块未接工作流）。

## 二、技术栈

| 层 | 选型 | 说明 |
|---|---|---|
| 数据层 | 飞书多维表格（Base v3 API） | 采购任务台账 / 库存台账 / 自动化执行记录 三表模型；user 身份（OAuth Device Flow）建 Base，UI 可见 |
| 自动化引擎 | n8n 2.8.4（独立实例） | 10 节点工作流：手动触发 → 注入环境变量配置 → 获取 token → 读取台账 → 规则分类 → 去重分组 → 发送群消息 → 统计 → 写回执行记录 |
| 脚本层 | Python 3（无框架，纯标准库 + httpx） | 与 n8n **同一套规则逻辑双实现**（`rules.py` ↔ 工作流 JS Code 节点），pytest 验证口径一致性 |
| 通知 | 飞书群自定义机器人 Webhook | 自定义关键词安全设置；**业务码校验**（见下） |
| 凭据管理 | `.env` + gitignore | 全部凭据仅本人本地填写，仓库零真实凭据；n8n 凭据经环境变量注入（启动脚本自动加载），不硬编码 |
| 测试 | pytest（15 passed + 1 skipped） | 含 Python/JS 逻辑一致性回归、Webhook 业务码校验回归 |

**踩坑沉淀（面试可讲的真实细节）：**

- **HTTP 200 ≠ 业务成功**：飞书群机器人业务失败（如关键词不匹配，`code=19024`）时 HTTP 仍是 200。双侧（Python + n8n）最终都以响应体业务码判成败，失败不写 sent 状态、不污染去重状态、不盲目重试（仅 429/5xx 网络级重试 3 次）。
- **user 身份与 bot 身份差异**：user_access_token 下 bitable v1 建 Base 报 `invalid_parameters`，统一迁移 base v3 API（字段 type 为字符串、批量写入为 fields+rows 行式、读回为行式数组）。
- **n8n 排障方法论**：UI 全绿 ≠ 验收通过（onError continue 的失败节点也显示绿色）；用 `n8n execute --id` 无头执行拿全量节点输出，配合执行数据的扁平化数组解引用定位真因。
- **跨入口去重**：Python 与 n8n 共享同一 `notify_state.jsonl`（经 `SUPPLYFLOW_NOTIFY_STATE` 注入），任一入口发过的同日同事件不再重发。

## 三、目录结构

```
demo/
├── README.md                    ← 本文件
├── .env.example                 ← 凭据模板（真实凭据仅本人填 .env，不提交）
├── .gitignore                   ← 排除 .env / runtime / reports / fixtures 数据
├── workflows/                   ← n8n 工作流导出（10 节点，默认不激活，手动触发）
├── scripts/
│   ├── rules.py                 ← 分类规则：今日/临期/逾期/异常（与 n8n JS 同口径）
│   ├── run_feishu.py            ← 真实接驳全流程（读 Base → 分类 → 群发 → 写回执行记录）
│   ├── run_offline.py           ← 离线兜底全流程（本地文件模拟通知，支持故障注入）
│   ├── notify.py                ← Webhook 通道：业务码校验 + 去重 + 有限重试
│   ├── provision_feishu.py      ← base v3 一键建 Base / 建表 / 灌合成数据
│   ├── report.py                ← 三维度管理汇报（JSON + MD）
│   ├── reorder.py               ← P1 补货建议（独立模块）
│   ├── n8n_ctl.sh               ← n8n 独立实例启停 / 工作流导入 / 环境注入
│   ├── common.py                ← lark-cli 统一 API 通道（bot/user 双身份）
│   ├── generate_fixtures.py     ← 合成数据（日期按演示当天动态生成）
│   └── reset_demo.py            ← 一键重置
├── fixtures/                    ← 合成数据：8 条采购任务 + 5 条库存（gitignore）
├── runtime/                     ← 运行时：去重状态 / 模拟通知 / n8n 用户目录（gitignore）
├── tests/                       ← pytest 验收测试
└── docs/
    ├── demo_playbook.md         ← 8–12 分钟现场演示操作手册（S0–S8）
    ├── interview_script.md      ← 面试讲解稿
    ├── capability_mapping.md    ← 历史能力 vs 新增能力逐项对照（不夸大实绩）
    ├── base_model.md            ← 三表字段模型与初始化方案
    ├── authorization_checklist.md ← 授权清单 + S1–S5 联调证据链
    ├── lark_migration.md        ← Lark 国际版迁移思路（未实测，仅说明）
    └── limitations.md           ← 已知限制与风险清单
```

## 四、快速开始

### 方案 C：离线演示（开箱即用，无需任何凭据）

```bash
cd demo
python3 scripts/reset_demo.py                      # 重置 runtime/reports，按今日重新生成合成数据
python3 scripts/run_offline.py --task-id SF-001    # 全流程：分类 → 模拟通知 → 执行记录
python3 scripts/report.py --task-id SF-001         # 三维度管理汇报
python3 -m pytest tests -q --basetemp=/tmp/sf-t    # 15 项验收测试
```

故障重试演示：`run_offline.py --fault 502_once`（失败一次重试成功）→ `--fault 502`（3 次耗尽，如实记 failed）。

### 方案 A：真实飞书接驳（S1–S5 全链路）

前提：完成 `docs/authorization_checklist.md` 的 A 类授权（自建飞书应用 + `bitable:app` 权限发布生效 + 测试群自定义机器人）。

```bash
cd demo
cp .env.example .env    # 本人填写：FEISHU_APP_ID/SECRET、Base 标识、群机器人 Webhook
python3 scripts/provision_feishu.py               # S2：base v3 一键建 Base + 三表 + 灌合成数据
python3 scripts/run_feishu.py --task-id SF-LIVE   # S3：读 Base → 分类 → 群发 → 写回执行记录
python3 scripts/run_feishu.py --task-id SF-LIVE-2 # S5：二次执行，当天窗口去重（发送 0 / 跳过 N）
bash scripts/n8n_ctl.sh start                     # 启动 n8n 独立实例（127.0.0.1:5679，自动注入环境变量）
                                                  # → 浏览器导入 workflows/ 工作流，手动触发走引擎链路
python3 scripts/report.py --task-id SF-LIVE       # 三维度汇报
```

### 现场演示剧本

按 `docs/demo_playbook.md` 的 S0–S8 走：展示 Base 三表与画布 → 台账新增任务 → 触发 → 群消息按负责人分组 → **再触发一次验证去重** → 改数据再触发验证异常恢复 → 汇报 →（可选）补货建议 → Lark 迁移口述。

## 五、验收结果（2026-12-30）

| 验收项 | 结果 |
|---|---|
| S2 建 Base（base v3，user 身份） | ✅ 正式 Base 三表 + 执行记录表，UI「最近」可见 |
| S3 真实群发 | ✅ 3 组消息全 success，Base 回读 sent |
| S4 n8n 引擎链路 | ✅ CLI 无头执行 10/10 节点打通 |
| S5 跨入口去重闭环 | ✅ n8n 读 Python 写入的共享状态，同日重触发 0 组发送 |
| Webhook 业务码校验 | ✅ 19024 场景回归测试覆盖（failed 判定 + 状态不污染） |
| pytest | ✅ 15 passed + 1 skipped |
