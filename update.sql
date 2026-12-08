-- 智能股市分析系统数据库结构与增量变更账本
-- 数据库基线：MySQL 8.0+
--
-- 使用方式：
-- 1. 全新空库：从 000 开始按编号顺序执行，最终得到当前最新结构。
-- 2. 已有数据库：确认已应用的最后编号，只执行后续增量段落。
-- 3. 000 是完整初始结构快照，仅用于空库；001 及以后是可重复执行的增量。
-- 4. 已发布的历史段落只允许追加，不允许修改、删除或重排。
-- 5. 执行前备份数据库，并先在测试环境验证。

SET NAMES utf8mb4;

-- ============================================================================
-- 2026-07-29 / 000 / 项目初始完整表结构
-- 对应 IPO 字段变更前的初始 Model；执行后继续执行 001 得到最新结构。
-- ============================================================================

CREATE TABLE IF NOT EXISTS `daily_quotes` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `stock_code` VARCHAR(10) NOT NULL,
    `trade_date` DATE NOT NULL,
    `open` DECIMAL(10,3) NOT NULL,
    `high` DECIMAL(10,3) NOT NULL,
    `low` DECIMAL(10,3) NOT NULL,
    `close` DECIMAL(10,3) NOT NULL,
    `volume` BIGINT NOT NULL,
    `amount` DECIMAL(18,2) NOT NULL,
    `turnover_rate` DECIMAL(8,4) NULL,
    `change_pct` DECIMAL(8,4) NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_stock_date` (`stock_code`, `trade_date`),
    KEY `ix_dq_trade_date` (`trade_date`),
    KEY `ix_dq_stock_date_desc` (`stock_code`, `trade_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `event_market_impacts` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `event_id` BIGINT NOT NULL,
    `market` VARCHAR(20) NOT NULL,
    `impact_date` DATE NULL,
    `index_change_pct` DECIMAL(6,2) NULL,
    `volume_change_pct` DECIMAL(8,2) NULL,
    `northbound_flow` DECIMAL(12,2) NULL,
    `period` ENUM('same_day','1_week','1_month','3_month') NOT NULL,
    `created_at` DATE NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_event_market_period` (`event_id`, `market`, `period`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `financial_metrics` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `stock_code` VARCHAR(10) NOT NULL,
    `report_date` DATE NOT NULL,
    `pe_ttm` DECIMAL(10,2) NULL,
    `pb` DECIMAL(10,2) NULL,
    `roe` DECIMAL(8,4) NULL,
    `revenue` DECIMAL(18,2) NULL,
    `net_profit` DECIMAL(18,2) NULL,
    `revenue_yoy` DECIMAL(8,4) NULL,
    `profit_yoy` DECIMAL(8,4) NULL,
    `debt_ratio` DECIMAL(8,4) NULL,
    `cash_flow` DECIMAL(18,2) NULL,
    `total_market_cap` DECIMAL(18,2) NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_stock_report` (`stock_code`, `report_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `high_risk_companies` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `stock_code` VARCHAR(10) NOT NULL,
    `company_name` VARCHAR(200) NOT NULL,
    `risk_level` ENUM('high','medium','low') NOT NULL,
    `risk_type` VARCHAR(50) NOT NULL,
    `risk_reason` TEXT NOT NULL,
    `source` VARCHAR(200) NULL,
    `discovered_at` DATE NOT NULL,
    `status` ENUM('active','resolved','monitoring') NOT NULL,
    `created_at` DATETIME NOT NULL,
    `updated_at` DATETIME NOT NULL,
    PRIMARY KEY (`id`),
    KEY `ix_hrc_stock` (`stock_code`),
    KEY `ix_hrc_risk_level` (`risk_level`),
    KEY `ix_hrc_discovered` (`discovered_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `historical_events` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `title` VARCHAR(200) NOT NULL,
    `event_date` DATE NOT NULL,
    `category` ENUM('macro_economy','international','domestic_policy','market') NOT NULL,
    `sub_category` VARCHAR(50) NULL,
    `description` TEXT NOT NULL,
    `keywords` VARCHAR(500) NULL,
    `affected_markets` JSON NULL,
    `affected_industries` JSON NULL,
    `impact_duration_days` INT NULL,
    `response_strategy` TEXT NULL,
    `lessons_learned` TEXT NULL,
    `created_by` BIGINT NULL,
    `created_at` DATETIME NOT NULL,
    `updated_at` DATETIME NOT NULL,
    PRIMARY KEY (`id`),
    KEY `ix_he_event_date` (`event_date`),
    KEY `ix_he_category` (`category`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `industries` (
    `id` INT NOT NULL AUTO_INCREMENT,
    `code` VARCHAR(20) NOT NULL,
    `name` VARCHAR(50) NOT NULL,
    `level` SMALLINT NOT NULL,
    `parent_code` VARCHAR(20) NULL,
    `created_at` DATE NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_industries_code` (`code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `industry_valuations` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `industry_code` VARCHAR(20) NOT NULL,
    `industry_name` VARCHAR(50) NULL,
    `analysis_date` DATE NOT NULL,
    `stock_code` VARCHAR(10) NOT NULL,
    `stock_name` VARCHAR(50) NULL,
    `rank_in_industry` SMALLINT NOT NULL,
    `total_score` DECIMAL(5,2) NOT NULL,
    `pe_score` DECIMAL(5,2) NULL,
    `pb_score` DECIMAL(5,2) NULL,
    `roe_score` DECIMAL(5,2) NULL,
    `growth_score` DECIMAL(5,2) NULL,
    `financial_health_score` DECIMAL(5,2) NULL,
    `analysis_summary` TEXT NULL,
    `created_at` DATE NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_ind_date_stock` (`industry_code`, `analysis_date`, `stock_code`),
    KEY `ix_iv_analysis_date` (`analysis_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `ipo_beneficiaries` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `ipo_id` BIGINT NOT NULL,
    `stock_code` VARCHAR(10) NOT NULL,
    `stock_name` VARCHAR(50) NULL,
    `benefit_type` ENUM('direct_holding','upstream','downstream','peer','sponsor') NOT NULL,
    `benefit_score` DECIMAL(5,2) NOT NULL,
    `benefit_rank` SMALLINT NOT NULL,
    `benefit_reason` TEXT NULL,
    `created_at` DATE NULL,
    PRIMARY KEY (`id`),
    KEY `ix_ipob_ipo_rank` (`ipo_id`, `benefit_rank`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `ipo_companies` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `company_name` VARCHAR(200) NOT NULL,
    `stock_code` VARCHAR(10) NULL,
    `industry` VARCHAR(50) NULL,
    `exchange` VARCHAR(20) NULL,
    `stage` ENUM('pre_disclosure','accepted','inquiry','committee','registered','issued') NOT NULL,
    `sponsor` VARCHAR(100) NULL,
    `planned_raise` DECIMAL(18,2) NULL,
    `disclosure_date` DATE NULL,
    `latest_update_date` DATE NULL,
    `status` ENUM('active','withdrawn','completed') NOT NULL,
    `created_at` DATETIME NOT NULL,
    `updated_at` DATETIME NOT NULL,
    PRIMARY KEY (`id`),
    KEY `ix_ipo_stage` (`stage`),
    KEY `ix_ipo_disclosure` (`disclosure_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `predictions` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `stock_code` VARCHAR(10) NOT NULL,
    `stock_name` VARCHAR(50) NULL,
    `prediction_date` DATE NOT NULL,
    `target_date` DATE NOT NULL,
    `direction` ENUM('up','down','neutral') NOT NULL,
    `predicted_change_min` DECIMAL(6,2) NULL,
    `predicted_change_max` DECIMAL(6,2) NULL,
    `confidence` ENUM('high','medium','low') NOT NULL,
    `confidence_score` DECIMAL(5,4) NULL,
    `reasons` JSON NULL,
    `technical_signals` JSON NULL,
    `risk_level` ENUM('high','medium','low') NULL,
    `risk_note` VARCHAR(500) NULL,
    `actual_change` DECIMAL(6,2) NULL,
    `is_correct` INT NULL,
    `created_at` DATE NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_stock_pred_date` (`stock_code`, `prediction_date`),
    KEY `ix_pred_date` (`prediction_date`),
    KEY `ix_pred_target` (`target_date`),
    KEY `ix_pred_direction` (`direction`, `confidence`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `roles` (
    `id` INT NOT NULL AUTO_INCREMENT,
    `code` VARCHAR(30) NOT NULL,
    `name` VARCHAR(50) NOT NULL,
    `description` VARCHAR(200) NULL,
    `created_at` DATETIME NOT NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_roles_code` (`code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `stocks` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `stock_code` VARCHAR(10) NOT NULL,
    `stock_name` VARCHAR(50) NOT NULL,
    `market` VARCHAR(10) NOT NULL,
    `industry_code` VARCHAR(20) NULL,
    `list_date` DATE NULL,
    `status` ENUM('normal','suspended','delisted') NOT NULL,
    `created_at` DATETIME NOT NULL,
    `updated_at` DATETIME NOT NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_stocks_stock_code` (`stock_code`),
    KEY `ix_stocks_industry` (`industry_code`),
    KEY `ix_stocks_market` (`market`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `users` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `feishu_user_id` VARCHAR(64) NULL,
    `feishu_union_id` VARCHAR(64) NULL,
    `username` VARCHAR(50) NULL,
    `password_hash` VARCHAR(200) NULL,
    `name` VARCHAR(100) NOT NULL,
    `email` VARCHAR(200) NULL,
    `avatar_url` VARCHAR(500) NULL,
    `department` VARCHAR(200) NULL,
    `status` ENUM('active','disabled') NOT NULL,
    `last_login_at` DATETIME NULL,
    `created_at` DATETIME NOT NULL,
    `updated_at` DATETIME NOT NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_users_feishu_user_id` (`feishu_user_id`),
    UNIQUE KEY `uq_users_feishu_union_id` (`feishu_union_id`),
    UNIQUE KEY `uq_users_username` (`username`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `user_roles` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `user_id` BIGINT NOT NULL,
    `role_id` INT NOT NULL,
    `granted_by` BIGINT NULL,
    `created_at` DATETIME NOT NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_user_role` (`user_id`, `role_id`),
    CONSTRAINT `fk_user_roles_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE,
    CONSTRAINT `fk_user_roles_role` FOREIGN KEY (`role_id`) REFERENCES `roles` (`id`) ON DELETE CASCADE,
    CONSTRAINT `fk_user_roles_granted_by` FOREIGN KEY (`granted_by`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============================================================================
-- 2026-07-29 / 001 / IPO 监测增加上市板块与预计上市时间
-- 关联代码：app/models/ipo.py
-- ============================================================================

ALTER TABLE ipo_companies ADD COLUMN listing_board VARCHAR(30) NULL COMMENT '上市板块' AFTER exchange;

ALTER TABLE ipo_companies ADD COLUMN expected_listing_date DATE NULL COMMENT '预计上市时间' AFTER listing_board;

-- 当前最新结构 = 000 + 001。

-- ============================================================================
-- 2026-07-29 / 002 / 增加科技与 AI 主题行业基础数据
-- 关联代码：app/data_sources/industry_data.py、scripts/seed_data.py
-- ============================================================================

INSERT INTO `industries` (`code`, `name`, `level`, `parent_code`, `created_at`) VALUES
    ('THEME_ROBOTICS', '机器人', 2, NULL, CURRENT_DATE),
    ('THEME_SPACE', '商业航天', 2, NULL, CURRENT_DATE),
    ('THEME_AI_MEDICAL', 'AI医疗', 2, NULL, CURRENT_DATE),
    ('THEME_AI_GLASSES', 'AI眼镜', 2, NULL, CURRENT_DATE),
    ('THEME_COMPUTING', 'AI算力基础设施', 2, NULL, CURRENT_DATE),
    ('THEME_SEMICONDUCTOR', 'AI芯片与半导体', 2, NULL, CURRENT_DATE),
    ('THEME_AUTONOMOUS', '智能驾驶', 2, NULL, CURRENT_DATE),
    ('THEME_AI_APP', 'AI应用与智能体', 2, NULL, CURRENT_DATE)
ON DUPLICATE KEY UPDATE
    `name` = VALUES(`name`),
    `level` = VALUES(`level`);

-- 当前最新结构与基础分类数据 = 000 + 001 + 002。
-- 后续数据库变更从 003 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-07-30 / 003 / 补充 IPO 受理、上会、招股书和股票简称字段
-- 关联代码：app/models/ipo.py、app/tasks/sync_ipo_data.py
-- 金额约定：ipo_companies.planned_raise 统一存储为亿元。
-- ============================================================================

SET @schema_name = DATABASE();

SET @ddl = IF(
    EXISTS(SELECT 1 FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA = @schema_name AND TABLE_NAME = 'ipo_companies' AND COLUMN_NAME = 'stock_name'),
    'SELECT ''skip ipo_companies.stock_name: already exists''',
    'ALTER TABLE ipo_companies ADD COLUMN stock_name VARCHAR(50) NULL COMMENT ''股票简称'' AFTER company_name'
);
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @ddl = IF(
    EXISTS(SELECT 1 FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA = @schema_name AND TABLE_NAME = 'ipo_companies' AND COLUMN_NAME = 'accepted_date'),
    'SELECT ''skip ipo_companies.accepted_date: already exists''',
    'ALTER TABLE ipo_companies ADD COLUMN accepted_date DATE NULL COMMENT ''受理日期'' AFTER sponsor'
);
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @ddl = IF(
    EXISTS(SELECT 1 FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA = @schema_name AND TABLE_NAME = 'ipo_companies' AND COLUMN_NAME = 'meeting_date'),
    'SELECT ''skip ipo_companies.meeting_date: already exists''',
    'ALTER TABLE ipo_companies ADD COLUMN meeting_date DATE NULL COMMENT ''上会日期'' AFTER accepted_date'
);
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @ddl = IF(
    EXISTS(SELECT 1 FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA = @schema_name AND TABLE_NAME = 'ipo_companies' AND COLUMN_NAME = 'prospectus_url'),
    'SELECT ''skip ipo_companies.prospectus_url: already exists''',
    'ALTER TABLE ipo_companies ADD COLUMN prospectus_url VARCHAR(1000) NULL COMMENT ''招股说明书链接'' AFTER meeting_date'
);
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

-- 旧同步逻辑曾将“拟融资额(元)”直接写入 planned_raise。大于 100 万的值
-- 可判定为元值，转换为亿元；重复执行不会再次命中。
UPDATE `ipo_companies`
SET `planned_raise` = `planned_raise` / 100000000
WHERE `planned_raise` > 1000000;

SET @ddl = NULL;
SET @schema_name = NULL;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003。
-- 后续数据库变更从 004 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-07-30 / 004 / 高风险数据幂等标识与定时任务状态表
-- 关联代码：app/models/high_risk.py、app/models/scheduled_task.py
-- ============================================================================

SET @schema_name = DATABASE();

SET @ddl = IF(
    EXISTS(SELECT 1 FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA = @schema_name AND TABLE_NAME = 'high_risk_companies' AND COLUMN_NAME = 'source_url'),
    'SELECT ''skip high_risk_companies.source_url: already exists''',
    'ALTER TABLE high_risk_companies ADD COLUMN source_url VARCHAR(1000) NULL COMMENT ''原始信息链接'' AFTER source'
);
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @ddl = IF(
    EXISTS(SELECT 1 FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA = @schema_name AND TABLE_NAME = 'high_risk_companies' AND COLUMN_NAME = 'source_key'),
    'SELECT ''skip high_risk_companies.source_key: already exists''',
    'ALTER TABLE high_risk_companies ADD COLUMN source_key VARCHAR(64) NULL COMMENT ''来源事件唯一键'' AFTER source_url'
);
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @ddl = IF(
    EXISTS(SELECT 1 FROM information_schema.STATISTICS
           WHERE TABLE_SCHEMA = @schema_name AND TABLE_NAME = 'high_risk_companies' AND INDEX_NAME = 'ux_hrc_source_key'),
    'SELECT ''skip ux_hrc_source_key: already exists''',
    'CREATE UNIQUE INDEX ux_hrc_source_key ON high_risk_companies (source_key)'
);
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

CREATE TABLE IF NOT EXISTS `scheduled_tasks` (
    `id` INT NOT NULL AUTO_INCREMENT,
    `job_id` VARCHAR(64) NOT NULL,
    `task_name` VARCHAR(100) NOT NULL,
    `task_content` VARCHAR(500) NOT NULL,
    `schedule_text` VARCHAR(100) NOT NULL,
    `enabled` BOOLEAN NOT NULL,
    `last_started_at` DATETIME NULL,
    `last_finished_at` DATETIME NULL,
    `last_status` VARCHAR(20) NULL,
    `last_result` TEXT NULL,
    `last_error` TEXT NULL,
    `next_run_time` DATETIME NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_scheduled_tasks_job_id` (`job_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET @ddl = NULL;
SET @schema_name = NULL;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004。
-- 后续数据库变更从 005 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-02 / 005 / 高风险记录区分公司全称与股票简称
-- 关联代码：app/models/high_risk.py、app/tasks/sync_high_risk.py
-- 执行顺序：新增字段 -> 用历史公司名称初始化股票简称。
-- ============================================================================

SET @schema_name = DATABASE();

SET @ddl = IF(
    EXISTS(SELECT 1 FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA = @schema_name AND TABLE_NAME = 'high_risk_companies' AND COLUMN_NAME = 'stock_name'),
    'SELECT ''skip high_risk_companies.stock_name: already exists''',
    'ALTER TABLE high_risk_companies ADD COLUMN stock_name VARCHAR(50) NULL COMMENT ''股票简称（保留ST/*ST等交易简称）'' AFTER company_name'
);
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

-- 历史数据此前只有 company_name，先无损复制为股票简称；后续同步会在公司资料源
-- 可用时逐步把 company_name 更新为法定公司全称。重复执行不会覆盖已补充的简称。
UPDATE `high_risk_companies`
SET `stock_name` = `company_name`
WHERE `stock_name` IS NULL OR `stock_name` = '';

SET @ddl = NULL;
SET @schema_name = NULL;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005。
-- 后续数据库变更从 006 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-02 / 006 / 补充存量高风险记录的事实说明
-- 关联业务：高风险监测列表风险原因展示。
-- 仅扩充原有说明，不改变风险分类、等级、日期和状态；条件保证重复执行安全。
-- ============================================================================

UPDATE `high_risk_companies`
SET `risk_reason` = CONCAT(
    `company_name`, '于 ', DATE_FORMAT(`discovered_at`, '%Y-%m-%d'), ' 披露《', `risk_reason`,
    '》，系统据公告标题识别为', `risk_type`, '风险；具体事实、责任主体及处理结果请以公告正文为准。'
)
WHERE `source` = '巨潮资讯'
  AND `risk_reason` NOT LIKE '%系统据公告标题识别为%';

UPDATE `high_risk_companies`
SET `risk_reason` = CONCAT(
    COALESCE(NULLIF(`stock_name`, ''), `company_name`), '（', `stock_code`, '）于 ',
    DATE_FORMAT(`discovered_at`, '%Y-%m-%d'),
    ' 被数据源列入交易所 ST/*ST 风险警示名单；该状态表示公司存在退市风险警示或其他风险警示，具体触发原因以公司及交易所公告为准。'
)
WHERE `risk_type` = 'ST风险警示'
  AND `risk_reason` NOT LIKE '%具体触发原因以公司及交易所公告为准%';

UPDATE `high_risk_companies`
SET `risk_reason` = CONCAT(
    COALESCE(NULLIF(`stock_name`, ''), `company_name`), '（', `stock_code`, '）记录的终止或暂停上市日期为 ',
    DATE_FORMAT(`discovered_at`, '%Y-%m-%d'),
    '；该证券已不处于正常上市交易状态，具体退市原因以交易所公告为准。'
)
WHERE `risk_type` = '退市'
  AND `risk_reason` NOT LIKE '%具体退市原因以交易所公告为准%';

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006。
-- 后续数据库变更从 007 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-02 / 007 / 公司分析、用户关注与系统配置
-- 关联代码：app/models/company_analysis.py
-- 执行顺序：共享公司 -> 多交易所上市记录 -> 用户私有关注 -> 系统配置。
-- ============================================================================

CREATE TABLE IF NOT EXISTS `analyzed_companies` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `company_name` VARCHAR(200) NOT NULL,
    `core_business` TEXT NULL,
    `industry_position` TEXT NULL,
    `risk_info` TEXT NULL,
    `ai_estimated_valuation` DECIMAL(18,2) NULL COMMENT 'AI预计估值，亿元人民币',
    `recent_positive` TEXT NULL,
    `recent_negative` TEXT NULL,
    `ai_model` VARCHAR(100) NULL,
    `ai_updated_at` DATETIME NULL,
    `created_at` DATETIME NOT NULL,
    `updated_at` DATETIME NOT NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_analyzed_companies_name` (`company_name`),
    KEY `ix_ac_name` (`company_name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `company_listings` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `company_id` BIGINT NOT NULL,
    `stock_code` VARCHAR(20) NULL,
    `stock_name` VARCHAR(100) NULL,
    `exchange` VARCHAR(50) NOT NULL,
    `listing_status` VARCHAR(20) NOT NULL,
    `dynamic_pe` DECIMAL(12,4) NULL,
    `dynamic_pb` DECIMAL(12,4) NULL,
    `current_market_cap` DECIMAL(18,2) NULL COMMENT '当前市值，亿元人民币',
    `current_price` DECIMAL(18,4) NULL,
    `ai_estimated_price` DECIMAL(18,4) NULL,
    `created_at` DATETIME NOT NULL,
    `updated_at` DATETIME NOT NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_company_listing_exchange_code` (`exchange`, `stock_code`),
    KEY `ix_cl_company` (`company_id`),
    CONSTRAINT `fk_cl_company` FOREIGN KEY (`company_id`) REFERENCES `analyzed_companies` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `company_watches` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `user_id` BIGINT NOT NULL,
    `company_id` BIGINT NOT NULL,
    `personal_note` TEXT NULL,
    `created_at` DATETIME NOT NULL,
    `updated_at` DATETIME NOT NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_company_watch_user_company` (`user_id`, `company_id`),
    CONSTRAINT `fk_cw_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE,
    CONSTRAINT `fk_cw_company` FOREIGN KEY (`company_id`) REFERENCES `analyzed_companies` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `system_configs` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `config_key` VARCHAR(100) NOT NULL,
    `config_value` TEXT NULL,
    `encrypted` VARCHAR(10) NOT NULL DEFAULT 'false',
    `updated_by` BIGINT NULL,
    `created_at` DATETIME NOT NULL,
    `updated_at` DATETIME NOT NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_system_configs_key` (`config_key`),
    CONSTRAINT `fk_sc_updated_by` FOREIGN KEY (`updated_by`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007。
-- 后续数据库变更从 008 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-02 / 008 / 公司分析增加最新信息及更新时间
-- 关联代码：app/models/company_analysis.py、app/tasks/update_unlisted_companies.py
-- ============================================================================

SET @schema_name = DATABASE();

SET @ddl = IF(
    EXISTS(SELECT 1 FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA = @schema_name AND TABLE_NAME = 'analyzed_companies' AND COLUMN_NAME = 'latest_info'),
    'SELECT ''skip analyzed_companies.latest_info: already exists''',
    'ALTER TABLE analyzed_companies ADD COLUMN latest_info TEXT NULL COMMENT ''最新上市进度、公告或市场消息'' AFTER recent_negative'
);
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @ddl = IF(
    EXISTS(SELECT 1 FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA = @schema_name AND TABLE_NAME = 'analyzed_companies' AND COLUMN_NAME = 'latest_info_updated_at'),
    'SELECT ''skip analyzed_companies.latest_info_updated_at: already exists''',
    'ALTER TABLE analyzed_companies ADD COLUMN latest_info_updated_at DATETIME NULL COMMENT ''最新信息更新时间'' AFTER latest_info'
);
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @ddl = NULL;
SET @schema_name = NULL;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008。
-- 后续数据库变更从 009 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-02 / 009 / 公司分析增加受益上市公司信息
-- 关联代码：app/models/company_analysis.py
-- 字段保存 JSON 数组，每项包含 company_name、stock_code、reason。
-- ============================================================================

SET @schema_name = DATABASE();

SET @ddl = IF(
    EXISTS(SELECT 1 FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA = @schema_name AND TABLE_NAME = 'analyzed_companies' AND COLUMN_NAME = 'beneficiary_companies'),
    'SELECT ''skip analyzed_companies.beneficiary_companies: already exists''',
    'ALTER TABLE analyzed_companies ADD COLUMN beneficiary_companies TEXT NULL COMMENT ''受益上市公司及原因JSON数组'' AFTER latest_info_updated_at'
);
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @ddl = NULL;
SET @schema_name = NULL;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009。
-- 后续数据库变更从 010 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-02 / 010 / 公司分析增加自动风险等级
-- 关联代码：app/models/company_analysis.py、app/services/company_analysis_service.py
-- 分级依据风险信息中的明确风险信号；缺失信息保持 NULL（待评估）。
-- ============================================================================

SET @schema_name = DATABASE();

SET @ddl = IF(
    EXISTS(SELECT 1 FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA = @schema_name AND TABLE_NAME = 'analyzed_companies' AND COLUMN_NAME = 'risk_level'),
    'SELECT ''skip analyzed_companies.risk_level: already exists''',
    'ALTER TABLE analyzed_companies ADD COLUMN risk_level VARCHAR(20) NULL COMMENT ''自动风险等级：high/medium/low'' AFTER industry_position'
);
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

UPDATE `analyzed_companies`
SET `risk_level` = CASE
    WHEN `risk_info` IS NULL OR TRIM(`risk_info`) = '' THEN NULL
    WHEN `risk_info` LIKE '%财务造假%' OR `risk_info` LIKE '%重大违法%'
      OR `risk_info` LIKE '%立案调查%' OR `risk_info` LIKE '%退市风险%'
      OR `risk_info` LIKE '%*ST%' OR `risk_info` LIKE '%资不抵债%'
      OR `risk_info` LIKE '%债务违约%' OR `risk_info` LIKE '%破产重整%'
      OR `risk_info` LIKE '%资金占用%' OR `risk_info` LIKE '%欺诈发行%' THEN 'high'
    WHEN `risk_info` LIKE '%监管措施%' OR `risk_info` LIKE '%行政处罚%'
      OR `risk_info` LIKE '%诉讼%' OR `risk_info` LIKE '%仲裁%'
      OR `risk_info` LIKE '%持续亏损%' OR `risk_info` LIKE '%业绩下滑%'
      OR `risk_info` LIKE '%股权质押%' OR `risk_info` LIKE '%现金流%'
      OR `risk_info` LIKE '%减持%' OR `risk_info` LIKE '%审计意见%'
      OR `risk_info` LIKE '%经营风险%' OR `risk_info` LIKE '%不确定性%' THEN 'medium'
    ELSE 'low'
END;

SET @ddl = NULL;
SET @schema_name = NULL;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010。
-- 后续数据库变更从 011 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-02 / 011 / 公司 AI 助手切换 DeepSeek V4 Flash 原生联网搜索
-- 关联代码：app/services/company_ai_service.py、app/services/system_config_service.py
-- 保留历史 Tavily 配置记录以支持回滚，不再由当前代码读取。
-- ============================================================================

INSERT INTO `system_configs` (`config_key`, `config_value`, `encrypted`, `created_at`, `updated_at`)
VALUES ('ai_model', 'deepseek-v4-flash', 'false', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
ON DUPLICATE KEY UPDATE
    `config_value` = VALUES(`config_value`),
    `encrypted` = 'false',
    `updated_at` = CURRENT_TIMESTAMP;

INSERT INTO `system_configs` (`config_key`, `config_value`, `encrypted`, `created_at`, `updated_at`)
VALUES ('web_search_provider', 'deepseek', 'false', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
ON DUPLICATE KEY UPDATE
    `config_value` = VALUES(`config_value`),
    `encrypted` = 'false',
    `updated_at` = CURRENT_TIMESTAMP;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011。
-- 后续数据库变更从 012 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-02 / 012 / 上市公司增加 AI 目标股价理由
-- 关联代码：app/models/company_analysis.py、app/services/company_analysis_service.py
-- 理由按上市地点保存，与各交易所的未来1月 AI 目标股价一一对应。
-- ============================================================================

SET @schema_name = DATABASE();

SET @ddl = IF(
    EXISTS(SELECT 1 FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA = @schema_name AND TABLE_NAME = 'company_listings' AND COLUMN_NAME = 'ai_target_reason'),
    'SELECT ''skip company_listings.ai_target_reason: already exists''',
    'ALTER TABLE company_listings ADD COLUMN ai_target_reason TEXT NULL COMMENT ''未来1月AI目标股价的推导理由'' AFTER ai_estimated_price'
);
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @ddl = NULL;
SET @schema_name = NULL;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012。
-- 后续数据库变更从 013 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-02 / 013 / 未上市公司增加 IPO 阶段
-- 关联代码：app/models/company_analysis.py、app/tasks/update_unlisted_companies.py
-- IPO 阶段是公司共享研究信息，由每日 AI 联网任务持续更新。
-- ============================================================================

SET @schema_name = DATABASE();

SET @ddl = IF(
    EXISTS(SELECT 1 FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA = @schema_name AND TABLE_NAME = 'analyzed_companies' AND COLUMN_NAME = 'ipo_stage'),
    'SELECT ''skip analyzed_companies.ipo_stage: already exists''',
    'ALTER TABLE analyzed_companies ADD COLUMN ipo_stage VARCHAR(100) NULL COMMENT ''未上市公司当前IPO阶段'' AFTER latest_info_updated_at'
);
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @ddl = NULL;
SET @schema_name = NULL;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013。
-- 后续数据库变更从 014 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-02 / 014 / 统一定时任务执行时间
-- 关联代码：app/tasks/scheduler.py
-- 上午任务统一为 07:30，下午任务统一为 20:00；next_run_time 由调度器启动后重算。
-- ============================================================================

UPDATE `scheduled_tasks`
SET `schedule_text` = CASE
        WHEN `job_id` IN ('sync_ipo', 'sync_high_risk', 'update_unlisted_companies',
                          'update_listed_companies', 'sync_stock_list')
            THEN CASE WHEN `job_id` = 'update_listed_companies' THEN '交易日 07:30' ELSE '每天 07:30' END
        WHEN `job_id` IN ('sync_daily_quotes', 'run_predictions', 'run_industry_analysis')
            THEN '周一至周五 20:00'
        ELSE `schedule_text`
    END,
    `next_run_time` = NULL
WHERE `job_id` IN (
    'sync_ipo', 'sync_high_risk', 'update_unlisted_companies', 'update_listed_companies',
    'sync_stock_list', 'sync_daily_quotes', 'run_predictions', 'run_industry_analysis'
);

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014。
-- 后续数据库变更从 015 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-02 / 015 / 上午定时任务调整为 08:00
-- 关联代码：app/tasks/scheduler.py
-- 下午任务继续保持 20:00；next_run_time 由调度器启动后重算。
-- ============================================================================

UPDATE `scheduled_tasks`
SET `schedule_text` = CASE
        WHEN `job_id` = 'update_listed_companies' THEN '交易日 08:00'
        ELSE '每天 08:00'
    END,
    `next_run_time` = NULL
WHERE `job_id` IN (
    'sync_ipo', 'sync_high_risk', 'update_unlisted_companies',
    'update_listed_companies', 'sync_stock_list'
);

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015。
-- 后续数据库变更从 016 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-02 / 016 / AI 个股预测字段与指数预测配置
-- 关联代码：app/models/prediction.py、app/tasks/run_predictions.py
-- 执行顺序：扩展个股记录 -> 指数配置 -> 指数预测历史。
-- ============================================================================

SET @schema_name = DATABASE();

SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='predictions' AND COLUMN_NAME='opening_price'),
    'SELECT ''skip predictions.opening_price''', 'ALTER TABLE predictions ADD COLUMN opening_price DECIMAL(18,4) NULL COMMENT ''预测参考开盘价'' AFTER is_correct');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='predictions' AND COLUMN_NAME='predicted_price_min'),
    'SELECT ''skip predictions.predicted_price_min''', 'ALTER TABLE predictions ADD COLUMN predicted_price_min DECIMAL(18,4) NULL COMMENT ''预估股价下限'' AFTER opening_price');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='predictions' AND COLUMN_NAME='predicted_price_max'),
    'SELECT ''skip predictions.predicted_price_max''', 'ALTER TABLE predictions ADD COLUMN predicted_price_max DECIMAL(18,4) NULL COMMENT ''预估股价上限'' AFTER predicted_price_min');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='predictions' AND COLUMN_NAME='ai_model'),
    'SELECT ''skip predictions.ai_model''', 'ALTER TABLE predictions ADD COLUMN ai_model VARCHAR(100) NULL COMMENT ''生成预测的AI模型'' AFTER predicted_price_max');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

CREATE TABLE IF NOT EXISTS `prediction_indices` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `index_code` VARCHAR(30) NOT NULL,
    `index_name` VARCHAR(100) NOT NULL,
    `enabled` BOOLEAN NOT NULL DEFAULT TRUE,
    `created_at` DATETIME NOT NULL,
    `updated_at` DATETIME NOT NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_prediction_indices_code` (`index_code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `index_predictions` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `index_id` BIGINT NOT NULL,
    `index_name` VARCHAR(100) NOT NULL,
    `prediction_date` DATE NOT NULL,
    `target_date` DATE NOT NULL,
    `opening_value` DECIMAL(18,4) NULL,
    `direction` VARCHAR(20) NOT NULL,
    `predicted_change_min` DECIMAL(8,2) NULL,
    `predicted_change_max` DECIMAL(8,2) NULL,
    `predicted_value_min` DECIMAL(18,4) NULL,
    `predicted_value_max` DECIMAL(18,4) NULL,
    `confidence` VARCHAR(20) NOT NULL,
    `confidence_score` DECIMAL(5,4) NULL,
    `reasons` JSON NULL,
    `risk_note` VARCHAR(500) NULL,
    `is_correct` INT NULL,
    `ai_model` VARCHAR(100) NULL,
    `created_at` DATETIME NOT NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_index_pred_date` (`index_id`, `prediction_date`),
    KEY `ix_index_pred_target` (`target_date`),
    CONSTRAINT `fk_index_prediction_index` FOREIGN KEY (`index_id`) REFERENCES `prediction_indices` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET @ddl = NULL;
SET @schema_name = NULL;

UPDATE `scheduled_tasks`
SET `task_content` = '调用AI助手联网预测公司分析中的上市公司及页面已配置指数'
WHERE `job_id` = 'run_predictions';

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016。
-- 后续数据库变更从 017 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-03 / 017 / 次日走势预测调整为每天 08:00
-- 关联代码：app/tasks/scheduler.py
-- 非交易日由任务内部跳过；next_run_time 由调度器启动后重算。
-- ============================================================================

UPDATE `scheduled_tasks`
SET `schedule_text` = '每天 08:00',
    `next_run_time` = NULL
WHERE `job_id` = 'run_predictions';

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016 + 017。
-- 后续数据库变更从 018 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-03 / 018 / 预测结果错误原因与晚间复盘任务
-- 关联代码：app/tasks/evaluate_predictions.py、app/models/prediction.py
-- 每天 20:00 联网核验到期预测；错误时结合原 AI 理由生成复盘原因。
-- ============================================================================

SET @schema_name = DATABASE();

SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='predictions' AND COLUMN_NAME='prediction_error_reason'),
    'SELECT ''skip predictions.prediction_error_reason''', 'ALTER TABLE predictions ADD COLUMN prediction_error_reason TEXT NULL COMMENT ''结合原AI理由生成的预测错误原因'' AFTER ai_model');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='index_predictions' AND COLUMN_NAME='prediction_error_reason'),
    'SELECT ''skip index_predictions.prediction_error_reason''', 'ALTER TABLE index_predictions ADD COLUMN prediction_error_reason TEXT NULL COMMENT ''结合原AI理由生成的预测错误原因'' AFTER ai_model');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @ddl = NULL;
SET @schema_name = NULL;

INSERT INTO `scheduled_tasks` (`job_id`, `task_name`, `task_content`, `schedule_text`, `enabled`)
VALUES ('evaluate_predictions', '预测结果复盘', '联网核验个股和指数实际走势，预测错误时结合AI预测理由分析错误原因', '每天 20:00', TRUE)
ON DUPLICATE KEY UPDATE
    `task_name` = VALUES(`task_name`), `task_content` = VALUES(`task_content`),
    `schedule_text` = VALUES(`schedule_text`), `enabled` = TRUE;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016 + 017 + 018。
-- 后续数据库变更从 019 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-03 / 019 / AI知识库
-- 关联代码：app/models/ai_knowledge.py、app/services/ai_knowledge_service.py
-- 保存人工经验与预测失败自动复盘经验，供后续分析和预测读取。
-- ============================================================================

CREATE TABLE IF NOT EXISTS `ai_knowledge` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `title` VARCHAR(200) NOT NULL,
    `category` VARCHAR(50) NOT NULL,
    `applicable_scope` VARCHAR(30) NOT NULL,
    `content` TEXT NOT NULL,
    `failure_reason` TEXT NULL,
    `optimization` TEXT NULL,
    `source_type` VARCHAR(30) NOT NULL,
    `related_type` VARCHAR(30) NULL,
    `related_id` BIGINT NULL,
    `status` VARCHAR(20) NOT NULL,
    `created_by` BIGINT NULL,
    `created_at` DATETIME NOT NULL,
    `updated_at` DATETIME NOT NULL,
    PRIMARY KEY (`id`),
    KEY `ix_ai_knowledge_scope_status` (`applicable_scope`, `status`),
    KEY `ix_ai_knowledge_source` (`source_type`),
    UNIQUE KEY `uq_ai_knowledge_iteration` (`source_type`, `related_type`, `related_id`),
    CONSTRAINT `fk_ai_knowledge_created_by` FOREIGN KEY (`created_by`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016 + 017 + 018 + 019。
-- 后续数据库变更从 020 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-04 / 020 / 今日走势预测与每日结果分析
-- 关联代码：app/tasks/run_predictions.py、app/tasks/evaluate_predictions.py
-- 08:00预测当天走势；20:00更新实际结果、正确性及AI结果分析。
-- ============================================================================

SET @schema_name = DATABASE();
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='predictions' AND COLUMN_NAME='prediction_result_analysis'),
    'SELECT ''skip predictions.prediction_result_analysis''', 'ALTER TABLE predictions ADD COLUMN prediction_result_analysis TEXT NULL COMMENT ''每日预测实际结果分析'' AFTER prediction_error_reason');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='index_predictions' AND COLUMN_NAME='prediction_result_analysis'),
    'SELECT ''skip index_predictions.prediction_result_analysis''', 'ALTER TABLE index_predictions ADD COLUMN prediction_result_analysis TEXT NULL COMMENT ''每日预测实际结果分析'' AFTER prediction_error_reason');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = NULL;
SET @schema_name = NULL;

UPDATE `scheduled_tasks`
SET `task_name` = '今日走势预测',
    `task_content` = '每天为公司分析中的上市公司及页面已配置指数生成一条今日AI联网预测',
    `schedule_text` = '每天 08:00'
WHERE `job_id` = 'run_predictions';

UPDATE `scheduled_tasks`
SET `task_content` = '每天更新个股和指数预测结果及结果分析，错误时结合AI预测理由分析原因'
WHERE `job_id` = 'evaluate_predictions';

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016 + 017 + 018 + 019 + 020。
-- 后续数据库变更从 021 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-04 / 021 / 行业 AI 潜力 TOP5 分析
-- 关联代码：app/models/industry.py、app/services/industry_ai_service.py
-- 保存用户触发的 DeepSeek 联网行业分析；同一行业、日期、股票保持唯一。
-- ============================================================================

CREATE TABLE IF NOT EXISTS `industry_ai_analyses` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `industry_code` VARCHAR(20) NOT NULL,
    `industry_name` VARCHAR(50) NOT NULL,
    `analysis_date` DATE NOT NULL,
    `rank_in_industry` SMALLINT NOT NULL,
    `company_name` VARCHAR(200) NOT NULL,
    `stock_code` VARCHAR(20) NOT NULL,
    `exchange` VARCHAR(50) NULL,
    `selection_reason` TEXT NOT NULL,
    `profit_model` TEXT NULL,
    `industry_position` TEXT NULL,
    `core_moat` TEXT NULL,
    `current_price` DECIMAL(18,4) NULL,
    `current_market_cap` DECIMAL(18,2) NULL COMMENT '亿元人民币',
    `estimated_price_min_1y` DECIMAL(18,4) NULL,
    `estimated_price_max_1y` DECIMAL(18,4) NULL,
    `price_date` DATE NULL,
    `risk_note` TEXT NULL,
    `sources_json` TEXT NULL,
    `ai_model` VARCHAR(100) NOT NULL,
    `created_at` DATETIME NOT NULL,
    `updated_at` DATETIME NOT NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_industry_ai_date_stock` (`industry_code`, `analysis_date`, `stock_code`),
    KEY `ix_industry_ai_code_date_rank` (`industry_code`, `analysis_date`, `rank_in_industry`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016 + 017 + 018 + 019 + 020 + 021。
-- 后续数据库变更从 022 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-04 / 022 / 行业 TOP5 扩展至全球上市及未上市公司
-- 关联代码：app/models/industry.py、app/services/industry_ai_service.py
-- 股票代码改为可空；新增稳定公司身份键，用于同一行业分析批次内去重。
-- 执行顺序：新增身份键 -> 回填历史数据 -> 放宽股票代码 -> 建立唯一索引。
-- ============================================================================

SET @schema_name = DATABASE();
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='industry_ai_analyses' AND COLUMN_NAME='company_identity'),
    'SELECT ''skip industry_ai_analyses.company_identity''',
    'ALTER TABLE industry_ai_analyses ADD COLUMN company_identity VARCHAR(255) NULL AFTER company_name');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

UPDATE `industry_ai_analyses`
SET `company_identity` = CASE
    WHEN `stock_code` IS NOT NULL AND `stock_code` <> '' THEN CONCAT('stock:', COALESCE(`exchange`, ''), ':', `stock_code`)
    ELSE CONCAT('company:', LOWER(`company_name`))
END
WHERE `company_identity` IS NULL OR `company_identity` = '';

ALTER TABLE `industry_ai_analyses`
    MODIFY COLUMN `company_identity` VARCHAR(255) NOT NULL,
    MODIFY COLUMN `stock_code` VARCHAR(20) NULL;

SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='industry_ai_analyses' AND INDEX_NAME='uq_industry_ai_date_identity'),
    'SELECT ''skip uq_industry_ai_date_identity''',
    'CREATE UNIQUE INDEX uq_industry_ai_date_identity ON industry_ai_analyses (industry_code, analysis_date, company_identity)');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = NULL;
SET @schema_name = NULL;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016 + 017 + 018 + 019 + 020 + 021 + 022。
-- 后续数据库变更从 023 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-04 / 023 / 基金分析与公司持仓关联
-- 关联代码：app/models/fund.py、app/tasks/sync_funds.py、app/services/fund_service.py
-- 执行顺序：基金主表 -> 持仓快照 -> 调仓记录 -> 定时任务定义。
-- ============================================================================
CREATE TABLE IF NOT EXISTS `equity_funds` (
 `id` BIGINT NOT NULL AUTO_INCREMENT, `fund_code` VARCHAR(40) NOT NULL, `fund_name` VARCHAR(200) NOT NULL,
 `market` VARCHAR(20) NOT NULL, `currency` VARCHAR(20) NULL, `latest_nav_date` DATE NULL,
 `return_6m` DECIMAL(12,4) NULL, `return_since_inception` DECIMAL(12,4) NULL,
 `fund_scale` DECIMAL(18,4) NULL COMMENT '亿元', `established_at` DATE NULL,
 `latest_rebalance_at` DATE NULL, `rebalance_rhythm` VARCHAR(100) NULL,
 `source` VARCHAR(100) NOT NULL DEFAULT '东方财富/天天基金', `source_updated_at` DATETIME NULL,
 `created_at` DATETIME NOT NULL, `updated_at` DATETIME NOT NULL,
 PRIMARY KEY (`id`), UNIQUE KEY `uq_equity_fund_market_code` (`market`,`fund_code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE IF NOT EXISTS `fund_holdings` (
 `id` BIGINT NOT NULL AUTO_INCREMENT, `fund_id` BIGINT NOT NULL, `report_period` VARCHAR(50) NOT NULL,
 `stock_code` VARCHAR(30) NOT NULL, `stock_name` VARCHAR(200) NULL, `holding_ratio` DECIMAL(10,4) NULL,
 `shares_10k` DECIMAL(18,4) NULL, `market_value_10k` DECIMAL(18,4) NULL,
 `created_at` DATETIME NOT NULL, `updated_at` DATETIME NOT NULL, PRIMARY KEY (`id`),
 UNIQUE KEY `uq_fund_holding_period_stock` (`fund_id`,`report_period`,`stock_code`), KEY `ix_fund_holding_stock` (`stock_code`),
 CONSTRAINT `fk_fund_holding_fund` FOREIGN KEY (`fund_id`) REFERENCES `equity_funds` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE IF NOT EXISTS `fund_adjustments` (
 `id` BIGINT NOT NULL AUTO_INCREMENT, `fund_id` BIGINT NOT NULL, `report_period` VARCHAR(50) NOT NULL,
 `stock_code` VARCHAR(30) NOT NULL, `stock_name` VARCHAR(200) NULL, `action` VARCHAR(20) NOT NULL,
 `ratio_change` DECIMAL(10,4) NULL, `current_ratio` DECIMAL(10,4) NULL,
 `created_at` DATETIME NOT NULL, `updated_at` DATETIME NOT NULL, PRIMARY KEY (`id`),
 UNIQUE KEY `uq_fund_adjust_period_stock_action` (`fund_id`,`report_period`,`stock_code`,`action`), KEY `ix_fund_adjust_stock` (`stock_code`),
 CONSTRAINT `fk_fund_adjust_fund` FOREIGN KEY (`fund_id`) REFERENCES `equity_funds` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
INSERT INTO `scheduled_tasks` (`job_id`,`task_name`,`task_content`,`schedule_text`,`enabled`)
VALUES ('sync_equity_funds','基金分析更新','同步A股及港股股票型基金、最新持仓与调仓变化','每天 08:00',TRUE)
ON DUPLICATE KEY UPDATE `task_name`=VALUES(`task_name`),`task_content`=VALUES(`task_content`),`schedule_text`=VALUES(`schedule_text`),`enabled`=TRUE;
-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016 + 017 + 018 + 019 + 020 + 021 + 022 + 023。
-- 后续数据库变更从 024 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-05 / 024 / 修复上市公司错误未上市状态
-- 关联代码：app/services/company_analysis_service.py
-- 交易所明确且不为“未上市”的记录统一修复为 listed，恢复股票代码及行情展示。
-- ============================================================================
UPDATE `company_listings`
SET `listing_status` = 'listed'
WHERE `exchange` IS NOT NULL
  AND `exchange` <> ''
  AND `exchange` <> '未上市'
  AND `listing_status` <> 'listed';

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016 + 017 + 018 + 019 + 020 + 021 + 022 + 023 + 024。
-- 后续数据库变更从 025 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-05 / 025 / 公司流通市值与基金持仓占比
-- 关联代码：app/models/company_analysis.py、app/tasks/sync_stock_data.py、app/services/fund_service.py
-- 新增流通市值（亿元），股票列表同步时从A股实时行情更新总市值与流通市值。
-- ============================================================================
SET @schema_name = DATABASE();
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='company_listings' AND COLUMN_NAME='circulating_market_cap'),
    'SELECT ''skip company_listings.circulating_market_cap''',
    'ALTER TABLE company_listings ADD COLUMN circulating_market_cap DECIMAL(18,2) NULL COMMENT ''流通市值，亿元人民币'' AFTER current_market_cap');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = NULL;
SET @schema_name = NULL;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016 + 017 + 018 + 019 + 020 + 021 + 022 + 023 + 024 + 025。
-- 后续数据库变更从 026 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-05 / 026 / 全市场股票总市值与流通市值
-- 关联代码：app/models/stock.py、app/tasks/sync_stock_data.py、app/services/fund_service.py
-- 股票列表任务从A股实时行情更新，持仓股分析按股票代码回退关联该表。
-- ============================================================================
SET @schema_name = DATABASE();
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='stocks' AND COLUMN_NAME='total_market_cap'),
    'SELECT ''skip stocks.total_market_cap''', 'ALTER TABLE stocks ADD COLUMN total_market_cap DECIMAL(18,2) NULL COMMENT ''总市值，亿元人民币'' AFTER list_date');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='stocks' AND COLUMN_NAME='circulating_market_cap'),
    'SELECT ''skip stocks.circulating_market_cap''', 'ALTER TABLE stocks ADD COLUMN circulating_market_cap DECIMAL(18,2) NULL COMMENT ''流通市值，亿元人民币'' AFTER total_market_cap');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = NULL;
SET @schema_name = NULL;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016 + 017 + 018 + 019 + 020 + 021 + 022 + 023 + 024 + 025 + 026。
-- 后续数据库变更从 027 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-05 / 027 / 基金类型与指数、场内基金覆盖
-- 关联代码：app/models/fund.py、app/tasks/sync_funds.py、app/services/fund_service.py
-- 新增基金类型；历史基金按市场回填。同步任务扩展至指数型、ETF/LOF等场内基金，
-- 同一内地基金按市场和基金代码复用主记录，避免持仓市值重复累计。
-- ============================================================================
SET @schema_name = DATABASE();
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='equity_funds' AND COLUMN_NAME='fund_type'),
    'SELECT ''skip equity_funds.fund_type''',
    'ALTER TABLE equity_funds ADD COLUMN fund_type VARCHAR(50) NULL COMMENT ''股票型、指数型、ETF、LOF等基金分类'' AFTER market');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

UPDATE `equity_funds`
SET `fund_type` = CASE WHEN `market` = '港股基金' THEN '港股基金' ELSE '股票型' END
WHERE `fund_type` IS NULL OR `fund_type` = '';

UPDATE `scheduled_tasks`
SET `task_content` = '同步股票型、指数型、场内及港股基金的最新公开持仓与调仓变化',
    `schedule_text` = '每天 08:00'
WHERE `job_id` = 'sync_equity_funds';
SET @ddl = NULL;
SET @schema_name = NULL;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016 + 017 + 018 + 019 + 020 + 021 + 022 + 023 + 024 + 025 + 026 + 027。
-- 后续数据库变更从 028 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-05 / 028 / 手机号注册
-- 关联代码：app/models/user.py、app/services/auth_service.py、app/routers/auth.py
-- 用户表新增唯一手机号；注册账号由服务端固定授予普通用户角色。
-- ============================================================================
SET @schema_name = DATABASE();
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='users' AND COLUMN_NAME='mobile'),
    'SELECT ''skip users.mobile''',
    'ALTER TABLE users ADD COLUMN mobile VARCHAR(20) NULL COMMENT ''注册手机号'' AFTER username');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='users' AND INDEX_NAME='ux_users_mobile'),
    'SELECT ''skip ux_users_mobile''',
    'CREATE UNIQUE INDEX ux_users_mobile ON users (mobile)');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = NULL;
SET @schema_name = NULL;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016 + 017 + 018 + 019 + 020 + 021 + 022 + 023 + 024 + 025 + 026 + 027 + 028。
-- 后续数据库变更从 029 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-05 / 029 / 指数预测实际涨跌
-- 关联代码：app/models/prediction.py、app/tasks/evaluate_predictions.py
-- 个股预测已存在 actual_change；指数预测新增同语义字段，均记录收盘相对开盘涨跌幅。
-- ============================================================================
SET @schema_name = DATABASE();
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='index_predictions' AND COLUMN_NAME='actual_change'),
    'SELECT ''skip index_predictions.actual_change''',
    'ALTER TABLE index_predictions ADD COLUMN actual_change DECIMAL(8,2) NULL COMMENT ''实际收盘相对开盘涨跌幅'' AFTER predicted_change_max');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = NULL;
SET @schema_name = NULL;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016 + 017 + 018 + 019 + 020 + 021 + 022 + 023 + 024 + 025 + 026 + 027 + 028 + 029。
-- 后续数据库变更从 030 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-05 / 030 / 修正实际涨跌口径及张江高科当日数据
-- 关联代码：app/tasks/evaluate_predictions.py、app/services/prediction_ai_service.py
-- actual_change 统一为收盘价相对前收盘价的行情涨跌幅，不再使用收盘价相对开盘价。
-- 修复已按旧口径写入的张江高科 2026-08-05 预测记录。
-- ============================================================================
UPDATE `predictions`
SET `actual_change` = 6.73
WHERE `stock_code` = '600895'
  AND `target_date` = '2026-08-05'
  AND (`actual_change` IS NULL OR ABS(`actual_change` - 7.00) < 0.01);

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016 + 017 + 018 + 019 + 020 + 021 + 022 + 023 + 024 + 025 + 026 + 027 + 028 + 029 + 030。
-- 后续数据库变更从 031 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-05 / 031 / 预测未来一月波动与价格区间
-- 关联代码：app/models/prediction.py、app/tasks/run_predictions.py
-- 个股和指数预测分别保存未来一个月涨跌幅区间及价格/指数点位区间。
-- ============================================================================
SET @schema_name = DATABASE();
SET @table_name = 'predictions';
SET @column_name = 'one_month_change_min';
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME=@table_name AND COLUMN_NAME=@column_name), 'SELECT ''skip predictions.one_month_change_min''', 'ALTER TABLE predictions ADD COLUMN one_month_change_min DECIMAL(8,2) NULL'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @column_name = 'one_month_change_max';
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME=@table_name AND COLUMN_NAME=@column_name), 'SELECT ''skip predictions.one_month_change_max''', 'ALTER TABLE predictions ADD COLUMN one_month_change_max DECIMAL(8,2) NULL'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @column_name = 'one_month_value_min';
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME=@table_name AND COLUMN_NAME=@column_name), 'SELECT ''skip predictions.one_month_value_min''', 'ALTER TABLE predictions ADD COLUMN one_month_value_min DECIMAL(18,4) NULL'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @column_name = 'one_month_value_max';
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME=@table_name AND COLUMN_NAME=@column_name), 'SELECT ''skip predictions.one_month_value_max''', 'ALTER TABLE predictions ADD COLUMN one_month_value_max DECIMAL(18,4) NULL'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @table_name = 'index_predictions';
SET @column_name = 'one_month_change_min';
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME=@table_name AND COLUMN_NAME=@column_name), 'SELECT ''skip index_predictions.one_month_change_min''', 'ALTER TABLE index_predictions ADD COLUMN one_month_change_min DECIMAL(8,2) NULL'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @column_name = 'one_month_change_max';
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME=@table_name AND COLUMN_NAME=@column_name), 'SELECT ''skip index_predictions.one_month_change_max''', 'ALTER TABLE index_predictions ADD COLUMN one_month_change_max DECIMAL(8,2) NULL'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @column_name = 'one_month_value_min';
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME=@table_name AND COLUMN_NAME=@column_name), 'SELECT ''skip index_predictions.one_month_value_min''', 'ALTER TABLE index_predictions ADD COLUMN one_month_value_min DECIMAL(18,4) NULL'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @column_name = 'one_month_value_max';
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME=@table_name AND COLUMN_NAME=@column_name), 'SELECT ''skip index_predictions.one_month_value_max''', 'ALTER TABLE index_predictions ADD COLUMN one_month_value_max DECIMAL(18,4) NULL'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = NULL; SET @column_name = NULL; SET @table_name = NULL; SET @schema_name = NULL;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016 + 017 + 018 + 019 + 020 + 021 + 022 + 023 + 024 + 025 + 026 + 027 + 028 + 029 + 030 + 031。
-- 后续数据库变更从 032 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-06 / 032 / 用户私有置顶与IPO AI受益TOP3
-- 关联代码：app/models/user.py、app/models/ipo.py、app/services/ipo_beneficiary_ai_service.py
-- 新增用户私有置顶配置；IPO受益公司补充持股比例、来源及AI分析信息。
-- 执行顺序：用户置顶表 -> IPO受益字段。
-- ============================================================================
CREATE TABLE IF NOT EXISTS `user_pins` (
    `id` BIGINT NOT NULL AUTO_INCREMENT, `user_id` BIGINT NOT NULL,
    `item_type` VARCHAR(30) NOT NULL, `item_key` VARCHAR(100) NOT NULL,
    `created_at` DATETIME NOT NULL, PRIMARY KEY (`id`),
    UNIQUE KEY `uq_user_pin_item` (`user_id`,`item_type`,`item_key`),
    KEY `ix_user_pin_lookup` (`user_id`,`item_type`),
    CONSTRAINT `fk_user_pin_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET @schema_name = DATABASE();
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='ipo_beneficiaries' AND COLUMN_NAME='holding_ratio'), 'SELECT ''skip ipo_beneficiaries.holding_ratio''', 'ALTER TABLE ipo_beneficiaries ADD COLUMN holding_ratio DECIMAL(8,4) NULL COMMENT ''直接或间接持股比例，百分比'''); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='ipo_beneficiaries' AND COLUMN_NAME='source_url'), 'SELECT ''skip ipo_beneficiaries.source_url''', 'ALTER TABLE ipo_beneficiaries ADD COLUMN source_url VARCHAR(1000) NULL'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='ipo_beneficiaries' AND COLUMN_NAME='ai_model'), 'SELECT ''skip ipo_beneficiaries.ai_model''', 'ALTER TABLE ipo_beneficiaries ADD COLUMN ai_model VARCHAR(100) NULL'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='ipo_beneficiaries' AND COLUMN_NAME='analyzed_at'), 'SELECT ''skip ipo_beneficiaries.analyzed_at''', 'ALTER TABLE ipo_beneficiaries ADD COLUMN analyzed_at DATE NULL'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = NULL; SET @schema_name = NULL;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016 + 017 + 018 + 019 + 020 + 021 + 022 + 023 + 024 + 025 + 026 + 027 + 028 + 029 + 030 + 031 + 032。
-- 后续数据库变更从 033 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-07 / 033 / 交易日前预测与历史快照保护
-- 关联代码：app/tasks/run_predictions.py、app/tasks/scheduler.py
-- 今日走势预测改为交易日07:50；当天已有个股/指数预测时跳过，不覆盖历史快照。
-- ============================================================================
UPDATE `scheduled_tasks`
SET `task_name` = '今日走势预测',
    `task_content` = '仅在交易日开盘前为上市公司及已配置指数生成一条不可覆盖的AI预测快照',
    `schedule_text` = '交易日 07:50'
WHERE `job_id` = 'run_predictions';

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016 + 017 + 018 + 019 + 020 + 021 + 022 + 023 + 024 + 025 + 026 + 027 + 028 + 029 + 030 + 031 + 032 + 033。
-- 后续数据库变更从 034 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-09 / 034 / 行业TOP5国内受益上市公司
-- 关联代码：app/models/industry.py、app/services/industry_ai_service.py
-- 每家行业潜力公司保存其发展良好情景下国内受益最大的TOP3 A股上市公司及原因。
-- ============================================================================
SET @schema_name = DATABASE();
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='industry_ai_analyses' AND COLUMN_NAME='beneficiary_top3_json'),
    'SELECT ''skip industry_ai_analyses.beneficiary_top3_json''',
    'ALTER TABLE industry_ai_analyses ADD COLUMN beneficiary_top3_json TEXT NULL COMMENT ''国内受益TOP3上市公司JSON'' AFTER risk_note');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = NULL; SET @schema_name = NULL;

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016 + 017 + 018 + 019 + 020 + 021 + 022 + 023 + 024 + 025 + 026 + 027 + 028 + 029 + 030 + 031 + 032 + 033 + 034。
-- 后续数据库变更从 035 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-09 / 035 / IPO手动跟踪与置顶公司最新消息
-- 关联代码：app/models/ipo.py、app/services/ipo_tracking_ai_service.py、app/tasks/sync_ipo_data.py
-- 手动添加公司立即联网核实；每日任务更新全部手动跟踪及任一用户置顶公司的上市情况。
-- ============================================================================
SET @schema_name = DATABASE();
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='ipo_companies' AND COLUMN_NAME='latest_news'), 'SELECT ''skip ipo_companies.latest_news''', 'ALTER TABLE ipo_companies ADD COLUMN latest_news TEXT NULL AFTER company_name'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='ipo_companies' AND COLUMN_NAME='latest_news_source_url'), 'SELECT ''skip ipo_companies.latest_news_source_url''', 'ALTER TABLE ipo_companies ADD COLUMN latest_news_source_url VARCHAR(1000) NULL AFTER latest_news'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='ipo_companies' AND COLUMN_NAME='latest_news_updated_at'), 'SELECT ''skip ipo_companies.latest_news_updated_at''', 'ALTER TABLE ipo_companies ADD COLUMN latest_news_updated_at DATETIME NULL AFTER latest_news_source_url'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='ipo_companies' AND COLUMN_NAME='latest_news_ai_model'), 'SELECT ''skip ipo_companies.latest_news_ai_model''', 'ALTER TABLE ipo_companies ADD COLUMN latest_news_ai_model VARCHAR(100) NULL AFTER latest_news_updated_at'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@schema_name AND TABLE_NAME='ipo_companies' AND COLUMN_NAME='manually_tracked'), 'SELECT ''skip ipo_companies.manually_tracked''', 'ALTER TABLE ipo_companies ADD COLUMN manually_tracked BOOLEAN NOT NULL DEFAULT 0 AFTER latest_news_ai_model'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = NULL; SET @schema_name = NULL;

UPDATE `scheduled_tasks`
SET `task_content` = '发现并更新待上市公司；联网刷新全部手动跟踪及用户置顶公司的上市进展和最新消息'
WHERE `job_id` = 'sync_ipo';

-- 当前最新结构与基础分类数据 = 000 + 001 + 002 + 003 + 004 + 005 + 006 + 007 + 008 + 009 + 010 + 011 + 012 + 013 + 014 + 015 + 016 + 017 + 018 + 019 + 020 + 021 + 022 + 023 + 024 + 025 + 026 + 027 + 028 + 029 + 030 + 031 + 032 + 033 + 034 + 035。
-- 后续数据库变更从 036 开始，只能追加在本文件末尾。

-- ============================================================================
-- 2026-08-11 / 036 / 基金持仓·持仓股分析查询性能优化（复合索引）
-- 关联代码：app/services/fund_service.py、app/models/fund.py
-- 为基金持仓股分析页面新增复合索引，消除 latest_change/latest_holding 子查询的全表扫描。
-- ----------------------------------------------------------------------------
SET @ix_01 = IF(EXISTS(SELECT 1 FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='fund_holdings' AND INDEX_NAME='ix_fund_holding_fund_period'), 'SELECT ''skip ix_fund_holding_fund_period''', 'CREATE INDEX ix_fund_holding_fund_period ON fund_holdings (fund_id, report_period)'); PREPARE stmt FROM @ix_01; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ix_02 = IF(EXISTS(SELECT 1 FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='fund_adjustments' AND INDEX_NAME='ix_fund_adjust_fund_stock_period'), 'SELECT ''skip ix_fund_adjust_fund_stock_period''', 'CREATE INDEX ix_fund_adjust_fund_stock_period ON fund_adjustments (fund_id, stock_code, report_period)'); PREPARE stmt FROM @ix_02; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ix_01 = NULL; SET @ix_02 = NULL;

-- ============================================================================
-- 2026-08-11 / 037 / 系统任务计划（待办事项）
-- 关联代码：app/models/task_plan.py、app/services/task_plan_service.py、
--           app/routers/api_task_plan.py、app/templates/admin/task_plans.html
-- 管理员维护的系统共享任务计划，记录任务标题、详情、状态、优先级、计划完成日期
-- 及实际完成时间。仅系统管理入口（admin）可读写，不按用户隔离。
-- ----------------------------------------------------------------------------
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='task_plans'), 'SELECT ''skip task_plans''', 'CREATE TABLE task_plans (
  id INT NOT NULL AUTO_INCREMENT,
  title VARCHAR(200) NOT NULL,
  description TEXT NULL,
  status VARCHAR(20) NOT NULL DEFAULT ''todo'',
  priority VARCHAR(20) NOT NULL DEFAULT ''medium'',
  due_date DATE NULL,
  completed_at DATETIME NULL,
  created_by BIGINT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_tp_status (status),
  KEY ix_tp_priority (priority)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = NULL;

-- ============================================================================
-- 2026-08-13 / 038 / 历史事件：指数调整类别与受影响公司字段
-- 关联代码：app/models/event.py、app/services/event_service.py、
--           app/services/event_ai_service.py、app/routers/api_event.py、
--           app/core/schema_migrations.py（migrate_event_fields）
-- 为"指数调整"新增 category 枚举值 index_adjustment，并新增受影响/重点公司
-- JSON 字段 affected_companies（[{symbol,name,direction,change_pct,period,note}]）。
-- 该迁移同时由启动时 migrate_event_fields() 幂等执行，此处为生产库增量账本。
-- ----------------------------------------------------------------------------
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='historical_events' AND COLUMN_NAME='affected_companies'), 'SELECT ''skip affected_companies''', 'ALTER TABLE historical_events ADD COLUMN affected_companies JSON NULL'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ct = (SELECT COLUMN_TYPE FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='historical_events' AND COLUMN_NAME='category');
SET @ddl = IF(@ct IS NOT NULL AND LOCATE('index_adjustment', @ct) = 0, 'ALTER TABLE historical_events MODIFY COLUMN category ENUM(''macro_economy'',''international'',''domestic_policy'',''market'',''index_adjustment'') NOT NULL', 'SELECT ''skip category enum'''); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = NULL; SET @ct = NULL;

-- ============================================================================
-- 2026-08-13 / 039 / 用户管理：管理员备注字段
-- 关联代码：app/models/user.py（User.admin_note）、app/services/user_service.py、app/routers/api_admin.py、app/templates/admin/users.html
-- 在 users 表新增 admin_note 字段，供管理员在用户管理页面对用户添加内部备注。
-- 通过 information_schema 检查，可重复执行；不影响已有数据，无破坏性。
-- ----------------------------------------------------------------------------
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='users' AND COLUMN_NAME='admin_note'), 'SELECT ''skip admin_note''', 'ALTER TABLE users ADD COLUMN admin_note TEXT NULL COMMENT ''管理员备注''');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = NULL;

-- ----------------------------------------------------------------------------
-- 2026-08-14 / 040 / IPO监测：预估上市时间 + 每日AI进展判断字段
-- 关联代码：app/models/company_analysis.py（AnalyzedCompany.expected_listing_date/latest_progress/latest_progress_reason）、
--           app/models/ipo.py（IPOCompany.latest_progress/latest_progress_reason）、
--           app/core/schema_migrations.py（migrate_ipo_progress_fields）、
--           app/services/company_analysis_service.py、app/services/ipo_tracking_ai_service.py、app/services/dashboard_service.py
-- 说明：
--   1. analyzed_companies 新增 expected_listing_date（预估上市时间）、latest_progress（AI 判断的每日进展结果）、
--      latest_progress_reason（进展判断的简短原因）。
--   2. ipo_companies 新增 latest_progress、latest_progress_reason（expected_listing_date 已存在）。
--   3. 每日一览用 AI 更新预估上市时间并按「方案2」（当日更新时 AI 分析最新信息是否构成新进展），
--      结果回写到 IPO监测 与 未上市公司 两个页面。
-- 均为可空增量列，通过 information_schema 检查，可重复执行；无破坏性。
-- ----------------------------------------------------------------------------
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='analyzed_companies' AND COLUMN_NAME='expected_listing_date'), 'SELECT ''skip ac.expected_listing_date''', 'ALTER TABLE analyzed_companies ADD COLUMN expected_listing_date DATE NULL COMMENT ''预估上市时间''');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='analyzed_companies' AND COLUMN_NAME='latest_progress'), 'SELECT ''skip ac.latest_progress''', 'ALTER TABLE analyzed_companies ADD COLUMN latest_progress VARCHAR(40) NULL COMMENT ''每日AI进展判断：progress/no_progress''');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='analyzed_companies' AND COLUMN_NAME='latest_progress_reason'), 'SELECT ''skip ac.latest_progress_reason''', 'ALTER TABLE analyzed_companies ADD COLUMN latest_progress_reason TEXT NULL COMMENT ''进展判断简短原因''');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='ipo_companies' AND COLUMN_NAME='latest_progress'), 'SELECT ''skip ipo.latest_progress''', 'ALTER TABLE ipo_companies ADD COLUMN latest_progress VARCHAR(40) NULL COMMENT ''每日AI进展判断：progress/no_progress''');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='ipo_companies' AND COLUMN_NAME='latest_progress_reason'), 'SELECT ''skip ipo.latest_progress_reason''', 'ALTER TABLE ipo_companies ADD COLUMN latest_progress_reason TEXT NULL COMMENT ''进展判断简短原因''');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = NULL;


-- ============================================================================
-- 2026-08-15 / 041 / IPO监测：重复公司去重（数据修复 + 防重入）
-- 关联代码：app/analysis/ipo_dedup.py（归一化名称/代码检测已有记录）、
--           app/tasks/sync_ipo_data.py、app/services/ipo_tracking_ai_service.py（入库防重入）、
--           scripts/dedup_ipo_companies.py（存量去重脚本，已执行）
-- 说明：
--   1. 存量重复：ipo_companies 曾含 611 条重复记录（同一公司按归一化名称或非空股票代码
--      归为一组）。已通过 scripts/dedup_ipo_companies.py 清理：保留每组的“幸存”记录，
--      删除其余 611 条；引用表（ipo_beneficiaries、user_pins(ipo)）经核实均指向幸存记录，
--      无需重定向。清理后 ipo_companies 由 5174 行减至 4563 行，重复组 0 个。
--      删除前已备份：backups/ipo_companies_*.json、backups/ipo_beneficiaries_*.json、
--      backups/user_pins_*.json。
--   2. 防重入：批量同步（sync_ipo）与手动新增（add_manual）均改为先按“归一化公司名称
--      或非空股票代码”检测是否已存在，命中即更新而非新建；批量同步另做批内内存去重。
--   3. 本段为纯文档记录（存量修复由 Python 脚本完成后已验证），无新增 DDL。
-- ----------------------------------------------------------------------------

-- ============================================================================
-- 2026-08-15 / 042 / 事件分析：市场事件类别与影响方向字段
-- 关联代码：app/models/event.py（HistoricalEvent.market_direction / category 枚举追加 market_event）、
--           app/core/schema_migrations.py（migrate_event_fields）、
--           app/services/event_service.py、app/services/event_ai_service.py、app/routers/api_event.py
-- 说明：把「历史事件影响分析」页重命名为「事件分析」，拆分「周期事件」与「市场事件」两个页面。
--   市场事件复用 historical_events 表：
--     1. category 枚举追加 market_event（市场事件）——周期事件为其余全部类别；
--     2. 新增可空 market_direction 列，记录市场事件对股票市场的整体影响方向（正向/负向）。
-- 均为可空增量列/枚举扩展，通过 information_schema 检查，可重复执行；无破坏性。
-- ----------------------------------------------------------------------------
SET @ct = (SELECT COLUMN_TYPE FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='historical_events' AND COLUMN_NAME='category');
SET @ddl = IF(@ct IS NOT NULL AND LOCATE('market_event', @ct) = 0, 'ALTER TABLE historical_events MODIFY COLUMN category ENUM(''macro_economy'',''international'',''domestic_policy'',''market'',''index_adjustment'',''market_event'') NOT NULL', 'SELECT ''skip market_event category'''); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='historical_events' AND COLUMN_NAME='market_direction'), 'SELECT ''skip market_direction''', 'ALTER TABLE historical_events ADD COLUMN market_direction VARCHAR(20) NULL COMMENT ''市场事件对股票市场的影响方向：正向/负向'''); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = NULL; SET @ct = NULL;
SET @ddl = NULL; SET @ct = NULL;

-- 2026-08-16 / 043 / 历史经验：股票操作行为准则
-- 关联代码：app/models/trading_rule.py（TradingRule）、
--           app/core/schema_migrations.py（migrate_trading_rules）、
--           app/services/trading_rule_service.py、app/routers/api_trading_rule.py、
--           app/templates/trading_rules/list.html
-- 说明：新增「历史经验」页面，记录股票操作行为准则与原因（仅 admin 维护，普通用户只读）。
--   新建 trading_rules 表：rule(准则), reason(原因), sort_order(排序)；
--   并写入一条内置种子准则。通过 information_schema 检查，可重复执行；无破坏性。
-- ----------------------------------------------------------------------------
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='trading_rules'), 'SELECT ''skip trading_rules''', 'CREATE TABLE trading_rules (id INT NOT NULL AUTO_INCREMENT, rule VARCHAR(500) NOT NULL, reason TEXT NULL, sort_order INT NOT NULL DEFAULT 0, created_by BIGINT NULL, created_at DATETIME NULL, updated_at DATETIME NULL, PRIMARY KEY (id))'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='trading_rules' AND INDEX_NAME='ix_trading_rules_sort_order'), 'SELECT ''skip idx''', 'CREATE INDEX ix_trading_rules_sort_order ON trading_rules (sort_order)'); PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
INSERT INTO trading_rules (rule, reason, sort_order, created_at, updated_at) SELECT * FROM (SELECT '100万以内资金，股票数量控制在3只', '过多反而导致仓位分散，不便于控制单只股票仓位，不能有效利用仓位管理来降低风险。同时过度分散，很难真正赚到钱。', 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP) AS tmp WHERE NOT EXISTS (SELECT 1 FROM trading_rules LIMIT 1);
SET @ddl = NULL;

-- ============================================================================
-- 2026-12-04 / 044 / 定时任务启停与 AI 调用标记
-- 关联：ScheduledTask、task_metadata.py、scheduler.py、migrate_scheduled_task_controls。
-- 先补 uses_ai，再按现有调用链回填；保留管理员已有 enabled 状态，不删除历史执行记录。
-- 是表示任务可能调用大模型（IPO 仅在刷新跟踪公司等条件满足时调用），不是实际 Token 用量。
SET @ddl = IF(EXISTS(SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='scheduled_tasks' AND COLUMN_NAME='uses_ai'), 'SELECT ''skip scheduled_tasks.uses_ai''', 'ALTER TABLE scheduled_tasks ADD COLUMN uses_ai BOOLEAN NOT NULL DEFAULT 0');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
UPDATE scheduled_tasks SET uses_ai = CASE
  WHEN job_id IN ('sync_ipo', 'update_unlisted_companies', 'update_listed_companies', 'run_predictions', 'evaluate_predictions', 'sync_market_top3') THEN 1
  ELSE 0 END
WHERE job_id IN ('sync_ipo', 'sync_high_risk', 'update_unlisted_companies', 'update_listed_companies', 'sync_stock_list', 'sync_daily_quotes', 'run_predictions', 'evaluate_predictions', 'run_industry_analysis', 'sync_equity_funds', 'sync_market_top3');
SET @ddl = NULL;

-- 2026-12-08 / 045 / MCP访问IP配置（复用system_configs，无DDL或数据回填）
-- 关联：MCPAccessService / SystemConfig；config_key=mcp_allowed_ips。
-- config_value为IP/CIDR字符串JSON数组，encrypted=false，updated_by记录保存管理员。
-- 不插入默认记录：记录不存在或显式[]均表示所有IP允许；避免发布时覆盖已有白名单。
-- 管理员页面保存正常业务配置，不是迁移回填；无需执行SQL。回滚保留配置记录。
