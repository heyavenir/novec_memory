"""
LLM 설정 — Ollama (기본) 또는 OpenAI 호환 엔드포인트
"""
import os

# ── LLM 기본 설정 ─────────────────────────────────────
LLM_BASE_URL = os.getenv("ASMR_LLM_URL", "http://localhost:11434/v1")
LLM_API_KEY  = os.getenv("ASMR_LLM_KEY", "ollama")   # Ollama는 아무 값이나 OK
LLM_MODEL    = os.getenv("ASMR_MODEL",   "llama3.1")  # 기본 모델 (미지정 시 fallback)

# ── 역할별 모델 (미설정 시 LLM_MODEL로 fallback) ──────
MODEL_OBSERVER   = os.getenv("ASMR_MODEL_OBSERVER",   LLM_MODEL)  # Phase 1: 사실 추출 (temp 0.3)
MODEL_SEARCH     = os.getenv("ASMR_MODEL_SEARCH",     LLM_MODEL)  # Phase 2: 검색 (temp 0.4)
MODEL_VARIANT    = os.getenv("ASMR_MODEL_VARIANT",    LLM_MODEL)  # Phase 3: Answering variant (temp 0.6)
MODEL_CONSENSUS  = os.getenv("ASMR_MODEL_CONSENSUS",  LLM_MODEL)  # Phase 3: Consensus (temp 0.0)
MODEL_JUDGE      = os.getenv("ASMR_MODEL_JUDGE",      LLM_MODEL)  # eval: LLM-as-judge (temp 0.0)

# ── DB ────────────────────────────────────────────────
DB_PATH = os.getenv("ASMR_DB", "asmr_memory.db")

# ── Agent 설정 ────────────────────────────────────────
INGESTION_MAX_WORKERS = 3   # Observer Agent 병렬 수
SEARCH_MAX_WORKERS    = 3   # Search Agent 병렬 수
VARIANT_COUNT         = 12  # Answering variant 수

# ── 6가지 카테고리 ────────────────────────────────────
CATEGORIES = [
    "personal_info",
    "preferences",
    "events",
    "temporal",
    "updates",
    "assistant_info",
]
