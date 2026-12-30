# SupplyFlow 现场演示操作手册（8–12 分钟）

> 两种模式：**方案 A（真实飞书）**需本人完成授权清单；**方案 C（离线模拟）**开箱即用。演示主线优先方案 A，离线兜底随时可切。

## 演示前环境检查（2 分钟，演示前一天完成）

```bash
cd "01_SupplyFlow/demo"
python3 scripts/reset_demo.py            # 一键重置：runtime/reports 清空 + 按今日重新生成合成数据
bash scripts/n8n_ctl.sh check            # 方案 A：确认 n8n 独立实例运行（127.0.0.1:5679）
# 方案 A 还需确认：测试 Base 三表可见、测试群机器人 Webhook 已填入 .env
```

### 一键启动/停止（方案 A）

```bash
bash scripts/n8n_ctl.sh start     # 已修复：脚本自动 unset NODE_OPTIONS（会话注入钩子致挂起）并解除代理
bash scripts/n8n_ctl.sh stop
```

> 2026-12-29 诊断结论：n8n 启动挂起根因是 `NODE_OPTIONS` 被注入 `--require(node-language-shim.cjs)`；脚本已内置清除，真实启动已验证（healthz 200）。启停脚本使用独立 `N8N_USER_FOLDER`（`demo/runtime/n8n-user`）与端口 5679，且有防御拒绝指向 `~/.n8n`（PRJ-017 试点）。所有工作流默认不激活定时任务，现场用手动触发。
> 去重状态：Python 与 n8n **共享同一去重文件**（`runtime/notify_state.jsonl`，n8n 经 `SUPPLYFLOW_NOTIFY_STATE` 读写），两种执行入口同日不会重复发送同一业务事件。

## 方案 A 现场流程（S0–S8）

| 阶段 | 操作 | 预期结果 | 重点展示 |
|---|---|---|---|
| S0 | 展示测试 Base 三表 + n8n 画布 | 8 条合成任务、5 条库存 | 工作流节点结构（读取→分类→去重分组→发送→记录） |
| S1 | 在台账新增/修改一条任务并指定负责人 | 记录保存 | 「任务分配 = Base 录入 + 负责人字段」 |
| S2 | n8n 手动触发 | 读取台账→规则分类 | 执行日志：分类结果 JSON（今日/临期/逾期/异常） |
| S3 | 查看测试群消息 | 按负责人分组的结构化提醒 | 消息内任务编号、风险标签、预计日期 |
| S4 | **再次手动触发** | 去重跳过（当天同事件不重发） | 执行统计：`sent=0, dedup_skipped=N` |
| S5 | 修改数据再触发（补齐缺失字段 / 逾期任务标记已完成） | 异常恢复→不再提醒 | 状态变化影响下一轮执行的实时性 |
| S6 | 运行 `python3 scripts/report.py --task-id SF-LIVE` | 三维度管理汇报 | 维度一业务/维度二风险/维度三系统执行 |
| S7（可选） | `python3 scripts/reorder.py SF-LIVE` | 补货建议表 | 补货点公式与「不自动采购」边界 |
| S8 | 口述 Lark 迁移思路 | 见 `docs/lark_migration.md` | 域名/鉴权差异与未验证事项 |

自然语言任务指令（供 WorkBuddy/ChatGPT 编排参考，非硬性依赖）：
> 「读取 SupplyFlow 演示工程的采购台账，按 zaojing…（应改为：按 demo/scripts/rules.py 的规则）分类今日到货、临期、逾期和数据异常任务，按负责人分组发送提醒，重复事件跳过，最后生成三维度管理汇报。完成后停在汇报，等待我确认是否需要人工跟进。」

## 方案 C 离线兜底流程（任一环境 5 分钟可用）

```bash
python3 scripts/run_offline.py --task-id SF-OFFLINE   # 全流程：分类→模拟通知→执行记录
python3 scripts/report.py --task-id SF-OFFLINE        # 三维度汇报
open runtime/sent_notifications/                      # 查看"模拟通知"文件（明确非真实发送）
```

故障重试演示：先 `--fault 502_once`（失败一次重试成功）→ 再 `--fault 502`（3 次耗尽，如实记 failed）。

## 常见异常与现场恢复

| 现象 | 处理 |
|---|---|
| n8n 未启动 | `bash scripts/n8n_ctl.sh start`；仍失败→直接切方案 C，不冷场 |
| 真实 webhook 无响应 | 检查 `.env` 的 `SUPPLYFLOW_NOTIFY_WEBHOOK`；n8n 节点已设 3 次重试；持续失败切方案 C |
| 日期过期导致场景漂移 | 演示当天先 `reset_demo.py`（日期按当日动态生成） |
| 去重误命中 | `reset_demo.py` 清空去重状态（仅本项目数据） |
| Agent/模型不可用 | 全部脚本可手动执行；讲解稿按离线剧本走 |

## 明确边界（防误述）

- 离线模式通知是**本地文件模拟**，不是飞书消息。
- 负责人为**模拟业务角色**；测试群通知 ≠ 真实员工私聊/待办分发。
- 不自动下单、不改采购数量、不变更审批状态。
- 未实现：Lark 国际版实测、无人值守自动调用模型生成汇报——不宣称。
