"""Small compatibility migrations until the project adopts Alembic fully."""
import logging

from sqlalchemy import inspect, text

logger = logging.getLogger(__name__)


def migrate_scheduled_task_controls(engine):
    """Migration 044: AI usage metadata; never reset administrator enable switches."""
    from app.tasks.task_metadata import TASK_AI_USAGE
    inspector = inspect(engine)
    if "scheduled_tasks" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("scheduled_tasks")}
    with engine.begin() as connection:
        if "uses_ai" not in columns:
            connection.execute(text(
                "ALTER TABLE scheduled_tasks ADD COLUMN uses_ai BOOLEAN NOT NULL DEFAULT 0"
            ))
        for job_id, uses_ai in TASK_AI_USAGE.items():
            connection.execute(text(
                "UPDATE scheduled_tasks SET uses_ai = :uses_ai WHERE job_id = :job_id"
            ), {"uses_ai": uses_ai, "job_id": job_id})


def migrate_user_registration(engine):
    """为存量用户表补充手机号注册字段和唯一索引。"""
    inspector = inspect(engine)
    if "users" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("users")}
    if "mobile" not in columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE users ADD COLUMN mobile VARCHAR(20) NULL"))
            logger.info("Added users.mobile")
    indexes = {index["name"] for index in inspect(engine).get_indexes("users")}
    if "ux_users_mobile" not in indexes:
        with engine.begin() as connection:
            connection.execute(text("CREATE UNIQUE INDEX ux_users_mobile ON users (mobile)"))
    if "user_pins" not in inspect(engine).get_table_names():
        logger.warning("user_pins table absent after metadata initialization")


def migrate_ipo_fields(engine):
    """Add the IPO listing fields to databases created by older versions."""
    inspector = inspect(engine)
    if "ipo_companies" not in inspector.get_table_names():
        return

    existing = {column["name"] for column in inspector.get_columns("ipo_companies")}
    definitions = {
        "listing_board": "VARCHAR(30) NULL",
        "expected_listing_date": "DATE NULL",
        "stock_name": "VARCHAR(50) NULL",
        "accepted_date": "DATE NULL",
        "meeting_date": "DATE NULL",
        "prospectus_url": "VARCHAR(1000) NULL",
        "latest_news": "TEXT NULL", "latest_news_source_url": "VARCHAR(1000) NULL",
        "latest_news_updated_at": "DATETIME NULL", "latest_news_ai_model": "VARCHAR(100) NULL",
        "manually_tracked": "BOOLEAN NOT NULL DEFAULT 0",
    }
    with engine.begin() as connection:
        for column, definition in definitions.items():
            if column not in existing:
                connection.execute(text(f"ALTER TABLE ipo_companies ADD COLUMN {column} {definition}"))
                logger.info("Added ipo_companies.%s", column)
        # Older sync code stored Eastmoney's 拟融资额(元) directly. Current code
        # stores all planned_raise values in 亿元; the threshold makes this safe
        # to run repeatedly.
        connection.execute(text(
            "UPDATE ipo_companies SET planned_raise = planned_raise / 100000000 "
            "WHERE planned_raise > 1000000"
        ))
    inspector = inspect(engine)
    if "ipo_beneficiaries" in inspector.get_table_names():
        benefit_columns = {column["name"] for column in inspector.get_columns("ipo_beneficiaries")}
        benefit_definitions = {
            "holding_ratio": "DECIMAL(8,4) NULL", "source_url": "VARCHAR(1000) NULL",
            "ai_model": "VARCHAR(100) NULL", "analyzed_at": "DATE NULL",
        }
        with engine.begin() as connection:
            for column, definition in benefit_definitions.items():
                if column not in benefit_columns:
                    connection.execute(text(f"ALTER TABLE ipo_beneficiaries ADD COLUMN {column} {definition}"))
                    logger.info("Added ipo_beneficiaries.%s", column)


def migrate_high_risk_fields(engine):
    """Add source identity fields needed for idempotent risk synchronization."""
    inspector = inspect(engine)
    if "high_risk_companies" not in inspector.get_table_names():
        return
    existing = {column["name"] for column in inspector.get_columns("high_risk_companies")}
    definitions = {
        "source_url": "VARCHAR(1000) NULL",
        "source_key": "VARCHAR(64) NULL",
        "stock_name": "VARCHAR(50) NULL",
    }
    with engine.begin() as connection:
        for column, definition in definitions.items():
            if column not in existing:
                connection.execute(text(f"ALTER TABLE high_risk_companies ADD COLUMN {column} {definition}"))
                logger.info("Added high_risk_companies.%s", column)
        connection.execute(text(
            "UPDATE high_risk_companies SET stock_name = company_name "
            "WHERE stock_name IS NULL OR stock_name = ''"
        ))
        if engine.dialect.name == "mysql":
            connection.execute(text(
                "UPDATE high_risk_companies SET risk_reason = CONCAT(company_name, '于 ', "
                "DATE_FORMAT(discovered_at, '%Y-%m-%d'), ' 披露《', risk_reason, "
                "'》，系统据公告标题识别为', risk_type, "
                "'风险；具体事实、责任主体及处理结果请以公告正文为准。') "
                "WHERE source = '巨潮资讯' AND risk_reason NOT LIKE '%系统据公告标题识别为%'"
            ))
            connection.execute(text(
                "UPDATE high_risk_companies SET risk_reason = CONCAT("
                "COALESCE(NULLIF(stock_name, ''), company_name), '（', stock_code, '）于 ', "
                "DATE_FORMAT(discovered_at, '%Y-%m-%d'), "
                "' 被数据源列入交易所 ST/*ST 风险警示名单；该状态表示公司存在退市风险警示或其他风险警示，具体触发原因以公司及交易所公告为准。') "
                "WHERE risk_type = 'ST风险警示' "
                "AND risk_reason NOT LIKE '%具体触发原因以公司及交易所公告为准%'"
            ))
            connection.execute(text(
                "UPDATE high_risk_companies SET risk_reason = CONCAT("
                "COALESCE(NULLIF(stock_name, ''), company_name), '（', stock_code, "
                "'）记录的终止或暂停上市日期为 ', DATE_FORMAT(discovered_at, '%Y-%m-%d'), "
                "'；该证券已不处于正常上市交易状态，具体退市原因以交易所公告为准。') "
                "WHERE risk_type = '退市' AND risk_reason NOT LIKE '%具体退市原因以交易所公告为准%'"
            ))

    indexes = {index["name"] for index in inspect(engine).get_indexes("high_risk_companies")}
    if "ux_hrc_source_key" not in indexes:
        with engine.begin() as connection:
            connection.execute(text(
                "CREATE UNIQUE INDEX ux_hrc_source_key ON high_risk_companies (source_key)"
            ))


def migrate_company_analysis_fields(engine):
    """为已有公司分析表补充最新信息字段。"""
    inspector = inspect(engine)
    if "analyzed_companies" not in inspector.get_table_names():
        return
    existing = {column["name"] for column in inspector.get_columns("analyzed_companies")}
    definitions = {
        "latest_info": "TEXT NULL", "latest_info_updated_at": "DATETIME NULL",
        "ipo_stage": "VARCHAR(100) NULL", "beneficiary_companies": "TEXT NULL", "risk_level": "VARCHAR(20) NULL",
    }
    with engine.begin() as connection:
        for column, definition in definitions.items():
            if column not in existing:
                connection.execute(text(f"ALTER TABLE analyzed_companies ADD COLUMN {column} {definition}"))
                logger.info("Added analyzed_companies.%s", column)
        connection.execute(text(
            "UPDATE analyzed_companies SET risk_level = CASE "
            "WHEN risk_info IS NULL OR TRIM(risk_info) = '' THEN NULL "
            "WHEN risk_info LIKE '%财务造假%' OR risk_info LIKE '%重大违法%' "
            "OR risk_info LIKE '%立案调查%' OR risk_info LIKE '%退市风险%' "
            "OR risk_info LIKE '%*ST%' OR risk_info LIKE '%资不抵债%' "
            "OR risk_info LIKE '%债务违约%' OR risk_info LIKE '%破产重整%' "
            "OR risk_info LIKE '%资金占用%' OR risk_info LIKE '%欺诈发行%' THEN 'high' "
            "WHEN risk_info LIKE '%监管措施%' OR risk_info LIKE '%行政处罚%' "
            "OR risk_info LIKE '%诉讼%' OR risk_info LIKE '%仲裁%' "
            "OR risk_info LIKE '%持续亏损%' OR risk_info LIKE '%业绩下滑%' "
            "OR risk_info LIKE '%股权质押%' OR risk_info LIKE '%现金流%' "
            "OR risk_info LIKE '%减持%' OR risk_info LIKE '%审计意见%' "
            "OR risk_info LIKE '%经营风险%' OR risk_info LIKE '%不确定性%' THEN 'medium' "
            "ELSE 'low' END"
        ))

    inspector = inspect(engine)
    if "company_listings" in inspector.get_table_names():
        listing_columns = {column["name"] for column in inspector.get_columns("company_listings")}
        if "ai_target_reason" not in listing_columns:
            with engine.begin() as connection:
                connection.execute(text("ALTER TABLE company_listings ADD COLUMN ai_target_reason TEXT NULL"))
                logger.info("Added company_listings.ai_target_reason")
        if "circulating_market_cap" not in listing_columns:
            with engine.begin() as connection:
                connection.execute(text("ALTER TABLE company_listings ADD COLUMN circulating_market_cap DECIMAL(18,2) NULL"))
                logger.info("Added company_listings.circulating_market_cap")
        with engine.begin() as connection:
            connection.execute(text(
                "UPDATE company_listings SET listing_status = 'listed' "
                "WHERE exchange IS NOT NULL AND exchange <> '' AND exchange <> '未上市' "
                "AND listing_status <> 'listed'"
            ))


def migrate_prediction_fields(engine):
    """为历史个股预测表补充 AI 价格字段；新指数表由 metadata 创建。"""
    inspector = inspect(engine)
    if "predictions" not in inspector.get_table_names():
        return
    existing = {column["name"] for column in inspector.get_columns("predictions")}
    definitions = {
        "opening_price": "DECIMAL(18,4) NULL",
        "predicted_price_min": "DECIMAL(18,4) NULL",
        "predicted_price_max": "DECIMAL(18,4) NULL",
        "ai_model": "VARCHAR(100) NULL",
        "prediction_error_reason": "TEXT NULL",
        "prediction_result_analysis": "TEXT NULL",
        "one_month_change_min": "DECIMAL(8,2) NULL",
        "one_month_change_max": "DECIMAL(8,2) NULL",
        "one_month_value_min": "DECIMAL(18,4) NULL",
        "one_month_value_max": "DECIMAL(18,4) NULL",
    }
    with engine.begin() as connection:
        for column, definition in definitions.items():
            if column not in existing:
                connection.execute(text(f"ALTER TABLE predictions ADD COLUMN {column} {definition}"))
                logger.info("Added predictions.%s", column)
    inspector = inspect(engine)
    if "index_predictions" in inspector.get_table_names():
        index_columns = {column["name"] for column in inspector.get_columns("index_predictions")}
        with engine.begin() as connection:
            index_definitions = {
                "one_month_change_min": "DECIMAL(8,2) NULL",
                "one_month_change_max": "DECIMAL(8,2) NULL",
                "one_month_value_min": "DECIMAL(18,4) NULL",
                "one_month_value_max": "DECIMAL(18,4) NULL",
            }
            for column, definition in index_definitions.items():
                if column not in index_columns:
                    connection.execute(text(f"ALTER TABLE index_predictions ADD COLUMN {column} {definition}"))
                    logger.info("Added index_predictions.%s", column)
            if "prediction_error_reason" not in index_columns:
                connection.execute(text("ALTER TABLE index_predictions ADD COLUMN prediction_error_reason TEXT NULL"))
                logger.info("Added index_predictions.prediction_error_reason")
            if "prediction_result_analysis" not in index_columns:
                connection.execute(text("ALTER TABLE index_predictions ADD COLUMN prediction_result_analysis TEXT NULL"))
                logger.info("Added index_predictions.prediction_result_analysis")
            if "actual_change" not in index_columns:
                connection.execute(text("ALTER TABLE index_predictions ADD COLUMN actual_change DECIMAL(8,2) NULL"))
                logger.info("Added index_predictions.actual_change")


def migrate_industry_ai_analysis(engine):
    """兼容全球上市/未上市公司：增加稳定身份键并允许股票代码为空。"""
    inspector = inspect(engine)
    if "industry_ai_analyses" not in inspector.get_table_names():
        logger.warning("industry_ai_analyses is absent after metadata initialization")
        return
    column_info = {column["name"]: column for column in inspector.get_columns("industry_ai_analyses")}
    columns = set(column_info)
    with engine.begin() as connection:
        if "beneficiary_top3_json" not in columns:
            connection.execute(text("ALTER TABLE industry_ai_analyses ADD COLUMN beneficiary_top3_json TEXT NULL"))
            logger.info("Added industry_ai_analyses.beneficiary_top3_json")
        if "company_identity" not in columns:
            connection.execute(text("ALTER TABLE industry_ai_analyses ADD COLUMN company_identity VARCHAR(255) NULL"))
        if engine.dialect.name == "mysql" and not column_info.get("stock_code", {}).get("nullable", True):
            connection.execute(text("ALTER TABLE industry_ai_analyses MODIFY COLUMN stock_code VARCHAR(20) NULL"))
        if engine.dialect.name == "mysql":
            connection.execute(text(
                "UPDATE industry_ai_analyses SET company_identity = CASE "
                "WHEN stock_code IS NOT NULL AND stock_code <> '' THEN CONCAT('stock:', COALESCE(exchange, ''), ':', stock_code) "
                "ELSE CONCAT('company:', LOWER(company_name)) END "
                "WHERE company_identity IS NULL OR company_identity = ''"
            ))
        else:
            connection.execute(text(
                "UPDATE industry_ai_analyses SET company_identity = CASE "
                "WHEN stock_code IS NOT NULL AND stock_code <> '' THEN 'stock:' || COALESCE(exchange, '') || ':' || stock_code "
                "ELSE 'company:' || LOWER(company_name) END "
                "WHERE company_identity IS NULL OR company_identity = ''"
            ))
    indexes = {index["name"] for index in inspect(engine).get_indexes("industry_ai_analyses")}
    if "uq_industry_ai_date_identity" not in indexes:
        with engine.begin() as connection:
            connection.execute(text(
                "CREATE UNIQUE INDEX uq_industry_ai_date_identity "
                "ON industry_ai_analyses (industry_code, analysis_date, company_identity)"
            ))


def migrate_fund_analysis(engine):
    """检查基金分析实体，并为已有数据库补充基金类型。"""
    expected = {"equity_funds", "fund_holdings", "fund_adjustments"}
    missing = expected - set(inspect(engine).get_table_names())
    if missing:
        logger.warning("Fund analysis tables absent after metadata initialization: %s", sorted(missing))
        return
    columns = {column["name"] for column in inspect(engine).get_columns("equity_funds")}
    with engine.begin() as connection:
        if "fund_type" not in columns:
            connection.execute(text("ALTER TABLE equity_funds ADD COLUMN fund_type VARCHAR(50) NULL"))
            logger.info("Added equity_funds.fund_type")
        connection.execute(text(
            "UPDATE equity_funds SET fund_type = CASE "
            "WHEN market = '港股基金' THEN '港股基金' ELSE '股票型' END "
            "WHERE fund_type IS NULL OR fund_type = ''"
        ))


def migrate_stock_market_caps(engine):
    """为全市场股票主表补充总市值和流通市值，供基金持仓关联使用。"""
    inspector = inspect(engine)
    if "stocks" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("stocks")}
    with engine.begin() as connection:
        for column in ("total_market_cap", "circulating_market_cap"):
            if column not in columns:
                connection.execute(text(f"ALTER TABLE stocks ADD COLUMN {column} DECIMAL(18,2) NULL"))
                logger.info("Added stocks.%s", column)


def migrate_event_fields(engine):
    """为历史事件表补充"指数调整"类别、受影响公司 JSON 字段，以及市场事件类别/方向（迁移 042）。"""
    inspector = inspect(engine)
    if "historical_events" not in inspector.get_table_names():
        return
    existing = {column["name"] for column in inspector.get_columns("historical_events")}
    with engine.begin() as connection:
        if "affected_companies" not in existing:
            connection.execute(text("ALTER TABLE historical_events ADD COLUMN affected_companies JSON NULL"))
            logger.info("Added historical_events.affected_companies")
        # 扩展 category 枚举，追加 index_adjustment（幂等：仅当缺失时 MODIFY）
        result = connection.execute(text(
            "SELECT COLUMN_TYPE FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'historical_events' AND COLUMN_NAME = 'category'"
        )).fetchone()
        col_type = (result[0] if result else "") or ""
        if "index_adjustment" not in col_type:
            connection.execute(text(
                "ALTER TABLE historical_events MODIFY COLUMN category "
                "ENUM('macro_economy','international','domestic_policy','market','index_adjustment') NOT NULL"
            ))
            logger.info("Extended historical_events.category enum with index_adjustment")
        # 市场事件：新增可空 market_direction 列 + category 追加 market_event（迁移 042）
        # 重新检查列集合（affected_companies 及后续列可能已随开始执行而变化）
        current_cols = {column["name"] for column in inspector.get_columns("historical_events")}
        if "market_direction" not in current_cols:
            connection.execute(text(
                "ALTER TABLE historical_events ADD COLUMN market_direction VARCHAR(20) NULL"
            ))
            logger.info("Added historical_events.market_direction")
        result = connection.execute(text(
            "SELECT COLUMN_TYPE FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'historical_events' AND COLUMN_NAME = 'category'"
        )).fetchone()
        col_type = (result[0] if result else "") or ""
        if "market_event" not in col_type:
            connection.execute(text(
                "ALTER TABLE historical_events MODIFY COLUMN category "
                "ENUM('macro_economy','international','domestic_policy','market','index_adjustment','market_event') NOT NULL"
            ))
            logger.info("Extended historical_events.category enum with market_event")


def migrate_ipo_progress_fields(engine):
    """为 IPO/未上市公司补充「预估上市时间 + 每日进展」字段（迁移 040）。

    - analyzed_companies：新增 expected_listing_date、latest_progress、latest_progress_reason。
    - ipo_companies：新增 latest_progress、latest_progress_reason（expected_listing_date 已存在）。
    均为可空增量列，可重复执行。
    """
    inspector = inspect(engine)
    tables = inspector.get_table_names()

    def _add_columns(table, definitions):
        if table not in tables:
            return
        existing = {column["name"] for column in inspector.get_columns(table)}
        with engine.begin() as connection:
            for column, definition in definitions.items():
                if column not in existing:
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {definition}"))
                    logger.info("Added %s.%s", table, column)

    _add_columns("analyzed_companies", {
        "expected_listing_date": "DATE NULL",
        "latest_progress": "VARCHAR(40) NULL",
        "latest_progress_reason": "TEXT NULL",
    })
    _add_columns("ipo_companies", {
        "latest_progress": "VARCHAR(40) NULL",
        "latest_progress_reason": "TEXT NULL",
    })


def migrate_trading_rules(engine):
    """创建历史经验表 trading_rules 并写入内置种子（迁移 043）。

    表由 Base.metadata.create_all 已建；此处为兼容旧库做幂等保障：表不存在则创建，
    表为空则写入一条内置操作准则。可重复执行。
    """
    inspector = inspect(engine)
    if "trading_rules" not in inspector.get_table_names():
        with engine.begin() as connection:
            connection.execute(text(
                "CREATE TABLE trading_rules ("
                "id INTEGER NOT NULL AUTO_INCREMENT, "
                "rule VARCHAR(500) NOT NULL, "
                "reason TEXT NULL, "
                "sort_order INTEGER NOT NULL DEFAULT 0, "
                "created_by BIGINT NULL, "
                "created_at DATETIME NULL, "
                "updated_at DATETIME NULL, "
                "PRIMARY KEY (id)"
                ")"
            ))
            logger.info("Created trading_rules table")
    with engine.begin() as connection:
        count = connection.execute(text("SELECT COUNT(*) FROM trading_rules")).scalar()
        if not count:
            connection.execute(text(
                "INSERT INTO trading_rules (rule, reason, sort_order, created_at, updated_at) VALUES ("
                ":rule, :reason, :sort_order, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ), {
                "rule": "100万以内资金，股票数量控制在3只",
                "reason": "过多反而导致仓位分散，不便于控制单只股票仓位，不能有效利用仓位管理来降低风险。同时过度分散，很难真正赚到钱。",
                "sort_order": 0,
            })
            logger.info("Seeded trading_rules initial rule")
    inspector = inspect(engine)
    indexes = {index["name"] for index in inspector.get_indexes("trading_rules")}
    if not any(i.startswith("ix_trading_rules_") for i in indexes):
        with engine.begin() as connection:
            connection.execute(text(
                "CREATE INDEX ix_trading_rules_sort_order ON trading_rules (sort_order)"
            ))
            logger.info("Added trading_rules.sort_order index")
