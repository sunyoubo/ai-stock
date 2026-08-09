import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.company_analysis import SystemConfig


AI_CONFIG_DEFAULTS = {
    "ai_base_url": "https://api.deepseek.com",
    "ai_model": "deepseek-v4-flash",
}


def _cipher():
    """构造配置加密器；优先使用独立密钥，未配置时兼容性回退到 JWT 密钥派生。"""
    settings = get_settings()
    secret = settings.APP_ENCRYPTION_KEY or settings.JWT_SECRET_KEY
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest())
    return Fernet(key)


class SystemConfigService:
    def __init__(self, db: Session):
        self.db = db

    def _get(self, key):
        return self.db.query(SystemConfig).filter(SystemConfig.config_key == key).first()

    def get_value(self, key, default=None):
        """读取配置并按标记解密；解密失败时不泄露密文。"""
        record = self._get(key)
        if not record or not record.config_value:
            return default
        if record.encrypted == "true":
            try:
                return _cipher().decrypt(record.config_value.encode("utf-8")).decode("utf-8")
            except InvalidToken:
                return None
        return record.config_value

    def get_ai_config(self, reveal_secret=False):
        """返回 AI 配置；普通展示只返回密钥是否存在和掩码。"""
        api_key = self.get_value("ai_api_key")
        result = {
            "base_url": self.get_value("ai_base_url", AI_CONFIG_DEFAULTS["ai_base_url"]),
            "model": self.get_value("ai_model", AI_CONFIG_DEFAULTS["ai_model"]),
            "api_key_configured": bool(api_key),
            "api_key_masked": ("****" + api_key[-4:]) if api_key else "",
            "web_search_provider": "deepseek",
        }
        if reveal_secret:
            result["api_key"] = api_key
        return result

    def save_ai_config(self, data, user_id):
        """保存模型、兼容接口地址和可选新密钥；空密钥表示保留原值。"""
        values = {
            "ai_base_url": (data.get("base_url") or "").strip().rstrip("/"),
            "ai_model": (data.get("model") or "").strip(),
        }
        if not values["ai_base_url"].startswith("https://"):
            raise ValueError("AI 接口地址必须使用 HTTPS")
        if not values["ai_model"]:
            raise ValueError("模型名称不能为空")
        if values["ai_model"] != "deepseek-v4-flash":
            raise ValueError("公司 AI 助手必须使用支持原生联网搜索的 deepseek-v4-flash")
        api_key = (data.get("api_key") or "").strip()
        if api_key:
            values["ai_api_key"] = _cipher().encrypt(api_key.encode("utf-8")).decode("utf-8")

        for key, value in values.items():
            record = self._get(key) or SystemConfig(config_key=key)
            if record.id is None:
                self.db.add(record)
            record.config_value = value
            record.encrypted = "true" if key == "ai_api_key" else "false"
            record.updated_by = user_id
        self.db.commit()
        return self.get_ai_config()
