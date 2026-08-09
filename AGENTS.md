# AGENTS.md

本文件是本仓库内编码代理的工作规范，作用域为项目根目录及全部子目录。开始修改前，先阅读 `WORKSPACE.md`、`docs/智能股市分析系统-产品文档.md` 和 `docs/智能股市分析系统-技术实现文档.md`。若文档与可运行代码不一致，以代码现状为基线，并在变更说明中指出差异；不要把路线图能力描述成已经实现。

## 项目目标与边界

本项目是面向 A 股/港股投资研究的智能分析系统，当前覆盖：次日走势预测、行业价值 TOP3、IPO 监测及受益公司分析、高风险公司、历史事件影响、用户认证和 RBAC 管理。任何输出都只能作为研究参考，不得提供确定收益承诺，不得弱化风险提示，也不得引入未获合法授权的数据。

## 当前技术基线

- Python 3.10+、FastAPI、SQLAlchemy 2、Jinja2、Pandas/NumPy、APScheduler。
- 默认配置使用 MySQL 8；数据库层同时兼容 SQLite，仓库中的 `ai_stock.db*` 仅是本地运行产物。
- 页面为服务端 Jinja2 模板，静态资源位于 `static/`；JSON API 统一挂载在 `/api/v1`。
- 认证支持本地账号和飞书 OAuth，登录态使用 JWT Cookie 或 Bearer Token；角色代码为 `admin`、`vip`、`user`、`guest`。
- 数据采集通过 `app/data_sources/` 封装 AkShare 等外部来源；分析逻辑位于 `app/analysis/`；后台任务由进程内 APScheduler 执行。
- 技术文档中的 PostgreSQL/TimescaleDB、向量数据库、PyTorch、Celery、Redis、消息订阅和付费能力属于目标架构，目前不是仓库运行依赖。

## 修改原则

1. 保持分层：router 只处理 HTTP 输入输出和权限，service 组织业务与事务，analysis 保持可测试的计算逻辑，data_sources 隔离外部 API，model 负责持久化结构，task 负责批处理编排。
2. 不在 router、模板或任务中复制业务算法；复用或扩展 service/analysis。
3. 数据源返回字段可能缺失、为空或变更。必须做字段映射、类型转换、空值和异常保护；调用外部接口应复用 `akshare_client.safe_call` 的限速/重试思路。
4. 金融计算必须避免未来数据泄漏。预测日只能使用当时可获得的数据；交易日逻辑复用 `app/tasks/trading_calendar.py`；金额、百分比、日期和股票代码语义必须明确。
5. 数据写入应幂等，定时任务重复执行不得制造重复记录。批量任务要记录成功、跳过和失败数，单只股票失败不应让整批静默丢失。
6. 新增数据库实体后同步导出到 `app/models/__init__.py`，确认建表可发现。任何表、字段、索引、约束或数据修复变更都必须同步追加到根目录 `update.sql`；正式结构变更不能只依赖 `create_all()` 或运行时代码修改已有表。
7. 新增 API 使用 `/api/v1` 下的资源化路径、明确状态码，并通过 `Depends(require_auth)` 或角色依赖保护；管理操作必须校验 `admin`。
8. 页面和 API 都要保留中文用户体验；代码标识符和日志字段使用清晰英文。不要把异常细节、密钥或数据库连接串返回给客户端。
9. 不做无关重构，不修改用户已有变更，不提交生成物或本地状态文件。

## 安全与合规硬规则

- 禁止提交 `.env`、JWT/飞书密钥、数据库密码、Token、个人信息、授权数据快照。
- 禁止提交 `.venv/`、`__pycache__/`、IDE 配置、`ai_stock.db*`、日志和临时文件。
- 生产环境不得使用默认 `JWT_SECRET_KEY` 或种子账号密码；涉及认证的改动需同时检查 Cookie 安全属性、Token 过期、停用用户和权限提升路径。
- SQL 使用 SQLAlchemy 参数化表达式，不拼接用户输入。模板默认保持自动转义，未经清洗不得标记 HTML 为安全。
- 每个预测或推荐界面都应清晰展示“仅供参考，不构成投资建议”以及置信度/不确定性。

## 常用命令

```bash
# 一键准备环境、初始化数据库并启动开发服务
./start.sh

# 手动准备
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/init_db.py
python -m uvicorn app.main:app --reload

# 容器启动
docker compose up --build

# 最低限度静态校验
python -m compileall -q app scripts
```

访问地址默认是 `http://localhost:8000`，交互式 API 文档为 `/docs`。数据库配置来自 `.env`；需要轻量本地验证时可显式使用 `DATABASE_URL=sqlite:///./ai_stock.db`。

## 验证与完成标准

仓库使用 `tests/` 下的 pytest 测试，当前已覆盖 IPO 模块的部分核心行为。涉及行为变更时应继续补充测试，并优先覆盖：分析函数边界值、service 查询/排序/幂等、API 的 200/401/403/404 路径、外部数据源失败与缺字段场景。外部 API 必须 mock，测试不得依赖实时行情、互联网或真实飞书账号。

交付前至少执行与改动相称的检查：

1. `python -m compileall -q app scripts`；
2. 若已有/新增测试，执行 `pytest -q`；
3. 涉及启动、路由、模板或数据库时，使用隔离的 SQLite 数据库做启动/接口冒烟验证；
4. 涉及前端时检查登录态、空数据、错误态和窄屏布局；
5. 汇报运行过的命令、结果、未验证项，以及数据库/配置兼容影响。

不要仅以“代码已写完”作为完成标准。功能必须可导入、关键路径可验证、错误可观察、文档与行为一致。

## 数据库变更记录规范

`update.sql` 是 MySQL 8.0+ 生产数据库的增量变更账本，按文件从上到下执行。数据库变更必须遵循：

1. 只在文件末尾追加新变更，不修改、重排或删除已经发布的历史 SQL；
2. 每段使用 `YYYY-MM-DD / 三位序号 / 变更名称` 标题，并注明关联模型或业务；
3. DDL 尽可能可重复执行，新增对象前检查 `information_schema`，避免重复发布失败；
4. 表结构、索引、约束、枚举调整和必要的数据回填必须放在同一个编号段落，并说明执行顺序；
5. 破坏性操作（删表、删字段、缩短字段、不可逆数据更新）不得直接加入，必须先提供备份、兼容发布和回滚方案并获得确认；
6. SQL 必须先在测试数据库验证。交付说明需列出新增的变更编号及验证结果；
7. SQLAlchemy Model、`update.sql` 和数据库兼容迁移代码必须保持一致。仅修改 Model 不算完成。
