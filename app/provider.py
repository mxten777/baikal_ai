import logging
from dataclasses import dataclass
from typing import Optional
import httpx
from app.config import get_settings

logger = logging.getLogger("baikal.provider")


class LLMConfigError(Exception):
    """LLM 설정 오류"""
    pass


class LLMTimeoutError(Exception):
    """LLM 응답 타임아웃"""
    pass


class LLMProviderError(Exception):
    """LLM 외부 API 오류"""
    pass


@dataclass(frozen=True)
class GenerationResult:
    content: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class OpenAIProvider:
    def __init__(self):
        settings = get_settings()
        if not settings.LLM_API_KEY:
            raise LLMConfigError("LLM_API_KEY가 설정되지 않았습니다.")
        self._api_key = settings.LLM_API_KEY
        self._model = settings.LLM_MODEL or "gpt-4o-mini"
        self._base_url = settings.LLM_BASE_URL or "https://api.openai.com/v1"
        self._timeout = settings.LLM_TIMEOUT

    async def _request(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
        max_completion_tokens: Optional[int] = None,
    ) -> dict:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
        }
        if max_completion_tokens is not None:
            payload["max_completion_tokens"] = max_completion_tokens
        url = f"{self._base_url.rstrip('/')}/chat/completions"
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(url, headers=headers, json=payload)
                response.raise_for_status()
                return response.json()
        except httpx.TimeoutException:
            logger.warning("LLM 요청 타임아웃")
            raise LLMTimeoutError("LLM 응답 시간이 초과되었습니다.")
        except httpx.HTTPStatusError as e:
            logger.warning(f"LLM API HTTP 오류: {e.response.status_code}")
            raise LLMProviderError(f"LLM API 오류 (HTTP {e.response.status_code})")
        except Exception as e:
            logger.warning(f"LLM 호출 오류: {type(e).__name__}")
            raise LLMProviderError("LLM API 호출 중 오류가 발생했습니다.")

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
        max_completion_tokens: Optional[int] = None,
    ) -> str:
        data = await self._request(system_prompt, user_prompt, temperature, max_completion_tokens)
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            logger.warning("LLM 응답 형식 오류: %s", type(e).__name__)
            raise LLMProviderError("LLM API 호출 중 오류가 발생했습니다.") from e

    async def generate_with_usage(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
        max_completion_tokens: Optional[int] = None,
    ) -> GenerationResult:
        data = await self._request(system_prompt, user_prompt, temperature, max_completion_tokens)
        try:
            content = data["choices"][0]["message"]["content"]
            usage = data["usage"]
            tokens = (usage["prompt_tokens"], usage["completion_tokens"], usage["total_tokens"])
            if not isinstance(content, str) or any(type(value) is not int or value < 0 for value in tokens):
                raise ValueError("Invalid content or usage")
            return GenerationResult(content, *tokens)
        except (KeyError, IndexError, TypeError, ValueError) as e:
            logger.warning("LLM 응답 또는 사용량 형식 오류: %s", type(e).__name__)
            raise LLMProviderError("LLM API 응답 또는 사용량 형식이 올바르지 않습니다.") from e

    @property
    def model_name(self) -> str:
        return self._model

    @property
    def provider_name(self) -> str:
        return "openai"


def get_provider() -> OpenAIProvider:
    settings = get_settings()
    if not settings.LLM_API_KEY:
        raise LLMConfigError("LLM_API_KEY가 설정되지 않았습니다.")
    return OpenAIProvider()
