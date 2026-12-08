# WORKSPACE.md

## 1. 项目概览

智能股市分析系统是一个 FastAPI 驱动的投资研究 Web 应用，通过行情、财务、行业和 IPO 数据生成结构化分析结果。产品强调结论可追溯、风险显式和数据合规；系统结论仅供研究参考，不构成投资建议。

产品文档描述长期路线图，代码仓库代表当前 MVP。当前已经形成的主要业务闭环是：外部数据采集 → SQLAlchemy 持久化 → 指标/规则分析 → service 聚合 → API 与 Jinja2 页面展示 → APScheduler 定时刷新。

## 2. 功能地图

| 领域 | 当前入口 | 核心实现 | 主要数据表 |
|---|---|---|---|
| 仪表盘 | `/dashboard`、`/api/v1/dashboard/summary` | `dashboard_service.py` | 多表聚合 |
| 今日走势预测 | `/prediction/stocks`、`/prediction/indices`、`/api/v1/predictions`、`/api/v1/index-predictions` | 已确认交易日 07:50 为当天生成一次不可覆盖的 AI 联网预测快照；非交易日跳过、交易日历未知时失败关闭；20:00 更新结果、正确性和分析 | `predictions`、`prediction_indices`、`index_predictions`、`daily_quotes`、`ai_knowledge` |
| 行业分析 | `/industry`、`/api/v1/industries` | 申万一级行业 + 科技/AI 主题赛道；AI TOP5 从全球上市与未上市公司统一筛选，每家公司同时分析行业发展良好时国内受益最大的 TOP3 A股上市公司及理由；管理员可重分析及手工调榜 | `industries`、`industry_valuations`、`industry_ai_analyses` |
| 公司分析 | `/companies/listed`、`/companies/unlisted`、`/api/v1/companies` | 上市/未上市独立页面；公司公共资料全局共享，按公司全称或股票简称命中已有公司时只增加用户关注和私有备注、不重复调用 AI；首次添加时先提交公司、关注和备注，再调用 AI，模型失败仍保留公司并允许后续重试 | `analyzed_companies`、`company_listings`、`company_watches` |
| 基金分析 | `/funds`、`/funds/stocks`、`/api/v1/funds`、`/api/v1/fund-holdings/stocks` | 覆盖股票型、指数型、ETF/LOF 等场内基金及港股基金；每日同步公开持仓和调仓差异，按股票代码汇总公司被哪些基金持有、持仓市值及增减持；持仓股支持用户私有置顶 | `equity_funds`、`fund_holdings`、`fund_adjustments`、`user_pins` |
| IPO 监测 | `/ipo`、`/api/v1/ipo` | 支持手动添加公司并立即联网核实上市情况；每日任务更新常规 IPO 数据，并联网刷新全部手动跟踪及任一用户置顶公司的最新上市进展和消息；详情可生成带来源、持股比例的 AI TOP3 受益公司 | `ipo_companies`、`ipo_beneficiaries`、`user_pins` |
| 高风险公司 | `/high-risk`、`/api/v1/high-risk` | `risk_scorer.py`、`high_risk_service.py`、`sync_high_risk.py` | `high_risk_companies` |
| 定时任务 | `/admin/system/tasks`、`/api/v1/scheduled-tasks`（仅管理员） | 支持持久化启用/禁用，重启不重置开关；`uses_ai` 标记是否可能调用大模型消耗 Token | `scheduled_tasks` |
| 历史事件 | `/event`、`/api/v1/events` | `event_matcher.py`、`event_service.py` | `historical_events`、`event_market_impacts` |
| 用户与权限 | `/login`、`/admin/users` | `auth_service.py`、`user_service.py` | `users`、`roles`、`user_roles` |
| AI管理 | `/admin/ai/config`、`/admin/ai/knowledge` | 管理员配置 AI 模型和密钥；维护人工经验及预测失败自动复盘知识，分析与预测会读取适用经验 | `system_configs`、`ai_knowledge` |

产品规划但尚未形成完整实现的能力包括：飞书主动消息/订阅、付费套餐与支付、RAG/向量检索、深度学习预测流水线、Redis/Celery、TimescaleDB，以及生产级监控告警。设计新功能时可以参考这些方向，但不得默认相关基础设施存在。

当前仓库没有独立租户实体。公司分析以 `user_id` 作为现阶段的数据隔离边界：公司及多交易所上市资料全局共享，`company_watches.personal_note` 仅对所属用户可见。未来引入租户表时应显式迁移关注关系，不能把个人备注提升为共享字段。

角色配额由服务端统一执行：普通用户分别最多关注 1 家上市公司和 1 家未上市公司，VIP 分别最多 5 家，管理员不限，访客只读；上市公司关注列表同时是个股预测标的列表。指数配置只有管理员可新增或停用，其他角色只读。登录用户可修改本人密码，管理员可将其他用户密码重置为临时密码 `123456`。

公司 AI 助手固定使用 `deepseek-v4-flash` 的 Responses API 原生联网搜索。每次请求必须携带 `web_search` 工具并强制选择该工具；响应中没有 `web_search_call`、搜索失败或结果无法解析时必须终止更新，禁止退化为仅凭模型固有知识生成“最新信息”。不再依赖 Tavily 等第三方搜索服务，DeepSeek SK 加密保存在 `system_configs`，API 只返回掩码。

## 3. 目录职责

```text
app/
  main.py          应用工厂、中间件、路由注册、启动初始化
  config.py        Pydantic 环境配置
  routers/         页面/API 边界、参数解析、认证授权
  services/        业务用例、查询、事务与结果组装
  analysis/        技术指标、预测、估值、风险与匹配算法
  data_sources/    AkShare 等外部数据适配器
  models/          SQLAlchemy ORM 实体
  tasks/           数据同步、日分析任务与调度器
  templates/       Jinja2 页面与公共组件
  core/            数据库、安全、权限、异常
static/             浏览器端 CSS/JavaScript
scripts/            建表与基础种子数据
docs/               产品需求与目标技术方案
alembic/            数据库迁移预留目录
update.sql          MySQL 生产数据库增量变更账本（只追加）
```

依赖方向建议为 `router/task → service → model/analysis/data_source`。`analysis` 尽量不依赖 Web 和数据库，`data_sources` 不承载业务决策，模板不直接访问数据库。

## 4. 运行模型

配置由 `app/config.py` 从环境变量和根目录 `.env` 读取。`DATABASE_URL` 必须显式配置，代码不提供包含数据库凭据的默认连接串；默认端口为 8000。Docker Compose 同时启动 MySQL 8 和 Web 服务。代码也支持 SQLite，适合本地冒烟和测试。

应用、Uvicorn 和定时任务日志统一写入根目录 `logs/ai-stock.log`，默认按每天零点或单文件达到 100MB 轮转，并清理 3 天前的轮转文件。日志目录、单文件大小和保留天数分别由 `LOG_DIR`、`LOG_MAX_BYTES`、`LOG_RETENTION_DAYS` 配置；`logs/` 属于本地运行产物，不得提交。

应用启动时会：

1. 通过 `Base.metadata.create_all()` 创建缺失表；
2. 写入四类角色、默认管理员/演示账号和申万一级行业；
3. 在 Web 进程内启动 APScheduler。

任务开关通过 `PUT /api/v1/scheduled-tasks/{job_id}/enabled` 管理，仅管理员可操作。禁用会暂停后续触发，执行入口同时核验数据库开关；已开始的任务继续执行。启用后恢复下一个计划时间，不立即补跑。`uses_ai` 由 `app/tasks/task_metadata.py` 维护，表示可能调用模型而非实际 Token 计量；现有记录随迁移 044 回填，新增任务在注册时填充。当前调度器仍要求单 Web worker 部署。

调度器使用 Asia/Shanghai 时区。今日走势预测在周一至周五 07:50 触发，并联网确认真实 A 股交易日；非交易日跳过，交易日历不可用时失败关闭。其他上午任务在 08:00 执行，下午 20:00 执行行情同步、预测复盘和行业分析。预测任务对每个标的每天只新增一条记录，当天记录已存在时直接跳过，禁止覆盖预测快照；正确性与结果分析仅由晚间复盘更新。未上市公司任务每日通过 AI 原生联网搜索更新最新信息、IPO 阶段、IPO 风险及更新时间。IPO、高风险和两类公司动态任务使用 MySQL advisory lock 防止多进程重复同步；其余任务在多进程或多副本部署时仍可能重复执行，生产部署前应拆分调度职责或补充分布式锁。任务定义、最近执行时间、状态、结果和下一次执行时间会持久化到 `scheduled_tasks`，并在 `/tasks` 展示。

高风险同步覆盖当前 ST、深市历史名称变更、沪深退市名单及巨潮资讯网的处罚、违规、立案、纪律处分和监管措施公告。写入通过 `source_key` 保持幂等；日常任务在每天 08:00 增量检测，历史回填可运行 `app.tasks.sync_high_risk.backfill_high_risk_history()`。外部来源可能因网络、限流或字段调整而部分失败，任务结果必须保留成功、跳过和错误统计，不得将部分成功描述为全量成功。

## 5. 数据与分析约定

- 股票代码作为字符串处理，保留前导零；日期字段区分自然日、交易日、报告期和预测目标日。
- 通用 `DateTime` 字段以 UTC 无时区值持久化，API 和页面统一通过 `app/core/timezone.py` 转换为 `Asia/Shanghai` 后展示；定时任务执行时间属于上海本地无时区值，格式化时禁止重复增加 8 小时。日志时间固定使用上海时区，不依赖服务器操作系统时区。
- 数据源边界负责把第三方中文列名转换为稳定的内部字段，业务层不依赖供应商原始列名。
- 技术指标至少需要足够历史窗口；数据不足时返回明确的不可计算状态，不用零值伪装结果。
- 预测、估值、风险分数须记录输入日期、算法版本/规则依据、原因和置信度，方便回测与审计。
- 排名必须定义并稳定处理并列、空值和样本不足。TOP3 是上限，不应为凑数推荐不合格标的。
- 科技/AI 主题定义和潜力说明集中维护在 `app/data_sources/industry_data.py`。潜力分是赛道研究先验，不得表述为收益预测；主题成分股来自公开概念板块并与本地财务数据交叉分析。
- 所有增量同步以业务唯一键去重，并在事务边界内保证重复运行安全。

## 6. 认证、角色与接口

手机号注册、本地登录和飞书 OAuth 最终都映射为本地 `User`。手机号注册当前不校验短信验证码，服务端固定分配 `user` 普通用户角色。JWT 可从 `access_token` Cookie 或 `Authorization: Bearer` 获取。普通受保护接口使用 `require_auth`；角色限制使用统一依赖，不在页面按钮隐藏上替代服务端鉴权。

API 路径统一在 `/api/v1`，页面路由不加此前缀。新增接口应保持一致的错误语义：未认证 401、无权限 403、资源不存在 404、参数问题 422、不可预期错误 500。写接口要说明幂等性和权限要求。

可选 MCP 入口为 `app/mcp_server.py`，采用官方 SDK，独立进程提供标准 `/mcp` Streamable HTTP 或 stdio；不导入 `app.main`，不运行种子、迁移或调度器。工具 `get_stock_snapshot` 只读聚合行情、5/20交易日主力净额及近7日AI联网消息，HTTP使用独立 `MCP_API_KEY`（不是用户JWT），不开放个人备注或写操作。此标准协议路径不挂 `/api/v1`；普通业务JSON API仍遵循原有约定。部署和接入见 `docs/MCP接入与使用说明.md`。MCP依赖放在 `requirements-mcp.txt`，仅网站运行无需安装；新增MCP工具应继续复用service及数据源边界，保留来源、时效、缺失状态和风险声明。

管理员可在 `/admin/system/mcp` 管理MCP访问IP，API为 `/api/v1/admin/system/mcp-access`，服务端根据数据库实时管理员权限校验。配置复用 `system_configs.mcp_allowed_ips`（JSON数组），空/不存在允许所有IP，非空按IP或CIDR匹配，每次HTTP请求从数据库重新读取；读取异常拒绝访问。IP限制叠加独立Key，不影响网站或stdio。可信代理默认仅本机，Nginx必须覆盖 `X-Real-IP`，MCP Uvicorn禁止自动改写对端地址，不接受任意外部XFF；发布时必须先升级Nginx配置。

## 7. 开发工作流

首次开发推荐：

```bash
cp .env.example .env
# 编辑 DATABASE_URL、JWT_SECRET_KEY 和可选的飞书配置
./start.sh
```

也可使用 `docker compose up --build`。服务启动后访问 `/docs` 检查 API，访问 `/login` 检查页面认证。`scripts/init_db.py` 只负责创建缺失表和种子数据，不是正式迁移工具。已有数据库的每次结构或数据迁移必须按顺序追加到根目录 `update.sql`；该文件以 MySQL 8.0+ 为执行基线，已发布段落不得修改。

自动化测试位于 `tests/`，使用 pytest，当前主要覆盖 IPO 模块。新增测试继续使用临时 SQLite，并通过 FastAPI TestClient/HTTPX 覆盖接口；替换外部数据源和调度器，避免启动钩子访问网络或污染开发数据库。

## 8. 变更决策清单

开始实现前确认：需求属于现有 MVP 还是路线图；数据源是否合法且字段稳定；是否影响数据库结构、历史数据或定时任务；是否涉及新的权限码、个人数据或密钥；预测是否存在未来函数和不可解释输出。

完成前确认：API 与页面是否一致；空数据和第三方失败是否可用；同步是否幂等；管理功能是否服务端鉴权；风险声明是否存在；是否补充测试、迁移和相关文档；是否避免提交 `.env`、数据库、缓存、日志及 IDE/虚拟环境文件。

## 9. 已知工程风险

- 仓库当前缺少自动化测试、锁定依赖和完整 Alembic 配置，可重复构建能力有限。
- `create_all()` 无法迁移已有表结构，模型变更可能与存量数据库不一致。
- Scheduler 与 Web 进程耦合，不适合多 worker/多副本部署。
- 默认配置和种子账号仅适用于开发；生产必须轮换密钥、禁用默认密码并强化 Cookie/HTTPS 设置。
- 外部行情接口的限流、字段漂移和可用性会直接影响任务结果，需要指标、告警和降级策略。
- 技术文档与实现栈存在差距，架构升级应分阶段迁移并保留可回滚方案。

## 10. 权威资料顺序

1. 可执行代码、数据库迁移和测试：当前真实行为；
2. `WORKSPACE.md` 与 `AGENTS.md`：工程协作约束；
3. `docs/智能股市分析系统-产品文档.md`：产品范围、体验与合规目标；
4. `docs/智能股市分析系统-技术实现文档.md`：长期目标架构。

若四者不一致，不要静默选择。按上述顺序理解现状，并在变更中更新对应文档或明确记录待决策差异。
