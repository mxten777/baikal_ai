import json
import logging
from app.models import (
    ContentRequest, SummaryRequest, ClassifyRequest, InquiryRequest,
    ClassifyResult, InquiryResult, MarketingRequest,
)
from app.provider import OpenAIProvider

logger = logging.getLogger("baikal.services")


_CHANNEL_DEFAULTS: dict = {
    "instagram": {
        "max_length": 300,
        "format_instruction": "해시태그 5개를 본문 끝에 포함하고 줄바꿈을 활용하여 가독성 높게 작성합니다.",
    },
    "threads": {
        "max_length": 500,
        "format_instruction": "대화체로 자연스럽게 작성하며 해시태그는 2개 이내로 제한합니다.",
    },
    "naver_blog": {
        "max_length": 1500,
        "format_instruction": "소제목(##)을 2~3개 포함하고 SEO 키워드를 자연스럽게 삽입합니다.",
    },
}


async def generate_content(req: ContentRequest, provider: OpenAIProvider) -> str:
    keywords_str = ", ".join(req.keywords) if req.keywords else "없음"

    channel_defaults = _CHANNEL_DEFAULTS.get(req.channel or "", {})
    effective_max_length = req.max_length or channel_defaults.get("max_length")
    max_len_str = f"{effective_max_length}자 이내" if effective_max_length else "제한 없음"

    channel_instruction = channel_defaults.get("format_instruction", "")
    system_prompt = (
        "당신은 전문 콘텐츠 작성 어시스턴트입니다. "
        "요청된 조건에 맞게 자연스럽고 완성도 높은 글을 작성합니다."
        + (f" {channel_instruction}" if channel_instruction else "")
    )
    user_prompt = (
        f"주제: {req.topic}\n"
        f"목적: {req.purpose}\n"
        f"대상 독자: {req.audience or '일반 독자'}\n"
        f"톤앤매너: {req.tone or '자연스럽게'}\n"
        f"키워드 포함: {keywords_str}\n"
        f"분량: {max_len_str}\n\n"
        "위 조건에 맞는 완성된 콘텐츠를 작성해 주세요."
    )
    return await provider.generate(system_prompt, user_prompt, temperature=0.7)


async def summarize_text(req: SummaryRequest, provider: OpenAIProvider) -> str:
    sentences_str = f"{req.max_sentences}문장 이내로" if req.max_sentences else "적절하게"
    style_str = req.style or "핵심 위주"

    system_prompt = (
        "당신은 전문 요약 어시스턴트입니다. "
        "원문의 핵심 내용을 간결하고 명확하게 요약합니다."
    )
    user_prompt = (
        f"다음 텍스트를 {sentences_str} {style_str} 요약해 주세요.\n\n"
        f"[원문]\n{req.text}"
    )
    return await provider.generate(system_prompt, user_prompt, temperature=0.2)


async def classify_text(req: ClassifyRequest, provider: OpenAIProvider) -> ClassifyResult:
    categories_str = ", ".join(req.categories)
    system_prompt = (
        "당신은 텍스트 분류 전문가입니다. "
        "주어진 텍스트를 분석하여 반드시 제공된 카테고리 중 하나로 분류하고, "
        "다음 JSON 형식으로만 응답합니다:\n"
        '{"category": "카테고리명", "confidence": 0.95, "reason": "분류 근거"}\n'
        "category는 반드시 제공된 목록 중 하나여야 합니다. "
        "confidence는 0.0에서 1.0 사이 숫자입니다."
    )
    user_prompt = (
        f"분류 카테고리: {categories_str}\n\n"
        f"분류할 텍스트:\n{req.text}"
    )
    raw = await provider.generate(system_prompt, user_prompt, temperature=0.1)

    try:
        # JSON 블록 추출
        raw = raw.strip()
        if "```" in raw:
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        data = json.loads(raw.strip())
        result = ClassifyResult(**data)
        # 반환된 category가 요청 목록 내에 있는지 검증
        if result.category not in req.categories:
            logger.warning(f"LLM이 허용되지 않은 category 반환: {result.category}")
            result.category = req.categories[0]
        return result
    except (json.JSONDecodeError, ValueError, KeyError) as e:
        logger.warning(f"LLM JSON 파싱 실패: {e}")
        from app.provider import LLMProviderError
        raise LLMProviderError("LLM이 유효하지 않은 분류 응답을 반환했습니다.")


_MARKETING_CHANNEL_RULES: dict[str, str] = {
    "instagram": (
        "- 짧고 읽기 쉬운 문단으로 구성한다.\n"
        "- 첫 문장에 독자의 관심을 끄는 Hook을 넣는다.\n"
        "- 과장되거나 사실과 다른 표현을 쓰지 않는다.\n"
        "- 관련 해시태그를 포함하되 5개를 초과하지 않는다."
    ),
    "threads": (
        "- 대화체로 자연스럽게 작성한다.\n"
        "- 짧은 문단 구조로 핵심 의견을 앞에 배치한다.\n"
        "- 불필요한 광고 문구를 최소화한다.\n"
        "- 해시태그는 2개 이내로 제한한다."
    ),
    "naver_blog": (
        "- 제목, 도입부, 본문 소제목(##), 마무리 CTA 순서로 작성한다.\n"
        "- 검색을 고려한 핵심어를 자연스럽게 삽입한다.\n"
        "- 키워드 반복 남용을 금지한다.\n"
        "- Markdown 서식을 사용한다."
    ),
}


async def generate_marketing_content(req: MarketingRequest, provider: OpenAIProvider) -> str:
    channel_rules = _MARKETING_CHANNEL_RULES.get(req.channel, "")
    system_prompt = (
        "당신은 브랜드 마케팅 콘텐츠 에디터다.\n"
        "주어진 원본 내용을 사실과 의미를 왜곡하지 않고 "
        "선택한 채널에 적합한 콘텐츠로 변환한다.\n\n"
        f"브랜드: {req.brand}\n"
        f"채널: {req.channel}\n"
        f"목적: {req.purpose}\n"
        f"톤: {req.tone}\n"
        f"언어: {req.language}\n\n"
        f"채널 규칙:\n{channel_rules}"
    )
    user_prompt = f"원본:\n{req.source_content}"
    if req.additional_instruction:
        user_prompt += f"\n\n추가 지시:\n{req.additional_instruction}"
    return await provider.generate(system_prompt, user_prompt, temperature=0.7)


async def analyze_inquiry(req: InquiryRequest, provider: OpenAIProvider) -> InquiryResult:
    system_prompt = (
        "당신은 고객 문의 분석 전문가입니다. "
        "문의 내용을 분석하여 다음 JSON 형식으로만 응답합니다:\n"
        "{\n"
        '  "inquiry_type": "문의 유형",\n'
        '  "summary": "문의 내용 요약",\n'
        '  "intent": "문의자의 의도",\n'
        '  "urgency": "low|normal|high",\n'
        '  "sentiment": "positive|neutral|negative",\n'
        '  "recommended_action": "권장 대응 방법"\n'
        "}\n"
        "urgency는 low, normal, high 중 하나입니다. "
        "sentiment는 positive, neutral, negative 중 하나입니다."
    )
    name_str = f"이름: {req.name}\n" if req.name else ""
    user_prompt = (
        f"{name_str}"
        f"문의 내용:\n{req.message}"
    )
    raw = await provider.generate(system_prompt, user_prompt, temperature=0.1)

    try:
        raw = raw.strip()
        if "```" in raw:
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        data = json.loads(raw.strip())
        return InquiryResult(**data)
    except (json.JSONDecodeError, ValueError, KeyError) as e:
        logger.warning(f"LLM JSON 파싱 실패: {e}")
        from app.provider import LLMProviderError
        raise LLMProviderError("LLM이 유효하지 않은 문의 분석 응답을 반환했습니다.")
