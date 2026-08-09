import json
import re

import httpx

from app.services.company_ai_service import CompanyAIService
from app.services.system_config_service import SystemConfigService
from app.services.ai_knowledge_service import AIKnowledgeService


class PredictionAIService:
    """通过管理员配置的 DeepSeek 模型强制联网生成股票或指数预测。"""

    def __init__(self, db):
        self.db = db

    def predict(self, security_type, name, code, prediction_date, target_date, market_data=None):
        config = SystemConfigService(self.db).get_ai_config(reveal_secret=True)
        if not config.get("api_key"):
            raise ValueError("管理员尚未配置 AI 助手密钥")
        if config.get("model") != "deepseek-v4-flash":
            raise ValueError("走势预测必须使用支持原生联网搜索的 deepseek-v4-flash")
        unit = "价格" if security_type == "stock" else "指数点位"
        scope = "stock_prediction" if security_type == "stock" else "index_prediction"
        knowledge = AIKnowledgeService(self.db).context_for(scope)
        prompt = f"""
请联网研究{('上市公司' if security_type == 'stock' else '市场指数')}“{name}”（代码：{code}），预测今天 {target_date} 的日内走势。
预测生成日期为 {prediction_date}。本地最近行情参考：{json.dumps(market_data or {}, ensure_ascii=False)}。
必须搜索截至预测时点可获得的最新行情、公告、宏观与市场信息，不能使用目标日期之后的信息。
内部历史经验（只用于修正分析方法，不得替代实时联网证据）：{knowledge}
只返回 JSON：
{{
  "opening_value": 最新一个已完成交易日的开盘{unit}或 null,
  "latest_close_value": 最新一个已完成交易日的收盘{unit}或 null,
  "direction": "up"或"down"或"neutral",
  "predicted_change_min": 预计涨跌幅下限数字,
  "predicted_change_max": 预计涨跌幅上限数字,
  "predicted_value_min": 预计{unit}下限数字,
  "predicted_value_max": 预计{unit}上限数字,
  "one_month_change_min": 从当前基准值到未来一个月末的预计涨跌幅下限数字,
  "one_month_change_max": 从当前基准值到未来一个月末的预计涨跌幅上限数字,
  "one_month_value_min": 未来一个月内预计{unit}区间下限数字,
  "one_month_value_max": 未来一个月内预计{unit}区间上限数字,
  "confidence": "high"或"medium"或"low",
  "confidence_score": 0到1数字,
  "reasons": [包含日期和来源URL的主要理由],
  "risk_note": "不确定性和风险说明"
}}
不得承诺收益；数据不可靠时返回 null 并降低置信度。预测仅供研究参考，不构成投资建议。
""".strip()
        try:
            response = httpx.post(
                f"{config['base_url']}/responses",
                headers={"Authorization": f"Bearer {config['api_key']}"},
                json={
                    "model": config["model"],
                    "instructions": "你是严谨的证券走势研究助手。必须先联网搜索，只返回有效 JSON。",
                    "input": prompt,
                    "temperature": 0.1,
                    "tools": [{"type": "web_search"}],
                    "tool_choice": {"type": "web_search"},
                    "text": {"format": {"type": "json_object"}},
                },
                timeout=120,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            raise ValueError(f"DeepSeek 联网预测失败：{exc}") from exc
        if not any(
            item.get("type") == "web_search_call" and item.get("status") == "completed"
            for item in payload.get("output") or []
        ):
            raise ValueError("DeepSeek 响应未完成联网搜索")
        content = CompanyAIService._extract_output_text(payload)
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", (content or "").strip())
        try:
            data = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError("DeepSeek 联网预测未返回有效 JSON") from exc
        if data.get("direction") not in {"up", "down", "neutral"}:
            raise ValueError("DeepSeek 联网预测方向无效")
        if data.get("confidence") not in {"high", "medium", "low"}:
            data["confidence"] = "low"
        data["ai_model"] = config["model"]
        return data

    def evaluate(self, security_type, name, code, target_date, predicted_direction, reasons):
        """联网核实目标日实际走势，并在预测错误时分析原始理由失效原因。"""
        config = SystemConfigService(self.db).get_ai_config(reveal_secret=True)
        if not config.get("api_key") or config.get("model") != "deepseek-v4-flash":
            raise ValueError("预测复盘需要已配置的 deepseek-v4-flash")
        prompt = f"""
请联网核实{('股票' if security_type == 'stock' else '指数')}“{name}”（{code}）在 {target_date} 的实际开盘值和收盘值。
原预测方向：{predicted_direction}；原 AI 预测理由：{json.dumps(reasons or [], ensure_ascii=False)}。
只有在该交易日已经收盘且能找到可靠行情来源时，market_closed 才返回 true。
如果实际方向与预测方向不一致，结合原预测理由、目标日实际新闻和行情，分析预测错误原因，指出哪些假设、信号或事件判断失效；必须包含来源 URL。
actual_change_pct 必须采用行情源公布的当日涨跌幅，即收盘价相对前一交易日收盘价的百分比，不能用收盘价相对当日开盘价计算，也不要对开收盘价取整。
只返回 JSON：{{"market_closed":true或false,"actual_open":精确数字或null,"actual_close":精确数字或null,"actual_change_pct":当日涨跌幅数字或null,"result_analysis":"结合原预测理由说明实际走势、理由是否兑现、主要驱动及偏差；未收盘时为null","error_reason":"错误原因；预测正确或未收盘时为null","next_optimization":"下一次预测如何改进数据、权重、信号或风险判断；预测正确或未收盘时为null"}}。
""".strip()
        try:
            response = httpx.post(
                f"{config['base_url']}/responses",
                headers={"Authorization": f"Bearer {config['api_key']}"},
                json={
                    "model": config["model"],
                    "instructions": "你是证券预测复盘助手。必须先联网核实真实行情，只返回有效 JSON。",
                    "input": prompt, "temperature": 0.1,
                    "tools": [{"type": "web_search"}], "tool_choice": {"type": "web_search"},
                    "text": {"format": {"type": "json_object"}},
                }, timeout=120,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            raise ValueError(f"DeepSeek 联网复盘失败：{exc}") from exc
        if not any(item.get("type") == "web_search_call" and item.get("status") == "completed" for item in payload.get("output") or []):
            raise ValueError("DeepSeek 复盘响应未完成联网搜索")
        content = CompanyAIService._extract_output_text(payload)
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", (content or "").strip())
        try:
            return json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError("DeepSeek 联网复盘未返回有效 JSON") from exc
