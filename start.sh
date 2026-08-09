#!/usr/bin/env bash
set -e

# ============================================
# 智能股市分析系统 - 本地启动脚本
# ============================================

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV_DIR="$PROJECT_DIR/.venv"
VENV_PYTHON="$VENV_DIR/bin/python"
PYTHON_MIN_VERSION="3.9"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

log_info()  { echo -e "${GREEN}[INFO]${NC}  $1"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC}  $1"; }
log_error() { echo -e "${RED}[ERROR]${NC} $1"; }

# ------------------------------------------
# 1. 检查 Python 版本
# ------------------------------------------
check_python() {
    local py=""
    for cmd in python3 python; do
        if command -v "$cmd" &>/dev/null; then
            py="$cmd"
            break
        fi
    done

    if [ -z "$py" ]; then
        log_error "未找到 Python，请先安装 Python >= $PYTHON_MIN_VERSION"
        exit 1
    fi

    local ver
    ver=$($py -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
    if $py -c "import sys; exit(0 if sys.version_info >= (3,9) else 1)"; then
        log_info "Python 版本: $ver ($py)"
    else
        log_error "Python 版本 $ver 过低，需要 >= $PYTHON_MIN_VERSION"
        exit 1
    fi
    PYTHON_CMD="$py"
}

# ------------------------------------------
# 2. 虚拟环境检测与创建
# ------------------------------------------
setup_venv() {
    if [ -d "$VENV_DIR" ]; then
        log_info "检测到虚拟环境: $VENV_DIR"
    else
        log_info "创建虚拟环境: $VENV_DIR"
        $PYTHON_CMD -m venv "$VENV_DIR"
        log_info "虚拟环境创建完成"
    fi

    # 激活虚拟环境
    source "$VENV_DIR/bin/activate"
    if [ ! -x "$VENV_PYTHON" ]; then
        log_error "虚拟环境 Python 不可用: $VENV_PYTHON"
        log_error "请删除损坏的 .venv 后重新运行 ./start.sh"
        exit 1
    fi
    log_info "已激活虚拟环境 ($($VENV_PYTHON --version))"
    log_info "Python 路径: $VENV_PYTHON"
}

# ------------------------------------------
# 3. 安装依赖
# ------------------------------------------
install_deps() {
    # 用 marker 文件避免每次重复安装
    local marker="$VENV_DIR/.deps_installed"
    local req="$PROJECT_DIR/requirements.txt"

    if [ -f "$marker" ] && [ "$marker" -nt "$req" ]; then
        log_info "依赖已安装，跳过 (删除 $VENV_DIR/.deps_installed 可强制重装)"
        return
    fi

    # requirements.txt 更新后先离线检查。若当前环境已满足，不访问网络。
    if "$VENV_PYTHON" -m pip install --no-index --disable-pip-version-check -r "$req" >/dev/null 2>&1; then
        touch "$marker"
        log_info "当前虚拟环境已满足全部依赖，跳过安装"
        return
    fi

    log_info "安装项目依赖..."
    log_info "首次安装可能需要几分钟，下面会显示下载进度"
    # 始终使用项目虚拟环境的绝对路径，避免 Conda base 和失效 pip shebang 干扰。
    "$VENV_PYTHON" -m pip install \
        --disable-pip-version-check \
        --timeout 20 \
        --retries 2 \
        -r "$req"
    touch "$marker"
    log_info "依赖安装完成"
}

# ------------------------------------------
# 4. 检查 MySQL 连接
# ------------------------------------------
check_mysql() {
    log_info "检查 MySQL 连接..."
    "$VENV_PYTHON" -c "
from app.config import get_settings
s = get_settings()
if s.is_sqlite:
    print('使用 SQLite，跳过 MySQL 检查')
else:
    from sqlalchemy import create_engine, text
    engine = create_engine(s.DATABASE_URL)
    # 尝试提取数据库名并先连接不带数据库名的 URL 创建数据库
    url = s.DATABASE_URL
    db_name = url.rsplit('/', 1)[-1].split('?')[0]
    base_url = url.rsplit('/', 1)[0]
    try:
        base_engine = create_engine(base_url)
        with base_engine.connect() as conn:
            conn.execute(text(f'CREATE DATABASE IF NOT EXISTS \`{db_name}\` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci'))
            conn.commit()
        base_engine.dispose()
    except Exception:
        pass
    # 验证连接
    with engine.connect() as conn:
        conn.execute(text('SELECT 1'))
    engine.dispose()
    print('MySQL 连接成功')
" 2>&1
    if [ $? -ne 0 ]; then
        log_error "数据库连接失败，请检查 .env 中的 DATABASE_URL 配置"
        exit 1
    fi
    log_info "数据库连接正常"
}

# ------------------------------------------
# 5. 初始化数据库（建表 + 种子数据）
# ------------------------------------------
init_db() {
    log_info "初始化数据库（建表 + 种子数据）..."
    "$VENV_PYTHON" "$PROJECT_DIR/scripts/init_db.py"
    log_info "数据库初始化完成"
}

# ------------------------------------------
# 6. 启动应用
# ------------------------------------------
start_app() {
    local host="${APP_HOST:-0.0.0.0}"
    local port="${APP_PORT:-8000}"

    echo ""
    echo "============================================"
    log_info "启动智能股市分析系统"
    echo "============================================"
    echo ""
    echo "  访问地址:  http://localhost:${port}"
    echo "  管理账号:  admin / admin123"
    echo "  演示账号:  demo  / demo123"
    echo ""
    echo "  按 Ctrl+C 停止服务"
    echo "============================================"
    echo ""

    exec "$VENV_PYTHON" -m uvicorn app.main:app \
        --host "$host" \
        --port "$port" \
        --reload
}

# ------------------------------------------
# 主流程
# ------------------------------------------
main() {
    cd "$PROJECT_DIR"

    echo ""
    echo "============================================"
    echo "  智能股市分析系统 - 启动中..."
    echo "============================================"
    echo ""

    check_python
    setup_venv
    install_deps
    check_mysql
    init_db
    start_app
}

main "$@"
