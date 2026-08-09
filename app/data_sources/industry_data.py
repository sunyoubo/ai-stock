"""Industry data from AKShare."""
import logging
from typing import Optional, List

import pandas as pd

logger = logging.getLogger(__name__)

# Shenwan (申万) Level-1 Industries - static data for reliability
SW_INDUSTRIES = [
    ("801010", "农林牧渔"), ("801020", "采掘"), ("801030", "化工"),
    ("801040", "钢铁"), ("801050", "有色金属"), ("801060", "电子"),
    ("801070", "汽车"), ("801080", "家用电器"), ("801090", "食品饮料"),
    ("801100", "纺织服装"), ("801110", "轻工制造"), ("801120", "医药生物"),
    ("801130", "公用事业"), ("801140", "交通运输"), ("801150", "房地产"),
    ("801160", "商业贸易"), ("801170", "休闲服务"), ("801180", "综合"),
    ("801200", "建筑材料"), ("801210", "建筑装饰"), ("801220", "电气设备"),
    ("801230", "国防军工"), ("801710", "计算机"), ("801720", "传媒"),
    ("801730", "通信"), ("801740", "银行"), ("801750", "非银金融"),
    ("801760", "机械设备"), ("801770", "环保"), ("801780", "美容护理"),
    ("801790", "社会服务"), ("801880", "电力设备"), ("801890", "煤炭"),
]

# Technology/AI themes complement the traditional Shenwan taxonomy.  The
# potential score is a transparent, configurable research prior rather than a
# return forecast. source_names map to Eastmoney concept-board names.
TECH_THEME_INDUSTRIES = [
    {
        "code": "THEME_ROBOTICS", "name": "机器人", "level": 2,
        "source_names": ["机器人概念", "人形机器人", "减速器"],
        "potential_score": 92,
        "potential_summary": "具身智能、工业自动化与核心零部件国产化共同驱动，关注量产节奏和成本下降。",
    },
    {
        "code": "THEME_SPACE", "name": "商业航天", "level": 2,
        "source_names": ["商业航天", "卫星导航"],
        "potential_score": 90,
        "potential_summary": "低轨卫星组网、火箭运力和卫星应用进入加速期，订单兑现周期较长。",
    },
    {
        "code": "THEME_AI_MEDICAL", "name": "AI医疗", "level": 2,
        "source_names": ["AI医疗", "医疗信息化"],
        "potential_score": 88,
        "potential_summary": "医学影像、辅助诊断和药物研发场景明确，商业化取决于临床验证与监管准入。",
    },
    {
        "code": "THEME_AI_GLASSES", "name": "AI眼镜", "level": 2,
        "source_names": ["AI眼镜", "智能穿戴"],
        "potential_score": 87,
        "potential_summary": "端侧模型与轻量化硬件推动新交互入口，重点观察销量、续航和应用生态。",
    },
    {
        "code": "THEME_COMPUTING", "name": "AI算力基础设施", "level": 2,
        "source_names": ["算力租赁", "液冷服务器", "CPO概念"],
        "potential_score": 91,
        "potential_summary": "模型训练和推理需求带动服务器、光互联和液冷升级，需关注资本开支周期。",
    },
    {
        "code": "THEME_SEMICONDUCTOR", "name": "AI芯片与半导体", "level": 2,
        "source_names": ["AI芯片", "半导体概念", "先进封装"],
        "potential_score": 90,
        "potential_summary": "算力芯片、先进封装与设备材料国产化空间较大，同时具有较强周期波动。",
    },
    {
        "code": "THEME_AUTONOMOUS", "name": "智能驾驶", "level": 2,
        "source_names": ["无人驾驶", "车联网", "激光雷达"],
        "potential_score": 86,
        "potential_summary": "高阶辅助驾驶渗透率提升，核心变量是法规、成本和责任边界。",
    },
    {
        "code": "THEME_AI_APP", "name": "AI应用与智能体", "level": 2,
        "source_names": ["AIGC概念", "ChatGPT概念", "多模态AI"],
        "potential_score": 89,
        "potential_summary": "企业服务与内容生产正在落地，需重点验证付费意愿、留存和推理成本。",
    },
]

TECH_THEME_BY_CODE = {item["code"]: item for item in TECH_THEME_INDUSTRIES}


def get_sw_industries() -> List[dict]:
    """Get Shenwan Level-1 industry list."""
    return [{"code": code, "name": name, "level": 1} for code, name in SW_INDUSTRIES]


def get_all_industries() -> List[dict]:
    return get_sw_industries() + [
        {"code": item["code"], "name": item["name"], "level": item["level"]}
        for item in TECH_THEME_INDUSTRIES
    ]


def fetch_industry_stocks(industry_code: str) -> Optional[pd.DataFrame]:
    """Fetch stocks in an industry."""
    try:
        from app.data_sources.akshare_client import _get_ak, safe_call
        ak = _get_ak()
        if ak is None:
            return None
        df = safe_call(ak.sw_index_cons, index_code=industry_code)
        return df
    except Exception as e:
        logger.warning(f"Failed to fetch industry stocks for {industry_code}: {e}")
    return None


def fetch_theme_stock_codes(industry_code: str) -> List[str]:
    """Fetch and merge stock codes from concept boards backing a tech theme."""
    theme = TECH_THEME_BY_CODE.get(industry_code)
    if not theme:
        return []
    from app.data_sources.akshare_client import _get_ak, safe_call
    ak = _get_ak()
    if ak is None:
        return []

    codes = set()
    for concept_name in theme["source_names"]:
        try:
            frame = safe_call(ak.stock_board_concept_cons_em, symbol=concept_name)
            if frame is None or frame.empty:
                continue
            for column in ("代码", "股票代码", "证券代码"):
                if column in frame.columns:
                    codes.update(frame[column].dropna().astype(str).str.zfill(6).tolist())
                    break
        except Exception as exc:
            logger.warning("Failed to fetch concept %s for %s: %s", concept_name, industry_code, exc)
    return sorted(codes)
