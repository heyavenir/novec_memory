#!/usr/bin/env python3
"""
ASMR — Agentic Search and Memory Retrieval
CLI Entry Point

사용법:
  python cli.py ingest --session "세션 내용" --date 2024-03-10
  python cli.py ingest --file sessions.jsonl
  python cli.py query  "내 생일에 뭐 선물해줄까?"
  python cli.py store  (Knowledge Store 조회)
  python cli.py chain  --fact-id fh_001
  python cli.py reset  (DB 초기화)
  python cli.py demo   (샘플 세션으로 전체 파이프라인 실행)
"""
import asyncio
import json
import sys
import os

import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from rich.rule import Rule
from rich import box

from asmr.config import LLM_BASE_URL, LLM_MODEL, DB_PATH
from asmr.knowledge_store import KnowledgeStore
from asmr.agents import run_ingestion, run_search, run_answering

console = Console()

# ── 샘플 세션 (demo 커맨드용) ──────────────────────────────
DEMO_SESSIONS = [
    {"id": "s03", "date": "2024-03-10", "text": "나 매일 아침 스타벅스 라떼 마셔. 진짜 없으면 못 살아."},
    {"id": "s15", "date": "2024-07-22", "text": "커피 끊었어. 위장이 너무 안 좋아서. 요즘 루이보스 마셔."},
    {"id": "s28", "date": "2024-09-05", "text": "나 비건 됐어. 동물성 식품 다 끊었어."},
    {"id": "s41", "date": "2024-11-10", "text": "내 생일이 11월 23일인데, 뭐 선물해줄까?"},
]
DEMO_QUERY = "내 생일에 뭐 선물해줄까?"


# ── 공통 헬퍼 ──────────────────────────────────────────────
def _header():
    console.print(Rule(style="blue"))
    console.print(
        "[bold blue]  ASMR[/bold blue]  [dim]Agentic Search & Memory Retrieval[/dim]"
        f"  [dim]model={LLM_MODEL}  db={DB_PATH}[/dim]"
    )
    console.print(Rule(style="blue"))


def _print_ingestion_result(result: dict):
    console.print()
    t = Table(box=box.SIMPLE_HEAVY, show_header=False, padding=(0, 2))
    t.add_row("[bold]신규 Facts[/bold]",   f"[green]{result['new_facts']}[/green]")
    t.add_row("[bold]Supersede 연결[/bold]",f"[yellow]{result['supersede_links']}[/yellow]")
    t.add_row("[bold]Active[/bold]",        f"[green]{result['active']}[/green]")
    t.add_row("[bold]Superseded[/bold]",    f"[red]{result['superseded']}[/red]")
    t.add_row("[bold]총 Facts[/bold]",      str(result["total"]))
    console.print(Panel(t, title="[bold green]✓ Ingestion 완료[/bold green]", border_style="green"))

    console.print("[dim]Agent별 추출:[/dim]")
    for agent, cnt in result["by_agent"].items():
        console.print(f"  [cyan]{agent}[/cyan]: {cnt}개")
    console.print()


def _print_store(store: KnowledgeStore):
    facts = store.get_all()
    counts = store.count()

    console.print(
        f"\n[bold]Knowledge Store[/bold]  "
        f"active=[green]{counts.get('active',0)}[/green]  "
        f"superseded=[red]{counts.get('superseded',0)}[/red]  "
        f"total={len(facts)}\n"
    )

    t = Table(
        "status", "fact_id", "category", "cluster", "content",
        box=box.SIMPLE, padding=(0, 1),
    )
    for f in facts:
        s_color = "green" if f.status == "active" else "red"
        sup_note = f" [dim]→ {f.superseded_by}[/dim]" if f.superseded_by else ""
        t.add_row(
            f"[{s_color}]{f.status}[/{s_color}]",
            f"[cyan]{f.fact_id}[/cyan]",
            f.category,
            f"[yellow]{f.topic_cluster}[/yellow]",
            f.content[:70] + ("…" if len(f.content) > 70 else "") + sup_note,
        )
    console.print(t)

    # supersedes 체인 표시
    chains = [(f.supersedes, f.fact_id) for f in facts if f.supersedes]
    if chains:
        console.print("\n[bold yellow]🔗 Supersedes 체인[/bold yellow]")
        for old_id, new_id in chains:
            old_f = store.get_by_id(old_id)
            new_f = store.get_by_id(new_id)
            old_txt = old_f.content[:40] if old_f else "?"
            new_txt = new_f.content[:40] if new_f else "?"
            console.print(
                f"  [red]{old_id}[/red] [dim]{old_txt}…[/dim]"
                f" → [green]{new_id}[/green] [dim]{new_txt}…[/dim]"
            )
    console.print()


def _print_search(context: dict):
    console.print()
    for label, key, color in [
        ("SA-1  Direct Seeker",    "direct",    "green"),
        ("SA-2  Inference Engine", "inference", "yellow"),
        ("SA-3  Temporal Reasoner","temporal",  "magenta"),
    ]:
        data = context.get(key, {})
        lines = []
        for k in ("findings", "inferences", "implications", "warnings", "timeline", "patterns"):
            items = data.get(k, [])
            if items:
                lines.append(f"[dim]{k}:[/dim]")
                for item in items:
                    lines.append(f"  • {item}")
        summary = data.get("summary") or data.get("current_state", "")
        if summary:
            lines.append(f"[dim]→ {summary}[/dim]")
        body = "\n".join(lines) if lines else "[dim](결과 없음)[/dim]"
        console.print(Panel(body, title=f"[bold {color}]{label}[/bold {color}]", border_style=color))
    console.print()


def _print_answering(result: dict):
    variants  = result["variants"]
    consensus = result["consensus"]

    # Variant 요약
    console.print("[bold]12개 Variant 답변 요약[/bold]")
    t = Table("idx", "variant", "answer_preview", box=box.SIMPLE, padding=(0,1))
    for v in variants:
        ans = v.get("answer", "")
        t.add_row(
            str(v["idx"]+1),
            f"[cyan]{v['variant']}[/cyan]",
            ans[:80] + ("…" if len(ans) > 80 else ""),
        )
    console.print(t)

    # Consensus
    console.print()
    lines = []
    lines.append(f"[bold]{consensus.get('answer','')}[/bold]")
    if consensus.get("key_facts"):
        lines.append("\n[dim]근거 Facts:[/dim]")
        for f in consensus["key_facts"]:
            lines.append(f"  [green]✓[/green] {f}")
    if consensus.get("warnings"):
        lines.append("\n[dim]⚠ 주의 사항:[/dim]")
        for w in consensus["warnings"]:
            lines.append(f"  [red]⚠[/red] {w}")
    if consensus.get("variant_consensus"):
        lines.append(f"\n[dim]{consensus['variant_consensus']}[/dim]")
    conf = consensus.get("confidence", 0)
    conf_color = "green" if conf >= 0.8 else "yellow" if conf >= 0.5 else "red"
    lines.append(f"\n[dim]confidence:[/dim] [{conf_color}]{conf}[/{conf_color}]")

    console.print(Panel(
        "\n".join(lines),
        title="[bold blue]⚖ Consensus — 최종 답변[/bold blue]",
        border_style="blue",
    ))
    console.print()


# ── CLI Commands ───────────────────────────────────────────
@click.group()
def cli():
    """ASMR — Agentic Search and Memory Retrieval CLI"""
    pass


@cli.command()
@click.option("--session", "-s", multiple=True, help="세션 텍스트 (여러 번 사용 가능)")
@click.option("--date",    "-d", multiple=True, help="날짜 (--session과 1:1 대응)")
@click.option("--file",    "-f", type=click.Path(), help="JSON Lines 파일 (id, date, text)")
def ingest(session, date, file):
    """세션을 수집하여 Knowledge Store에 저장 (Phase 1)."""
    _header()
    store = KnowledgeStore()
    sessions = []

    if file:
        with open(file) as fh:
            for line in fh:
                line = line.strip()
                if line:
                    sessions.append(json.loads(line))
    elif session:
        for i, (s, d) in enumerate(zip(session, date or [None]*len(session))):
            sessions.append({"id": f"cli_{i:03d}", "date": d or "unknown", "text": s})
    else:
        console.print("[red]세션을 입력하세요. --session 또는 --file 사용.[/red]")
        sys.exit(1)

    console.print(f"[bold]{len(sessions)}개 세션 → Ingestion 시작[/bold]\n")
    for s in sessions:
        console.print(f"  [cyan][{s['id']}][/cyan] {s['date']}  {s['text'][:60]}…")
    console.print()

    result = asyncio.run(run_ingestion(sessions, store))
    _print_ingestion_result(result)


@cli.command()
@click.argument("question")
@click.option("--phase", type=click.Choice(["all", "search", "answer"]), default="all",
              help="실행할 Phase (기본: all)")
def query(question, phase):
    """질문에 대한 검색 + 12-Variant Answering 실행 (Phase 2 + 3)."""
    _header()
    store = KnowledgeStore()

    counts = store.count()
    if not counts:
        console.print("[red]Knowledge Store가 비어 있습니다. ingest를 먼저 실행하세요.[/red]")
        sys.exit(1)

    console.print(f"[bold]질문:[/bold] {question}\n")
    console.print(
        f"[dim]Store: active={counts.get('active',0)}, "
        f"superseded={counts.get('superseded',0)}[/dim]\n"
    )

    context = asyncio.run(run_search(question, store))
    _print_search(context)

    if phase in ("all", "answer"):
        result = asyncio.run(run_answering(question, context))
        _print_answering(result)


@cli.command()
@click.option("--active-only", is_flag=True, default=False)
def store(active_only):
    """Knowledge Store 내용 조회."""
    _header()
    ks = KnowledgeStore()
    _print_store(ks)


@cli.command()
@click.argument("fact_id")
def chain(fact_id):
    """특정 fact의 supersedes 체인 추적."""
    _header()
    ks = KnowledgeStore()
    ch = ks.get_chain(fact_id)
    if not ch:
        console.print(f"[red]Fact not found: {fact_id}[/red]")
        return
    console.print(f"\n[bold]Supersedes 체인: {fact_id}[/bold]\n")
    for i, f in enumerate(ch):
        color = "green" if f.status == "active" else "red"
        arrow = "→ " if i > 0 else "   "
        console.print(
            f"{arrow}[{color}][{f.status.upper()}][/{color}]  "
            f"[cyan]{f.fact_id}[/cyan]  {f.content}"
        )
        if f.verbatim_excerpt:
            console.print(f"     [dim]\"{f.verbatim_excerpt}\"[/dim]")
    console.print()


@cli.command()
@click.option("--yes", "-y", is_flag=True, help="확인 없이 삭제")
def reset(yes):
    """Knowledge Store 초기화."""
    _header()
    if not yes:
        click.confirm("Knowledge Store를 초기화하겠습니까?", abort=True)
    ks = KnowledgeStore()
    ks.clear()
    console.print("[green]✓ Knowledge Store 초기화 완료[/green]")


@cli.command()
@click.option("--query", "-q", "question", default=DEMO_QUERY,
              help=f"쿼리 (기본: '{DEMO_QUERY}')")
@click.option("--reset-db", is_flag=True, default=False, help="DB 초기화 후 실행")
def demo(question, reset_db):
    """
    샘플 세션으로 전체 파이프라인 실행.

    커피→끊음→비건→생일 시나리오를 수집하고 쿼리까지 실행.
    """
    _header()
    store = KnowledgeStore()

    if reset_db:
        store.clear()
        console.print("[yellow]DB 초기화됨[/yellow]\n")

    console.print("[bold]Demo 시나리오[/bold]\n")
    for s in DEMO_SESSIONS:
        console.print(f"  [cyan][{s['id']}][/cyan] {s['date']}  {s['text']}")
    console.print()

    # Phase 1
    console.print(Rule("[bold blue]Phase 1 — Ingestion[/bold blue]", style="blue"))
    result = asyncio.run(run_ingestion(DEMO_SESSIONS, store))
    _print_ingestion_result(result)

    # Phase 2
    console.print(Rule("[bold blue]Phase 2 — Search[/bold blue]", style="blue"))
    console.print(f"[bold]질문:[/bold] {question}\n")
    context = asyncio.run(run_search(question, store))
    _print_search(context)

    # Phase 3
    console.print(Rule("[bold blue]Phase 3 — 12-Variant + Consensus[/bold blue]", style="blue"))
    answer_result = asyncio.run(run_answering(question, context))
    _print_answering(answer_result)

    # Store 요약
    console.print(Rule("[bold]Knowledge Store 최종 상태[/bold]"))
    _print_store(store)


@cli.command()
def config():
    """현재 LLM / DB 설정 확인."""
    _header()
    console.print(f"[bold]LLM URL[/bold]  : {LLM_BASE_URL}")
    console.print(f"[bold]모델[/bold]     : {LLM_MODEL}")
    console.print(f"[bold]DB 경로[/bold]  : {DB_PATH}")
    console.print()
    console.print("[dim]환경변수로 변경:[/dim]")
    console.print("  ASMR_LLM_URL  → Ollama 주소 (기본: http://localhost:11434/v1)")
    console.print("  ASMR_MODEL    → 모델명 (기본: llama3.1)")
    console.print("  ASMR_LLM_KEY  → API 키 (Ollama: 아무 값, OpenAI: sk-...)")
    console.print("  ASMR_DB       → SQLite DB 경로")
    console.print()
    console.print("[bold]OpenAI 사용 예시:[/bold]")
    console.print("  export ASMR_LLM_URL=https://api.openai.com/v1")
    console.print("  export ASMR_LLM_KEY=sk-...")
    console.print("  export ASMR_MODEL=gpt-4o-mini")


if __name__ == "__main__":
    cli()
