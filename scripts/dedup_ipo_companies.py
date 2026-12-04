"""清理 ipo_companies 中的重复公司记录（数据修复）。

重复判定（同一组视为同一实体）：
1. 归一化公司名称相同（normalize_ipo_name：去括号/股份/有限/集团/公司/空白）；
2. 非空股票代码相同。

每组保留一个“幸存”记录，将其余记录的关联（ipo_beneficiaries.ipo_id、
user_pins.item_key(ipo)）重定向到幸存记录后删除。

用法：
    python -m scripts.dedup_ipo_companies --dry-run   # 仅预览要合并/删除的行
    python -m scripts.dedup_ipo_companies             # 执行（默认也先做一次备份打印）
"""
import argparse
import sys
from collections import defaultdict
from datetime import datetime

from sqlalchemy import func

from app.analysis.ipo_dedup import normalize_ipo_name
from app.core.database import SessionLocal
from app.models.ipo import IPOCompany, IPOBeneficiary
from app.models.user import UserPin


def collect_duplicate_groups(db):
    """返回 {group_key: [IPOCompany rows]}，其中每组候选数 > 1。

    分组策略（覆盖两种重复形态）：
    1. 优先按归一化公司名称分组——可同时抓住“同名同代码”与“同名不同代码”
       （后者如 上海百英生物 A23207/A25095 出现在不同数据快照）；
    2. 对未被名称分组命中的记录，再按非空股票代码分组——抓住“同代码但名称写法
       差异极大”的重复。
    """
    rows = db.query(IPOCompany).all()
    groups = defaultdict(list)
    by_name = defaultdict(list)
    for r in rows:
        norm = normalize_ipo_name(r.company_name)
        if norm:
            by_name[norm].append(r)
    # 名称分组
    for norm, members in by_name.items():
        if len(members) > 1:
            groups[("name", norm)] = members
    used_ids = {r.id for members in groups.values() for r in members}
    # 未被名称分组命中的剩余记录，按非空代码分组
    by_code = defaultdict(list)
    for r in rows:
        if r.id in used_ids or not r.stock_code:
            continue
        by_code[r.stock_code].append(r)
    for code, members in by_code.items():
        if len(members) > 1:
            groups[("code", code)] = members
    return groups


def pick_survivor(group):
    """从一组重复中选幸存记录：优先手动跟踪，其次最新更新，最后 id 最小。"""
    tracked = [r for r in group if r.manually_tracked]
    pool = tracked or group

    def _rank(r):
        return (
            (0 if r.manually_tracked else 1),
            (0 if r.latest_update_date else 1),
            (0 if r.latest_update_date is None else -r.latest_update_date.toordinal()),
            r.id,
        )
    return min(pool, key=_rank)


def rewire_references(db, survivor, dup_ids):
    """把其它记录的关联重定向到幸存记录，返回受影响行数 dict。"""
    refs = {"beneficiaries": 0, "pins": 0}
    for dup_id in dup_ids:
        moved = db.query(IPOBeneficiary).filter(IPOBeneficiary.ipo_id == dup_id).update(
            {IPOBeneficiary.ipo_id: survivor.id}, synchronize_session=False
        )
        refs["beneficiaries"] += moved
        pinned = db.query(UserPin).filter(
            UserPin.item_type == "ipo", UserPin.item_key == str(dup_id)
        ).all()
        for p in pinned:
            if db.query(UserPin.id).filter_by(
                user_id=p.user_id, item_type="ipo", item_key=str(survivor.id)
            ).first() is None:
                p.item_key = str(survivor.id)
                refs["pins"] += 1
            else:
                db.delete(p)  # 幸存已置顶，直接删除重复的置顶
                refs["pins"] += 1
    return refs


def run(dry_run=False):
    db = SessionLocal()
    try:
        groups = collect_duplicate_groups(db)
        print(f"发现重复组: {len(groups)}，涉及行: {sum(len(v) for v in groups.values())}")
        if dry_run:
            print("\n=== 预览（不执行）===")
        total_delete = 0
        for key, group in groups.items():
            survivor = pick_survivor(group)
            dups = [r for r in group if r.id != survivor.id]
            dups.sort(key=lambda r: r.id)
            total_delete += len(dups)
            print(f"[{'CODE' if key[0]=='code' else 'NAME'}] {key[1]}")
            print(f"   保留 id={survivor.id} name={survivor.company_name} "
                  f"code={survivor.stock_code} tracked={survivor.manually_tracked}")
            for d in dups:
                print(f"   删除 id={d.id} name={d.company_name} code={d.stock_code} "
                      f"tracked={d.manually_tracked}")
        print(f"\n合计将删除 {total_delete} 条重复记录（保留 {len(groups)} 条幸存）。")

        if dry_run:
            return
        # 执行：先重定向关联，再删除重复
        merged_refs = {"beneficiaries": 0, "pins": 0}
        for key, group in groups.items():
            survivor = pick_survivor(group)
            dups = [r for r in group if r.id != survivor.id]
            refs = rewire_references(db, survivor, [d.id for d in dups])
            for k, v in refs.items():
                merged_refs[k] += v
            for d in dups:
                db.delete(d)
        db.commit()
        print(f"\n执行完成：删除 {total_delete} 条，重定向受益公司关联 {merged_refs['beneficiaries']} 条、"
              f"置顶关联 {merged_refs['pins']} 条。")
        # 校验
        after = db.query(IPOCompany).count()
        print(f"清理后 ipo_companies 总行数: {after}")
    except Exception as exc:
        db.rollback()
        print(f"执行失败，已回滚：{exc}", file=sys.stderr)
        raise
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="仅预览不执行")
    args = parser.parse_args()
    run(dry_run=args.dry_run)
