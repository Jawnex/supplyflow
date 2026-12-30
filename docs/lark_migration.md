# Lark 国际版迁移说明（仅设计层面，未实测）

> 依据飞书/Lark 开放平台官方文档核实（2026-12）；不将飞书国内版实测结果表述为 Lark 国际版已验证。

## 一致的部分（迁移成本低）

| 项 | 说明 |
|---|---|
| API 路径 | `/open-apis/bitable/v1/...`、`/open-apis/auth/v3/tenant_access_token/internal`、`/open-apis/im/v1/...` 路径与参数结构一致 |
| 鉴权模型 | 自建应用 app_id/app_secret → tenant_access_token，模型一致 |
| 自定义机器人 Webhook | 消息结构 `{"msg_type":"text","content":{"text":"..."}}` 一致，创建流程一致 |
| n8n 接入 | 均可用 HTTP Request 节点直连 OpenAPI；Lark（国际版）有官方 Lark 节点，飞书可用 HTTP Request |

## 差异的部分（迁移需处理）

| 项 | 飞书（国内） | Lark（国际） |
|---|---|---|
| OpenAPI 域名 | `open.feishu.cn` | `open.larksuite.com` |
| 开发者后台 | `open.feishu.cn/app` | `open.larksuite.com/app` |
| 账号体系 | 飞书租户独立 | Lark 租户独立，**数据与凭证不互通** |
| 计费/额度 | 免费版基础 API 10,000 次/月（官方文档口径） | Starter 免费版类似额度，以官方页面实时口径为准 |

## 本工程的迁移点（已预留）

1. `scripts/run_feishu.py` 中域名硬编码为 `open.feishu.cn` —— 迁移时改为 `FEISHU_API_BASE` 环境变量（一行改动，Phase 3.3 可参数化）。
2. n8n 工作流中两个 HTTP Request 节点 URL 域名同理。
3. 应用/权限需在 Lark 开发者后台**重新创建并审批**，凭证不迁移。
4. Webhook URL 换为 Lark 群机器人地址即可，消息结构不变。

## 未验证事项（如实声明）

- 未注册 Lark 账号、未创建国际版应用、未实测任何 API 调用。
- 国际版自定义机器人是否需要管理员审批、免费版 API 额度的最新口径，需以官方文档为准。
- 本工程所有「真实接驳」证据仅来自飞书国内版测试环境（待本人授权后产生）。
