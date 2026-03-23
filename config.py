"""
LLM 설정 — Ollama (기본) 또는 OpenAI 호환 엔드포인트
"""
import os

# ── LLM 기본 설정 ─────────────────────────────────────
LLM_BASE_URL = os.getenv("ASMR_LLM_URL", "http://localhost:11434/v1")
LLM_API_KEY  = os.getenv("ASMR_LLM_KEY", "ollama")   # Ollama는 아무 값이나 OK
LLM_MODEL    = os.getenv("ASMR_MODEL",   "llama3.1")  # 로컬 모델명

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
