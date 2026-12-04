"""历史事件 AI 联网分析：补全事件对市场/行业/公司的影响判断。"""
import json
import re

import httpx

from app.services.system_config_service import SystemConfigService


class EventAIService:
    """使用 DeepSeek 原生联网搜索分析历史事件的市场影响。"""

    def __init__(self, db):
        self.db = db

    def analyze(self, title, event_date=None, description="", category=None, instruction=None):
        config = SystemConfigService(self.db).get_ai_config(reveal_secret=True)
        if not config.get("api_key"):
            raise ValueError("管理员尚未配置 AI 助手密钥")
        if config.get("model") != "deepseek-v4-flash":
            raise ValueError("事件 AI 分析必须使用支持原生联网搜索的 deepseek-v4-flash")
        if config.get("api_key", "").startswith("sk-or-"):
            raise ValueError("当前 AI 密钥不支持联网分析，请配置受支持的密钥")
        extra = (instruction or "").strip()
        prompt = f"""你是严谨的股市事件研究助手。请研究事件“{title}”（发生日期：{event_date or '未知'}），返回一个 JSON 对象，不要输出 Markdown。
已知描述：{description or '无'}
事件类别：{category or '未知'}
请基于联网搜索和历史规律，给出：
- affected_industries：受影响行业数组（字符串，用行业中文名）
- affected_companies：重点受影响/关注的上市公司数组，每项含 symbol（股票代码）、name（公司名）、direction（调入/调出/关注/利好/利空）、change_pct（代表涨跌幅数字或 null）、period（影响周期）、note（简要说明）
- market_direction：该事件对整体股票市场的影响方向，仅允许 “正向”/“负向”/“中性”/“不确定” 之一（重要：这是对“股票市场整体”的多空倾向，不是单只股票）
- impact_duration_days：影响持续时间（整数，天数），未知为 null
- impact_note：整体影响结果概述（一句话到几句话，说明市场方向与强度）
- response_strategy：应对策略建议
- lessons_learned：经验总结
- keywords：关键词字符串（逗号分隔）
若为指数调整类事件，请特别标注调出/调入的成分股及其短期股价反应。
若为市场事件（category=market_event），请优先联网核实其发生时间，并明确给出对股票市场整体、以及具体行业/上市公司的利好/利空判断。
未知数字必须为 null；不得编造数据、不得给出确定收益承诺。所有影响判断标注为研究参考并说明不确定性。"""
        prompt += f"\n用户补充要求：{extra or '无'}"
        prompt += "\n本次必须先使用联网搜索。只能基于联网结果和明确可核验事实回答；涉及价格、涨跌幅、成分股时必须注明信息日期。"

        try:
            response = httpx.post(
                f"{config['base_url']}/responses",
                headers={"Authorization": f"Bearer {config['api_key']}"},
                json={
                    "model": config["model"],
                    "instructions": "你是严谨的股市事件研究助手。必须先联网搜索，只返回有效 JSON。",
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
            raise ValueError(f"DeepSeek 联网搜索失败，本次未更新：{exc}") from exc

        output = payload.get("output") or []
        if not any(
            item.get("type") == "web_search_call" and item.get("status") == "completed"
            for item in output
        ):
            raise ValueError("DeepSeek 响应未执行联网搜索，本次未更新")

        content = self._extract_output_text(payload)
        if not content:
            raise ValueError("DeepSeek 联网响应未返回分析结果，本次未更新")
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip())
        try:
            data = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError("DeepSeek 联网响应不是有效 JSON，本次未更新") from exc
        data["ai_model"] = config["model"]
        return data

    @staticmethod
    def _extract_output_text(payload):
        if isinstance(payload.get("output_text"), str):
            return payload["output_text"]
        texts = []
        for item in payload.get("output") or []:
            if item.get("type") != "message":
                continue
            for part in item.get("content") or []:
                if part.get("type") == "output_text" and isinstance(part.get("text"), str):
                    texts.append(part["text"])
        return "".join(texts)

    def analyze_market_top3(self):
        """联网分析对股市有较大影响的最新重要事件，返回影响最大的 Top3（结构化列表）。

        供每日定时任务使用：选出标题、发生时间、影响的行业/公司、对股票市场
        整体影响方向（正向/负向）。返回的每个事件字典字段与 analyze() 单事件
        输出一致（多一个 title），未包含数字/多空倾向时用 None。
        """
        config = SystemConfigService(self.db).get_ai_config(reveal_secret=True)
        if not config.get("api_key"):
            raise ValueError("管理员尚未配置 AI 助手密钥")
        if config.get("model") != "deepseek-v4-flash":
            raise ValueError("事件 AI 分析必须使用支持原生联网搜索的 deepseek-v4-flash")
        if config.get("api_key", "").startswith("sk-or-"):
            raise ValueError("当前 AI 密钥不支持联网分析，请配置受支持的密钥")
        prompt = (
            "你是严谨的股市事件研究助手。请联网搜索最近24-48小时内对 A 股/港股股市有较大影响、"
            "比较确定能影响对应上市公司股价的最新重要事件，从中选出影响最大的 3 条（不足 3 条则按实际）。\n"
            "只返回如下 JSON 对象，不要输出 Markdown：\n"
            "{\n"
            "  \"events\": [\n"
            "    {\n"
            "      \"title\": \"事件标题\",\n"
            "      \"event_date\": \"YYYY-MM-DD（事件发生/发布日，可联网核实）\",\n"
            "      \"description\": \"事件详情概述（一两句，勿空）\",\n"
            "      \"affected_industries\": [\"受影响行业中文名\"],\n"
            "      \"affected_companies\": [{\"symbol\":\"股票代码\",\"name\":\"公司名\",\"direction\":\"利好/利空/关注\",\"note\":\"简要说明\"}],\n"
            "      \"market_direction\": \"正向/负向/中性/不确定（对股票市场整体的多空倾向）\",\n"
            "      \"impact_note\": \"整体影响结果概述（说明市场方向与强度）\"\n"
            "    }\n"
            "  ]\n"
            "}\n"
            "要求：每条事件必须对行业或上市公司有明确影响；只选择比较确定能影响股价的事件，"
            "剔除纯宏观噪音；价格/涨跌幅必须注明信息日期；不得编造数据、不得给出确定收益承诺；"
            "每次判断标注研究参考并说明不确定性。若当天确无重大事件，events 可返回空数组。"
        )
        try:
            response = httpx.post(
                f"{config['base_url']}/responses",
                headers={"Authorization": f"Bearer {config['api_key']}"},
                json={
                    "model": config["model"],
                    "instructions": "你是严谨的股市事件研究助手。必须先联网搜索，只返回有效 JSON。",
                    "input": prompt,
                    "temperature": 0.2,
                    "tools": [{"type": "web_search"}],
                    "tool_choice": {"type": "web_search"},
                    "text": {"format": {"type": "json_object"}},
                },
                timeout=120,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            raise ValueError(f"DeepSeek 联网搜索失败：{exc}") from exc

        if not any(
            item.get("type") == "web_search_call" and item.get("status") == "completed"
            for item in payload.get("output") or []
        ):
            raise ValueError("DeepSeek 响应未执行联网搜索")

        content = self._extract_output_text(payload)
        if not content:
            raise ValueError("DeepSeek 联网响应未返回分析结果")
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip())
        try:
            data = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError("DeepSeek 联网响应不是有效 JSON") from exc
        events = data.get("events") or []
        if not isinstance(events, list):
            raise ValueError("AI 响应事件字段不是数组")
        for ev in events:
            ev["ai_model"] = config["model"]
        return events
