ROLE_COMPANY_LIMITS = {"admin": None, "vip": 5, "user": 1, "guest": 0}


def primary_role(roles):
    """多角色场景取权限最高的角色，避免角色顺序影响配额。"""
    values = set(roles or [])
    for role in ("admin", "vip", "user", "guest"):
        if role in values:
            return role
    return "guest"


def company_watch_limit(roles):
    return ROLE_COMPANY_LIMITS[primary_role(roles)]


def is_admin(roles):
    return "admin" in set(roles or [])
