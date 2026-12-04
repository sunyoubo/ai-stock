import json
import logging
import re
import threading
from datetime import date, datetime

import httpx

from app.models.ipo import IPOCompany
from app.analysis.ipo_dedup import find_existing_ipo
from app.services.company_ai_service import CompanyAIService
from app.services.system_config_service import SystemConfigService


logger = logging.getLogger(__name__)


STAGES = {"pre_disclosure", "accepted", "inquiry", "committee", "registered", "issued"}
STATUSES = {"active", "withdrawn", "completed"}


class IPOTrackingAIService:
    """联网核实公司上市状态和最新消息，并更新 IPO 跟踪记录。"""

    def __init__(self, db):
        self.db = db

    def add_manual(self, company_name):
        name = str(company_name or "").strip()
        if len(name) < 2 or len(name) > 200:
            raise ValueError("公司名称长度必须为2–200位")
        # 按归一化名称或股票代码检测是否已存在，避免同一公司重复入库
        existing = find_existing_ipo(db=self.db, company_name=name)
        row = existing or IPOCompany(company_name=name, stage="pre_disclosure", status="active")
        if row.id is None:
            self.db.add(row)
        row.manually_tracked = True
        self.db.commit(); self.db.refresh(row)
        row_id = row.id
        row_name = row.company_name

        # 后台异步联网核实上市状态与最新消息，前端不阻塞。
        from sqlalchemy.orm import sessionmaker
        bg_factory = sessionmaker(bind=self.db.get_bind())
        threading.Thread(
            target=self._run_add_manual_background,
            args=(row_id, row_name),
            kwargs={"session_factory": bg_factory},
            daemon=True,
        ).start()
        row.ai_pending = True
        return row

    def _run_add_manual_background(self, row_id, company_name, session_factory):
        """后台线程：为手工添加的 IPO 记录联网核实上市状态并补全新旧消息。"""
        db = session_factory()
        try:
            row = db.query(IPOCompany).filter(IPOCompany.id == row_id).first()
            if row is None:
                return
            try:
                data, model = self._research(row.company_name or company_name, row)
                self._apply(row, data, model)
                db.commit()
            except Exception:
                db.rollback()
                logger.exception("Background IPO add_manual research failed: row_id=%s", row_id)
        except Exception:
            db.rollback()
            logger.exception("Background IPO add_manual completion failed: row_id=%s", row_id)
        finally:
            db.close()

    def refresh(self, row):
        data, model = self._research(row.company_name, row)
        self._apply(row, data, model)
        self.db.commit()
        return row

    def _research(self, company_name, existing):
        config = SystemConfigService(self.db).get_ai_config(reveal_secret=True)
        if not config.get("api_key") or config.get("model") != "deepseek-v4-flash":
            raise ValueError("IPO上市跟踪需要已配置的 deepseek-v4-flash")
        context = "无" if not existing else f"当前记录：阶段={existing.stage}，交易所={existing.exchange}，板块={existing.listing_board}，更新时间={existing.latest_update_date}"
        prev_news = (existing.latest_news or "").strip() if existing else ""
        prev_ctx = f"\n此前最新消息（用于判断今日是否出现新进展，仅作为对比参考）：{prev_news}" if prev_news else "\n此前暂无已记录的最新消息（本次为首次建立最新消息）。"
        prompt = f"""
请联网核实公司“{company_name}”截至今天的上市情况、IPO审核进度和最新市场消息。{context}{prev_ctx}
优先使用证监会、交易所、港交所、招股说明书、公司官网或权威媒体，必须识别公司是否尚未申报、辅导、受理、问询、上会、注册、发行上市、撤回或终止。
只返回JSON：{{"company_name":"法定全称","stock_name":"股票简称或null","stock_code":"代码或null","industry":"行业或null","exchange":"上海证券交易所/深圳证券交易所/北京证券交易所/香港交易所或null","listing_board":"板块或null","stage":"pre_disclosure/accepted/inquiry/committee/registered/issued","status":"active/withdrawn/completed","sponsor":"保荐机构或null","accepted_date":"YYYY-MM-DD或null","meeting_date":"YYYY-MM-DD或null","expected_listing_date":"预估上市时间YYYY-MM-DD或null","prospectus_url":"URL或null","planned_raise":拟融资亿元数字或null,"latest_news":"包含明确日期的最新上市进展或市场消息及不确定性","latest_news_source_url":"最关键的http/https来源","has_progress":布尔-最新消息较此前是否存在实质新进展(如阶段推进、新增披露、达成里程碑等；无则false),"progress_reason":"has_progress为true时的简短进展说明，30字以内；无进展则为null"}}。
不得编造；没有启动IPO时 stage 使用 pre_disclosure、status 使用 active，并在最新消息中明确“尚未发现正式IPO申报”。
""".strip()
        try:
            response = httpx.post(
                f"{config['base_url']}/responses", headers={"Authorization": f"Bearer {config['api_key']}"},
                json={"model": config["model"], "instructions": "必须先联网核实公司上市状态，只返回有效JSON。",
                      "input": prompt, "temperature": 0.1, "tools": [{"type": "web_search"}],
                      "tool_choice": {"type": "web_search"}, "text": {"format": {"type": "json_object"}}}, timeout=120,
            )
            response.raise_for_status(); payload = response.json()
        except Exception as exc:
            raise ValueError(f"公司上市情况联网查询失败：{exc}") from exc
        if not any(item.get("type") == "web_search_call" and item.get("status") == "completed"
                   for item in payload.get("output") or []):
            raise ValueError("AI响应未完成联网搜索，本次未更新")
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", (CompanyAIService._extract_output_text(payload) or "").strip())
        try:
            data = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError("AI未返回有效的上市情况JSON") from exc
        if data.get("stage") not in STAGES or data.get("status") not in STATUSES:
            raise ValueError("AI返回的上市阶段或状态无效")
        news = str(data.get("latest_news") or "").strip()
        source = str(data.get("latest_news_source_url") or "").strip()
        if not news or not source.startswith(("http://", "https://")):
            raise ValueError("AI未返回可核验的最新上市消息，本次未更新")
        return data, config["model"]

    @staticmethod
    def _apply(row, data, model):
        for field in ("stock_name", "stock_code", "industry", "exchange", "listing_board", "sponsor", "prospectus_url"):
            value = str(data.get(field) or "").strip()
            if value:
                setattr(row, field, value)
        row.stage, row.status = data["stage"], data["status"]
        for field in ("accepted_date", "meeting_date", "expected_listing_date"):
            value = data.get(field)
            if value:
                try: setattr(row, field, datetime.strptime(str(value), "%Y-%m-%d").date())
                except ValueError: pass
        try:
            if data.get("planned_raise") is not None: row.planned_raise = float(data["planned_raise"])
        except (TypeError, ValueError): pass
        url = str(data.get("prospectus_url") or "").strip()
        if url and not url.startswith(("http://", "https://")): row.prospectus_url = None
        row.latest_news = str(data["latest_news"]).strip()
        row.latest_news_source_url = str(data["latest_news_source_url"]).strip()
        row.latest_news_updated_at = datetime.utcnow()
        row.latest_news_ai_model = model
        row.latest_update_date = date.today()
        # 方案2：AI 判断本次最新消息较此前是否有实质进展（阶段推进/新披露等），回写到页面。
        if data.get("has_progress") is not None:
            row.latest_progress = "progress" if data.get("has_progress") else "no_progress"
            reason = str(data.get("progress_reason") or "").strip()
            row.latest_progress_reason = reason[:300] or None
