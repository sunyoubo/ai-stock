"""Administrator-owned shared MCP IP policy, independent of transport and secrets."""
import ipaddress
import json

from app.models.company_analysis import SystemConfig

CONFIG_KEY = "mcp_allowed_ips"


def parse_ip(value):
    if not isinstance(value, str) or "%" in value:
        raise ValueError("无效IP地址")
    address = ipaddress.ip_address(value.strip())
    return getattr(address, "ipv4_mapped", None) or address


def normalize_rules(values):
    if not isinstance(values, list) or len(values) > 100:
        raise ValueError("最多填写100个IP地址或CIDR网段")
    result = []
    for value in values:
        if not isinstance(value, str) or not value.strip() or len(value) > 64 or "%" in value:
            raise ValueError("请填写有效的IPv4、IPv6地址或CIDR网段")
        try:
            value = value.strip()
            normalized = str(ipaddress.ip_network(value, strict=False)) if "/" in value else str(parse_ip(value))
        except ValueError:
            raise ValueError("请填写有效的IPv4、IPv6地址或CIDR网段，不支持域名、端口或通配符") from None
        if normalized not in result:
            result.append(normalized)
    return result


def matches_ip(address, rules):
    if not rules:
        return True
    try:
        address = parse_ip(address)
    except (TypeError, ValueError):
        return False
    return any(address.version == network.version and address in network
               for network in (ipaddress.ip_network(rule, strict=False) for rule in rules))


class MCPAccessService:
    def __init__(self, db):
        self.db = db

    def get_config(self):
        record = self.db.query(SystemConfig).filter_by(config_key=CONFIG_KEY).first()
        # Only an absent record or an explicit empty list means allow all.
        rules = [] if record is None else normalize_rules(json.loads(record.config_value))
        return {"allowed_ips": rules, "allow_all": not rules}

    def save_config(self, allowed_ips, user_id):
        rules = normalize_rules(allowed_ips)
        record = self.db.query(SystemConfig).filter_by(config_key=CONFIG_KEY).first()
        if record is None:
            record = SystemConfig(config_key=CONFIG_KEY)
            self.db.add(record)
        record.config_value = json.dumps(rules)
        record.encrypted = "false"
        record.updated_by = user_id
        self.db.commit()
        return {"allowed_ips": rules, "allow_all": not rules}


def client_ip(scope, trusted_proxies):
    """Use X-Real-IP only from a trusted TCP peer; Nginx must overwrite this header.

    Uvicorn must have proxy_headers=False. Never accept X-Forwarded-For from callers.
    """
    peer = (scope.get("client") or (None,))[0]
    if not peer:
        return None
    if trusted_proxies and matches_ip(peer, trusted_proxies):
        values = [v for k, v in scope.get("headers", []) if k.lower() == b"x-real-ip"]
        if values:
            if len(values) != 1:
                return None
            try:
                return str(parse_ip(values[0].decode("ascii")))
            except (ValueError, UnicodeError):
                return None
        return None  # Restricted policy must not match the proxy's loopback IP on missing headers.
    return peer
