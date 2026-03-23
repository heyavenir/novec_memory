"""
Knowledge Store — SQLite 기반 구조화 저장소
supersedes 체인 / active-superseded 상태 관리
"""
import sqlite3
import uuid
from datetime import datetime
from dataclasses import dataclass, field, asdict
from typing import Optional
from asmr.config import DB_PATH


# ── 데이터 모델 ────────────────────────────────────────────
@dataclass
class Fact:
    content:          str
    category:         str                    # 6가지 카테고리
    topic_cluster:    str                    # 검색 범위 좁히기용
    verbatim_excerpt: str = ""
    tags:             list[str] = field(default_factory=list)
    temporality:      str = "permanent"     # permanent | temporary
    status:           str = "active"        # active | superseded
    confidence:       float = 0.8
    fact_id:          str = field(default_factory=lambda: f"fact_{uuid.uuid4().hex[:8]}")
    session_id:       str = ""
    supersedes:       Optional[str] = None  # 이 fact가 대체하는 fact_id
    superseded_by:    Optional[str] = None  # 이 fact를 대체한 fact_id
    observed_at:      str = field(default_factory=lambda: datetime.now().isoformat())
    source_agent:     str = ""              # 어떤 Observer Agent가 추출했는지


# ── DB 초기화 ──────────────────────────────────────────────
def init_db(path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS facts (
            fact_id          TEXT PRIMARY KEY,
            session_id       TEXT,
            category         TEXT,
            tags             TEXT,           -- JSON 배열
            topic_cluster    TEXT,
            content          TEXT,
            temporality      TEXT DEFAULT 'permanent',
            status           TEXT DEFAULT 'active',
            observed_at      TEXT,
            supersedes       TEXT,
            superseded_by    TEXT,
            verbatim_excerpt TEXT,
            confidence       REAL DEFAULT 0.8,
            source_agent     TEXT
        )
    """)
    conn.commit()
    return conn


# ── CRUD ──────────────────────────────────────────────────
class KnowledgeStore:
    def __init__(self, path: str = DB_PATH):
        self.conn = init_db(path)

    # 저장 ─────────────────────────────────────────────────
    def save(self, fact: Fact) -> None:
        import json
        self.conn.execute("""
            INSERT OR REPLACE INTO facts
            (fact_id, session_id, category, tags, topic_cluster, content,
             temporality, status, observed_at, supersedes, superseded_by,
             verbatim_excerpt, confidence, source_agent)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            fact.fact_id, fact.session_id, fact.category,
            json.dumps(fact.tags, ensure_ascii=False),
            fact.topic_cluster, fact.content,
            fact.temporality, fact.status, fact.observed_at,
            fact.supersedes, fact.superseded_by,
            fact.verbatim_excerpt, fact.confidence, fact.source_agent,
        ))
        self.conn.commit()

    # supersede 처리 ───────────────────────────────────────
    def mark_superseded(self, old_fact_id: str, new_fact_id: str) -> bool:
        cur = self.conn.execute(
            "SELECT fact_id FROM facts WHERE fact_id=? AND status='active'",
            (old_fact_id,)
        )
        if not cur.fetchone():
            return False
        self.conn.execute(
            "UPDATE facts SET status='superseded', superseded_by=? WHERE fact_id=?",
            (new_fact_id, old_fact_id)
        )
        self.conn.commit()
        return True

    # 조회 ─────────────────────────────────────────────────
    def get_active(
        self,
        categories: list[str] | None = None,
        topic_clusters: list[str] | None = None,
    ) -> list[Fact]:
        import json
        clauses = ["status='active'"]
        params: list = []
        if categories:
            clauses.append(f"category IN ({','.join('?'*len(categories))})")
            params += categories
        if topic_clusters:
            clauses.append(f"topic_cluster IN ({','.join('?'*len(topic_clusters))})")
            params += topic_clusters
        where = " AND ".join(clauses)
        rows = self.conn.execute(
            f"SELECT * FROM facts WHERE {where} ORDER BY observed_at ASC", params
        ).fetchall()
        return [self._row_to_fact(r) for r in rows]

    def get_all(self) -> list[Fact]:
        import json
        rows = self.conn.execute(
            "SELECT * FROM facts ORDER BY observed_at ASC"
        ).fetchall()
        return [self._row_to_fact(r) for r in rows]

    def get_by_id(self, fact_id: str) -> Fact | None:
        row = self.conn.execute(
            "SELECT * FROM facts WHERE fact_id=?", (fact_id,)
        ).fetchone()
        return self._row_to_fact(row) if row else None

    def count(self) -> dict:
        rows = self.conn.execute(
            "SELECT status, COUNT(*) as cnt FROM facts GROUP BY status"
        ).fetchall()
        return {r["status"]: r["cnt"] for r in rows}

    def clear(self) -> None:
        self.conn.execute("DELETE FROM facts")
        self.conn.commit()

    # 내부 ─────────────────────────────────────────────────
    def _row_to_fact(self, row: sqlite3.Row) -> Fact:
        import json
        return Fact(
            fact_id=row["fact_id"],
            session_id=row["session_id"] or "",
            category=row["category"],
            tags=json.loads(row["tags"] or "[]"),
            topic_cluster=row["topic_cluster"] or "",
            content=row["content"],
            temporality=row["temporality"] or "permanent",
            status=row["status"],
            observed_at=row["observed_at"] or "",
            supersedes=row["supersedes"],
            superseded_by=row["superseded_by"],
            verbatim_excerpt=row["verbatim_excerpt"] or "",
            confidence=row["confidence"] or 0.8,
            source_agent=row["source_agent"] or "",
        )

    # supersedes 체인 추적 ────────────────────────────────
    def get_chain(self, fact_id: str) -> list[Fact]:
        """주어진 fact부터 체인의 끝(active)까지 추적"""
        chain = []
        current = self.get_by_id(fact_id)
        while current:
            chain.append(current)
            if current.superseded_by:
                current = self.get_by_id(current.superseded_by)
            else:
                break
        return chain

    # 텍스트 요약 (Agent 프롬프트용) ─────────────────────
    def facts_to_text(self, facts: list[Fact]) -> str:
        lines = []
        for f in facts:
            sup = f" [SUPERSEDES:{f.supersedes}]" if f.supersedes else ""
            sup_by = f" [SUPERSEDED_BY:{f.superseded_by}]" if f.superseded_by else ""
            lines.append(
                f"[{f.fact_id}|{f.status.upper()}|{f.category}|{f.topic_cluster}]"
                f" {f.content}{sup}{sup_by}"
            )
        return "\n".join(lines)
