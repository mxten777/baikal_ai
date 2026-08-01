# BAIKAL AI

여러 프로젝트에서 공통으로 사용할 AI 실행 엔진입니다. FastAPI 기반으로 콘텐츠 생성, 요약, 분류, 문의 분석 API를 제공합니다.

---

## 로컬 실행

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt   # Windows
# source .venv/bin/activate && pip install -r requirements.txt  # Linux/Mac

cp .env.example .env   # .env 편집 후 API_KEY, LLM_API_KEY 설정

uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## 환경변수 설정

`.env.example`을 복사하여 `.env`로 저장하고 다음 값을 설정합니다.

| 변수 | 설명 |
|------|------|
| `API_KEY` | 이 서버에 접근하는 클라이언트의 API Key |
| `LLM_API_KEY` | OpenAI 또는 호환 API Key |
| `LLM_MODEL` | 사용할 모델 (예: `gpt-4o-mini`) |
| `LLM_BASE_URL` | OpenAI 호환 API URL (기본값: OpenAI) |
| `LLM_TIMEOUT` | LLM 응답 타임아웃 (초, 기본값: 60) |

## Docker 실행

```bash
cp .env.example .env   # .env 설정 필수

docker build -t baikal-ai:phase1 .
docker compose up -d

docker compose logs -f baikal-ai
```

## API 목록

| Method | Endpoint | 인증 | 설명 |
|--------|----------|------|------|
| GET | `/health` | 없음 | 서비스 상태 확인 |
| POST | `/content` | X-API-Key | 콘텐츠 생성 |
| POST | `/summary` | X-API-Key | 텍스트 요약 |
| POST | `/classify` | X-API-Key | 텍스트 분류 |
| POST | `/inquiry` | X-API-Key | 문의 분석 |

## 테스트 실행

```bash
python -m pytest tests/ -v
```

## curl 호출 예제

```bash
# Health
curl http://localhost:8000/health

# 콘텐츠 생성
curl -X POST http://localhost:8000/content \
  -H "X-API-Key: your-api-key" \
  -H "Content-Type: application/json" \
  -d '{"topic": "복합문화공간 여름 행사", "purpose": "블로그 소개"}'

# 텍스트 요약
curl -X POST http://localhost:8000/summary \
  -H "X-API-Key: your-api-key" \
  -H "Content-Type: application/json" \
  -d '{"text": "요약할 텍스트...", "max_sentences": 3}'

# 텍스트 분류
curl -X POST http://localhost:8000/classify \
  -H "X-API-Key: your-api-key" \
  -H "Content-Type: application/json" \
  -d '{"text": "공간을 대여하고 싶습니다.", "categories": ["예약", "대관", "웨딩", "불만", "기타"]}'

# 문의 분석
curl -X POST http://localhost:8000/inquiry \
  -H "X-API-Key: your-api-key" \
  -H "Content-Type: application/json" \
  -d '{"name": "홍길동", "email": "user@example.com", "message": "10월 기업 행사 대관 문의드립니다."}'
```

## Phase 1 제한사항

- Provider: OpenAI 및 OpenAI 호환 API만 지원
- `LLM_API_KEY` 미설정 시 LLM 호출 API는 503 반환
- 테스트는 실제 LLM 호출 없이 Mock 기반으로 동작
- 로그는 콘솔 출력만 지원
