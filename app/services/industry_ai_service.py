import json
import logging
import re
import threading
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import httpx

from app.models.industry import Industry, IndustryAIAnalysis
from app.services.ai_knowledge_service import AIKnowledgeService
from app.services.company_ai_service import CompanyAIService
from app.services.system_config_service import SystemConfigService
from app.core.timezone import format_shanghai


logger = logging.getLogger(__name__)



# 行业内存中的“正在分析”标记，防止同一行业重复发起并行联网分析。
_ANALYSIS_RUNNING = set()


class IndustryAIService:
    def __init__(self, db):
        self.db = db

    def run_async(self, industry_code):
        """在后台线程执行联网分析，前台立即返回，不阻塞。

        同一行业同时只允许一个分析任务；重复触发会返回 409 语义的错误。
        后台使用绑定同一引擎的独立会话，避免复用已返回请求的会话。
        """
        if industry_code in _ANALYSIS_RUNNING:
            raise ValueError("该行业正在后台分析中，请稍候再试")
        # 提前校验行业存在性与 AI 配置，避免后台线程静默失败。
        industry = self.db.query(Industry).filter(Industry.code == industry_code).first()
        if not industry:
            raise ValueError("行业不存在")
        config = SystemConfigService(self.db).get_ai_config(reveal_secret=True)
        if not config.get("api_key"):
            raise ValueError("管理员尚未配置 AI 助手密钥")
        if config.get("model") != "deepseek-v4-flash":
            raise ValueError("行业 AI 助手必须使用支持原生联网搜索的 deepseek-v4-flash")

        from sqlalchemy.orm import sessionmaker
        bg_factory = sessionmaker(bind=self.db.get_bind())
        _ANALYSIS_RUNNING.add(industry_code)

        def _worker():
            db = None
            try:
                db = bg_factory()
                IndustryAIService(db).analyze(industry_code)
            except Exception:
                logger.exception("行业 TOP5 后台联网分析失败 industry_code=%s", industry_code)
            finally:
                _ANALYSIS_RUNNING.discard(industry_code)
                if db is not None:
                    db.close()

        threading.Thread(target=_worker, daemon=True).start()
        return {"status": "pending", "industry_code": industry_code}

    def analyze(self, industry_code):
        industry = self.db.query(Industry).filter(Industry.code == industry_code).first()
        if not industry:
            raise ValueError("行业不存在")
        config = SystemConfigService(self.db).get_ai_config(reveal_secret=True)
        if not config.get("api_key"):
            raise ValueError("管理员尚未配置 AI 助手密钥")
        if config.get("model") != "deepseek-v4-flash":
            raise ValueError("行业 AI 助手必须使用支持原生联网搜索的 deepseek-v4-flash")
        knowledge = AIKnowledgeService(self.db).context_for("industry")
        prompt = f"""
请联网研究“{industry.name}”行业，从全球市场所有真实公司中筛选未来发展潜力最大的 5 家公司，按潜力从高到低排序。
候选范围不得局限于上市公司、中国公司或 A 股/港股，必须同时评估国内外上市与未上市公司，并根据真实竞争力统一排名。
只返回 JSON 对象，结构为 {{"companies": [...]}}。companies 必须恰好 5 项，每项字段：
rank（1-5）、company_name、stock_code（未上市公司可为 null）、exchange（未上市公司填写“未上市”，国外公司填写真实交易所）、selection_reason（入选理由）、profit_model（核心盈利模式）、
industry_position（行业地位）、core_moat（核心壁垒）、current_price（数字或 null）、current_market_cap（亿元人民币数字或 null）、
estimated_price_min_1y（未来1年股价估算下限，数字或 null）、estimated_price_max_1y（上限，数字或 null）、
price_date（YYYY-MM-DD 或 null）、risk_note（主要风险与区间估算的不确定性）、
beneficiary_top3（数组，恰好3家中国境内A股上市公司，每项包含 company_name、stock_code、reason、source_url；表示当前潜力公司及其所在行业发展良好时，国内受益最大的上市公司及具体传导理由）、sources（来源 URL 数组）。
必须先联网搜索并交叉核验。价格、市值必须注明对应日期；未来价格区间要基于估值、盈利假设和行业情景，不得承诺收益。
无法可靠核验的数字返回 null，禁止编造。未上市公司不得虚构股票代码、股价或公开市值。每家公司至少提供一个可核验来源 URL。
内部历史经验仅用于改进分析方法，不得替代本次联网事实：{knowledge}
""".strip()
        try:
            response = httpx.post(
                f"{config['base_url']}/responses",
                headers={"Authorization": f"Bearer {config['api_key']}"},
                json={
                    "model": config["model"],
                    "instructions": "你是严谨的行业研究助手。必须先联网搜索，只返回有效 JSON。",
                    "input": prompt,
                    "temperature": 0.1,
                    "tools": [{"type": "web_search"}],
                    "tool_choice": {"type": "web_search"},
                    "text": {"format": {"type": "json_object"}},
                },
                timeout=180,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            raise ValueError(f"DeepSeek 联网搜索失败，本次未更新：{exc}") from exc
        if not any(item.get("type") == "web_search_call" and item.get("status") == "completed"
                   for item in payload.get("output") or []):
            raise ValueError("DeepSeek 响应未执行联网搜索，本次未更新")
        content = CompanyAIService._extract_output_text(payload)
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", (content or "").strip())
        try:
            companies = json.loads(content).get("companies", [])
        except (json.JSONDecodeError, AttributeError) as exc:
            raise ValueError("DeepSeek 联网响应不是有效 JSON，本次未更新") from exc
        if len(companies) != 5:
            raise ValueError("DeepSeek 未返回完整的 5 家公司，本次未更新")
        if any(len(item.get("beneficiary_top3") or []) != 3 for item in companies if isinstance(item, dict)):
            raise ValueError("DeepSeek 未为每家公司返回完整的国内受益 TOP3，本次未更新")

        today = date.today()
        normalized = [self._normalize_company(item, rank) for rank, item in enumerate(companies, 1)]
        if len({item["company_identity"] for item in normalized}) != 5:
            raise ValueError("DeepSeek 返回了重复公司，本次未更新")
        try:
            self.db.query(IndustryAIAnalysis).filter(
                IndustryAIAnalysis.industry_code == industry.code,
                IndustryAIAnalysis.analysis_date == today,
            ).delete(synchronize_session=False)
            for item in normalized:
                self.db.add(IndustryAIAnalysis(
                    industry_code=industry.code, industry_name=industry.name,
                    analysis_date=today, ai_model=config["model"], **item,
                ))
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return self.get_latest(industry.code)

    def get_latest(self, industry_code):
        industry = self.db.query(Industry).filter(Industry.code == industry_code).first()
        if not industry:
            raise ValueError("行业不存在")
        latest = self.db.query(IndustryAIAnalysis.analysis_date).filter(
            IndustryAIAnalysis.industry_code == industry_code
        ).order_by(IndustryAIAnalysis.analysis_date.desc()).first()
        rows = [] if not latest else self.db.query(IndustryAIAnalysis).filter(
            IndustryAIAnalysis.industry_code == industry_code,
            IndustryAIAnalysis.analysis_date == latest[0],
        ).order_by(IndustryAIAnalysis.rank_in_industry).all()
        return {
            "industry": {"code": industry.code, "name": industry.name},
            "analysis_date": str(latest[0]) if latest else None,
            "items": [self._format(row) for row in rows],
            "disclaimer": "AI 分析仅供研究参考，不构成投资建议；未来股价区间存在重大不确定性。",
        }

    def update_latest(self, industry_code, items):
        """管理员手工调整最新一批公司资料和顺序，整批替换以保持排名连续。"""
        industry = self._industry(industry_code)
        latest = self._latest_date(industry_code)
        if not latest:
            raise ValueError("暂无可调整的 TOP5 结果")
        if not isinstance(items, list) or len(items) != 5:
            raise ValueError("TOP5 必须恰好包含 5 家公司")
        normalized = [self._normalize_company(item, rank) for rank, item in enumerate(items, 1)]
        if len({item["company_identity"] for item in normalized}) != 5:
            raise ValueError("TOP5 中不能包含重复公司")
        model = self.db.query(IndustryAIAnalysis.ai_model).filter(
            IndustryAIAnalysis.industry_code == industry_code,
            IndustryAIAnalysis.analysis_date == latest,
        ).first()
        try:
            self.db.query(IndustryAIAnalysis).filter(
                IndustryAIAnalysis.industry_code == industry_code,
                IndustryAIAnalysis.analysis_date == latest,
            ).delete(synchronize_session=False)
            for item in normalized:
                self.db.add(IndustryAIAnalysis(
                    industry_code=industry.code, industry_name=industry.name,
                    analysis_date=latest, ai_model=(model[0] if model else "manual"), **item,
                ))
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return self.get_latest(industry_code)

    def reanalyze_async(self, industry_code, analysis_id):
        """保持榜单位置不变，联网重新分析指定公司，后台异步执行，前端不阻塞。

        校验通过后立即返回 pending；联网分析在后台线程执行并落库。
        """
        # 提前校验行业与记录存在性，避免后台线程静默失败。
        industry = self._industry(industry_code)
        row = self.db.query(IndustryAIAnalysis).filter(
            IndustryAIAnalysis.id == analysis_id,
            IndustryAIAnalysis.industry_code == industry_code,
            IndustryAIAnalysis.analysis_date == self._latest_date(industry_code),
        ).first()
        if not row:
            raise ValueError("TOP5 公司记录不存在")
        config = SystemConfigService(self.db).get_ai_config(reveal_secret=True)
        if not config.get("api_key") or config.get("model") != "deepseek-v4-flash":
            raise ValueError("管理员尚未正确配置 deepseek-v4-flash AI 助手")

        from sqlalchemy.orm import sessionmaker
        bg_factory = sessionmaker(bind=self.db.get_bind())

        def _worker():
            db = None
            try:
                db = bg_factory()
                IndustryAIService(db).analyze_company(industry_code, analysis_id)
            except Exception:
                logger.exception(
                    "行业 TOP5 单公司后台重新分析失败 industry_code=%s analysis_id=%s",
                    industry_code, analysis_id,
                )
            finally:
                if db is not None:
                    db.close()

        threading.Thread(target=_worker, daemon=True).start()
        return {"status": "pending", "industry_code": industry_code, "analysis_id": analysis_id}

    def analyze_company(self, industry_code, analysis_id):
        """保持榜单位置不变，仅联网重新分析指定公司。"""
        industry = self._industry(industry_code)
        row = self.db.query(IndustryAIAnalysis).filter(
            IndustryAIAnalysis.id == analysis_id,
            IndustryAIAnalysis.industry_code == industry_code,
            IndustryAIAnalysis.analysis_date == self._latest_date(industry_code),
        ).first()
        if not row:
            raise ValueError("TOP5 公司记录不存在")
        config = SystemConfigService(self.db).get_ai_config(reveal_secret=True)
        if not config.get("api_key") or config.get("model") != "deepseek-v4-flash":
            raise ValueError("管理员尚未正确配置 deepseek-v4-flash AI 助手")
        prompt = f"""
请联网重新研究“{industry.name}”行业 TOP5 中的“{row.company_name}（{row.stock_code or '未上市'}）”。候选公司可以是国内外上市或未上市公司。
只返回 JSON 对象，字段：company_name、stock_code（未上市可为null）、exchange（未上市填“未上市”）、selection_reason、profit_model、industry_position、core_moat、
current_price（数字或null）、current_market_cap（亿元人民币数字或null）、estimated_price_min_1y、estimated_price_max_1y、
price_date（YYYY-MM-DD或null）、risk_note、beneficiary_top3（恰好3家中国境内A股上市公司，每项含company_name、stock_code、reason、source_url）、sources（来源URL数组）。必须联网交叉核验，未知数字返回null，禁止承诺收益。
""".strip()
        payload = self._online_json(config, prompt)
        item = payload.get("company", payload)
        if len(item.get("beneficiary_top3") or []) != 3:
            raise ValueError("重新分析未返回完整的国内受益 TOP3，本次未更新")
        normalized = self._normalize_company(item, row.rank_in_industry)
        duplicate = self.db.query(IndustryAIAnalysis).filter(
            IndustryAIAnalysis.industry_code == industry_code,
            IndustryAIAnalysis.analysis_date == row.analysis_date,
            IndustryAIAnalysis.company_identity == normalized["company_identity"],
            IndustryAIAnalysis.id != row.id,
        ).first()
        if duplicate:
            raise ValueError("重新分析结果与榜单中其他公司重复")
        for field, value in normalized.items():
            setattr(row, field, value)
        row.ai_model = config["model"]
        self.db.commit()
        return self.get_latest(industry_code)

    def _online_json(self, config, prompt):
        try:
            response = httpx.post(
                f"{config['base_url']}/responses",
                headers={"Authorization": f"Bearer {config['api_key']}"},
                json={"model": config["model"], "instructions": "必须先联网搜索，只返回有效 JSON。",
                      "input": prompt, "temperature": 0.1, "tools": [{"type": "web_search"}],
                      "tool_choice": {"type": "web_search"}, "text": {"format": {"type": "json_object"}}},
                timeout=180,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            raise ValueError(f"DeepSeek 联网搜索失败，本次未更新：{exc}") from exc
        if not any(item.get("type") == "web_search_call" and item.get("status") == "completed"
                   for item in payload.get("output") or []):
            raise ValueError("DeepSeek 响应未执行联网搜索，本次未更新")
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", (CompanyAIService._extract_output_text(payload) or "").strip())
        try:
            return json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError("DeepSeek 联网响应不是有效 JSON，本次未更新") from exc

    def _industry(self, industry_code):
        row = self.db.query(Industry).filter(Industry.code == industry_code).first()
        if not row:
            raise ValueError("行业不存在")
        return row

    def _latest_date(self, industry_code):
        latest = self.db.query(IndustryAIAnalysis.analysis_date).filter(
            IndustryAIAnalysis.industry_code == industry_code
        ).order_by(IndustryAIAnalysis.analysis_date.desc()).first()
        return latest[0] if latest else None

    @staticmethod
    def _normalize_company(item, rank):
        if not isinstance(item, dict):
            raise ValueError("AI 公司数据格式无效")
        required = ("company_name", "selection_reason")
        if any(not str(item.get(field) or "").strip() for field in required):
            raise ValueError("AI 公司数据缺少公司名称或入选理由")
        sources = [str(url).strip() for url in item.get("sources", [])
                   if str(url).strip().startswith(("https://", "http://"))]
        if not sources:
            raise ValueError("AI 公司数据缺少可核验来源")
        company_name = str(item["company_name"]).strip()[:200]
        stock_code = str(item.get("stock_code") or "").strip()[:20] or None
        exchange = str(item.get("exchange") or "未上市").strip()[:50] or "未上市"
        identity = f"stock:{exchange}:{stock_code}" if stock_code else f"company:{company_name.casefold()}"
        beneficiaries = IndustryAIService._normalize_beneficiaries(item.get("beneficiary_top3"))
        return {
            "rank_in_industry": rank,
            "company_name": company_name,
            "company_identity": identity[:255],
            "stock_code": stock_code,
            "exchange": exchange,
            "selection_reason": str(item["selection_reason"]).strip(),
            "profit_model": str(item.get("profit_model") or "").strip() or None,
            "industry_position": str(item.get("industry_position") or "").strip() or None,
            "core_moat": str(item.get("core_moat") or "").strip() or None,
            "current_price": IndustryAIService._decimal(item.get("current_price")),
            "current_market_cap": IndustryAIService._decimal(item.get("current_market_cap")),
            "estimated_price_min_1y": IndustryAIService._decimal(item.get("estimated_price_min_1y")),
            "estimated_price_max_1y": IndustryAIService._decimal(item.get("estimated_price_max_1y")),
            "price_date": IndustryAIService._date(item.get("price_date")),
            "risk_note": str(item.get("risk_note") or "").strip() or None,
            "beneficiary_top3_json": json.dumps(beneficiaries, ensure_ascii=False),
            "sources_json": json.dumps(sources, ensure_ascii=False),
        }

    @staticmethod
    def _normalize_beneficiaries(value):
        if value in (None, ""):
            return []
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                raise ValueError("国内受益 TOP3 格式无效")
        if not isinstance(value, list):
            raise ValueError("国内受益 TOP3 格式无效")
        result, seen = [], set()
        for item in value[:3]:
            if not isinstance(item, dict):
                continue
            name = str(item.get("company_name") or "").strip()[:200]
            code = str(item.get("stock_code") or "").strip()[:20]
            reason = str(item.get("reason") or "").strip()
            source_url = str(item.get("source_url") or "").strip()
            if not name or not re.fullmatch(r"\d{6}", code) or not reason or code in seen:
                continue
            if source_url and not source_url.startswith(("http://", "https://")):
                source_url = ""
            seen.add(code)
            result.append({"company_name": name, "stock_code": code, "reason": reason,
                           "source_url": source_url or None})
        if value and len(result) != 3:
            raise ValueError("国内受益 TOP3 必须包含3家不重复的A股上市公司及具体理由")
        return result

    @staticmethod
    def _decimal(value):
        if value in (None, ""):
            return None
        try:
            return Decimal(str(value).replace(",", ""))
        except (InvalidOperation, ValueError):
            return None

    @staticmethod
    def _date(value):
        try:
            return datetime.strptime(str(value), "%Y-%m-%d").date() if value else None
        except ValueError:
            return None

    @staticmethod
    def _format(row):
        def number(value):
            return float(value) if value is not None else None
        return {
            "id": row.id, "rank": row.rank_in_industry, "company_name": row.company_name,
            "stock_code": row.stock_code, "exchange": row.exchange,
            "selection_reason": row.selection_reason, "profit_model": row.profit_model,
            "industry_position": row.industry_position, "core_moat": row.core_moat,
            "current_price": number(row.current_price), "current_market_cap": number(row.current_market_cap),
            "estimated_price_min_1y": number(row.estimated_price_min_1y),
            "estimated_price_max_1y": number(row.estimated_price_max_1y),
            "price_date": str(row.price_date) if row.price_date else None,
            "risk_note": row.risk_note,
            "beneficiary_top3": json.loads(row.beneficiary_top3_json or "[]"),
            "sources": json.loads(row.sources_json or "[]"),
            "ai_model": row.ai_model, "updated_at": format_shanghai(row.updated_at),
        }
