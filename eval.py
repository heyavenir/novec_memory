#!/usr/bin/env python3
"""
LongMemEval 벤치마크 평가 스크립트

사용법:
  # 데이터셋 다운로드
  git clone https://github.com/xiaowu0162/LongMemEval
  # LongMemEval/data/ 폴더에서 JSON 파일 확인

  # 평가 실행
  python eval.py --data LongMemEval/data/longmemeval_s.json
  python eval.py --data LongMemEval/data/longmemeval_s.json --limit 10   # 빠른 테스트
  python eval.py --data longmemeval_s.json --output results.json          # 결과 저장
  python eval.py --data longmemeval_s.json --skip-abstention              # abstention 제외
"""
import asyncio
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, MofNCompleteColumn
from rich.rule import Rule
from rich import box

from asmr.config import LLM_MODEL, DB_PATH, MODEL_JUDGE
from asmr.knowledge_store import KnowledgeStore
from asmr.agents import run_ingestion, run_search, run_answering
from asmr.llm import chat

console = Console()

# 평가 DB — 메인 DB와 분리
EVAL_DB = os.getenv("ASMR_EVAL_DB", "eval_memory.db")


# ── LongMemEval 데이터 변환 ────────────────────────────────────

def _sessions_to_asmr(haystack_sessions: list, haystack_dates: list) -> list[dict]:
    """
    LongMemEval haystack_sessions → ASMR session 형식 변환.
    각 세션의 turns를 하나의 텍스트로 합칩니다.
    """
    asmr_sessions = []
    for i, (turns, date) in enumerate(zip(haystack_sessions, haystack_dates)):
        # turns: [{"role": "user"|"assistant", "content": "..."}]
        lines = []
        for turn in turns:
            role = "User" if turn.get("role") == "user" else "Assistant"
            content = turn.get("content", "").strip()
            if content:
                lines.append(f"{role}: {content}")
        text = "\n".join(lines)
        if text:
            asmr_sessions.append({
                "id": f"s{i+1:03d}",
                "date": str(date)[:10],  # ISO date 앞 10자
                "text": text,
            })
    return asmr_sessions


# ── LLM-as-Judge 채점 ─────────────────────────────────────────

JUDGE_SYSTEM = """You are an answer evaluation judge.
Compare the predicted answer with the ground truth answer and rate correctness.

Return ONLY JSON:
{
  "correct": true|false,
  "score": 0.0-1.0,
  "reason": "brief explanation in English"
}

Scoring guide:
- 1.0: Fully correct — same meaning, key facts match
- 0.5: Partially correct — some key info correct but incomplete or has minor errors
- 0.0: Wrong or missing critical information

Be lenient with phrasing differences. Focus on factual accuracy."""


async def _judge(question: str, prediction: str, ground_truth: str) -> dict:
    user_msg = (
        f"Question: {question}\n\n"
        f"Ground Truth: {ground_truth}\n\n"
        f"Predicted Answer: {prediction}"
    )
    try:
        raw = await chat(system=JUDGE_SYSTEM, user=user_msg, temperature=0.0, model=MODEL_JUDGE)
        # JSON 파싱
        from asmr.llm import parse_json
        parsed = parse_json(raw)
        if isinstance(parsed, dict) and "score" in parsed:
            return parsed
        return {"correct": False, "score": 0.0, "reason": f"judge parse failed: {raw[:100]}"}
    except Exception as e:
        return {"correct": False, "score": 0.0, "reason": f"judge error: {e}"}


# ── 단일 예제 평가 ────────────────────────────────────────────

async def _evaluate_example(example: dict, db_path: str) -> dict:
    """하나의 LongMemEval 예제를 평가합니다."""
    qid = example.get("question_id", "unknown")
    qtype = example.get("question_type", "unknown")
    question = example.get("question", "")
    ground_truth = example.get("answer", "")
    haystack_sessions = example.get("haystack_sessions", [])
    haystack_dates = example.get("haystack_dates", [])

    # 날짜 수가 세션 수보다 적으면 채우기
    if len(haystack_dates) < len(haystack_sessions):
        haystack_dates = haystack_dates + ["2024-01-01"] * (len(haystack_sessions) - len(haystack_dates))

    # 세션 변환
    sessions = _sessions_to_asmr(haystack_sessions, haystack_dates)
    if not sessions:
        return {
            "question_id": qid,
            "question_type": qtype,
            "question": question,
            "ground_truth": ground_truth,
            "prediction": "",
            "score": 0.0,
            "correct": False,
            "reason": "no sessions to ingest",
            "error": True,
        }

    # 예제별 독립 DB 사용
    store = KnowledgeStore(db_path)
    store.clear()

    try:
        # Phase 1: 세션 수집
        await run_ingestion(sessions, store)

        # Phase 2+3: 쿼리
        context = await run_search(question, store)
        result = await run_answering(question, context)
        prediction = result.get("consensus", {}).get("answer", "")

        # 채점
        judgment = await _judge(question, prediction, ground_truth)

        return {
            "question_id": qid,
            "question_type": qtype,
            "question": question,
            "ground_truth": ground_truth,
            "prediction": prediction,
            "score": judgment.get("score", 0.0),
            "correct": judgment.get("correct", False),
            "reason": judgment.get("reason", ""),
            "error": False,
        }
    except Exception as e:
        return {
            "question_id": qid,
            "question_type": qtype,
            "question": question,
            "ground_truth": ground_truth,
            "prediction": "",
            "score": 0.0,
            "correct": False,
            "reason": str(e),
            "error": True,
        }
    finally:
        store.clear()


# ── 결과 출력 ─────────────────────────────────────────────────

def _print_summary(results: list[dict]):
    console.print(Rule("[bold]평가 결과 요약[/bold]", style="blue"))

    # 전체 통계
    total = len(results)
    errors = sum(1 for r in results if r.get("error"))
    valid = [r for r in results if not r.get("error")]
    if valid:
        avg_score = sum(r["score"] for r in valid) / len(valid)
        correct = sum(1 for r in valid if r["correct"])
    else:
        avg_score, correct = 0.0, 0

    console.print(f"\n전체: {total}개  |  오류: {errors}개  |  유효: {len(valid)}개")
    console.print(f"정확도: [bold green]{correct}/{len(valid)} ({correct/len(valid)*100:.1f}%)[/bold green]" if valid else "")
    console.print(f"평균 점수: [bold]{avg_score:.3f}[/bold]\n")

    # 유형별 통계
    types: dict[str, list] = {}
    for r in valid:
        t = r["question_type"]
        types.setdefault(t, []).append(r)

    if types:
        table = Table(title="질문 유형별 성능", box=box.SIMPLE_HEAVY)
        table.add_column("Question Type", style="cyan")
        table.add_column("Count", justify="right")
        table.add_column("Correct", justify="right")
        table.add_column("Accuracy", justify="right")
        table.add_column("Avg Score", justify="right")
        for t, rs in sorted(types.items()):
            c = sum(1 for r in rs if r["correct"])
            s = sum(r["score"] for r in rs) / len(rs)
            table.add_row(
                t,
                str(len(rs)),
                str(c),
                f"{c/len(rs)*100:.1f}%",
                f"{s:.3f}",
            )
        console.print(table)


# ── CLI ──────────────────────────────────────────────────────

@click.command()
@click.option("--data",    "-d", required=True, help="LongMemEval JSON 파일 경로")
@click.option("--limit",   "-n", default=0,     help="평가할 최대 예제 수 (0 = 전체)", type=int)
@click.option("--output",  "-o", default="",    help="결과 저장 경로 (JSON)")
@click.option("--skip-abstention", is_flag=True, default=True,
              help="abstention 유형(_abs) 제외 (기본: True)")
@click.option("--concurrency", "-c", default=1, type=int,
              help="동시 평가 예제 수 (기본: 1, 높이면 빠르지만 LLM 부하 증가)")
def main(data, limit, output, skip_abstention, concurrency):
    """LongMemEval 벤치마크로 ASMR 파이프라인을 평가합니다."""
    console.print(Rule("[bold blue]ASMR — LongMemEval 평가[/bold blue]"))
    console.print(f"데이터: {data}  |  모델: {LLM_MODEL}  |  평가DB: {EVAL_DB}\n")

    # 데이터 로드
    path = Path(data)
    if not path.exists():
        console.print(f"[red]파일 없음: {data}[/red]")
        console.print("\n데이터셋 다운로드:")
        console.print("  git clone https://github.com/xiaowu0162/LongMemEval")
        console.print("  python eval.py --data LongMemEval/data/longmemeval_s.json")
        sys.exit(1)

    with open(path) as f:
        dataset = json.load(f)

    # abstention 제외
    if skip_abstention:
        before = len(dataset)
        dataset = [ex for ex in dataset if not ex.get("question_type", "").endswith("_abs")]
        skipped = before - len(dataset)
        if skipped:
            console.print(f"[dim]abstention 유형 {skipped}개 제외[/dim]")

    # 수량 제한
    if limit > 0:
        dataset = dataset[:limit]

    console.print(f"평가 예제: [bold]{len(dataset)}개[/bold]\n")

    # 평가 실행
    results = []
    asyncio.run(_run_eval(dataset, results, concurrency))

    # 결과 출력
    _print_summary(results)

    # 저장
    if output:
        with open(output, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        console.print(f"\n[green]결과 저장: {output}[/green]")


async def _run_eval(dataset: list, results: list, concurrency: int):
    """concurrency 수만큼 동시 평가, 각 예제는 독립 DB 사용."""
    semaphore = asyncio.Semaphore(concurrency)

    async def bounded(example: dict, idx: int):
        db_path = EVAL_DB.replace(".db", f"_{idx}.db")
        async with semaphore:
            console.print(f"[dim][{idx+1}/{len(dataset)}][/dim] {example.get('question_id')} ({example.get('question_type')})")
            result = await _evaluate_example(example, db_path)
            score_str = f"[green]{result['score']:.2f}[/green]" if result["score"] >= 0.5 else f"[red]{result['score']:.2f}[/red]"
            console.print(f"  → {score_str}  {result['reason'][:80]}")
            # 임시 DB 정리
            try:
                Path(db_path).unlink(missing_ok=True)
            except Exception:
                pass
            return result

    tasks = [bounded(ex, i) for i, ex in enumerate(dataset)]
    for coro in asyncio.as_completed(tasks):
        results.append(await coro)


if __name__ == "__main__":
    main()
