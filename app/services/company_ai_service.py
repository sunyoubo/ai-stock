import json
import re

import httpx

from app.services.system_config_service import SystemConfigService
from app.services.ai_knowledge_service import AIKnowledgeService


class CompanyAIService:
    def __init__(self, db):
        self.db = db

    def analyze(self, company_name, fields=None, instruction=None, prev_info=None):
        """使用 DeepSeek 原生联网搜索并按指定字段生成结构化公司分析。"""
        config = SystemConfigService(self.db).get_ai_config(reveal_secret=True)
        if not config.get("api_key"):
            raise ValueError("管理员尚未配置 AI 助手密钥")
        if config.get("model") != "deepseek-v4-flash":
            raise ValueError("公司 AI 助手必须使用支持原生联网搜索的 deepseek-v4-flash")
        requested = "全部字段" if not fields else "、".join(fields)
        extra = (instruction or "").strip()
        knowledge = AIKnowledgeService(self.db).context_for("company")
        prev = (prev_info or "").strip()
        prev_context = f"\n此前最新信息（用于判断今日是否出现新进展，仅作为对比参考）：{prev}" if prev else "\n此前暂无已记录的最新信息（本次为首次建立最新信息）。"
        prompt = f"""
请研究公司“{company_name}”，返回一个 JSON 对象，不要输出 Markdown。
本次只需重点更新：{requested}。即使只更新部分字段，也必须返回 listings 中的 stock_code、stock_name、exchange、listing_status 作为记录身份；未请求字段可以省略。
字段：company_name（法定全称）、core_business、industry_position、risk_info（未上市公司重点说明 IPO 失败、中止、审核、合规、经营和融资风险）、
latest_info（最新上市进度、公司公告或市场消息，需包含信息日期）、
ipo_stage（未上市公司的当前 IPO 阶段，如尚未启动、辅导备案、递交申请、已受理、问询、上会、注册、发行、中止或终止；上市公司可省略）、
expected_listing_date（预估上市时间，YYYY-MM-DD，未知或尚未明确时返回 null）、
has_progress（布尔值：本次刷新获得的最新信息较“此前最新信息”是否构成今日实质新进展，如 IPO 阶段推进、新增披露、达成里程碑等；无实质变化返回 false）、
progress_reason（has_progress 为 true 时的简短进展说明，30字以内；无进展则为 null）、
beneficiary_companies（受益上市公司数组，每项包含 company_name、stock_code、reason；没有可靠受益关系时返回空数组）、
ai_estimated_valuation（亿元人民币数字或 null）、recent_positive、recent_negative、
listings（数组，每项含 stock_code、stock_name、exchange、listing_status、dynamic_pe、dynamic_pb、
current_market_cap（亿元人民币）、current_price、ai_estimated_price（未来1个月的AI目标股价）、
ai_target_reason（目标股价的推导理由，说明关键依据、计算或估值方法、时间范围、主要假设与风险；无法给出目标价时说明原因）；未知数字必须为 null）。
同一公司在多个交易所上市时 listings 必须分别列出；未上市公司也返回一项，exchange 为“未上市”、listing_status 为 unlisted，并在 latest_info 中重点说明最新上市进度或最新市场消息。
近期信息应明确时间范围；不得编造未知数据，不得给出确定收益承诺。估值和未来1月目标股价必须表达为研究估算，并说明其存在不确定性。
用户补充要求：{extra or '无'}{prev_context}
本次必须先使用联网搜索。只能基于联网结果和明确可核验事实回答；涉及最新状态、价格、估值、利好利空时必须注明信息日期和来源 URL。
内部历史经验（仅作为分析参考，不得替代本次联网事实）：{knowledge}
""".strip()
        try:
            response = httpx.post(
                f"{config['base_url']}/responses",
                headers={"Authorization": f"Bearer {config['api_key']}"},
                json={
                    "model": config["model"],
                    "instructions": "你是严谨的公司研究助手。必须先联网搜索，只返回有效 JSON。",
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
        if not data.get("company_name"):
            data["company_name"] = company_name
        data["ai_model"] = config["model"]
        return data

    @staticmethod
    def _extract_output_text(payload):
        """兼容 Responses API 的消息内容结构，提取最终文本。"""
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
