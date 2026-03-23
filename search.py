"""
Phase 2 — Search Agent 3개 병렬 실행
"""
import asyncio
from rich.console import Console
from asmr.llm import chat, parse_json
from asmr.knowledge_store import KnowledgeStore
from asmr.agents.prompts import DIRECT_SEEKER, INFERENCE_ENGINE, TEMPORAL_REASONER
from asmr.config import MODEL_SEARCH

console = Console()


def _build_query_msg(query: str, store: KnowledgeStore) -> str:
    all_facts   = store.get_all()
    active_facts = store.get_active()

    active_str = store.facts_to_text(active_facts)
    all_str    = store.facts_to_text(all_facts)

    return (
        f'질문: "{query}"\n\n'
        f"--- ACTIVE FACTS (현재 유효한 사실) ---\n{active_str}\n\n"
        f"--- ALL FACTS (superseded 포함 — 이력/함의 추출용) ---\n{all_str}"
    )


async def _run_search(name: str, system: str, user_msg: str) -> dict:
    try:
        raw = await chat(system=system, user=user_msg, temperature=0.4, model=MODEL_SEARCH)
        parsed = parse_json(raw)
        if isinstance(parsed, dict):
            return parsed
        return {"raw": raw, "summary": raw[:120]}
    except Exception as e:
        return {"error": str(e), "summary": f"오류: {e}"}


async def run_search(query: str, store: KnowledgeStore) -> dict:
    """
    Phase 2: 3개 Search Agent 병렬 실행 → Context Package 조립.
    """
    user_msg = _build_query_msg(query, store)

    console.print("[bold blue]◆ Phase 2: Search Agents 병렬 실행 중...[/bold blue]")

    (direct, inference, temporal) = await asyncio.gather(
        _run_search("Direct Seeker",    DIRECT_SEEKER,    user_msg),
        _run_search("Inference Engine", INFERENCE_ENGINE, user_msg),
        _run_search("Temporal Reasoner",TEMPORAL_REASONER,user_msg),
    )

    context_package = {
        "query":     query,
        "direct":    direct,
        "inference": inference,
        "temporal":  temporal,
    }
    return context_package
