#!/usr/bin/env bash
# SupplyFlow 独立 n8n 实例启停脚本。使用独立 N8N_USER_FOLDER 与端口 5679，
# 不读取/不影响 ~/.n8n 现有工作区（PRJ-017 试点）。默认不激活任何定时任务。
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
DEMO_DIR="$(dirname "$SCRIPT_DIR")"
N8N_BIN="${N8N_BIN:-$HOME/.nvm/versions/node/v20.20.2/bin/n8n}"
export N8N_USER_FOLDER="${N8N_USER_FOLDER:-$DEMO_DIR/runtime/n8n-user}"
export N8N_PORT="${N8N_PORT:-5679}"
# Task Broker 默认端口也是 5679，会抢占 IPv4 127.0.0.1 导致浏览器 "Cannot GET /"
# （2026-12-30 实测：编辑器仅在 [::1]:5679 可达）。挪到 5681，避开 5680（launcher 健康检查默认端口）
export N8N_RUNNERS_BROKER_PORT="${N8N_RUNNERS_BROKER_PORT:-5681}"
export N8N_HOST="${N8N_HOST:-127.0.0.1}"
export N8N_PROTOCOL=http
export N8N_SECURE_COOKIE=false
export N8N_RUNNERS_ENABLED=false
# 环境变量注入节点需要放开（凭据仍走 .env / n8n credentials，不硬编码）
export N8N_BLOCK_ENV_ACCESS_IN_NODE=false
export GENERIC_TIMEZONE=Asia/Shanghai
export NODE_FUNCTION_ALLOW_BUILTIN=fs
# 共享去重状态文件：n8n 与 Python 通知入口共用同一事件键存储，避免跨入口重复发送
export SUPPLYFLOW_NOTIFY_STATE="${SUPPLYFLOW_NOTIFY_STATE:-$DEMO_DIR/runtime/notify_state.jsonl}"
# 从 demo/.env 加载飞书凭据与 Base 标识（由本人自行填写，Secret 不经聊天传输）
ENV_FILE="$DEMO_DIR/.env"
if [[ -f "$ENV_FILE" ]]; then
  while IFS='=' read -r k v; do
    [[ "$k" =~ ^[A-Z_]+$ ]] && [[ -n "$v" ]] && export "$k=$v"
  done < <(grep -E '^[A-Z_]+=' "$ENV_FILE" || true)
fi
# 诊断结论：WorkBuddy 会话注入 NODE_OPTIONS=--require(node-language-shim.cjs) 导致 n8n 启动挂起，
# 必须清除（2026-12-29 实测：清除后 healthz 200）
unset NODE_OPTIONS
# 解除代理环境对 n8n 启动联网检查的干扰（如本机终端仍挂起可保留此段）
unset HTTP_PROXY HTTPS_PROXY http_proxy https_proxy
export NO_PROXY="127.0.0.1,localhost"
export no_proxy="127.0.0.1,localhost"

mkdir -p "$N8N_USER_FOLDER"
# 防误操作：独立 user folder 绝不允许指向 ~/.n8n（PRJ-017 试点工作区）
if [[ "$N8N_USER_FOLDER" == "$HOME/.n8n" || "$N8N_USER_FOLDER" == "$HOME/.n8n/"* ]]; then
  echo "[refuse] N8N_USER_FOLDER 不得指向 ~/.n8n（现有试点工作区）"; exit 1
fi
case "${1:-}" in
  start)
    echo "[n8n] user_folder=$N8N_USER_FOLDER port=$N8N_PORT (仅本地)"
    exec "$N8N_BIN" start
    ;;
  stop)
    pkill -f "n8n start.*$N8N_USER_FOLDER" 2>/dev/null || pkill -f "n8n start" 2>/dev/null || true
    echo "[n8n] stopped"
    ;;
  check)
    if curl -fsS "http://127.0.0.1:$N8N_PORT/healthz" >/dev/null 2>&1; then
      echo "[n8n] healthz OK on $N8N_PORT"
    else
      echo "[n8n] NOT RUNNING on $N8N_PORT"; exit 1
    fi
    ;;
  import)
    # n8n 2.x：--separate 是布尔 flag（传 =0 会报 Invalid flags）；导入需归属个人项目
    PROJECT_ID=$("$N8N_BIN" list:project 2>/dev/null | grep personal | awk -F'|' '{print $1}' | tr -d ' ' || true)
    if [[ -n "$PROJECT_ID" ]]; then
      "$N8N_BIN" import:workflow --input="$DEMO_DIR/workflows/supplyflow-procurement-reminder.json" --projectId="$PROJECT_ID" 2>&1 | tail -3
    else
      "$N8N_BIN" import:workflow --input="$DEMO_DIR/workflows/supplyflow-procurement-reminder.json" 2>&1 | tail -3
    fi
    ;;
  *)
    echo "用法: n8n_ctl.sh start|stop|check|import"; exit 1
    ;;
esac
