# 发布范围

2026-12-08，腾讯云现有 ai-stock 服务器新增独立只读 MCP 进程，向授权外部 Agent 提供股票查询。

## 发布清单

- 仓库 `sunyoubo/ai-stock`，发布分支 `main`。
- 服务目录 `/home/agentuser/ai-stock`；MCP 使用独立虚拟环境安装 `requirements.txt` 和 `requirements-mcp.txt`，避免变更网站及 Hermes 的依赖。
- MCP 监听本机 8001，使用现有 HTTPS 域名的 `/mcp` 反向代理；实际域名、服务托管方式及提交号以发布验证后记录为准。
- 无数据库结构/数据迁移，不执行 `update.sql`，不重启网站调度器。

## 发布前准备

确认服务器工作区及当前提交、8001 端口占用、现有 HTTPS 证书和 Nginx 配置。备份需修改的 Nginx 配置和 `.env` 到服务器受限目录，不提交真实配置或密钥。

## 发布顺序

1. 更新至已推送的 MCP 功能提交。
2. 为 MCP 创建独立 Python 3.10+ 虚拟环境并安装两份依赖清单；执行 `python -m compileall -q app scripts`。
3. 在服务器生成独立随机 `MCP_API_KEY`，仅写入受限配置；配置 `MCP_HOST=127.0.0.1`、`MCP_PORT=8001` 和真实域名 Host 白名单。
4. 创建独立 MCP 托管服务，工作目录为项目目录，启动命令 `python -m app.mcp_server --transport streamable-http`，不启动 `app.main`。
5. 配置 HTTPS `/mcp` 精确路径反向代理；先 `nginx -t`，成功后 reload。

## 发布后验证

- 无密钥、错误密钥返回 401；外部官方 MCP 客户端正确密钥可 initialize、list_tools 和 call_tool。
- A 股股价、近5/20交易日资金覆盖与日期、联网利好利空分别验证；数据缺失时如实记录。
- MCP 进程托管正常且仅监听本机；原有网站登录页仍为 200。
- 公网 HTTPS 证书校验正常，不通过关闭 TLS 校验测试。

## 回滚策略

停止新增 MCP 托管服务，恢复备份的本次 `/mcp` Nginx 改动，`nginx -t` 成功后 reload。保留数据库和网站运行状态，不回滚共享依赖，不停止 Hermes 或其他应用。撤销外部接入时停止 MCP 或轮换其独立密钥。

## 其他注意点

发布前确认：服务器连接、独立环境、实际 HTTPS 域名及端到端验收尚未完成。不得把本地 mock 测试等同生产数据源验证。密钥不得出现在 Git、日志或聊天公开内容中。
