import pytest

from app.services.company_ai_service import CompanyAIService


class _Response:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def _config(model="deepseek-v4-flash"):
    return {
        "base_url": "https://api.deepseek.com",
        "model": model,
        "api_key": "test-key",
    }


def _payload(include_search=True):
    output = []
    if include_search:
        output.append({"type": "web_search_call", "id": "search_1", "status": "completed"})
    output.append({
        "type": "message",
        "content": [{
            "type": "output_text",
            "text": '{"company_name":"示例公司","latest_info":"2026-08-02 来源：https://example.com/news"}',
        }],
    })
    return {"output": output}


def test_every_ai_request_forces_deepseek_web_search(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        "app.services.company_ai_service.SystemConfigService.get_ai_config",
        lambda self, reveal_secret=False: _config(),
    )

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured["json"] = kwargs["json"]
        return _Response(_payload())

    monkeypatch.setattr("app.services.company_ai_service.httpx.post", fake_post)
    result = CompanyAIService(None).analyze("示例公司")

    assert captured["url"] == "https://api.deepseek.com/responses"
    assert captured["json"]["model"] == "deepseek-v4-flash"
    assert captured["json"]["tools"] == [{"type": "web_search"}]
    assert captured["json"]["tool_choice"] == {"type": "web_search"}
    assert result["ai_model"] == "deepseek-v4-flash"


def test_response_without_web_search_call_is_rejected(monkeypatch):
    monkeypatch.setattr(
        "app.services.company_ai_service.SystemConfigService.get_ai_config",
        lambda self, reveal_secret=False: _config(),
    )
    monkeypatch.setattr(
        "app.services.company_ai_service.httpx.post",
        lambda *args, **kwargs: _Response(_payload(include_search=False)),
    )
    with pytest.raises(ValueError, match="未执行联网搜索"):
        CompanyAIService(None).analyze("示例公司")


def test_incomplete_web_search_call_is_rejected(monkeypatch):
    payload = _payload()
    payload["output"][0]["status"] = "failed"
    monkeypatch.setattr(
        "app.services.company_ai_service.SystemConfigService.get_ai_config",
        lambda self, reveal_secret=False: _config(),
    )
    monkeypatch.setattr(
        "app.services.company_ai_service.httpx.post",
        lambda *args, **kwargs: _Response(payload),
    )
    with pytest.raises(ValueError, match="未执行联网搜索"):
        CompanyAIService(None).analyze("示例公司")


def test_non_search_model_is_rejected(monkeypatch):
    monkeypatch.setattr(
        "app.services.company_ai_service.SystemConfigService.get_ai_config",
        lambda self, reveal_secret=False: _config("deepseek-v4-pro"),
    )
    with pytest.raises(ValueError, match="deepseek-v4-flash"):
        CompanyAIService(None).analyze("示例公司")
