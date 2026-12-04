#!/usr/bin/env bash
# Restart a deployed Web service and verify readiness; keep MySQL running.
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODE=auto
SERVICE=ai-stock.service
HEALTH_URL="${RESTART_HEALTH_URL:-http://127.0.0.1:8000/login}"
WAIT_SECONDS=120

usage() {
    printf '%s\n' \
        '用法：./restart.sh [--mode auto|systemd|docker] [--service 服务名]' \
        '                 [--url 就绪检查地址] [--timeout 秒数]' \
        '默认：自动识别 systemd 或已启动的 Docker Compose Web 服务，等待 120 秒。' \
        '示例：./restart.sh --mode systemd --service ai-stock.service' \
        '      ./restart.sh --mode docker --url http://127.0.0.1:8000/login' \
        '执行前请完成依赖更新和 update.sql 增量迁移；脚本不会拉取代码或重启 MySQL。'
}

fail() { printf '[ERROR] %s\n' "$*" >&2; exit 1; }
info() { printf '[INFO] %s\n' "$*"; }

while (( $# )); do
    case "$1" in
        --mode|--service|--url|--timeout)
            (( $# >= 2 )) || fail "$1 缺少参数"
            case "$1" in
                --mode) MODE="$2" ;;
                --service) SERVICE="$2" ;;
                --url) HEALTH_URL="$2" ;;
                --timeout) WAIT_SECONDS="$2" ;;
            esac
            shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) fail "未知参数：$1；使用 --help 查看用法" ;;
    esac
done

case "$MODE" in auto|systemd|docker) ;; *) fail 'mode 仅支持 auto、systemd、docker' ;; esac
[[ "$WAIT_SECONDS" =~ ^[1-9][0-9]*$ ]] || fail 'timeout 必须为正整数'
[[ "$SERVICE" =~ ^[a-zA-Z0-9_.@-]+$ && "$SERVICE" != -* ]] || fail '服务名格式无效'
case "$HEALTH_URL" in http://*|https://*) ;; *) fail '就绪检查地址必须使用 http:// 或 https://' ;; esac
command -v curl >/dev/null 2>&1 || fail '未找到 curl，请先安装'
cd "$PROJECT_DIR"

has_systemd_service() {
    command -v systemctl >/dev/null 2>&1 &&
        [[ "$(systemctl show "$SERVICE" --property=LoadState --value 2>/dev/null)" == loaded ]]
}

has_compose() {
    command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1
}

if [[ "$MODE" == auto ]]; then
    if has_systemd_service; then
        MODE=systemd
    elif has_compose && [[ -n "$(docker compose ps -q web 2>/dev/null)" ]]; then
        MODE=docker
    else
        fail '未识别到 systemd 服务或已运行的 Compose Web 容器。请按 README 配置 ai-stock.service，或使用 --mode docker。通过 start.sh/手工启动的进程请先迁移至服务管理。'
    fi
fi

if [[ "$MODE" == systemd ]]; then
    has_systemd_service || fail "未找到 systemd 服务：$SERVICE"
    info "重启 $SERVICE"
    if (( EUID == 0 )); then
        systemctl restart "$SERVICE"
    else
        command -v sudo >/dev/null 2>&1 || fail '需要 sudo 权限以重启 systemd 服务'
        sudo systemctl restart "$SERVICE"
    fi
else
    has_compose || fail '未找到可用的 docker compose'
    info '重建并重启 Web 容器（保留 MySQL 及其数据卷）'
    docker compose up -d --build --no-deps --force-recreate web
fi

info "等待 Web 就绪，最长 ${WAIT_SECONDS} 秒"
deadline=$((SECONDS + WAIT_SECONDS))
while (( SECONDS < deadline )); do
    remaining=$((deadline - SECONDS))
    request_timeout=5
    (( remaining >= request_timeout )) || request_timeout=$remaining
    if curl --silent --fail --output /dev/null --noproxy '*' \
        --connect-timeout "$request_timeout" --max-time "$request_timeout" "$HEALTH_URL"; then
        if [[ "$MODE" != systemd ]] || systemctl is-active --quiet "$SERVICE"; then
            info '服务重启成功，就绪检查通过'
            exit 0
        fi
    fi
    (( SECONDS >= deadline )) || sleep 1
done

printf '[ERROR] 重启后就绪检查超时。请检查 logs/ai-stock.log。\n' >&2
if [[ "$MODE" == systemd ]]; then
    printf '进一步检查：sudo systemctl status %s；sudo journalctl -u %s -n 80\n' "$SERVICE" "$SERVICE" >&2
else
    printf '进一步检查：docker compose ps web；docker compose logs --tail=80 web\n' >&2
fi
exit 1
