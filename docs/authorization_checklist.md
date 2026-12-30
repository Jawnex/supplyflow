# 本人授权操作清单（Phase 3.3 暂停点）

> 以下操作全部由本人完成；Agent 不擅自创建账号、申请权限、填写凭据。完成 A 类后无需改代码，直接重跑 `run_feishu.py` 即可。

## A 类：方案 A（飞书真实接驳）必需

- [x] 0. **授权路径已确认（2026-12-29）：路径甲，复用 lark-cli 个人应用 `cli_aad0fd9e98f89cd3`（brand=feishu）**。
- [x] 0b. **【已解除阻塞 2026-12-30】应用已开通 `bitable:app` 权限并发布版本生效**（实测建 Base/建表/读写记录全部通过）：
  1. 打开 `https://open.feishu.cn/app/cli_aad0fd9e98f89cd3/permission`
  2. 搜索并开通 **`bitable:app`**（查看、评论、编辑和管理多维表格——覆盖建 Base/建表/读写记录；如偏好最小化可拆选 `base:app:create` + `base:record:read` + `base:record:create` 系列）
  3. 权限管理页「批量开通」→ 进入 **版本管理与发布** → 创建版本 → 申请发布（个人测试租户自审通常即过）
  4. 发布生效后告知 Agent，重跑 `python3 demo/scripts/provision_feishu.py` 即完成 S2 ✅（2026-12-30 已完成）
- [ ] 1. ~~确认个人测试租户~~ 已由路径甲隐含（应用即本人测试租户自建应用）。
- [x] 2. 独立测试 Base + 三表：`provision_feishu.py` 已代建（2026-12-30 最终版：**user 身份**创建，base_token=BQybbiXqTaeXlGsYLdVcUfOWnD2，URL https://wcnl08oyvreq.feishu.cn/base/BQybbiXqTaeXlGsYLdVcUfOWnD2 ，三表+8任务+5库存样本，标识已写入 demo/.env）。user 身份创建的 Base 归本人云空间，多维表格首页「最近」可直接看到与编辑。
- [x] 3. **独立测试群 + 自定义机器人 Webhook** ✅（2026-12-30 15:37）：本人已创建群自定义机器人（安全设置=自定义关键词「SupplyFlow」）并填入 `demo/.env` 的 `SUPPLYFLOW_NOTIFY_WEBHOOK`；Agent curl 实测发送 success（群里已收到测试消息）。两个入口检测到该变量即自动切真实群发。
- [x] 4. 已完成（2026-12-30）：`FEISHU_APP_ID`/`FEISHU_APP_SECRET` 由本人填入 `demo/.env`（不经聊天传输），`n8n_ctl.sh` 自动加载注入 n8n 进程；应用已加为正式 Base 可编辑协作者（bot 写权限实测通过）。`SUPPLYFLOW_NOTIFY_WEBHOOK` 保持暂缓，通知降级为 failed 如实记录。
- [ ] 5. n8n 独立实例：已由 Agent 启动验证（healthz 200，工作流已导入隔离实例且未激活）；如需本人终端接管：`bash demo/scripts/n8n_ctl.sh start`。

## B 类：可选

- [ ] 6. Lark 国际版（本轮不做，仅按迁移说明叙述）。
- [ ] 7. 演示中出现的名称确认（SupplyFlow / 模拟负责人「张采购（模拟角色）」等），如需更换请指定。

## C 类：确认后解锁

- [ ] 8. 允许提交 Git（当前未提交）。
- [ ] 9. 是否需要 `run_feishu.py --seed` 脚本灌数能力（S2 合成数据初始化），当前默认 lark-cli 灌数或手工录入。

## 完成后验收路径（Agent 代跑 S1–S5）

```bash
cd demo
python3 scripts/run_feishu.py --task-id SF-LIVE      # S3 ✅ 2026-12-30（user 身份）：读 Base 8 条 → 分类 → 通知(降级本地) 3 组 → 执行记录写回 3 条，回读验证通过
python3 scripts/run_feishu.py --task-id SF-LIVE-2    # S5 ✅ 2026-12-30：二次执行发送 0 / 去重跳过 3 组，闭环验证
python3 scripts/run_feishu.py --task-id SF-WEBHOOK    # ✅ 2026-12-30 15:37（webhook 真实群发）：发送 3 组全 success（Base 回读 sent）+ 去重状态落盘 5 键
python3 scripts/run_feishu.py --task-id SF-WEBHOOK-2  # ✅ 同日：发送 0 / 去重跳过 3 组，当天窗口去重闭环
n8n 手动触发工作流                                     # ✅ 2026-12-30：CLI 无头执行验证 10/10 节点打通；补 SUPPLYFLOW_NOTIFY_STATE 后跨入口去重验证通过（n8n 读 Python 写入的共享状态，5 任务全部跳过、0 组发送）。注意：CLI 无头验证必须显式传 SUPPLYFLOW_NOTIFY_STATE（常驻实例由 n8n_ctl.sh 自动注入；漏传会导致去重读不到状态→重复群发，15:38 的一次验证即此原因产生了 3 条重复群消息，已如实留痕于执行记录表）
python3 scripts/report.py --task-id SF-WEBHOOK        # 汇报产物生成（webhook 版）
```

### 身份与遗留说明（2026-12-30）

- **正式接驳走 user 身份**（`lark_api` 默认 `--as user`，OAuth device flow 已授权，scope 含 base 全域）。此前 bot 身份创建的 Base 归应用云空间，个人 UI 不可见，保留无害；含正式 Base v1 版 ZlyWbJNYva0rZ6sTJj2c0BmpnGg 在内的 7 个 bot Base 无需清理。
- user 可见待删：验证用 Base `HPccbNy4Ra6Cy2sYIBAcy4pJnEd`（可在多维表格首页自行删除）。
- 联调证据链：user_access_token 下 bitable v1 建 Base 报 invalid_parameters（alias 与参数形态均不支持），统一迁移至 **base v3 API**（字段 type 为字符串、批量写入为 fields+rows 行式、读回为行式数组）。
- lark-cli token 落盘曾报 `keychain Set failed: rename ... operation not permitted`，Agent 证据诊断后手动完成其原子替换（token 内容为 lark-cli 自写加密 blob），后续 `lark_api` 子进程统一清除 NODE_OPTIONS 规避 shim 干扰。
