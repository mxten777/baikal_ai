import hmac
from typing import Optional
from fastapi import Header
from fastapi.exceptions import HTTPException
from starlette.status import HTTP_401_UNAUTHORIZED
from app.config import get_settings


class UnauthorizedError(HTTPException):
    def __init__(self):
        super().__init__(status_code=HTTP_401_UNAUTHORIZED, detail="UNAUTHORIZED")


def verify_api_key(x_api_key: Optional[str] = Header(None, alias="X-API-Key")) -> str:
    if not x_api_key:
        raise UnauthorizedError()
    settings = get_settings()
    # 상수 시간 비교로 타이밍 공격 방지
    if not hmac.compare_digest(x_api_key.encode(), settings.API_KEY.encode()):
        raise UnauthorizedError()
    return x_api_key
