"""
Marketing channel 파라미터 테스트.
기존 /content 동작에 영향을 주지 않는지 함께 검증한다.
"""
import os
from unittest.mock import AsyncMock, patch

os.environ.setdefault("API_KEY", "test-api-key-12345")
os.environ.setdefault("LLM_API_KEY", "fake-key-for-tests")
os.environ.setdefault("LLM_MODEL", "gpt-4o-mini")

from fastapi.testclient import TestClient
from app.main import app
from app.services import _CHANNEL_DEFAULTS, generate_content
from app.models import ContentRequest
from app.provider import LLMProviderError

TEST_API_KEY = os.environ["API_KEY"]
HEADERS = {"X-API-Key": TEST_API_KEY}

client = TestClient(app, raise_server_exceptions=False)


def _mock_provider(return_value: str = "생성된 마케팅 콘텐츠"):
    m = AsyncMock()
    m.provider_name = "openai"
    m.model_name = "gpt-4o-mini"
    m.generate = AsyncMock(return_value=return_value)
    return m


# ─── channel 없을 때 기존 동작 유지 ────────────────────────────────────────────

def test_content_without_channel_unchanged():
    """channel 미지정 시 기존 응답 구조 그대로."""
    with patch("app.main.get_provider", return_value=_mock_provider()):
        resp = client.post(
            "/content",
            json={"topic": "여름 행사", "purpose": "블로그 소개"},
            headers=HEADERS,
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert "content" in body["data"]


# ─── 채널별 성공 케이스 ────────────────────────────────────────────────────────

def test_content_instagram_channel():
    with patch("app.main.get_provider", return_value=_mock_provider()):
        resp = client.post(
            "/content",
            json={"topic": "복합문화공간 가을 전시", "purpose": "홍보", "channel": "instagram"},
            headers=HEADERS,
        )
    assert resp.status_code == 200
    assert resp.json()["success"] is True


def test_content_threads_channel():
    with patch("app.main.get_provider", return_value=_mock_provider()):
        resp = client.post(
            "/content",
            json={"topic": "주말 프로그램 안내", "purpose": "SNS 홍보", "channel": "threads"},
            headers=HEADERS,
        )
    assert resp.status_code == 200
    assert resp.json()["success"] is True


def test_content_naver_blog_channel():
    with patch("app.main.get_provider", return_value=_mock_provider()):
        resp = client.post(
            "/content",
            json={"topic": "공간 대관 안내", "purpose": "블로그", "channel": "naver_blog"},
            headers=HEADERS,
        )
    assert resp.status_code == 200
    assert resp.json()["success"] is True


# ─── 잘못된 channel 값 거부 ───────────────────────────────────────────────────

def test_content_invalid_channel_rejected():
    resp = client.post(
        "/content",
        json={"topic": "테스트", "purpose": "테스트", "channel": "twitter"},
        headers=HEADERS,
    )
    assert resp.status_code == 422
    body = resp.json()
    assert body["success"] is False
    assert body["error"]["code"] == "VALIDATION_ERROR"


# ─── max_length 우선순위: 명시 값이 채널 기본값보다 우선 ───────────────────────

def test_explicit_max_length_overrides_channel_default():
    """명시적 max_length가 채널 기본값(300)보다 우선 적용되는지 확인."""
    req = ContentRequest(
        topic="테스트",
        purpose="테스트",
        channel="instagram",
        max_length=800,
    )
    assert req.max_length == 800  # 명시 값 유지
    assert req.channel == "instagram"


# ─── 채널별 기본 설정 존재 여부 ──────────────────────────────────────────────

def test_channel_defaults_defined():
    for ch in ("instagram", "threads", "naver_blog"):
        assert ch in _CHANNEL_DEFAULTS
        assert "max_length" in _CHANNEL_DEFAULTS[ch]
        assert "format_instruction" in _CHANNEL_DEFAULTS[ch]


# ─── 응답 구조: channel 추가 후에도 기존 필드 유지 ───────────────────────────

def test_response_structure_unchanged_with_channel():
    """channel 추가 후에도 응답에 success / data.content / meta 존재."""
    with patch("app.main.get_provider", return_value=_mock_provider("SNS 본문")):
        resp = client.post(
            "/content",
            json={"topic": "행사 안내", "purpose": "SNS", "channel": "threads"},
            headers=HEADERS,
        )
    body = resp.json()
    assert body["success"] is True
    assert "content" in body["data"]
    assert "request_id" in body["meta"]


# =============================================================================
# /marketing/generate 전용 테스트
# =============================================================================

MARKETING_URL = "/marketing/generate"
_VALID_PAYLOAD = {
    "source_content": "바이칼시스템즈는 AI 기반 소프트웨어 개발 전문 기업입니다.",
    "channel": "instagram",
}


# 1. API Key 없음 → 인증 실패
def test_marketing_no_api_key():
    resp = client.post(MARKETING_URL, json=_VALID_PAYLOAD)
    assert resp.status_code == 401
    body = resp.json()
    assert body["success"] is False
    assert body["error"]["code"] == "UNAUTHORIZED"


# 2. 잘못된 API Key → 인증 실패
def test_marketing_wrong_api_key():
    resp = client.post(MARKETING_URL, json=_VALID_PAYLOAD, headers={"X-API-Key": "wrong"})
    assert resp.status_code == 401
    body = resp.json()
    assert body["success"] is False
    assert body["error"]["code"] == "UNAUTHORIZED"


# 3. source_content 없음 → 422
def test_marketing_missing_source_content():
    resp = client.post(MARKETING_URL, json={"channel": "instagram"}, headers=HEADERS)
    assert resp.status_code == 422
    body = resp.json()
    assert body["success"] is False
    assert body["error"]["code"] == "VALIDATION_ERROR"


# 4. 지원하지 않는 channel → 422 (Pydantic Literal 검증)
def test_marketing_invalid_channel():
    resp = client.post(
        MARKETING_URL,
        json={"source_content": "테스트", "channel": "twitter"},
        headers=HEADERS,
    )
    assert resp.status_code == 422
    body = resp.json()
    assert body["success"] is False


# 5. 정상 요청 → 200, success/content/channel 포함
def test_marketing_success():
    with patch("app.main.get_provider", return_value=_mock_provider("인스타그램 본문 생성 결과")):
        resp = client.post(MARKETING_URL, json=_VALID_PAYLOAD, headers=HEADERS)
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["content"] == "인스타그램 본문 생성 결과"
    assert body["channel"] == "instagram"
    assert "metadata" in body
    assert body["metadata"]["brand"] == "BAIKAL"
    assert body["metadata"]["language"] == "ko"


# 6. Provider 실패 → 502
def test_marketing_provider_error():
    mock_p = _mock_provider()
    mock_p.generate = AsyncMock(side_effect=LLMProviderError("외부 API 오류"))
    with patch("app.main.get_provider", return_value=mock_p):
        resp = client.post(MARKETING_URL, json=_VALID_PAYLOAD, headers=HEADERS)
    assert resp.status_code == 502
    body = resp.json()
    assert body["error"]["code"] == "LLM_PROVIDER_ERROR"


# 7. 응답에 success / content / channel 포함
def test_marketing_response_fields():
    with patch("app.main.get_provider", return_value=_mock_provider("스레드 본문")):
        resp = client.post(
            MARKETING_URL,
            json={"source_content": "원본 텍스트", "channel": "threads", "brand": "BAIKAL_TEST", "language": "en"},
            headers=HEADERS,
        )
    assert resp.status_code == 200
    body = resp.json()
    assert "success" in body
    assert "content" in body
    assert "channel" in body
    assert body["channel"] == "threads"
    assert body["metadata"]["brand"] == "BAIKAL_TEST"
    assert body["metadata"]["language"] == "en"
