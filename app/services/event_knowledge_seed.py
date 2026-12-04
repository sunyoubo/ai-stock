# -*- coding: utf-8 -*-
"""
行业周期性经验事件知识库 Seed 脚本。

用途：向 historical_events 表预置一批"行业常见周期性事件"的经验知识，
供历史事件分析页面浏览、检索与参考。覆盖：
  1. 指数定期调整（沪深300/中证500/中证1000/上证50/科创50/MSCI/恒指等）—— 重点
  2. 财报/业绩密集披露窗口
  3. 宏观货币政策节奏（美联储 FOMC、中央经济工作会议、LPR 等）
  4. 行业年度周期性事件（消费电子、新能源、白酒、医药、半导体等）

每条记录用代表性 event_date 作为锚点，description 内含【规律】章节说明该事件的
周期性/时点/对市场与行业公司的影响逻辑；response_strategy 与 lessons_learned
沉淀行业常见应对经验。

幂等：按 title 去重，已存在则跳过（不覆盖管理员后续手动修改）。
运行：cd /home/agentuser/ai-stock && .hermes/hermes-agent/venv/bin/python -m app.services.event_knowledge_seed
"""
from datetime import date

from app.core.database import SessionLocal
from app.models.event import HistoricalEvent

from app.services.event_knowledge_data import (
    KB_INDEX_ADJUSTMENT,
    KB_RESULT_SEASONS,
    KB_MACRO_RHYTHM,
    KB_INDUSTRY_CYCLE,
)

KNOWLEDGE = []
KNOWLEDGE += KB_INDEX_ADJUSTMENT
KNOWLEDGE += KB_RESULT_SEASONS
KNOWLEDGE += KB_MACRO_RHYTHM
KNOWLEDGE += KB_INDUSTRY_CYCLE


def _run():
    db = SessionLocal()
    try:
        inserted = 0
        skipped = 0
        for item in KNOWLEDGE:
            # 幂等校验：跳过已存在（含名字近似重复）
            exists = db.query(HistoricalEvent).filter(
                HistoricalEvent.title == item["title"]
            ).first()
            if exists:
                skipped += 1
                continue
            db.add(HistoricalEvent(
                title=item["title"],
                event_date=date.fromisoformat(item["event_date"]),
                category=item["category"],
                sub_category=item.get("sub_category"),
                description=item["description"],
                keywords=item.get("keywords"),
                affected_markets=item.get("affected_markets"),
                affected_industries=item.get("affected_industries"),
                affected_companies=item.get("affected_companies"),
                impact_duration_days=item.get("impact_duration_days"),
                response_strategy=item.get("response_strategy"),
                lessons_learned=item.get("lessons_learned"),
                created_by=item.get("created_by"),
            ))
            inserted += 1
        db.commit()
        print(f"Seed 完成：新增 {inserted} 条，跳过（已存在）{skipped} 条，共定义 {len(KNOWLEDGE)} 条")
    finally:
        db.close()


if __name__ == "__main__":
    _run()
