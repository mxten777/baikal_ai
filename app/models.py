from typing import Any, Literal, Optional
from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

ContentChannel = Literal["instagram", "threads", "naver_blog"]
MarketingChannel = Literal[
    "instagram", "threads", "naver_blog", "website", "press_release",
]

# ─── Request Models ─────────────────────────────────────────────────────────

class ContentRequest(BaseModel):
    topic: str = Field(..., min_length=1, max_length=500)
    purpose: str = Field(..., min_length=1, max_length=500)
    audience: Optional[str] = Field(None, max_length=200)
    tone: Optional[str] = Field(None, max_length=200)
    keywords: Optional[list[str]] = Field(None, max_length=20)
    max_length: Optional[int] = Field(None, ge=100, le=5000)
    # 채널 지정 시 채널별 프롬프트·기본 길이 적용; 없으면 기존 동작
    channel: Optional[ContentChannel] = None


class SummaryRequest(BaseModel):
    text: str = Field(..., min_length=20, max_length=20000)
    max_sentences: Optional[int] = Field(None, ge=1, le=20)
    style: Optional[str] = Field(None, max_length=200)


class ClassifyRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=5000)
    categories: list[str] = Field(..., min_length=2, max_length=20)

    @field_validator("categories")
    @classmethod
    def validate_categories(cls, v: list[str]) -> list[str]:
        stripped = [c.strip() for c in v if c.strip()]
        unique = list(dict.fromkeys(stripped))
        if len(unique) < 2:
            raise ValueError("categories는 고유한 값 2개 이상이어야 합니다.")
        return unique


class InquiryRequest(BaseModel):
    message: str = Field(..., min_length=5, max_length=5000)
    name: Optional[str] = Field(None, max_length=100)
    email: Optional[EmailStr] = None


# ─── Response Models ─────────────────────────────────────────────────────────

class MetaInfo(BaseModel):
    request_id: str
    provider: Optional[str] = None
    model: Optional[str] = None


class SuccessResponse(BaseModel):
    success: bool = True
    data: Any
    meta: MetaInfo


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    success: bool = False
    error: ErrorDetail
    meta: MetaInfo


# ─── LLM Structured Output ───────────────────────────────────────────────────

class ClassifyResult(BaseModel):
    category: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    reason: str


class InquiryResult(BaseModel):
    inquiry_type: str
    summary: str
    intent: str
    urgency: str = Field(..., pattern="^(low|normal|high)$")
    sentiment: str = Field(..., pattern="^(positive|neutral|negative)$")
    recommended_action: str


# ─── Marketing ───────────────────────────────────────────────────────────────

class MarketingRequest(BaseModel):
    source_content: str = Field(..., min_length=1, max_length=10000)
    channel: MarketingChannel
    output_format: Literal["default", "reels_script"] = "default"
    product_name: Optional[str] = Field(None, max_length=200)
    content_kind: Optional[str] = Field(None, max_length=200)
    purpose: str = Field(default="promotion", max_length=200)
    tone: str = Field(default="professional", max_length=200)
    language: str = Field(default="ko", max_length=10)
    brand: str = Field(default="", max_length=100)
    audience: Optional[str] = Field(None, max_length=200)
    additional_instruction: str = Field(default="", max_length=1000)

    @field_validator("product_name", "content_kind")
    @classmethod
    def validate_content_context(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("product_name과 content_kind는 빈 문자열일 수 없습니다.")
        return value

    @field_validator("audience")
    @classmethod
    def normalize_audience(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @model_validator(mode="after")
    def validate_output_format(self) -> "MarketingRequest":
        if self.output_format == "reels_script" and self.channel != "instagram":
            raise ValueError("reels_script는 instagram 채널에서만 사용할 수 있습니다.")
        return self


class MarketingMetadata(BaseModel):
    brand: str
    language: str
