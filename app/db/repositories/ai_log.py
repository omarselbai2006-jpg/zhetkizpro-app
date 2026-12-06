"""Журнал прогнозов ИИ и сохранённые сеансы принятия решений."""

from __future__ import annotations

import json
import sqlite3

from app import utils
from app.db.connection import Database


class AiLogRepository:
    """Запись и чтение таблицы ai_predictions."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def add(
        self, order_id: int | None, input_data: dict, hours: float, probability: float, risk: str, confidence: float
    ) -> int:
        """Сохранить результат прогноза."""
        with self.db.transaction() as conn:
            cur = conn.execute(
                """INSERT INTO ai_predictions (order_id, input_data, predicted_hours,
                       late_probability, risk_level, confidence, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    order_id,
                    json.dumps(input_data, ensure_ascii=False),
                    hours,
                    probability,
                    risk,
                    confidence,
                    utils.now_str(),
                ),
            )
            return int(cur.lastrowid)

    def recent(self, limit: int = 200) -> list[sqlite3.Row]:
        """Последние прогнозы."""
        return self.db.query(
            """SELECT p.*, COALESCE(o.code, '—') AS order_code FROM ai_predictions p
               LEFT JOIN orders o ON o.id = p.order_id ORDER BY p.id DESC LIMIT ?""",
            (limit,),
        )


class DecisionRepository:
    """Запись и чтение сохранённых расчётов AHP/TOPSIS."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def save(
        self,
        task_type: str,
        title: str,
        order_id: int | None,
        criteria: list[str],
        weights: list[float],
        cr: float,
        results: list[dict],
        actor: str,
    ) -> int:
        """Сохранить сеанс и его рейтинг в одной транзакции."""
        ranked = sorted(results, key=lambda r: r["rank"])
        with self.db.transaction() as conn:
            cur = conn.execute(
                """INSERT INTO decision_sessions (task_type, title, order_id, criteria, weights, cr,
                       winner, winner_score, created_by, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    task_type,
                    title,
                    order_id,
                    json.dumps(criteria, ensure_ascii=False),
                    json.dumps(weights),
                    cr,
                    ranked[0]["alternative"],
                    ranked[0]["topsis"],
                    actor,
                    utils.now_str(),
                ),
            )
            session_id = int(cur.lastrowid)
            conn.executemany(
                """INSERT INTO decision_results (session_id, alternative, topsis_score, saw_score, rank)
                   VALUES (?, ?, ?, ?, ?)""",
                [(session_id, r["alternative"], r["topsis"], r["saw"], r["rank"]) for r in ranked],
            )
        return session_id

    def sessions(self, date_from: str | None = None, date_to: str | None = None) -> list[sqlite3.Row]:
        """Сохранённые сеансы за период, новые — первыми."""
        return self.db.query(
            """SELECT * FROM decision_sessions
               WHERE date(created_at) >= COALESCE(?, '0000') AND date(created_at) <= COALESCE(?, '9999')
               ORDER BY id DESC""",
            (date_from, date_to),
        )

    def results(self, session_id: int) -> list[sqlite3.Row]:
        """Рейтинг альтернатив сеанса."""
        return self.db.query("SELECT * FROM decision_results WHERE session_id=? ORDER BY rank", (session_id,))
