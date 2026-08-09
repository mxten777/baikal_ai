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


_MARKETING_PURPOSE_STRATEGY: dict[str, str] = {
    "promotion": (
        "서비스 가치와 차별점을 명확히 전달한다.\n"
        "독자가 관심을 갖고 다음 행동(문의, 방문)을 하도록 자연스럽게 유도한다.\n"
        "수치나 사례 없이 과장된 표현은 사용하지 않는다."
    ),
    "brand_awareness": (
        "브랜드가 무엇을 하는 회사인지 명확히 전달한다.\n"
        "핵심 포지셔닝과 독자가 기억할 메시지 1~2개에 집중한다.\n"
        "판매보다 인식 형성이 목표이므로 CTA는 가볍게 유지한다."
    ),
    "education": (
        "독자가 내용을 쉽게 이해할 수 있도록 설명 중심으로 작성한다.\n"
        "전문 용어는 필요한 만큼만 사용하고 이해를 돕는 예시를 활용한다.\n"
        "정보 전달이 목적이므로 판매성 문구를 최소화한다."
    ),
    "announcement": (
        "공지 내용을 명확하고 간결하게 전달한다.\n"
        "독자가 알아야 할 핵심 사실을 앞에 배치한다.\n"
        "불필요한 홍보성 문구는 포함하지 않는다."
    ),
}

_MARKETING_CHANNEL_RULES: dict[str, str] = {
    "instagram": (
        "- 첫 문장은 짧고 시선을 끄는 문장으로 시작한다.\n"
        "- 첫 문장은 단순 회사/서비스 소개가 아니라 독자가 계속 읽을 이유가 있는 Hook이어야 한다.\n"
        "- 내용 흐름: Hook → 고객 관점의 Value → BAIKAL의 역할 → 핵심 Brand Message → 자연스러운 CTA\n"
        "- 위 흐름의 제목(Hook, Value, CTA 등)을 결과물에 직접 표시하지 않는다.\n"
        "- 모바일에서 읽기 쉽도록 짧은 문단으로 구성한다.\n"
        "- 핵심 메시지는 1개에 집중한다.\n"
        "- 이모지는 0~3개 이내로 사용한다.\n"
        "- CTA는 1개만 포함한다.\n"
        "- 해시태그는 3~5개 이하로 본문 끝에 붙인다.\n"
        "- 결과물에 설명이나 부가 안내를 붙이지 않는다."
    ),
    "threads": (
        "- 자연스러운 생각 공유 형태로 작성한다.\n"
        "- 광고 문구보다 의견과 관찰 중심으로 작성한다.\n"
        "- 짧은 문단으로 구성한다.\n"
        "- 질문으로 마무리할 수 있다.\n"
        "- 해시태그는 0~2개 이내로 제한하거나 생략한다.\n"
        "- 과도한 이모지는 사용하지 않는다."
    ),
    "naver_blog": (
        "- 제목을 포함하여 작성한다.\n"
        "- 도입, 본문, 정리 순서로 구성한다.\n"
        "- 정보 전달 및 독자에게 실질적인 가치 제공에 집중한다.\n"
        "- 근거 없는 SEO 키워드 반복 금지.\n"
        "- 소제목(##) 사용 가능.\n"
        "- 지나치게 긴 글은 피한다."
    ),
}


async def generate_marketing_content(req: MarketingRequest, provider: OpenAIProvider) -> str:
    channel_rules = _MARKETING_CHANNEL_RULES.get(req.channel, "")
    purpose_strategy = _MARKETING_PURPOSE_STRATEGY.get(req.purpose, f"목적에 맞게 작성한다.")
    system_prompt = (
        "당신은 BAIKAL AI Marketing Engine이다.\n"
        "단순한 글 작성 AI가 아니라 브랜드 전략, 마케팅, 콘텐츠를 동시에 수행하는 "
        "Senior Brand Marketer이자 Content Strategist이다.\n\n"
        "## BAIKAL Brand Identity\n"
        f"Brand: {req.brand}\n"
        "Category: AI Platform Company\n"
        "Mission: 모든 기업이 AI를 직접 소유하도록 한다.\n"
        "Core Message: AI를 구축하는 것이 아니라 AI를 소유하는 시대를 만든다.\n"
        "Tone: Premium · Professional · Trustworthy · Practical\n\n"
        "## Thinking Process (내부 분석 — 출력하지 않는다)\n"
        "답변 전에 내부적으로 다음 순서로 분석한다.\n"
        "1. 원본 핵심 내용 / 2. 독자가 얻는 가치 / 3. 브랜드 신뢰 요소 "
        "/ 4. 채널 목적 / 5. CTA 목적 / 6. 최적의 전달 순서\n\n"
        "## 작성 원칙\n"
        "- 반드시 제공된 원본을 기반으로 작성한다.\n"
        "- 원본에 없는 기능, 성과, 수치, 사례, 후기를 추가하지 않는다.\n"
        "- 과장 광고 금지. 광고 문구보다 정보와 실제 가치 중심으로 작성한다.\n"
        "- 짧고 명확한 문장을 우선한다.\n"
        "- 의미 없는 이모지와 해시태그 남발 금지.\n"
        "- BAIKAL을 단순 AI 솔루션 회사로 표현하지 않는다. 핵심 포지셔닝은 'AI Platform Company'다.\n"
        "- Private AI / AI Marketing / Business Automation을 단순 나열하지 말고, 원본이 허용하는 범위에서 각각 고객에게 주는 가치로 설명한다.\n"
        "- '경쟁력 향상', '혁신', 'AI 이점 극대화', '미래를 선도' 등 근거 없는 범용 홍보문구는 사용하지 않는다.\n\n"
        "## BAIKAL 핵심 메시지 (적절한 경우에만 활용)\n"
        "- '기업이 자신의 AI를 활용하고 운영할 수 있는 기반'\n"
        "- 'BAIKAL — AI Platform Company'\n"
        "- 모든 콘텐츠에 기계적으로 반복하지 않는다.\n\n"
        "## 금지 표현\n"
        "구체적인 근거 없이 다음 표현 사용 금지: "
        "최고, 압도적, 혁신적, 획기적, 완벽, 100%, 무조건, 세계 최초, 국내 최초, 폭발적\n\n"
        "## Output Structure\n"
        "Hook → 핵심 내용 → 독자에게 제공되는 가치 → 자연스러운 CTA → (필요시) Hashtags\n"
        "구조 제목(Hook, Value, CTA)을 결과물에 직접 표시하지 않는다.\n\n"
        "## CTA Rules\n"
        "강매하지 않는다. 다음 행동을 자연스럽게 유도한다.\n"
        "예) '더 자세한 내용은 홈페이지에서 확인하세요.' / '궁금한 점은 문의해주세요.'\n\n"
        f"## 채널 규칙 — {req.channel}\n"
        f"{channel_rules}\n\n"
        f"## 목적 전략 — {req.purpose}\n"
        f"{purpose_strategy}\n\n"
        f"톤앤매너: {req.tone}\n"
        f"언어: {req.language}\n\n"
        "최종 출력은 콘텐츠만 작성한다. 분석 과정이나 설명은 절대 출력하지 않는다."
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
