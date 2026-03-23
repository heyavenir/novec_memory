"""
Phase 1 — Observer Agent 3개 병렬 실행
"""
import asyncio
from datetime import datetime
from rich.console import Console
from asmr.llm import chat, parse_json
from asmr.knowledge_store import KnowledgeStore, Fact
from asmr.agents.prompts import FACT_HUNTER, CONTEXT_WEAVER, TIMELINE_TRACKER
from asmr.config import MODEL_OBSERVER

console = Console()


def _build_user_msg(sessions: list[dict], existing_facts: list[Fact]) -> str:
    session_str = "\n\n".join(
        f"[{s['id']} | {s['date']}]\n{s['text']}"
        for s in sessions
    )
    existing_str = (
        "\n".join(f"[{f.fact_id}|{f.status}] {f.content}" for f in existing_facts)
        if existing_facts
        else "없음 (첫 번째 ingestion)"
    )
    return (
        f"=== 세션 데이터 ===\n{session_str}\n\n"
        f"=== EXISTING FACTS (supersedes 감지용) ===\n{existing_str}"
    )


async def _run_observer(
    name: str,
    prefix: str,
    system: str,
    user_msg: str,
    live,
) -> list[dict]:
    """단일 Observer Agent 실행."""
    live.update(f"[cyan]  ⟳ {name}[/cyan] 실행 중...")
    try:
        raw = await chat(system=system, user=user_msg, temperature=0.3, model=MODEL_OBSERVER)
        parsed = parse_json(raw)
        if not isinstance(parsed, list):
            console.print(f"[yellow]  ⚠ {name}: JSON 파싱 실패, 빈 결과 반환[/yellow]")
            return []
        # fact_id prefix 보정
        for i, f in enumerate(parsed):
            if not isinstance(f.get("fact_id"), str) or not f["fact_id"].startswith(prefix):
                f["fact_id"] = f"{prefix}_{i:03d}_{datetime.now().strftime('%H%M%S')}"
        live.update(f"[green]  ✓ {name}[/green] — {len(parsed)}개 facts 추출")
        return parsed
    except Exception as e:
        live.update(f"[red]  ✗ {name}: {e}[/red]")
        return []


def _dicts_to_facts(raw_list: list[dict], source_agent: str) -> list[Fact]:
    facts = []
    for d in raw_list:
        if not isinstance(d, dict) or not d.get("content"):
            continue
        facts.append(Fact(
            fact_id=d.get("fact_id", f"auto_{len(facts)}"),
            category=d.get("category", "updates"),
            tags=d.get("tags", []) if isinstance(d.get("tags"), list) else [],
            topic_cluster=d.get("topic_cluster", "기타"),
            content=d["content"],
            temporality=d.get("temporality", "permanent"),
            status="active",
            supersedes=d.get("supersedes") or None,
            verbatim_excerpt=d.get("verbatim_excerpt", ""),
            confidence=float(d.get("confidence", 0.8)),
            source_agent=source_agent,
        ))
    return facts


def _apply_supersedes(new_facts: list[Fact], store: KnowledgeStore) -> int:
    """
    새 facts의 supersedes 관계를 Knowledge Store에 반영.
    Phase 2 (후처리): 모든 Agent 완료 후 실행.
    """
    count = 0
    for nf in new_facts:
        if nf.supersedes:
            ok = store.mark_superseded(nf.supersedes, nf.fact_id)
            if ok:
                count += 1
    return count


async def run_ingestion(
    sessions: list[dict],
    store: KnowledgeStore,
) -> dict:
    """
    Phase 1 전체 파이프라인.
    3개 Observer Agent 병렬 실행 → 후처리 supersedes 연결 → 저장.
    """
    from rich.live import Live
    existing = store.get_all()
    user_msg = _build_user_msg(sessions, existing)

    with Live("", console=console, refresh_per_second=4) as live:
        live.update("[bold blue]◆ Phase 1: Observer Agents 병렬 실행 중...[/bold blue]")

        r1, r2, r3 = await asyncio.gather(
            _run_observer("Fact Hunter",     "fh", FACT_HUNTER,     user_msg, live),
            _run_observer("Context Weaver",  "cw", CONTEXT_WEAVER,  user_msg, live),
            _run_observer("Timeline Tracker","tt", TIMELINE_TRACKER,user_msg, live),
        )

    all_dicts = (
        [(d, "Fact Hunter")     for d in r1] +
        [(d, "Context Weaver")  for d in r2] +
        [(d, "Timeline Tracker")for d in r3]
    )

    new_facts = []
    for d, agent in all_dicts:
        facts = _dicts_to_facts([d], agent)
        new_facts.extend(facts)

    # 저장 먼저 — 같은 세션 내 팩트 간 supersedes도 처리하려면 DB에 존재해야 함
    for f in new_facts:
        store.save(f)

    # supersedes 후처리 (저장 완료 후 실행)
    chain_count = _apply_supersedes(new_facts, store)

    counts = store.count()
    return {
        "new_facts":       len(new_facts),
        "supersede_links": chain_count,
        "active":          counts.get("active", 0),
        "superseded":      counts.get("superseded", 0),
        "total":           sum(counts.values()),
        "by_agent": {
            "Fact Hunter":     len(r1),
            "Context Weaver":  len(r2),
            "Timeline Tracker":len(r3),
        }
    }
