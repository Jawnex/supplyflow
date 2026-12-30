# SupplyFlow

面向企业采购到货场景的轻量级自动化提醒系统：飞书多维表格管理业务数据，n8n 编排自动化流程，确定性规则引擎完成风险分类，最终把每位负责人需要处理的事项以一条结构化消息送达飞书群。

项目源于 2026 年 7 月我在采购运营支持中接触到的实际场景：采购任务散落在表格里，到货节点靠人盯，提醒群发无差别、重复输入重复打扰、坏数据混进正常批次、自动化本身没有执行痕迹。SupplyFlow 在同一业务形态上独立重建并补齐这些缺口——风险分类、按负责人分组、跨入口去重、异常隔离、执行记录写回——所有数据为脱敏合成数据，不含原企业环境的任何代码、配置或业务数据。

## 核心功能

| 能力 | 说明 |
|---|---|
| 风险分类 | 四类互斥口径：数据异常 > 已逾期 > 今日到货 > 临期，优先级固定、口径可回归 |
| 分组提醒 | 按负责人分组，每人一条结构化消息（任务编号、状态、风险标签、预计日期） |
| 跨入口去重 | 稳定事件键 + 当天窗口持久化去重，Python 与 n8n 共享同一状态，同日同事件不重发 |
| 异常隔离 | 缺日期 / 缺负责人 / 格式错误的任务单条隔离并标注原因，不阻断整批 |
| 有限重试 | 仅网络级错误（429/5xx）重试三次，耗尽后如实记录；业务失败不进入重试 |
| 执行审计 | 每轮执行写回「自动化执行记录」表（结果、失败原因），写回失败降级本地 JSONL |
| 运营汇报 | 三维度管理汇报（业务 / 风险 / 系统执行），由程序基于真实记录统计生成 |
| 补货建议 | 库存补货点计算，独立扩展模块，仅输出建议不自动采购 |

## 系统架构与技术选型

```mermaid
flowchart LR
    Base["飞书多维表格<br/>采购任务台账 · 库存台账 · 自动化执行记录"]
    Engine["自动化流程<br/>n8n 工作流（10 节点）/ Python 脚本<br/>同一规则口径 · 共享去重状态"]
    Bot["飞书群机器人<br/>Webhook"]
    Report["运营汇报 · 补货建议<br/>Python 独立模块"]

    Base -- "读取" --> Engine
    Engine -- "按负责人分组提醒" --> Bot
    Engine -- "写回执行记录" --> Base
    Engine --> Report
```

| 层 | 选型 | 职责与理由 |
|---|---|---|
| 数据层 | 飞书多维表格（Base v3 API） | 业务人员可直接录入维护，开放 API 支撑建表与读写 |
| 编排层 | n8n 2.8.4，10 节点工作流 | 跨系统调用可视化编排；凭据经环境变量注入，不落进工作流定义 |
| 规则层 | Python `rules.py` + n8n Code 节点（JavaScript） | 分类是确定性逻辑，双实现面向不同执行入口，测试套件交叉验证口径一致 |
| 通知层 | 飞书群自定义机器人 Webhook | 成败判定以响应体业务码为准，HTTP 状态仅作通信校验 |
| 汇报层 | Python 程序统计（JSON + Markdown） | 统计可复现；AI 仅在统计产出后做可选的自然语言总结，不参与规则判断、不生成数据 |
| 凭据 | `.env`（gitignore）+ 环境变量注入 | 凭据仅存本地，不进入仓库 |

## 快速开始

前置要求：Python 3.10+（脚本层仅依赖标准库 + httpx）；n8n 2.8.4（实测运行于 Node.js v20.20.2，仅编排入口需要）；lark-cli（仅真实飞书接驳需要，飞书 API 经其统一通道）。

### 离线模式（无需外部服务与凭据）

```bash
git clone https://github.com/Jawnex/supplyflow.git
cd supplyflow
python3 -m pip install -r requirements.txt

python3 scripts/reset_demo.py                      # 重置运行时目录，按当天日期生成合成数据
python3 scripts/run_offline.py --task-id SF-001    # 分类 → 模拟通知（本地文件）→ 执行记录
python3 scripts/report.py --task-id SF-001         # 三维度汇报（reports/ 下输出 JSON + MD）
python3 -m pytest tests -q --basetemp=/tmp/sf-t    # 测试套件
```

故障注入验证重试路径：`--fault 502_once`（失败一次重试成功）、`--fault 502`（三次耗尽，如实记 failed）。

### 真实飞书接驳

复制 `.env.example` 为 `.env` 并填入应用凭据与 Base 标识（仅存本地，已被 gitignore），然后：

```bash
python3 scripts/provision_feishu.py                # Base v3 一键建 Base / 三表 / 灌合成数据
python3 scripts/run_feishu.py --task-id SF-LIVE    # 读 Base → 分类 → 群发 → 写回执行记录
python3 scripts/run_feishu.py --task-id SF-LIVE-2  # 二次执行：当天同事件全部跳过
bash scripts/n8n_ctl.sh start                      # 启动独立 n8n 实例（127.0.0.1:5679）
```

应用权限发布、测试群机器人配置等授权步骤见 `docs/authorization_checklist.md`；现场演示剧本见 `docs/demo_playbook.md`。

### 工程目录

```
├── workflows/     n8n 工作流导出（10 节点，默认不激活）
├── scripts/       主流程、规则引擎、通知通道、汇报、n8n 启停（入口见上）
├── tests/         pytest 验收测试
├── fixtures/      合成数据（日期按运行当天生成，gitignore）
├── docs/          操作手册、能力对照、限制清单、授权清单
└── assets/        运行截图（待补充）
```

## 作者

**JawneX** — 关注 AI 应用工程、业务流程自动化与企业数字化实践。

- 在线作品集：https://jawnex-portfolio.netlify.app/
- GitHub：https://github.com/Jawnex
