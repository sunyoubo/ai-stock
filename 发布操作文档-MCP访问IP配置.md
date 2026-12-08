# 发布范围

2026-12-08，腾讯云股票系统 `http://123.207.216.181:8080`，新增管理员MCP访问IP配置。

## 发布清单

- 仓库 `sunyoubo/ai-stock`，分支 `main`；Web和独立MCP进程均需加载新代码，无新依赖。
- 管理页面 `/admin/system/mcp`；配置API `/api/v1/admin/system/mcp-access`。
- 使用既有 `system_configs`，记录不存在或空数组允许全部IP；保留原有配置和MCP Key。
- `update.sql` 045仅记录配置键约定，无DDL、回填或SQL执行。

## 发布前准备

确认服务器工作区、当前提交、MCP和Web进程状态。记录当前IP策略（不输出其他系统配置或密钥）。代理升级脚本备份股票8080配置，不修改超级个体域名配置。

## 发布顺序

1. 在 `/home/agentuser/ai-stock` 拉取已推送的main提交，使用现有两个解释器执行compileall。
2. 执行 `sudo python3 scripts/deploy_mcp_server.py --stage proxy`，补齐并覆盖 `X-Real-IP $remote_addr`；脚本验证Nginx配置后reload。
3. 重启MCP：`sudo systemctl restart ai-stock-mcp.service`。
4. 重启Web：`./restart.sh --mode process --timeout 120`，等待登录页就绪。

## 发布后验证

- 登录页200，未登录配置API401；普通用户配置API403；管理员配置页面可用。
- MCP Key仍然必需，无Key401。使用现有集成密钥完成初始化和工具发现，不生成管理员代用会话。
- 在备份并可恢复原IP策略的前提下，使用独立MCP策略验证：空列表放行、指定不匹配IP403、伪造转发头不能绕过；验证后恢复原配置。不得把测试白名单留在生产。
- MCP运行稳定，Web与MCP保持独立进程；数据库配置异常时503，不能错误放开访问。

## 回滚策略

如新版本无法运行，停止新MCP，切回发布前已记录代码并恢复Web/MCP原进程启动方式。原MCP不支持IP过滤，若已有非空策略，不得直接回滚为公网无IP限制版本，应保持MCP停止或在Nginx临时落实等价限制。保留system_configs已有策略及Key，不删除数据。Nginx新增的X-Real-IP覆盖可保留。

## 其他注意点

本地148项测试、compileall、diff检查已通过。

## 服务器执行结果

2026-12-08 已发布运行代码 `5a0bc3b`。服务器直连GitHub多次超时，改用本地已推送提交的增量Git bundle，经SHA256及 `git bundle verify` 校验后，以 `git pull --ff-only /tmp/ai-stock-ip-release.bundle main` 快进更新；保留原工作区和配置。

- 两套现有Python解释器compileall通过。Nginx检查及reload通过，备份为 `/var/backups/ai-stock-mcp/ai-stock-ip8080.20261208_175601.conf`。
- MCP systemd重启成功；Web按原process方式重启，就绪通过，Web PID为1727125。
- 公网IP入口登录页200，未登录配置API401，无Key的MCP请求401。
- 官方MCP SDK通过公网入口完成初始化及工具发现，返回 `get_stock_snapshot`。
- 临时不匹配IP策略下，正常请求、伪造X-Real-IP、伪造X-Forwarded-For均403。测试后移除本次创建的临时策略记录，恢复发布前“未配置、所有IP允许”的状态，再次SDK初始化及工具发现成功。未修改原MCP Key。
- 使用现有管理员登录态打开 `/admin/system/mcp`，导航入口及表单正常，显示“已保存：所有IP允许访问”。普通用户403及异常配置503由本地隔离测试验证，未在生产制造异常配置或创建代用登录会话。

本次无DDL执行。原有上游AI联网及港股报价限制不属于本次变更。
