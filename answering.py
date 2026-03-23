"""
Phase 3 — 12-Variant Answering + Consensus Aggregator
"""
import asyncio
import json
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from asmr.llm import chat, parse_json
from asmr.agents.prompts import ANSWERING_VARIANTS, CONSENSUS_AGGREGATOR
from asmr.config import MODEL_VARIANT, MODEL_CONSENSUS

console = Console()


def _build_variant_msg(query: str, context: dict) -> str:
    return (
        f'질문: "{query}"\n\n'
        f"[직접 사실 — Direct Seeker]\n{json.dumps(context['direct'], ensure_ascii=False, indent=2)}\n\n"
        f"[맥락/함의 — Inference Engine]\n{json.dumps(context['inference'], ensure_ascii=False, indent=2)}\n\n"
        f"[타임라인 — Temporal Reasoner]\n{json.dumps(context['temporal'], ensure_ascii=False, indent=2)}"
    )


async def _run_variant(idx: int, name: str, instruction: str, user_msg: str) -> dict:
    system = (
        f"You are Answering Agent {idx+1} ({name}) in an ASMR memory system.\n"
        f"Style instruction: {instruction}\n"
        "Answer the user's question in Korean using the provided context.\n"
        "Return ONLY JSON: {\"answer\": \"string\", \"key_points\": [\"string\"]}"
    )
    try:
        raw = await chat(system=system, user=user_msg, temperature=0.6, model=MODEL_VARIANT)
        parsed = parse_json(raw)
        if isinstance(parsed, dict):
            return {"variant": name, "idx": idx, **parsed}
        return {"variant": name, "idx": idx, "answer": raw[:300], "key_points": []}
    except Exception as e:
        return {"variant": name, "idx": idx, "answer": f"오류: {e}", "key_points": []}


async def _run_consensus(query: str, variants: list[dict]) -> dict:
    variants_text = "\n\n".join(
        f"[Variant {v['idx']+1}: {v['variant']}]\n{v.get('answer','')}"
        for v in variants
    )
    user_msg = f'질문: "{query}"\n\n=== 12개 Variant 답변 ===\n{variants_text}'
    try:
        raw = await chat(system=CONSENSUS_AGGREGATOR, user=user_msg, temperature=0.0, model=MODEL_CONSENSUS)
        parsed = parse_json(raw)
        if isinstance(parsed, dict):
            return parsed
        return {"answer": raw, "key_facts": [], "warnings": [], "confidence": 0.7, "variant_consensus": ""}
    except Exception as e:
        return {"answer": f"Consensus 오류: {e}", "key_facts": [], "warnings": [], "confidence": 0.0}


async def run_answering(query: str, context: dict) -> dict:
    """
    Phase 3:
    1. 12개 Variant Agent 병렬 실행
    2. Consensus Aggregator (temp=0) 단일 답변 수렴
    """
    user_msg = _build_variant_msg(query, context)

    console.print(f"[bold blue]◆ Phase 3: 12-Variant 병렬 실행 중...[/bold blue]")

    # 12개 동시 실행
    tasks = [
        _run_variant(i, name, instruction, user_msg)
        for i, (name, instruction) in enumerate(ANSWERING_VARIANTS)
    ]
    variants = await asyncio.gather(*tasks)

    console.print("[bold blue]◆ Consensus Aggregator 실행 중...[/bold blue]")
    consensus = await _run_consensus(query, list(variants))

    return {
        "variants":  list(variants),
        "consensus": consensus,
    }
