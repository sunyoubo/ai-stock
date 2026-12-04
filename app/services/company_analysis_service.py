from datetime import datetime
import json
import logging
import threading
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, or_
from sqlalchemy.orm import Session, joinedload

from app.models.company_analysis import AnalyzedCompany, CompanyListing, CompanyWatch
from app.models.high_risk import HighRiskCompany
from app.models.fund import EquityFund, FundAdjustment, FundHolding
from app.models.stock import Stock
from app.core.timezone import format_shanghai
from app.services.company_ai_service import CompanyAIService


logger = logging.getLogger(__name__)


COMPANY_FIELDS = {
    "core_business", "industry_position", "risk_info", "latest_info", "ipo_stage", "beneficiary_companies", "ai_estimated_valuation",
    "recent_positive", "recent_negative", "listing_info", "dynamic_pe", "dynamic_pb",
    "current_market_cap", "current_price", "ai_estimated_price", "ai_target_reason", "expected_listing_date",
}
DYNAMIC_FIELDS = {
    "risk_info", "latest_info", "ipo_stage", "beneficiary_companies", "ai_estimated_valuation", "recent_positive", "recent_negative",
    "dynamic_pe", "dynamic_pb", "current_market_cap", "current_price", "ai_estimated_price", "ai_target_reason", "expected_listing_date",
}
LISTED_PAGE_FIELDS = {
    "listing_info", "latest_info", "current_price", "ai_estimated_price", "ai_target_reason", "recent_positive",
    "recent_negative", "core_business", "industry_position", "risk_info", "dynamic_pe",
    "dynamic_pb", "current_market_cap", "ai_estimated_valuation",
}
UNLISTED_PAGE_FIELDS = {
    "listing_info", "latest_info", "ipo_stage", "beneficiary_companies", "core_business",
    "industry_position", "risk_info", "ai_estimated_valuation", "expected_listing_date",
}

EXCHANGE_ALIASES = {
    "上海证券交易所": "上交所", "上海交易所": "上交所", "SSE": "上交所", "上交所": "上交所",
    "深圳证券交易所": "深交所", "深圳交易所": "深交所", "SZSE": "深交所", "深交所": "深交所",
    "香港证券交易所": "港交所", "香港联合交易所": "港交所", "联交所": "港交所",
    "香港交易所": "港交所", "港交所": "港交所", "HKEX": "港交所", "SEHK": "港交所",
    "北京证券交易所": "北交所", "BSE": "北交所", "北交所": "北交所",
}


def _normalize_exchange(value):
    """把同一交易所的常见全称、简称、板块名和英文缩写统一为展示标准名。

    支持“深交所创业板/中小板”“上交所科创板”等带板块的写法——它们都属于对应
    交易所，回归为标准交易所名，避免同一股票因交易所别名被误判为多地上市。
    """
    name = str(value or "未上市").strip()
    direct = EXCHANGE_ALIASES.get(name)
    if direct:
        return direct
    upper = name.upper()
    compact = upper.replace(" ", "").replace("（", "(").replace("）", ")")
    # 按交易所“家族关键词”先匹配，兼容“香港交易所（人民币柜台/港币柜台）”等扩展名
    if "上海" in name or "上交所" in name or "科创板" in name or compact in {"SSE"} or "(SSE)" in compact:
        return "上交所"
    if "深圳" in name or "深交所" in name or "创业板" in name or "中小板" in name or compact in {"SZSE"} or "(SZSE)" in compact:
        return "深交所"
    if "香港" in name or "港交所" in name or "联交所" in name or compact in {"HKEX", "SEHK"} or "(HKEX)" in compact:
        return "港交所"
    if "北京" in name or "北交所" in name or compact in {"BSE"}:
        return "北交所"
    if name in {"未上市", "非上市", "尚未上市"}:
        return "未上市"
    return name


def _listing_key(exchange, code):
    """同一证券的重复挂牌按 (交易所, 归一化代码) 聚合，避免误判为多地上市。

    港股代码存在带前导 0（02050）与不带前导 0（2050）两种写法，或带/不带
    .HK 后缀（02228 与 02228.HK）两种写法，都属于同一只股票，归一化后归为一组。
    """
    code_norm = str(code or "").strip()
    if exchange == "港交所" and code_norm:
        # 去掉 .HK/.HKEX 等交易所后缀，再统一去前导 0
        for suffix in (".HK", ".HKEX", ".SEHK", ".SS", ".SZ"):
            if code_norm.upper().endswith(suffix):
                code_norm = code_norm[: -len(suffix)]
                break
        code_norm = code_norm.lstrip("0")
    return exchange, code_norm


def _derive_risk_level(risk_info):
    """根据风险描述中的确定性信号分级，不把缺失信息误判为低风险。"""
    text_value = str(risk_info or "").strip()
    if not text_value:
        return None
    high_signals = (
        "财务造假", "重大违法", "立案调查", "退市风险", "*ST", "资不抵债",
        "债务违约", "破产重整", "资金占用", "欺诈发行",
    )
    medium_signals = (
        "监管措施", "行政处罚", "诉讼", "仲裁", "持续亏损", "业绩下滑",
        "股权质押", "现金流", "减持", "审计意见", "经营风险", "不确定性",
    )
    if any(signal in text_value for signal in high_signals):
        return "high"
    if any(signal in text_value for signal in medium_signals):
        return "medium"
    return "low"


def _max_risk_level(*levels):
    """按 high > medium > low 合并多个风险来源。"""
    weights = {None: 0, "low": 1, "medium": 2, "high": 3}
    return max(levels, key=lambda level: weights.get(level, 0), default=None)


def _decimal(value):
    """将 AI 数字安全转换为 Decimal；缺失和异常值返回 None。"""
    if value in (None, "", "-"):
        return None
    try:
        return Decimal(str(value).replace(",", ""))
    except (InvalidOperation, ValueError):
        return None


class CompanyAnalysisService:
    def __init__(self, db: Session):
        self.db = db

    def get_list(self, user_id, page=1, page_size=20, market_type=None):
        """按上市状态查询关注公司；公司主数据共享，个人备注来自用户关注关系。"""
        query = (
            self.db.query(CompanyWatch)
            .options(joinedload(CompanyWatch.company).joinedload(AnalyzedCompany.listings))
            .filter(CompanyWatch.user_id == user_id)
        )
        if market_type == "listed":
            query = query.filter(CompanyWatch.company.has(
                AnalyzedCompany.listings.any(
                    CompanyListing.exchange != "未上市"
                )
            ))
        elif market_type == "unlisted":
            query = query.filter(CompanyWatch.company.has(
                AnalyzedCompany.listings.any(CompanyListing.listing_status == "unlisted")
                & ~AnalyzedCompany.listings.any(
                    CompanyListing.exchange != "未上市"
                )
            ))
        elif market_type:
            raise ValueError("无效的公司上市状态")
        total = query.count()
        watches = query.order_by(CompanyWatch.updated_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
        return {
            "total": total, "page": page, "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size,
            "items": [self._format(watch) for watch in watches],
        }

    def ai_upsert(
        self, user_id, company_name, personal_note=None, watch_limit=None,
        requested_market_type=None,
    ):
        """先立即保存公司和关注关系并返回，再用后台线程异步补充 AI 共享公共资料。

        调用方（前台页面）无需等待 AI 联网分析，公司会先出现在关注列表里，
        随后 AI 在后台补齐核心业务、行业地位、风险、估值等共享字段。
        """
        name = (company_name or "").strip()
        if not name:
            raise ValueError("请输入公司名称")
        market_type = requested_market_type or "listed"
        if market_type not in {"listed", "unlisted"}:
            raise ValueError("无效的公司上市状态")

        # 公司全称和已知股票简称都属于共享身份。命中后只新增当前用户的关注
        # 及私有备注，禁止因为另一个用户关注而重复调用 AI 或覆盖共享资料。
        company = self._find_existing_company(name)
        if company:
            return self._attach_watch(
                user_id, company, personal_note, watch_limit, reused_existing=True,
            )

        # 先提交占位公司与用户关注。即使后台 AI 超时、联网搜索失败或返回异常，
        # 用户刚添加的公司和个人备注也不会丢失。
        company = AnalyzedCompany(company_name=name)
        self.db.add(company)
        self.db.flush()
        placeholder_exchange = "待核实" if market_type == "listed" else "未上市"
        self.db.add(CompanyListing(
            company_id=company.id,
            exchange=placeholder_exchange,
            listing_status="pending" if market_type == "listed" else "unlisted",
        ))
        initial_result = self._attach_watch(
            user_id, company, personal_note, watch_limit,
            reused_existing=False, market_type=market_type,
        )

        # 后台线程异步执行 AI 补齐。占位公司已通过 _attach_watch 提交落库，
        # 后台用绑定同一引擎的独立会话读取并更新，避免与请求会话竞争。
        company_id = company.id
        from sqlalchemy.orm import sessionmaker
        bg_factory = sessionmaker(bind=self.db.get_bind())
        threading.Thread(
            target=self._run_ai_completion,
            args=(company_id,),
            kwargs={
                "session_factory": bg_factory,
                "user_id": user_id,
                "personal_note": personal_note,
            },
            daemon=True,
        ).start()

        initial_result["ai_analysis_succeeded"] = True
        initial_result["ai_pending"] = True
        return initial_result

    def _run_ai_completion(self, company_id, session_factory, user_id=None, personal_note=None):
        """后台线程：用独立数据库会话为占位公司运行 AI 补齐与身份合并。

        session_factory 必须绑定与请求会话相同的引擎（生产为 MySQL、测试为隔离
        SQLite），以保证后台写入落在正确的库。与 ai_upsert 同进程执行，使用全新
        会话避免复用已返回请求的会话。AI 失败只记录日志，不丢失已落库的公司。
        """
        db = session_factory()
        try:
            company = db.query(AnalyzedCompany).filter(
                AnalyzedCompany.id == company_id
            ).first()
            if company is None:
                return
            try:
                data = CompanyAIService(db).analyze(
                    company.company_name, prev_info=company.latest_info
                )
            except Exception:
                db.rollback()
                logger.exception(
                    "Background AI company analysis failed: company_id=%s", company_id
                )
                return

            # AI 返回法定名称后，识别可能已存在的共享主体（名称或交易所+代码）。
            canonical_name = data.get("company_name", company.company_name).strip()
            resolved_company = db.query(AnalyzedCompany).filter(
                AnalyzedCompany.id != company.id,
                AnalyzedCompany.company_name == canonical_name,
            ).first()
            if not resolved_company:
                for item in data.get("listings") or []:
                    code = str(item.get("stock_code") or "").strip()
                    exchange = str(item.get("exchange") or "").strip()
                    if code and exchange:
                        existing_listing = db.query(CompanyListing).filter_by(
                            exchange=exchange, stock_code=code
                        ).first()
                        if existing_listing and existing_listing.company_id != company.id:
                            resolved_company = existing_listing.company
                            break

            if resolved_company:
                self._merge_into_resolved(
                    db, user_id, company, resolved_company, personal_note
                )
                return

            if canonical_name and canonical_name != company.company_name:
                company.company_name = canonical_name
            # 上市公司的“待核实”记录只用于模型失败时保证页面可见；拿到真实
            # 上市信息后立即移除，避免展示成额外交易所。
            if data.get("listings"):
                pending_listings = db.query(CompanyListing).filter_by(
                    company_id=company.id, exchange="待核实"
                ).all()
                for pending_listing in pending_listings:
                    db.delete(pending_listing)
                db.flush()
            # 用与当前会话一致的 service 实例执行字段应用，确保使用后台会话。
            CompanyAnalysisService(db)._apply_ai(company, data)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception(
                "Background AI company completion failed: company_id=%s", company_id
            )
        finally:
            db.close()

    def _merge_into_resolved(self, db, user_id, company, resolved_company, personal_note):
        """将占位公司合并到已存在的共享主体，并保留当前用户的关注。"""
        placeholder_watch = db.query(CompanyWatch).filter_by(
            user_id=user_id, company_id=company.id
        ).first()
        target_watch = db.query(CompanyWatch).filter_by(
            user_id=user_id, company_id=resolved_company.id
        ).first()
        if target_watch:
            if personal_note is not None:
                target_watch.personal_note = personal_note
            if placeholder_watch:
                db.delete(placeholder_watch)
        elif placeholder_watch:
            placeholder_watch.company_id = resolved_company.id
        db.delete(company)
        db.commit()
        if target_watch:
            db.refresh(target_watch)

    def _find_existing_company(self, name):
        """按共享公司全称或已知股票简称查找，不借助 AI 做身份解析。"""
        company = self.db.query(AnalyzedCompany).filter(
            AnalyzedCompany.company_name == name
        ).first()
        if company:
            return company
        listing = self.db.query(CompanyListing).filter(
            CompanyListing.stock_name == name
        ).order_by(CompanyListing.updated_at.desc()).first()
        return listing.company if listing else None

    @staticmethod
    def _company_market_type(company):
        return "listed" if any(
            _normalize_exchange(row.exchange) != "未上市"
            for row in company.listings
        ) else "unlisted"

    def _attach_watch(
        self, user_id, company, personal_note, watch_limit, reused_existing, market_type=None,
    ):
        existing_watch = self.db.query(CompanyWatch).filter_by(
            user_id=user_id, company_id=company.id
        ).first()
        if not existing_watch and watch_limit is not None:
            market_type = market_type or self._company_market_type(company)
            current = self._watch_count(user_id, market_type)
            if current >= watch_limit:
                label = "上市公司（同时作为个股预测标的）" if market_type == "listed" else "未上市公司"
                raise ValueError(f"当前角色最多可添加 {watch_limit} 个{label}")
        watch = existing_watch
        if not watch:
            watch = CompanyWatch(user_id=user_id, company_id=company.id)
            self.db.add(watch)
        if personal_note is not None:
            watch.personal_note = personal_note
        self.db.commit()
        self.db.refresh(watch)
        result = self._format(watch)
        result["reused_existing"] = reused_existing
        return result

    def _watch_count(self, user_id, market_type):
        query = self.db.query(CompanyWatch).filter(CompanyWatch.user_id == user_id)
        listed = AnalyzedCompany.listings.any(
            CompanyListing.exchange != "未上市"
        )
        if market_type == "listed":
            query = query.filter(CompanyWatch.company.has(listed))
        else:
            query = query.filter(CompanyWatch.company.has(~listed))
        return query.count()

    def refresh(self, user_id, company_id, mode="all", fields=None, instruction=None):
        """按全量、动态或指定字段刷新共享信息，后台异步执行，绝不触碰个人备注。

        校验通过后立即返回，AI 联网更新在后台线程执行，前端不阻塞。
        """
        watch = self.db.query(CompanyWatch).filter_by(user_id=user_id, company_id=company_id).first()
        if not watch:
            raise ValueError("未关注该公司")
        scope = "listed" if any(
            _normalize_exchange(row.exchange) != "未上市"
            for row in watch.company.listings
        ) else "unlisted"
        selected = self._resolve_refresh_fields(mode, fields, scope)
        extra = (instruction or "").strip()
        if len(extra) > 1000:
            raise ValueError("补充要求不能超过1000字")

        company_name = watch.company.company_name
        company_id = watch.company_id
        latest_info = watch.company.latest_info

        from sqlalchemy.orm import sessionmaker
        bg_factory = sessionmaker(bind=self.db.get_bind())
        threading.Thread(
            target=self._run_ai_refresh,
            args=(company_id, company_name),
            kwargs={
                "session_factory": bg_factory,
                "selected_fields": sorted(selected),
                "instruction": extra,
                "prev_info": latest_info,
            },
            daemon=True,
        ).start()
        return {"status": "pending", "company_id": company_id, "ai_pending": True}

    def _run_ai_refresh(self, company_id, company_name, session_factory,
                        selected_fields=None, instruction="", prev_info=None):
        """后台线程：用独立数据库会话为指定公司刷新共享信息。"""
        db = session_factory()
        try:
            company = db.query(AnalyzedCompany).filter(
                AnalyzedCompany.id == company_id
            ).first()
            if company is None:
                return
            try:
                data = CompanyAIService(db).analyze(
                    company.company_name, fields=selected_fields, instruction=instruction,
                    prev_info=company.latest_info or prev_info,
                )
            except Exception:
                db.rollback()
                logger.exception(
                    "Background AI company refresh failed: company_id=%s", company_id
                )
                return
            CompanyAnalysisService(db)._apply_ai(
                company, data, selected_fields=selected_fields
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.exception(
                "Background AI company refresh completion failed: company_id=%s", company_id
            )
        finally:
            db.close()

    def update_note(self, user_id, company_id, note):
        """更新当前用户私有备注，不修改其他用户数据。"""
        watch = self.db.query(CompanyWatch).filter_by(user_id=user_id, company_id=company_id).first()
        if not watch:
            raise ValueError("未关注该公司")
        watch.personal_note = note
        self.db.commit()
        return {"detail": "备注已保存"}

    def remove_watch(self, user_id, company_id):
        """取消个人关注但保留全局共享公司数据。"""
        deleted = self.db.query(CompanyWatch).filter_by(user_id=user_id, company_id=company_id).delete()
        self.db.commit()
        if not deleted:
            raise ValueError("未关注该公司")
        return {"detail": "已取消关注"}

    def _resolve_refresh_fields(self, mode, fields, scope="listed"):
        """按上市状态限制更新范围，防止覆盖另一个页面的隐藏字段。"""
        allowed = LISTED_PAGE_FIELDS if scope == "listed" else UNLISTED_PAGE_FIELDS
        if mode == "all":
            return allowed
        if mode == "dynamic":
            # listing_info 是内部状态字段，使未上市公司完成上市后能迁移页面。
            return (DYNAMIC_FIELDS & allowed) | ({"listing_info"} if scope == "unlisted" else set())
        if mode != "selected":
            raise ValueError("无效的更新模式")
        selected = set(fields or [])
        invalid = selected - allowed
        if invalid:
            raise ValueError(f"包含不支持的更新字段：{', '.join(sorted(invalid))}")
        if not selected:
            raise ValueError("请至少选择一个更新字段")
        return selected

    def _apply_ai(self, company, data, selected_fields=None):
        """仅覆盖本次指定且 AI 实际返回的字段，避免部分更新清空历史数据。"""
        def enabled(field):
            return selected_fields is None or field in selected_fields

        for field in ("core_business", "industry_position", "risk_info", "latest_info", "recent_positive", "recent_negative"):
            if enabled(field) and field in data:
                value = data.get(field)
                # DeepSeek 可能返回数组（每条利好/利空为一项）或字符串；TEXT 列必须写入标量。
                if isinstance(value, list):
                    value = "\n".join(str(item).strip() for item in value if str(item).strip())
                setattr(company, field, value or None)
                if field == "risk_info":
                    company.risk_level = _derive_risk_level(value)
                if field == "latest_info":
                    company.latest_info_updated_at = datetime.utcnow()
        if enabled("expected_listing_date"):
            elv = data.get("expected_listing_date")
            if isinstance(elv, str) and elv.strip():
                try:
                    company.expected_listing_date = datetime.strptime(elv.strip()[:10], "%Y-%m-%d").date()
                except ValueError:
                    company.expected_listing_date = None
            else:
                company.expected_listing_date = None
        # 方案2：「当日 AI 进展判断」。AI 对比此前最新信息与本次刷新结果，
        # 判断今日是否出现实质进展（阶段推进/新披露/里程碑等），结果回写到页面展示。
        if data.get("has_progress") is not None:
            company.latest_progress = "progress" if data.get("has_progress") else "no_progress"
            reason = str(data.get("progress_reason") or "").strip()
            company.latest_progress_reason = reason[:300] or None
        if enabled("ipo_stage") and "ipo_stage" in data:
            company.ipo_stage = str(data.get("ipo_stage") or "").strip()[:100] or None
        if enabled("beneficiary_companies") and "beneficiary_companies" in data:
            beneficiaries = []
            for item in data.get("beneficiary_companies") or []:
                if not isinstance(item, dict) or not item.get("company_name") or not item.get("reason"):
                    continue
                beneficiaries.append({
                    "company_name": str(item["company_name"])[:200],
                    "stock_code": str(item.get("stock_code") or "")[:20],
                    "reason": str(item["reason"])[:1000],
                })
            company.beneficiary_companies = json.dumps(beneficiaries, ensure_ascii=False)
        if enabled("ai_estimated_valuation") and "ai_estimated_valuation" in data:
            company.ai_estimated_valuation = _decimal(data.get("ai_estimated_valuation"))
        company.ai_model = data.get("ai_model")
        company.ai_updated_at = datetime.utcnow()
        listing_items = data.get("listings")
        if listing_items is None and selected_fields is None:
            listing_items = [{"exchange": "未上市", "listing_status": "unlisted"}]
        has_listed_identity = False
        for item in listing_items or []:
            exchange = _normalize_exchange(item.get("exchange"))[:50]
            has_listed_identity = has_listed_identity or exchange != "未上市"
            code = str(item.get("stock_code") or "").strip() or None
            listing = None
            if code:
                candidates = self.db.query(CompanyListing).filter(
                    CompanyListing.stock_code == code
                ).order_by(CompanyListing.updated_at.desc()).all()
                listing = next((row for row in candidates if _normalize_exchange(row.exchange) == exchange), None)
            else:
                listing = self.db.query(CompanyListing).filter_by(
                    company_id=company.id, exchange=exchange, stock_code=None
                ).first()
            if not listing:
                listing = CompanyListing(company_id=company.id, exchange=exchange, stock_code=code)
                self.db.add(listing)
            if enabled("listing_info"):
                if "stock_name" in item:
                    listing.stock_name = item.get("stock_name")
            listing.listing_status = "unlisted" if exchange == "未上市" else "listed"
            for field in ("dynamic_pe", "dynamic_pb", "current_market_cap", "current_price", "ai_estimated_price"):
                if enabled(field) and field in item:
                    setattr(listing, field, _decimal(item.get(field)))
            if enabled("ai_target_reason") and "ai_target_reason" in item:
                listing.ai_target_reason = str(item.get("ai_target_reason") or "").strip() or None
        if enabled("listing_info") and has_listed_identity:
            self.db.query(CompanyListing).filter(
                CompanyListing.company_id == company.id,
                CompanyListing.exchange.in_(["未上市", "待核实"]),
            ).delete(synchronize_session=False)

    def _format(self, watch):
        company = watch.company
        # 历史数据可能同时保存“上交所”和“上海证券交易所”等别名；按标准交易所和
        # 股票代码聚合，较新的非空行情覆盖旧值，避免页面误判为多地上市。
        grouped = {}
        rows = sorted(company.listings, key=lambda row: row.updated_at or datetime.min)
        for row in rows:
            exchange = _normalize_exchange(row.exchange)
            key = _listing_key(exchange, row.stock_code)
            item = grouped.setdefault(key, {
                "stock_code": row.stock_code, "stock_name": row.stock_name, "exchange": exchange,
                "listing_status": row.listing_status, "dynamic_pe": None, "dynamic_pb": None,
                "current_market_cap": None, "current_price": None, "ai_estimated_price": None,
                "ai_target_reason": None,
            })
            if row.stock_name:
                item["stock_name"] = row.stock_name
            # 标准交易所比 AI 返回的 listing_status 更可靠；交易所明确时不得被
            # 历史错误的 unlisted 状态覆盖，否则页面会隐藏全部行情字段。
            item["listing_status"] = "unlisted" if exchange == "未上市" else "listed"
            for field in ("dynamic_pe", "dynamic_pb", "current_market_cap", "current_price", "ai_estimated_price"):
                value = getattr(row, field)
                if value is not None:
                    item[field] = float(value)
            if row.ai_target_reason:
                item["ai_target_reason"] = row.ai_target_reason
        # 港交所股票代码统一为 5 位标准格式（如 2050 -> 02050，02228.HK -> 02228），
        # 避免 02050/2050、02228/02228.HK 混用
        for item in grouped.values():
            if item["exchange"] == "港交所" and item.get("stock_code"):
                sc = str(item["stock_code"])
                for suffix in (".HK", ".HKEX", ".SEHK"):
                    if sc.upper().endswith(suffix):
                        sc = sc[: -len(suffix)]
                        break
                sc = sc.lstrip("0")
                if sc.isdigit():
                    item["stock_code"] = sc.zfill(5)
        listings = list(grouped.values())
        try:
            beneficiary_companies = json.loads(company.beneficiary_companies or "[]")
        except (TypeError, json.JSONDecodeError):
            beneficiary_companies = []
        monitoring = self._get_high_risk_monitoring(company, listings)
        risk_info_parts = [company.risk_info.strip()] if company.risk_info and company.risk_info.strip() else []
        if monitoring["summary"]:
            risk_info_parts.append(monitoring["summary"])
        effective_risk_level = _max_risk_level(company.risk_level, monitoring["risk_level"])
        fund_activity = self._get_fund_activity(listings)
        return {
            "id": company.id, "company_name": company.company_name, "listings": listings,
            "core_business": company.core_business, "industry_position": company.industry_position,
            "risk_info": "\n\n".join(risk_info_parts) or None,
            "risk_level": effective_risk_level,
            "risk_level_label": {"high": "高风险", "medium": "中风险", "low": "低风险"}.get(effective_risk_level, "待评估"),
            "high_risk_records": monitoring["records"],
            "fund_activity": fund_activity,
            "ai_estimated_valuation": float(company.ai_estimated_valuation) if company.ai_estimated_valuation is not None else None,
            "recent_positive": company.recent_positive, "recent_negative": company.recent_negative,
            "latest_info": company.latest_info,
            "ipo_stage": company.ipo_stage,
            "latest_info_updated_at": format_shanghai(company.latest_info_updated_at),
            "expected_listing_date": str(company.expected_listing_date) if company.expected_listing_date else None,
            "latest_progress": company.latest_progress,
            "latest_progress_reason": company.latest_progress_reason,
            "beneficiary_companies": beneficiary_companies,
            "personal_note": watch.personal_note, "ai_model": company.ai_model,
            "ai_updated_at": format_shanghai(company.ai_updated_at),
        }

    def _get_fund_activity(self, listings):
        """持仓基金数量、持股市值、占总市值比例与“基金分析·持仓股分析”口径一致：
        仅统计每只基金最新报告期持仓（每基金去重），持股市值 = SUM(最新报告期 market_value_10k)/10000（亿元），
        占总市值比例 = 持股市值 / 公司总市值（亿元）* 100。
        """
        codes = {str(item.get("stock_code") or "").strip() for item in listings} - {""}
        if not codes:
            return {"holdings": [], "adjustments": [], "fund_count": 0,
                    "fund_holding_market_value": None, "holding_to_total_pct": None}

        # 与 fund_service 相同的“每基金最新报告期”子查询，保证口径完全一致
        latest_holding = self.db.query(
            FundHolding.fund_id.label("fund_id"), func.max(FundHolding.report_period).label("period")
        ).group_by(FundHolding.fund_id).subquery()
        agg = self.db.query(
            func.COALESCE(func.SUM(FundHolding.market_value_10k), 0).label("mv10k"),
            func.COUNT(func.DISTINCT(FundHolding.fund_id)).label("fund_count"),
        ).join(
            latest_holding,
            (FundHolding.fund_id == latest_holding.c.fund_id)
            & (FundHolding.report_period == latest_holding.c.period),
        ).filter(FundHolding.stock_code.in_(codes)).one()
        fund_holding_market_value = float(agg.mv10k or 0) / 10000  # 万元 -> 亿元
        fund_count = int(agg.fund_count or 0)
        # 市值分母只统计“实际有基金持仓”的代码（持仓归属交易所的市值），
        # 避免把无持仓的交易所市值纳入后稀释占比，与基金分析·持仓股分析逐代码口径一致。
        holding_codes = {sc for sc, in self.db.query(FundHolding.stock_code).filter(
            FundHolding.stock_code.in_(codes)).all()}
        cap = self._company_total_market_cap(holding_codes) if holding_codes else None
        holding_to_total_pct = (
            round(fund_holding_market_value / float(cap) * 100, 4) if cap else None
        )

        holding_rows = self.db.query(FundHolding, EquityFund).join(EquityFund, EquityFund.id == FundHolding.fund_id).filter(
            FundHolding.stock_code.in_(codes)
        ).order_by(FundHolding.report_period.desc(), FundHolding.updated_at.desc()).limit(50).all()
        latest_by_fund = {}
        for holding, fund in holding_rows:
            latest_by_fund.setdefault(fund.id, {
                "fund_name": fund.fund_name, "fund_code": fund.fund_code, "report_period": holding.report_period,
                "holding_ratio": float(holding.holding_ratio) if holding.holding_ratio is not None else None,
            })
        adjust_rows = self.db.query(FundAdjustment, EquityFund).join(EquityFund, EquityFund.id == FundAdjustment.fund_id).filter(
            FundAdjustment.stock_code.in_(codes), FundAdjustment.action != "unchanged"
        ).order_by(FundAdjustment.report_period.desc(), FundAdjustment.updated_at.desc()).limit(20).all()
        return {
            "holdings": list(latest_by_fund.values()),
            "adjustments": [{
                "fund_name": fund.fund_name, "fund_code": fund.fund_code, "report_period": row.report_period,
                "action": row.action, "ratio_change": float(row.ratio_change) if row.ratio_change is not None else None,
            } for row, fund in adjust_rows],
            "fund_count": fund_count,
            "fund_holding_market_value": round(fund_holding_market_value, 4),
            "holding_to_total_pct": holding_to_total_pct,
        }

    def _company_total_market_cap(self, codes):
        """与基金分析·持仓股分析同口径的公司总市值（亿元）：
        优先 CompanyListing.current_market_cap，其次 Stock.total_market_cap；
        同一公司在多个交易所挂牌时汇总（A+H 取两市市值之和）。
        """
        caps = {}
        for code, cap, _updated in self.db.query(
            CompanyListing.stock_code, CompanyListing.current_market_cap, CompanyListing.updated_at
        ).filter(CompanyListing.stock_code.in_(codes)).all():
            if code not in caps or (cap is not None and caps[code] is None):
                caps[code] = cap
        for stock in self.db.query(Stock).filter(Stock.stock_code.in_(codes)).all():
            if caps.get(stock.stock_code) is None and stock.total_market_cap is not None:
                caps[stock.stock_code] = stock.total_market_cap
        total = sum(float(v) for v in caps.values() if v is not None)
        return round(total, 4) if total else None

    def _get_high_risk_monitoring(self, company, listings):
        """按股票代码优先关联高风险记录，并把最近记录整理为风险字段补充内容。"""
        codes = {str(item.get("stock_code") or "").strip() for item in listings}
        codes.discard("")
        conditions = [HighRiskCompany.company_name == company.company_name]
        if codes:
            conditions.append(HighRiskCompany.stock_code.in_(codes))
        records = (
            self.db.query(HighRiskCompany)
            .filter(or_(*conditions))
            .order_by(HighRiskCompany.discovered_at.desc(), HighRiskCompany.id.desc())
            .limit(5)
            .all()
        )
        if not records:
            return {"summary": None, "risk_level": None, "records": []}
        status_labels = {"active": "活跃", "monitoring": "监控中", "resolved": "已解除"}
        formatted = [{
            "risk_type": record.risk_type, "risk_level": record.risk_level,
            "risk_reason": record.risk_reason, "disclosure_date": str(record.discovered_at),
            "status": record.status, "status_label": status_labels.get(record.status, record.status),
            "source": record.source, "source_url": record.source_url,
        } for record in records]
        lines = [
            f"{item['disclosure_date']} [{item['risk_type']}/{item['status_label']}] {item['risk_reason']}"
            for item in formatted
        ]
        risk_level = None
        for record in records:
            risk_level = _max_risk_level(risk_level, record.risk_level)
        return {
            "summary": "高风险监测补充：\n" + "\n".join(lines),
            "risk_level": risk_level,
            "records": formatted,
        }
