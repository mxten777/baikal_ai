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
