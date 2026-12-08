"""Bounded, read-only Eastmoney adapters. Never fetch caller-supplied URLs."""
import math
import time
from datetime import datetime
from decimal import Decimal, InvalidOperation
from threading import Lock
from zoneinfo import ZoneInfo

import httpx

SHANGHAI = ZoneInfo("Asia/Shanghai")
_lock = Lock()
_last_request = 0.0


def number(value):
    try:
        result = Decimal(str(value))
        return float(result) if math.isfinite(result) else None
    except (InvalidOperation, ValueError, TypeError):
        return None


class StockSnapshotData:
    def _get(self, url, params):
        global _last_request
        for attempt in range(2):
            with _lock:
                delay = 0.5 - (time.monotonic() - _last_request)
                if delay > 0:
                    time.sleep(delay)
                _last_request = time.monotonic()
            try:
                response = httpx.get(url, params=params, timeout=10,
                                     headers={"User-Agent": "Mozilla/5.0"})
                response.raise_for_status()
                return response.json()
            except (httpx.HTTPError, ValueError):
                if attempt:
                    raise
                time.sleep(1)

    @staticmethod
    def secid(stock):
        return f"{ {'sh': 1, 'sz': 0, 'bj': 0, 'hk': 116}[stock['market']]}.{stock['stock_code']}"

    def search(self, keyword):
        payload = self._get("https://searchapi.eastmoney.com/api/suggest/get",
                            {"input": keyword, "type": 14, "count": 20})
        rows = (payload.get("QuotationCodeTable") or {}).get("Data") or []
        result = []
        for row in rows:
            # Only stock securities, not ETFs, indices, futures or bonds.
            if str(row.get("SecurityType")) not in ("1", "19", "6"):
                continue
            code = str(row.get("Code") or "")
            market_id = str(row.get("MktNum"))
            market = {"1": "sh", "0": "sz", "116": "hk"}.get(market_id)
            if market == "sz" and code.startswith(("4", "8", "92")):
                market = "bj"
            if market and code.isdigit() and len(code) == (5 if market == "hk" else 6):
                result.append({"stock_code": code, "stock_name": str(row.get("Name") or code),
                               "market": market})
        return result

    def quote(self, stock):
        payload = self._get("https://push2.eastmoney.com/api/qt/stock/get", {
            "secid": self.secid(stock), "fltt": 2,
            "fields": "f43,f57,f58,f60,f86,f169,f170",
        })
        row = payload.get("data") or {}
        if row.get("f57") != stock["stock_code"]:
            raise ValueError("quote identity mismatch")
        price = number(row.get("f43"))
        if price is None or price <= 0:
            raise ValueError("quote unavailable")
        stamp = number(row.get("f86"))
        as_of = datetime.fromtimestamp(stamp, SHANGHAI) if stamp and stamp > 0 else None
        return {"status": "available", "price": price,
                "stock_name": row.get("f58") or stock["stock_name"],
                "previous_close": number(row.get("f60")),
                "change_pct": number(row.get("f170")),
                "currency": "HKD" if stock["market"] == "hk" and not stock["stock_code"].startswith("8") else "CNY",
                "as_of": as_of.isoformat() if as_of else None,
                "source": "东方财富行情", "source_url": "https://quote.eastmoney.com/",
                "note": "供应商最新可得报价，可能延迟；闭市时为最近报价，不承诺交易所实时数据。"}

    def fund_flow(self, stock):
        payload = self._get("https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get", {
            "secid": self.secid(stock), "lmt": 40, "klt": 101,
            "fields1": "f1,f2,f3,f7", "fields2": "f51,f52,f53,f54,f55,f56",
        })
        lines = (payload.get("data") or {}).get("klines") or []
        result = []
        for line in lines:
            parts = line.split(",")
            if len(parts) < 2:
                continue
            try:
                day = datetime.strptime(parts[0], "%Y-%m-%d").date()
            except ValueError:
                continue
            value = number(parts[1])
            if value is not None:
                result.append({"date": day.isoformat(), "main_net_inflow_yuan": value})
        return result
