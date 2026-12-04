import json
import logging
import re
import threading
from datetime import date

import httpx

from app.models.ipo import IPOBeneficiary, IPOCompany
from app.services.company_ai_service import CompanyAIService
from app.services.system_config_service import SystemConfigService


logger = logging.getLogger(__name__)


BENEFIT_TYPES = {"direct_holding", "upstream", "downstream", "peer", "sponsor"}


class IPOBeneficiaryAIService:
    """联网分析并持久化 IPO TOP3 受益上市公司。"""

    def __init__(self, db):
        self.db = db

    def analyze_async(self, ipo_id):
        """联网分析并持久化 IPO TOP3 受益上市公司，后台异步执行，前端不阻塞。

        校验通过后立即返回 pending；联网分析在后台线程执行并落库。
        """
        ipo = self.db.query(IPOCompany).filter_by(id=ipo_id).first()
        if not ipo:
            raise ValueError("IPO记录不存在")
        config = SystemConfigService(self.db).get_ai_config(reveal_secret=True)
        if not config.get("api_key") or config.get("model") != "deepseek-v4-flash":
            raise ValueError("IPO AI分析需要已配置的 deepseek-v4-flash")

        from sqlalchemy.orm import sessionmaker
        bg_factory = sessionmaker(bind=self.db.get_bind())

        def _worker():
            db = None
            try:
                db = bg_factory()
                IPOBeneficiaryAIService(db).analyze(ipo_id)
            except Exception:
                logger.exception("IPO 受益公司后台分析失败 ipo_id=%s", ipo_id)
            finally:
                if db is not None:
                    db.close()

        threading.Thread(target=_worker, daemon=True).start()
        return {"status": "pending", "ipo_id": ipo_id}

    def analyze(self, ipo_id):
        ipo = self.db.query(IPOCompany).filter_by(id=ipo_id).first()
        if not ipo:
            raise ValueError("IPO记录不存在")
        config = SystemConfigService(self.db).get_ai_config(reveal_secret=True)
        if not config.get("api_key") or config.get("model") != "deepseek-v4-flash":
            raise ValueError("IPO AI分析需要已配置的 deepseek-v4-flash")
        prompt = f"""
请联网研究拟上市公司“{ipo.company_name}”的股权关系、产业链、保荐机构和可比上市公司，筛选真实受益程度最高的3家已上市公司。
IPO信息：交易所={ipo.exchange or '未知'}；板块={ipo.listing_board or '未知'}；行业={ipo.industry or '未知'}；阶段={ipo.stage}；保荐机构={ipo.sponsor or '未知'}；招股书={ipo.prospectus_url or '无'}。
必须优先核对招股说明书、上市公司公告、交易所披露等权威来源。直接或间接持股比例只有存在可核验披露时才能填写，无法核实时必须为 null，禁止估算或编造。
只返回 JSON：{{"beneficiaries":[{{"stock_code":"股票代码","stock_name":"股票简称","benefit_type":"direct_holding/upstream/downstream/peer/sponsor之一","benefit_score":0到100,"benefit_reason":"具体受益事实、传导机制、重要限制和信息日期","holding_ratio":持股百分比数字或null,"source_url":"最关键的http/https来源"}}]}}。
必须返回恰好3家不同的真实上市公司，按受益程度从高到低排列。不能承诺收益；证据不足时在原因中明确不确定性。
""".strip()
        try:
            response = httpx.post(
                f"{config['base_url']}/responses",
                headers={"Authorization": f"Bearer {config['api_key']}"},
                json={
                    "model": config["model"],
                    "instructions": "你是严谨的IPO产业链研究助手。必须先联网搜索，只返回有效JSON。",
                    "input": prompt, "temperature": 0.1,
                    "tools": [{"type": "web_search"}], "tool_choice": {"type": "web_search"},
                    "text": {"format": {"type": "json_object"}},
                }, timeout=120,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            raise ValueError(f"IPO受益公司联网分析失败：{exc}") from exc
        if not any(item.get("type") == "web_search_call" and item.get("status") == "completed"
                   for item in payload.get("output") or []):
            raise ValueError("AI响应未完成联网搜索，本次未更新")
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", (CompanyAIService._extract_output_text(payload) or "").strip())
        try:
            raw_items = json.loads(content).get("beneficiaries") or []
        except (json.JSONDecodeError, AttributeError) as exc:
            raise ValueError("AI未返回有效的TOP3 JSON") from exc
        items, seen = [], set()
        for rank, item in enumerate(raw_items, 1):
            code = str(item.get("stock_code") or "").strip()
            name = str(item.get("stock_name") or "").strip()
            benefit_type = str(item.get("benefit_type") or "").strip()
            source_url = str(item.get("source_url") or "").strip()
            if not code or not name or code in seen or benefit_type not in BENEFIT_TYPES:
                continue
            if not source_url.startswith(("http://", "https://")):
                raise ValueError(f"{name} 缺少可核验来源，本次未更新")
            try:
                score = min(100, max(0, float(item.get("benefit_score"))))
                holding_ratio = None if item.get("holding_ratio") is None else float(item["holding_ratio"])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{name} 的评分或持股比例格式无效") from exc
            seen.add(code)
            items.append({**item, "stock_code": code, "stock_name": name, "benefit_type": benefit_type,
                          "benefit_score": score, "holding_ratio": holding_ratio,
                          "source_url": source_url, "benefit_rank": len(items) + 1})
            if len(items) == 3: break
        if len(items) != 3:
            raise ValueError("AI未返回3家证据完整且不重复的上市公司，本次保留原结果")
        try:
            self.db.query(IPOBeneficiary).filter_by(ipo_id=ipo_id).delete(synchronize_session=False)
            for item in items:
                self.db.add(IPOBeneficiary(
                    ipo_id=ipo_id, stock_code=item["stock_code"], stock_name=item["stock_name"],
                    benefit_type=item["benefit_type"], benefit_score=item["benefit_score"],
                    benefit_rank=item["benefit_rank"], benefit_reason=str(item.get("benefit_reason") or ""),
                    holding_ratio=item["holding_ratio"], source_url=item["source_url"],
                    ai_model=config["model"], analyzed_at=date.today(),
                ))
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        from app.services.ipo_service import IPOService
        return IPOService(self.db).get_beneficiaries(ipo_id)
