# ASMR — Agentic Search & Memory Retrieval

Supermemory 블로그의 ASMR 아키텍처를 검증하는 CLI 구현체.

## 아키텍처

```
Phase 1 — Data Ingestion
  ┌─────────────────────────────────────────┐
  │  Observer Agent 1: Fact Hunter          │  ← NER, 명시적 사실
  │  Observer Agent 2: Context Weaver   병렬│  ← 패턴, 함의, cascade
  │  Observer Agent 3: Timeline Tracker    │  ← 시간 순서, 상태 변화
  └─────────────────────────────────────────┘
             ↓ supersedes 체인 후처리
  Knowledge Store (SQLite, No Embeddings)

Phase 2 — Active Retrieval
  ┌─────────────────────────────────────────┐
  │  Search Agent 1: Direct Seeker          │  ← active facts 직접 탐색
  │  Search Agent 2: Inference Engine   병렬│  ← superseded 포함 함의 추출
  │  Search Agent 3: Temporal Reasoner     │  ← 타임라인 재구성
  └─────────────────────────────────────────┘
             ↓ Context Package 조립

Phase 3 — 12-Variant Answering + Consensus
  12개 Specialist Agents (병렬) → Consensus Aggregator (temp=0)
```

## 설치

```bash
pip install -r requirements.txt
```

## Ollama 설정 (기본)

```bash
# Ollama 설치 후 모델 pull
ollama pull llama3.1        # 권장 (8B)
ollama pull mistral         # 대안
ollama pull qwen2.5         # 한국어 강점

# Ollama 서버 실행
ollama serve
```

## 사용법

### 전체 파이프라인 데모 (커피→끊음→비건→생일 시나리오)
```bash
python cli.py demo
python cli.py demo --reset-db   # DB 초기화 후 실행
python cli.py demo -q "나에 대해 알고 있는 것 알려줘"
```

### 단계별 실행
```bash
# Phase 1: 세션 수집
python cli.py ingest -s "나 매일 아침 커피 마셔" -d 2024-03-10
python cli.py ingest -s "커피 끊었어 위장 때문에" -d 2024-07-22
python cli.py ingest -s "나 비건 됐어" -d 2024-09-05
python cli.py ingest -s "생일이 11월 23일인데 선물 뭐 줄까" -d 2024-11-10

# 파일로 일괄 수집 (JSON Lines 형식)
python cli.py ingest --file sessions.jsonl

# Knowledge Store 조회
python cli.py store

# supersedes 체인 추적
python cli.py chain fh_001

# Phase 2+3: 쿼리
python cli.py query "내 생일에 뭐 선물해줄까?"
python cli.py query "나에 대해 알고 있는 것 다 말해줘"

# DB 초기화
python cli.py reset
```

### 다른 LLM 연결
```bash
# 외부 OpenAI 호환 서버 (v1/chat/completions 엔드포인트)
export ASMR_LLM_URL=http://<서버IP>:<포트>/v1
export ASMR_MODEL=<모델명>
# API 키가 있으면:
export ASMR_LLM_KEY=your-api-key
python cli.py demo

# OpenAI
export ASMR_LLM_URL=https://api.openai.com/v1
export ASMR_LLM_KEY=sk-...
export ASMR_MODEL=gpt-4o-mini
python cli.py demo

# LM Studio
export ASMR_LLM_URL=http://localhost:1234/v1
export ASMR_MODEL=<LM Studio에서 로드한 모델명>
python cli.py demo

# Ollama 다른 모델 (JSON 준수 우수 순)
export ASMR_MODEL=qwen2.5:14b   # 추천
export ASMR_MODEL=llama3.1:8b   # 기본값
export ASMR_MODEL=mistral-nemo  # 경량
python cli.py demo

# 설정 확인
python cli.py config
```

> **모델 선택 팁**: 12개 에이전트가 동시에 JSON을 반환해야 하므로 JSON 준수도가 높은 모델이 유리합니다. `qwen2.5` 계열 추천.

### 역할별 모델 분리 설정

각 단계에 다른 모델을 지정할 수 있습니다. 미설정 시 `ASMR_MODEL`로 fallback됩니다.

```bash
export ASMR_MODEL=qwen2.5:14b            # 기본 모델 (모든 역할 fallback)

export ASMR_MODEL_OBSERVER=qwen2.5:14b  # Phase 1: 사실 추출 (temp 0.3)
export ASMR_MODEL_SEARCH=qwen2.5:7b     # Phase 2: 검색 (temp 0.4)
export ASMR_MODEL_VARIANT=qwen2.5:7b    # Phase 3: Answering variant (temp 0.6)
export ASMR_MODEL_CONSENSUS=qwen2.5:14b # Phase 3: Consensus 집계 (temp 0.0)
export ASMR_MODEL_JUDGE=qwen2.5:14b     # eval: LLM-as-judge 채점 (temp 0.0)
```

| 환경변수 | 역할 | 추천 전략 |
|---------|------|----------|
| `ASMR_MODEL_OBSERVER` | 사실 추출 — JSON 정확도 중요 | 크고 정확한 모델 |
| `ASMR_MODEL_SEARCH` | 검색 — 추론 능력 중요 | 중간 모델 |
| `ASMR_MODEL_VARIANT` | 12개 동시 답변 생성 — 속도 중요 | 빠른 경량 모델 |
| `ASMR_MODEL_CONSENSUS` | 최종 집계 — 정확도 중요 | 크고 정확한 모델 |
| `ASMR_MODEL_JUDGE` | 평가 채점 — 판단력 중요 | 가장 강력한 모델 |

## sessions.jsonl 형식

```jsonl
{"id": "s01", "date": "2024-03-10", "text": "나 매일 아침 스타벅스 라떼 마셔."}
{"id": "s02", "date": "2024-07-22", "text": "커피 끊었어. 위장이 안 좋아서."}
{"id": "s03", "date": "2024-09-05", "text": "나 비건 됐어."}
```

## LongMemEval 벤치마크 평가

블로그에서 ~99% 달성에 사용한 공식 벤치마크로 평가합니다.

```bash
# 1. 데이터셋 다운로드
git clone https://github.com/xiaowu0162/LongMemEval

# 2. 평가 실행 (전체)
python eval.py --data LongMemEval/data/longmemeval_s.json

# 3. 빠른 테스트 (10개만)
python eval.py --data LongMemEval/data/longmemeval_s.json --limit 10

# 4. 결과 저장
python eval.py --data LongMemEval/data/longmemeval_s.json --output results.json

# 5. 동시 평가 (빠르지만 LLM 부하 증가)
python eval.py --data LongMemEval/data/longmemeval_s.json --concurrency 3
```

**채점 방식**: LLM-as-judge (GPT-4o 방식과 동일) — 예측 답변을 ground truth와 비교해 0.0~1.0 점수 부여

**데이터셋 종류**:
| 파일 | 설명 | 토큰 수 |
|------|------|---------|
| `longmemeval_s.json` | Small — 128k 컨텍스트용 | ~115k |
| `longmemeval_m.json` | Medium — 더 긴 히스토리 | ~500k+ |

## 검증 포인트

| 포인트 | 확인 방법 |
|--------|-----------|
| 3개 Agent 병렬 수집 | `demo` 실행 후 로그에서 병렬 실행 확인 |
| supersedes 체인 | `store` 커맨드에서 체인 시각화 확인 |
| 커피 끊음 → 함의 추출 | query에서 Inference Engine 결과 확인 |
| 비건 cascade | Context Weaver가 동물성 전체 제한 추출하는지 |
| 12-Variant consensus | query에서 Variant 요약 + 최종 답변 비교 |
