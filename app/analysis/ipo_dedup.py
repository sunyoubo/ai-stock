"""IPO 公司去重工具。

为 IPO 监测（ipo_companies）提供统一的“公司是否已存在”检测，供
`sync_ipo`（批量同步）与 `add_manual`（手动新增）两个入库路径复用，
从而防止同一公司在重复入库时被误判为“不存在”而再次写入。

判定“已存在”（任一命中即视为重复）：
1. 归一化公司名称相同（去掉括号括注、股份/有限/集团/公司 等后缀、空白）；
2. 非空股票代码相同（同一代码对应同一公司）。

当归一化名称或代码命中多个候选时，返回一个“幸存”记录用于合并更新，
避免对存量重复再次追加。
"""

import re

from sqlalchemy import or_

from app.models.ipo import IPOCompany

# 归一化时需剔除的常见公司/法人后缀（含“公司”一词的形态）
_COMPANY_SUFFIX_PATTERNS = (
    r"股份有限公司",
    r"有限责任公司",
    r"股份公司",
    r"有限公司",
    r"集团公司",
    r"集团",
    r"公司",
)


def normalize_ipo_name(name):
    """把公司名称归一化用于去重比较。

    - 去掉中文/英文括号及其内部内容（常为所在地/注册地提示，如 “(十堰)”）；
    - 去掉 股份/有限/集团/公司 等后缀；
    - 去掉任意空白。
    示例：'江苏冠联新材料科技股份有限公司' 与 '江苏冠联新材料科技' 归一同为
    '江苏冠联新材料科技'。
    """
    if not name:
        return ""
    s = str(name).strip()
    # 去掉中英文括号括注
    s = re.sub(r"（[^）]*）", "", s)
    s = re.sub(r"\([^)]*\)", "", s)
    # 去掉公司/法人后缀（从最长的开始匹配，避免残留“有限”等字眼）
    for pattern in _COMPANY_SUFFIX_PATTERNS:
        s = re.sub(pattern, "", s)
    # 去掉所有空白
    s = re.sub(r"\s+", "", s)
    return s


def find_existing_ipo(db, company_name=None, stock_code=None, prefer_manually_tracked=True):
    """在 ipo_companies 中查找与给定公司属于同一实体的已有记录。

    :param db: SQLAlchemy Session
    :param company_name: 公司名称（可选），用于归一化名称匹配
    :param stock_code: 股票代码（可选），用于代码精确匹配
    :param prefer_manually_tracked: 多个候选时是否优先返回“手动跟踪”记录
    :return: 命中的 IPOCompany 记录；未命中返回 None
    """
    if not company_name and not stock_code:
        return None
    norm = normalize_ipo_name(company_name) if company_name else ""
    query = db.query(IPOCompany)
    conditions = []
    if norm:
        conditions.append(IPOCompany.company_name.isnot(None))
    # 无法用 SQL 直接做归一化比较，故先把可能命中的候选拉出来再在内存判定。
    # 用 stock_code 或名称关键词缩小查询范围。
    if stock_code:
        conditions.append(IPOCompany.stock_code == stock_code)
    elif norm:
        # 用规范化后的核心串做包含匹配缩小范围（例如取前 8~12 个字）作为候选
        core = norm[:10]
        if core:
            conditions.append(IPOCompany.company_name.contains(core, autoescape=True))
    if not conditions:
        return None
    candidates = query.filter(or_(*conditions)).all()

    matched = []
    seen = set()
    for row in candidates:
        if row.id in seen:
            continue
        seen.add(row.id)
        row_norm = normalize_ipo_name(row.company_name)
        name_hit = bool(norm) and row_norm == norm
        code_hit = bool(stock_code) and row.stock_code == stock_code
        if name_hit or code_hit:
            matched.append(row)
    if not matched:
        return None

    # 选择幸存：优先手动跟踪，其次最新更新，最后 id 最小（最老）
    def _rank(r):
        return (
            0 if (prefer_manually_tracked and r.manually_tracked) else 1,
            (0 if r.latest_update_date else 1),
            (r.latest_update_date is not None and -r.latest_update_date.toordinal() or 0),
            r.id,
        )
    return min(matched, key=_rank)
