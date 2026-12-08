# 智能股市分析系统（ai-stock）

面向 A 股和港股投资研究的 Web 系统，使用公开或已授权数据完成行情与财务分析、次日走势预测、科技/AI 行业价值分析、IPO 监测、高风险公司监测和历史事件分析。

> 系统输出仅供研究参考，不构成投资建议，不承诺任何投资收益。部署和使用数据采集能力前，请确认数据来源、授权范围和使用方式符合法律法规及数据提供方条款。

## 1. 当前功能

| 模块 | 页面 | 说明 |
|---|---|---|
| 仪表盘 | `/dashboard` | 汇总预测、行业、IPO 和风险信息 |
| 短期走势预测 | `/prediction/stocks`、`/prediction/indices` | AI 联网预测公司分析中的上市公司，以及页面已配置并启用的指数；保存开盘值、涨跌与目标范围和正确性 |
| 行业价值分析 | `/industry` | 覆盖申万行业及机器人、商业航天、AI 医疗、AI 眼镜等科技主题 |
| 公司分析 | `/companies/listed`、`/companies/unlisted` | 上市与未上市公司分开展示，多交易所聚合，AI 生成共享研究信息，个人备注隔离 |
| IPO 监测 | `/ipo` | 监测 A 股及港交所待上市公司、审核阶段、上市板块和招股信息 |
| 高风险监测 | `/high-risk` | 收集 ST、退市、处罚、违规、立案、纪律处分和监管措施记录 |
| 历史事件分析 | `/event` | 查询历史市场事件及影响 |
| 定时任务 | `/tasks` | 查看任务计划、最近执行时间、状态、结果及下一次执行时间 |
| 用户与权限 | `/login`、`/admin/users` | 本地账号、飞书 OAuth、JWT 和 RBAC 权限管理 |
| AI管理 | `/admin/ai/config`、`/admin/ai/knowledge` | 管理员配置 DeepSeek，并维护人工经验与预测失败自动沉淀的 AI 股票分析知识库 |
| API 文档 | `/docs` | FastAPI 自动生成的交互式接口文档 |
| MCP（可选独立进程） | `/mcp`（默认本机 8001） | 外部 Agent 只读查询最新可得股价、近5/20交易日主力净流入、联网利好/利空；独立密钥认证 |

外部大模型对接参见 [MCP接入与使用说明](docs/MCP接入与使用说明.md)，包含 HTTP/stdio 配置、启动方式、数据口径和可运行的 Python 客户端示例。安装可选依赖 `requirements-mcp.txt` 后运行 `python -m app.mcp_server --transport streamable-http`；此进程不启动网站定时任务。

管理员可在“系统管理 → MCP 访问配置”设置允许访问的 IP（支持 IPv4/IPv6/CIDR），留空允许所有 IP，保存后自动生效，调用仍需 MCP Key。升级时需按接入文档同步 Nginx 的 `X-Real-IP` 设置并重启网站和 MCP。

当前实现是 FastAPI + MySQL/SQLite + 进程内 APScheduler 的 MVP。产品技术文档中提到的 PostgreSQL、TimescaleDB、Redis、Celery、向量数据库、PyTorch、消息订阅和付费系统是目标架构，不是当前运行依赖。

## 2. 技术栈与目录

- Python 3.10+（代码最低兼容检查为 3.9）
- FastAPI、Uvicorn、Jinja2
- SQLAlchemy 2、MySQL 8 / SQLite
- Pandas、NumPy、AkShare
- APScheduler
- JWT Cookie / Bearer Token、飞书 OAuth（可选）

```text
app/
  analysis/       分析和评分逻辑
  core/           数据库、安全、权限和兼容迁移
  data_sources/   AkShare 等外部数据适配
  models/         SQLAlchemy 数据模型
  routers/        页面及 /api/v1 API
  services/       业务与事务编排
  tasks/          数据同步、分析任务和调度器
  templates/      Jinja2 页面
scripts/          数据库初始化和种子数据
static/           CSS、JavaScript 等静态资源
tests/            pytest 测试
docs/             产品文档和目标技术方案
update.sql        MySQL 8 完整基线及增量变更账本
start.sh          本地开发一键启动脚本
```

协作或使用 AI 修改代码前，请依次阅读 [AGENTS.md](AGENTS.md)、[WORKSPACE.md](WORKSPACE.md)、[产品文档](docs/智能股市分析系统-产品文档.md) 和 [技术实现文档](docs/智能股市分析系统-技术实现文档.md)。代码与路线图不一致时，以可运行代码为当前基线。

## 3. 环境变量

复制示例配置：

```bash
cp .env.example .env
```

主要变量：

| 变量 | 必填 | 说明 |
|---|---:|---|
| `DATABASE_URL` | 是 | SQLAlchemy 数据库连接地址 |
| `JWT_SECRET_KEY` | 是 | JWT 签名密钥，生产环境必须使用随机强密钥 |
| `JWT_ALGORITHM` | 否 | 默认 `HS256` |
| `JWT_EXPIRE_HOURS` | 否 | 登录令牌有效小时数，默认 24 |
| `FEISHU_APP_ID` | 否 | 启用飞书登录时填写 |
| `FEISHU_APP_SECRET` | 否 | 启用飞书登录时填写，不得提交到仓库 |
| `FEISHU_REDIRECT_URI` | 启用飞书时必填 | 飞书 OAuth 回调地址，必须与飞书开放平台重定向 URL 完全一致 |
| `APP_ENV` | 否 | 如 `development`、`production` |
| `APP_DEBUG` | 否 | 生产环境应设为 `false` |
| `APP_HOST` | 否 | 默认 `0.0.0.0` |
| `APP_PORT` | 否 | 默认 `8000` |
| `LOG_DIR` | 否 | 日志目录，默认根目录 `logs` |
| `LOG_MAX_BYTES` | 否 | 单个日志文件最大字节数，默认 104857600（100MB） |
| `LOG_RETENTION_DAYS` | 否 | 日志保留天数，默认 30 天 |

连接地址示例：

```dotenv
# 本机 MySQL
DATABASE_URL=mysql+pymysql://ai_stock_user:替换为密码@127.0.0.1:3306/ai_stock?charset=utf8mb4

# Docker Compose 中 Web 容器连接 mysql 服务
DATABASE_URL=mysql+pymysql://root:替换为密码@mysql:3306/ai_stock?charset=utf8mb4

# 仅用于本地轻量验证
DATABASE_URL=sqlite:///./ai_stock.db
```

`.env`、数据库文件、Token 和任何真实密钥都不得提交到版本库。

生产环境启用飞书登录时，例如系统访问地址为 `https://stock.example.com`，服务器配置必须为：

```dotenv
FEISHU_REDIRECT_URI=https://stock.example.com/auth/feishu/callback
```

同时在飞书开放平台对应应用的“安全设置/重定向 URL”中添加完全相同的地址。协议、域名、端口、路径和末尾斜杠任一不同都会触发飞书错误码 20029；修改 `.env` 后必须重启 Web 进程。

## 4. 本地启动

### 一键启动

准备 MySQL 8 和 `.env` 后执行：

```bash
./start.sh
```

脚本会创建或复用 `.venv`、安装依赖、检查数据库连接、初始化缺失表和基础数据，然后使用热重载模式启动服务。访问：

- 系统首页：<http://localhost:8000>
- 登录页：<http://localhost:8000/login>
- API 文档：<http://localhost:8000/docs>

应用、Uvicorn 和定时任务日志默认写入 `logs/ai-stock.log`，在每天零点或达到 100MB 时轮转，仅保留最近 3 天的轮转日志。`logs/` 已被 Git 忽略，不应提交到仓库。生产环境可通过 `LOG_DIR`、`LOG_MAX_BYTES` 和 `LOG_RETENTION_DAYS` 调整。

### 手动启动

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/init_db.py
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

如依赖安装在 `Preparing metadata` 长时间无进展，应先确认命令使用的是 `.venv/bin/python`。项目已经限制 `cryptography<47`，以避免部分 macOS/Python 3.10 环境回退到耗时的源码构建。确需镜像源时可临时使用可信源，但不要把私有源账号或 Token 写入仓库。

首次初始化会创建开发账号 `admin/admin123` 和 `demo/demo123`。这些账号只用于开发，服务器部署后必须立即修改或停用，禁止直接用于生产。

## 5. Docker Compose 启动

当前 `docker-compose.yml` 面向开发环境，会挂载项目目录并开启 Uvicorn 热重载。

1. 创建 `.env`，将数据库主机设置为 Compose 服务名 `mysql`。
2. 确保 `.env` 中数据库密码与 `docker-compose.yml` 的 MySQL 密码一致。
3. 启动：

```bash
docker compose up --build -d
docker compose logs -f web
```

停止服务：

```bash
docker compose down
```

MySQL 数据保存在 Docker volume `mysql_data`。`docker compose down -v` 会删除该数据卷及数据库数据，除非确认已备份，否则不要执行。

生产环境不要直接沿用 Compose 文件中的示例密码、端口暴露、源码挂载和 `--reload` 配置。

## 6. 数据库初始化与变更

### 数据库文件职责

- [update.sql](update.sql)：MySQL 8.0+ 的正式结构基线和增量变更账本，是服务器数据库变更的权威文件。
- [scripts/init_db.py](scripts/init_db.py)：创建当前 Model 中缺失的表、执行有限的兼容迁移并写入角色、开发账号及行业基础数据。
- `app/models/`：SQLAlchemy ORM 结构。
- `app/core/schema_migrations.py`：为已有开发数据库提供有限的启动兼容迁移，不能替代正式 SQL 发布。
- `ai_stock.db*`：本地 SQLite 运行产物，不是部署文件，不得提交或复制为生产数据库。

### 全新 MySQL 数据库

先创建空库并按文件从上到下执行全部 SQL：

```bash
mysql -h 127.0.0.1 -u root -p -e \
  "CREATE DATABASE IF NOT EXISTS ai_stock DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
mysql -h 127.0.0.1 -u root -p ai_stock < update.sql
python scripts/init_db.py
```

`update.sql` 的 `000` 是完整初始结构，后续编号是按顺序执行的增量。截至当前版本，最新段落为 `004`。

### 升级已有数据库

定时任务开关与 AI 标记对应 `update.sql` 的 `2026-12-04 / 044`。已有库需执行该增量，新增 `scheduled_tasks.uses_ai` 并回填任务标记；迁移保留已有启停状态。管理员可在“系统管理 → 定时任务”启用/禁用任务，重启服务后设置保留，已运行的任务不强制中断。AI 标记表示任务可能消耗 Token，行业规则评分任务不调用大模型。

1. 先备份数据库并在测试库验证。
2. 确认目标库已经执行到哪个编号。
3. 只执行尚未应用的后续编号，严格保持文件顺序。
4. 部署相同版本代码并运行 `python scripts/init_db.py`。
5. 执行测试和接口冒烟，确认定时任务及数据查询正常。

不要对已有数据库重新执行 `000` 来代替版本判断。`Base.metadata.create_all()` 只会创建缺失表，不能完整迁移已有字段、索引、约束或数据。任何新表、字段、索引、约束和数据修复都必须追加到 `update.sql`，已经发布的 SQL 不得修改、删除或重排。

备份示例：

```bash
mysqldump --single-transaction -h 127.0.0.1 -u root -p ai_stock > ai_stock_backup.sql
```

备份文件可能包含敏感数据，不得提交到仓库。

## 7. Linux 服务器部署

以下示例适用于 Ubuntu/Debian、单实例 Web 进程和独立 MySQL 8。建议至少准备 2 核 CPU、4 GB 内存、20 GB 可扩展磁盘，并为数据库和日志预留空间。

### 7.1 安装与初始化

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip build-essential default-libmysqlclient-dev pkg-config nginx

sudo mkdir -p /opt/ai-stock
sudo chown "$USER":"$USER" /opt/ai-stock
git clone <仓库地址> /opt/ai-stock
cd /opt/ai-stock

python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

编辑 `/opt/ai-stock/.env`，配置生产数据库、随机 JWT 密钥、正式域名和可选的飞书 OAuth。然后按上一节执行 `update.sql` 并初始化种子数据。

### 7.2 使用 systemd 运行

创建 `/etc/systemd/system/ai-stock.service`：

```ini
[Unit]
Description=AI Stock FastAPI Service
After=network-online.target mysql.service
Wants=network-online.target

[Service]
Type=simple
User=ai-stock
Group=ai-stock
WorkingDirectory=/opt/ai-stock
EnvironmentFile=/opt/ai-stock/.env
ExecStart=/opt/ai-stock/.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
Restart=always
RestartSec=5
TimeoutStopSec=30

[Install]
WantedBy=multi-user.target
```

目录应归 `ai-stock` 系统用户所有。启动并查看日志：

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now ai-stock
sudo systemctl status ai-stock
sudo journalctl -u ai-stock -f
```

必须保持 `--workers 1`：当前 APScheduler 在 Web 进程内运行，多 worker 或多个 Web 副本会各自启动调度器。IPO 和高风险任务已有数据库锁，但其他任务仍可能重复执行。在把调度器拆分为独立服务或为全部任务增加分布式锁之前，不要横向启动多个应用进程。

### 7.3 Nginx 与 HTTPS

Nginx 站点示例：

```nginx
server {
    listen 80;
    server_name stock.example.com;

    client_max_body_size 10m;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
    }
}
```

验证配置后重载 Nginx，并使用 Certbot 或云负载均衡配置 HTTPS。生产环境应只开放 80/443，MySQL 端口仅允许应用服务器或内网访问。

### 7.4 发布升级

```bash
cd /opt/ai-stock
git pull --ff-only
.venv/bin/python -m pip install -r requirements.txt
# 先备份数据库，再执行 update.sql 中尚未应用的编号
.venv/bin/python scripts/init_db.py
.venv/bin/python -m pytest -q
.venv/bin/python -m compileall -q app scripts
./restart.sh
```

`restart.sh` 自动优先识别 `ai-stock.service`，其次识别当前项目目录下的单进程 Uvicorn（包括 Hermes 启动的进程），最后识别正在运行的 Docker Compose Web 容器。脚本会重启 Web 并等待登录页就绪，默认最多 120 秒；失败时退出码为 1，并给出日志检查命令。首次使用可执行 `chmod +x restart.sh`。

```bash
# 一键重启（默认检查 http://127.0.0.1:8000/login）
./restart.sh
# 现有 Linux 普通进程部署：保留原 Python、环境、监听地址和端口
./restart.sh --mode process
# 自定义 systemd 服务名、端口及等待时间
./restart.sh --mode systemd --service ai-stock.service --url http://127.0.0.1:8000/login --timeout 180
# Docker：仅重建、重启 Web，保留 MySQL 和数据卷，也会应用新的 .env 配置
./restart.sh --mode docker
```

systemd 模式按需调用 sudo；Docker 模式要求当前用户可以访问 Docker。普通进程模式须在 Linux 上以原服务用户运行，只处理工作目录精确匹配当前仓库、应用为 `app.main:app` 的唯一 Uvicorn 进程；不重启启动它的 Hermes，也不操作其他项目。脚本先发送 SIGTERM 并等待最多 40 秒退出，再以原命令、原环境启动独立后台进程，退出 SSH 不影响运行；不会使用强制杀进程。默认就绪检查端口从原命令读取，应用日志沿用 `logs/ai-stock.log`。若原进程启动失败，先检查该日志，再用原启动方式启动；普通进程模式不提供 systemd 的自动故障拉起。热重载和多 worker 开发进程应先迁移为单 worker 服务。脚本不自动执行 Git 拉取、安装普通进程/systemd 模式依赖或 SQL 迁移，发布前仍需完成上述步骤；本次定时任务改动对应 `update.sql` 的 044 段。

2026-12-04 已只读核实当前腾讯云部署：项目位于 `/home/agentuser/ai-stock`，Uvicorn 由 Hermes 环境的 Python 启动、监听 `127.0.0.1:8000`；Nginx 8080 转发至此端口。该部署使用 `./restart.sh --mode process`，以 `agentuser` 运行，无需 Docker，也无需重启 Hermes、Nginx 或同机其他应用。

生产发布应保留上一个代码版本和数据库备份。涉及不可逆数据变更时，必须先设计兼容发布和回滚方案。

## 8. 定时任务

所有时间使用 `Asia/Shanghai`：

| 任务 | 时间 |
|---|---|
| IPO 监测更新 | 每天 08:00 |
| 高风险监测 | 每天 08:00 |
| 未上市公司动态更新 | 每天 08:00，AI 联网更新最新信息、IPO 阶段、IPO 风险及更新时间 |
| 上市公司盘前信息更新 | 已确认的交易日 08:00，联网更新最新信息及近期利好利空 |
| 股票列表更新 | 每天 08:00 |
| 日行情更新 | 周一至周五 20:00 |
| 今日走势预测 | 已确认交易日 07:50；为当天生成一条不可覆盖的预测快照，非交易日跳过，交易日历不可用时停止 |
| 预测结果复盘 | 每天 20:00；更新当日实际结果、正确性和结果分析，错误时结合原 AI 理由生成错误原因 |
| 行业价值分析 | 周一至周五 20:00 |

任务状态持久化在 `scheduled_tasks` 表，可从 `/tasks` 或 `/api/v1/scheduled-tasks` 查看。外部数据源可能因为网络、代理、限流或字段变化而部分失败，应结合任务状态、结果和服务日志判断，不能只以进程存活代表数据已更新。

## 9. 测试与排障

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m compileall -q app scripts tests
bash -n start.sh
```

常见问题：

- **安装到了 Conda/base 环境**：使用 `.venv/bin/python -m pip`，不要直接调用来源不明的 `pip`。
- **MySQL 连接失败**：检查主机、端口、账号权限、数据库是否存在和 `charset=utf8mb4`；容器内不能使用 `localhost` 访问另一个容器。
- **启动后任务执行两次**：确认只运行一个 Uvicorn worker，且没有启动多个应用副本。
- **外部数据为空或失败**：检查服务器 DNS、HTTPS、代理和数据源限流；查看 `/tasks` 的最近结果及 systemd 日志。
- **修改 Model 后数据库没有新字段**：为变更追加 `update.sql`，在测试库验证后执行对应增量；不要依赖 `create_all()` 修改已有表。

## 10. 生产安全检查

- 使用独立低权限数据库账号，不让应用使用 MySQL root。
- 更换 JWT 密钥，停用或修改默认开发账号。
- `.env` 权限限制为应用用户可读，不写入镜像或 Git。
- 开启 HTTPS，检查 Cookie 安全属性和飞书回调域名。
- 限制数据库安全组和防火墙，仅开放必要端口。
- 定期备份数据库并实际演练恢复。
- 监控磁盘、服务错误率、任务失败和数据更新时间。
- 核实 AkShare 及上游数据接口的授权、频率和生产使用限制。

## 11. 相关文档

- [AGENTS.md](AGENTS.md)：编码代理必须遵守的仓库规范
- [WORKSPACE.md](WORKSPACE.md)：当前真实架构、模块边界和工程约定
- [update.sql](update.sql)：MySQL 完整结构和增量变更记录
- [产品文档](docs/智能股市分析系统-产品文档.md)：产品范围和需求
- [技术实现文档](docs/智能股市分析系统-技术实现文档.md)：长期目标架构，部分能力尚未实现

如文档与可运行代码存在差异，以代码、数据库变更和测试代表的当前行为为准，并在同一次变更中同步更新文档。
