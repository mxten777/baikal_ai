import json
import os
from unittest.mock import AsyncMock, patch

# lru_cache 초기화 전에 환경변수 설정
os.environ.setdefault("API_KEY", "test-api-key-12345")
os.environ.setdefault("LLM_API_KEY", "fake-key-for-tests")
os.environ.setdefault("LLM_MODEL", "gpt-4o-mini")

from fastapi.testclient import TestClient
from app.main import app
from app.provider import LLMTimeoutError, LLMProviderError

TEST_API_KEY = os.environ["API_KEY"]
HEADERS = {"X-API-Key": TEST_API_KEY}

client = TestClient(app, raise_server_exceptions=False)


# ─── Health ───────────────────────────────────────────────────────────────────
def test_health_no_auth():
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["data"]["status"] == "ok"
    assert "request_id" in body["meta"]
    assert "X-Request-ID" in resp.headers


# ─── Auth ─────────────────────────────────────────────────────────────────────
def test_protected_endpoint_no_key():
    resp = client.post("/content", json={"topic": "테스트", "purpose": "블로그"})
    assert resp.status_code == 401
    body = resp.json()
    assert body["success"] is False
    assert body["error"]["code"] == "UNAUTHORIZED"


def test_protected_endpoint_wrong_key():
    resp = client.post(
        "/content",
        json={"topic": "테스트", "purpose": "블로그"},
        headers={"X-API-Key": "wrong-key"},
    )
    assert resp.status_code == 401
    body = resp.json()
    assert body["success"] is False
    assert body["error"]["code"] == "UNAUTHORIZED"


# ─── Content ─────────────────────────────────────────────────────────────────
def test_post_content_success():
    mock_provider = AsyncMock()
    mock_provider.provider_name = "openai"
    mock_provider.model_name = "gpt-4o-mini"
    mock_provider.generate = AsyncMock(return_value="생성된 콘텐츠 본문입니다.")

    with patch("app.main.get_provider", return_value=mock_provider):
        resp = client.post(
            "/content",
            json={"topic": "복합문화공간 여름 행사", "purpose": "블로그 소개", "audience": "20~40대"},
            headers=HEADERS,
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert "content" in body["data"]
    assert body["meta"]["provider"] == "openai"


def test_post_content_validation_fail():
    resp = client.post("/content", json={"purpose": "블로그"}, headers=HEADERS)
    assert resp.status_code == 422
    body = resp.json()
    assert body["success"] is False
    assert body["error"]["code"] == "VALIDATION_ERROR"


# ─── Summary ─────────────────────────────────────────────────────────────────
def test_post_summary_success():
    mock_provider = AsyncMock()
    mock_provider.provider_name = "openai"
    mock_provider.model_name = "gpt-4o-mini"
    mock_provider.generate = AsyncMock(return_value="요약 결과입니다.")

    with patch("app.main.get_provider", return_value=mock_provider):
        resp = client.post(
            "/summary",
            json={"text": "이것은 충분히 긴 요약 대상 텍스트입니다. " * 3},
            headers=HEADERS,
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert "summary" in body["data"]


def test_post_summary_too_short():
    resp = client.post("/summary", json={"text": "짧음"}, headers=HEADERS)
    assert resp.status_code == 422
    body = resp.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"


# ─── Classify ────────────────────────────────────────────────────────────────
def test_post_classify_success():
    llm_response = json.dumps({
        "category": "대관",
        "confidence": 0.92,
        "reason": "공간 대여 문의 내용",
    })
    mock_provider = AsyncMock()
    mock_provider.provider_name = "openai"
    mock_provider.model_name = "gpt-4o-mini"
    mock_provider.generate = AsyncMock(return_value=llm_response)

    with patch("app.main.get_provider", return_value=mock_provider):
        resp = client.post(
            "/classify",
            json={"text": "공간을 대여하고 싶습니다.", "categories": ["예약", "대관", "웨딩", "불만", "기타"]},
            headers=HEADERS,
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["data"]["category"] == "대관"
    assert 0.0 <= body["data"]["confidence"] <= 1.0


def test_post_classify_invalid_json_response():
    mock_provider = AsyncMock()
    mock_provider.provider_name = "openai"
    mock_provider.model_name = "gpt-4o-mini"
    mock_provider.generate = AsyncMock(return_value="유효하지 않은 응답")

    with patch("app.main.get_provider", return_value=mock_provider):
        resp = client.post(
            "/classify",
            json={"text": "문의 내용", "categories": ["예약", "기타"]},
            headers=HEADERS,
        )
    assert resp.status_code == 502
    body = resp.json()
    assert body["error"]["code"] == "LLM_PROVIDER_ERROR"


# ─── Inquiry ─────────────────────────────────────────────────────────────────
def test_post_inquiry_success():
    llm_response = json.dumps({
        "inquiry_type": "대관",
        "summary": "10월 기업 행사 대관 문의",
        "intent": "공간 대관 가능 여부 확인",
        "urgency": "normal",
        "sentiment": "neutral",
        "recommended_action": "행사 날짜와 인원 확인",
    })
    mock_provider = AsyncMock()
    mock_provider.provider_name = "openai"
    mock_provider.model_name = "gpt-4o-mini"
    mock_provider.generate = AsyncMock(return_value=llm_response)

    with patch("app.main.get_provider", return_value=mock_provider):
        resp = client.post(
            "/inquiry",
            json={
                "name": "홍길동",
                "email": "user@example.com",
                "message": "10월 기업 행사를 위해 공간을 대관하고 싶습니다. 100명 정도 참석합니다.",
            },
            headers=HEADERS,
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["data"]["urgency"] in ("low", "normal", "high")
    assert body["data"]["sentiment"] in ("positive", "neutral", "negative")


# ─── LLM Timeout ─────────────────────────────────────────────────────────────
def test_llm_timeout():
    mock_provider = AsyncMock()
    mock_provider.provider_name = "openai"
    mock_provider.model_name = "gpt-4o-mini"
    mock_provider.generate = AsyncMock(side_effect=LLMTimeoutError("타임아웃"))

    with patch("app.main.get_provider", return_value=mock_provider):
        resp = client.post(
            "/summary",
            json={"text": "타임아웃 테스트용 텍스트입니다. " * 3},
            headers=HEADERS,
        )
    assert resp.status_code == 504
    body = resp.json()
    assert body["error"]["code"] == "LLM_TIMEOUT"


# ─── LLM Not Configured ───────────────────────────────────────────────────────
def test_llm_not_configured():
    from app.provider import LLMConfigError

    with patch("app.main.get_provider", side_effect=LLMConfigError("LLM_API_KEY 미설정")):
        resp = client.post(
            "/content",
            json={"topic": "테스트", "purpose": "블로그"},
            headers=HEADERS,
        )
    assert resp.status_code == 503
    body = resp.json()
    assert body["error"]["code"] == "LLM_NOT_CONFIGURED"
