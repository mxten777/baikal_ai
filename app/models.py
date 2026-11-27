import json
import re
from datetime import date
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

    @model_validator(mode="before")
    @classmethod
    def reject_brand_product_fallback(cls, value: Any) -> Any:
        if isinstance(value, dict) and value.get("source_type") == "brand_product":
            raise ValueError("brand_product는 구조화된 브랜드·제품 요청으로 전달해야 합니다.")
        return value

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


_UNCONFIRMED = re.compile(r"미확인|확인\s*필요|확인되지\s*않|unknown|unverified", re.IGNORECASE)
_BRAND_FACT_FIELDS = {
    "industry", "website_url", "description", "philosophy", "positioning",
    "target_audience", "marketing_messages",
}
_PRODUCT_COMMON_FIELDS = {
    "category", "summary", "description", "features", "target_customers",
    "pricing_details", "detail_url", "marketing_messages",
}
_PRODUCT_COSMETIC_FIELDS = {
    "ingredients", "cosmetic_effects", "volume", "usage", "usage_cautions",
    "regular_price", "sale_price", "options",
}
_PRODUCT_SERVICE_FIELDS = {
    "purpose", "functions", "applicable_to", "how_to_use", "expected_benefits", "participation_info",
}


def _validate_facts(facts: dict[str, str], allowed: set[str]) -> dict[str, str]:
    if set(facts) - allowed:
        raise ValueError("허용되지 않는 공식 정보 항목입니다.")
    for value in facts.values():
        if not value.strip() or len(value) > 2000 or _UNCONFIRMED.search(value):
            raise ValueError("공식 정보는 확인된 비어 있지 않은 2000자 이하의 값이어야 합니다.")
    return facts


class BrandContext(BaseModel):
    model_config = {"extra": "forbid"}

    id: str = Field(min_length=1, max_length=100)
    customer_id: Optional[str] = Field(None, min_length=1, max_length=100)
    name_ko: Optional[str] = Field(None, min_length=1, max_length=200)
    name_en: Optional[str] = Field(None, min_length=1, max_length=200)
    tone_guidelines: Optional[str] = Field(None, max_length=2000)
    cautions: Optional[str] = Field(None, max_length=2000)
    official_sources: Optional[str] = Field(None, min_length=1, max_length=2000)
    official_information: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_facts(self) -> "BrandContext":
        if not any(name and name.strip() for name in (self.name_ko, self.name_en)):
            raise ValueError("브랜드 이름이 필요합니다.")
        if self.official_sources and (
            not self.official_sources.strip() or _UNCONFIRMED.search(self.official_sources)
        ):
            raise ValueError("브랜드 공식 출처를 확인해 주세요.")
        _validate_facts(self.official_information, _BRAND_FACT_FIELDS)
        if self.official_information and not self.official_sources:
            raise ValueError("브랜드 공식 정보에는 공식 출처가 필요합니다.")
        return self


class ProductServiceContext(BaseModel):
    model_config = {"extra": "forbid"}

    id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    kind: Literal["cosmetic", "solution", "public_service", "other_product", "other_service"]
    cautions: Optional[str] = Field(None, max_length=2000)
    official_sources: Optional[str] = Field(None, min_length=1, max_length=2000)
    verified_on: Optional[date] = None
    official_information: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_facts(self) -> "ProductServiceContext":
        if not self.name.strip():
            raise ValueError("제품·서비스 이름이 필요합니다.")
        if self.official_sources and (
            not self.official_sources.strip() or _UNCONFIRMED.search(self.official_sources)
        ):
            raise ValueError("제품·서비스 공식 출처를 확인해 주세요.")
        allowed = _PRODUCT_COMMON_FIELDS | (
            _PRODUCT_COSMETIC_FIELDS if self.kind == "cosmetic" else
            _PRODUCT_SERVICE_FIELDS if self.kind in ("solution", "public_service") else set()
        )
        _validate_facts(self.official_information, allowed)
        if self.official_information and not (self.official_sources and self.verified_on):
            raise ValueError("제품·서비스 공식 정보에는 출처와 확인일이 필요합니다.")
        return self


class BrandProductMarketingRequest(BaseModel):
    model_config = {"extra": "forbid"}

    source_type: Literal["brand_product"]
    brand: BrandContext
    product_service: Optional[ProductServiceContext] = None
    channel: Literal["instagram", "threads", "naver_blog", "reels", "website", "press_release"]
    purpose: Literal[
        "brand_awareness", "product_introduction", "conversion", "engagement", "campaign_announcement",
    ] = "brand_awareness"
    tone: str = Field(default="professional", max_length=200)
    language: str = Field(default="ko", max_length=10)
    audience: Optional[str] = Field(None, max_length=200)
    key_message: Optional[str] = Field(None, max_length=2000)
    additional_instruction: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def validate_request_size(self) -> "BrandProductMarketingRequest":
        if len(json.dumps(self.model_dump(mode="json"), ensure_ascii=False)) > 20000:
            raise ValueError("브랜드·제품 요청은 20000자를 초과할 수 없습니다.")
        return self
