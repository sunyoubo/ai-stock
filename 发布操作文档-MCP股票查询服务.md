# 发布范围

2026-12-08，腾讯云现有 ai-stock 服务器新增独立只读 MCP 进程，向授权外部 Agent 提供股票查询。

## 发布清单

- 仓库 `sunyoubo/ai-stock`，发布分支 `main`。
- 服务目录 `/home/agentuser/ai-stock`；MCP 使用独立虚拟环境安装 `requirements.txt` 和 `requirements-mcp.txt`，避免变更网站及 Hermes 的依赖。
- MCP 监听本机 8001，按用户指定使用 `http://123.207.216.181:8080/mcp` 反向代理，不使用超级个体域名。
- 无数据库结构/数据迁移，不执行 `update.sql`，不重启网站调度器。

## 发布前准备

确认服务器工作区及当前提交、8001 端口占用和股票系统 Nginx 配置。备份需修改的 Nginx 配置到服务器受限目录，不提交真实配置或密钥。

## 发布顺序

1. 更新至已推送的 MCP 功能提交。
2. 为 MCP 创建独立 Python 3.10+ 虚拟环境并安装两份依赖清单；执行 `python -m compileall -q app scripts`。
3. 在服务器生成独立随机 `MCP_API_KEY`，仅写入受限配置；配置 `MCP_HOST=127.0.0.1`、`MCP_PORT=8001` 和 IP Host 白名单。
4. 创建独立 MCP 托管服务，工作目录为项目目录，启动命令 `python -m app.mcp_server --transport streamable-http`，不启动 `app.main`。
5. 执行 `sudo python3 scripts/deploy_mcp_server.py --stage proxy`，在股票系统 8080 配置 `/mcp` 精确路径；先 `nginx -t`，成功后 reload。

## 发布后验证

- 无密钥、错误密钥返回 401；外部官方 MCP 客户端正确密钥可 initialize、list_tools 和 call_tool。
- A 股股价、近5/20交易日资金覆盖与日期、联网利好利空分别验证；数据缺失时如实记录。
- MCP 进程托管正常且仅监听本机；原有网站登录页仍为 200。
- 公网 IP 8080 可访问；用户明确选择 HTTP，Key 会明文传输。

## 回滚策略

停止新增 MCP 托管服务，恢复备份的本次 `/mcp` Nginx 改动，`nginx -t` 成功后 reload。保留数据库和网站运行状态，不回滚共享依赖，不停止 Hermes 或其他应用。撤销外部接入时停止 MCP 或轮换其独立密钥。

## 其他注意点

实际发布记录（2026-12-08 上海时区）：

- 功能提交 `7e3b2b9`，部署配置提交 `4e20068` 已推送并由服务器拉取，工作区干净。
- Python 3.11 独立虚拟环境安装完成，MCP SDK 1.30.0；`pip check`、`compileall` 通过。
- `ai-stock-mcp.service` 已启用开机启动，进程 PID `1712690`，运行用户 agentuser，8001 仅监听 127.0.0.1，验收时自动重启次数 0。服务使用只读文件系统保护，不启动网站定时任务。
- Key 独立生成在 `/home/agentuser/.config/ai-stock/mcp.env`，权限 600，目录权限 700；未修改网站 `.env`、数据库或管理员账户。
- 仅修改股票系统 Nginx `/etc/nginx/sites-available/ai-stock-ip8080`。备份 `/var/backups/ai-stock-mcp/ai-stock-ip8080.20261208_165455.conf`，`nginx -t` 通过后 reload。没有为超级个体域名添加 MCP 路由。
- 本机外部网络检查公网 `/mcp`：无密钥/错误密钥均为 401；`/login` 200。服务器上的官方 MCP 客户端经公网 IP 完成初始化和调用，张江高科报价可用，资金覆盖 5/20 个交易日，截止 2026-12-08。
- 官方客户端 `list_tools` 确认发现 `get_stock_snapshot`；生成权限 600 的 `/home/agentuser/.config/ai-stock/mcp-client.json`，管理员可安全获取用于外部客户端接入。港股 00700 本次报价源返回不可用，资金按能力边界返回 unsupported；不能宣称港股报价已验收成功。
- 联网消息验收未通过：上游 AI 响应没有成功执行 `web_search` 的确认，服务按设计返回 `unavailable`，不回退为模型固有知识。直接诊断已确认 AI 密钥存在，模型配置 deepseek-v4-flash，错误为“未执行联网搜索”。不要将此发布描述成全部数据功能均通过。
- 初始尝试为 predictor.im 申请证书失败，未安装证书或保留该域名的 MCP 路由。用户随后明确指定 IP/HTTP；不再依赖任何域名。

后续更新/重启 MCP：`sudo systemctl restart ai-stock-mcp.service`；网站 `restart.sh` 不会操作该服务。独立配置不随 Git 更新，后续轮换必须同步外部客户端。

未解决阻塞项：上游 AI 联网搜索确认缺失，利好/利空暂无可用验收结果；港股样本报价源本次不可用。MCP 协议、认证、A股报价及资金查询已通过，数据源仍可能临时失败。
