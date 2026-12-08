"""Standalone external agent example; does not need database access or user credentials."""
import argparse
import asyncio
import json
import os
from datetime import timedelta

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def query_stock(url, key, query, market=None, include_news=True):
    async with httpx.AsyncClient(headers={"Authorization": f"Bearer {key}"}, timeout=180) as http:
        async with streamable_http_client(url, http_client=http) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool("get_stock_snapshot", {
                    "query": query, "market": market, "include_news": include_news,
                }, read_timeout_seconds=timedelta(seconds=180))
                if result.isError:
                    raise RuntimeError("MCP工具调用失败，请检查参数及服务日志")
                return result.structuredContent


def main():
    parser = argparse.ArgumentParser(description="通过MCP查询股票最新情况")
    parser.add_argument("query", help="股票代码或名称")
    parser.add_argument("--market", choices=["sh", "sz", "bj", "hk"])
    parser.add_argument("--no-news", action="store_true", help="不调用AI，仅查询行情和资金流")
    args = parser.parse_args()
    url, key = os.environ.get("STOCK_MCP_URL"), os.environ.get("MCP_API_KEY")
    if not url or not key:
        parser.error("请设置STOCK_MCP_URL和MCP_API_KEY环境变量")
    result = asyncio.run(query_stock(url, key, args.query, args.market, not args.no_news))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
