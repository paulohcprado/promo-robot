from __future__ import annotations

import asyncio
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.categories import CATEGORY_BY_SLUG, classify_offer
from app.parser import OfferInput


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    """Camada de persistência SQLite assíncrona usando sqlite3 nativo (compatível com Python 3.10–3.14+)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._conn: sqlite3.Connection | None = None
        self._lock = asyncio.Lock()

    async def connect(self) -> None:
        async with self._lock:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA foreign_keys=ON;")
            self._create_schema_sync()

    async def close(self) -> None:
        async with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("Database is not connected.")
        return self._conn

    def _create_schema_sync(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                telegram_id INTEGER PRIMARY KEY,
                username TEXT DEFAULT '',
                first_name TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                keywords TEXT NOT NULL,
                min_price REAL DEFAULT NULL,
                max_price REAL NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(telegram_id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_alerts_user_active
                ON alerts(user_id, active);

            CREATE TABLE IF NOT EXISTS offers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fingerprint TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                price REAL DEFAULT NULL,
                store TEXT NOT NULL DEFAULT '',
                url TEXT NOT NULL DEFAULT '',
                source_type TEXT NOT NULL,
                source_name TEXT NOT NULL,
                raw_text TEXT DEFAULT '',
                image_url TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_offers_created_at
                ON offers(created_at DESC);

            CREATE TABLE IF NOT EXISTS alert_matches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                alert_id INTEGER NOT NULL,
                offer_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                notified_at TEXT NOT NULL,
                UNIQUE(alert_id, offer_id),
                FOREIGN KEY (alert_id) REFERENCES alerts(id) ON DELETE CASCADE,
                FOREIGN KEY (offer_id) REFERENCES offers(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_matches_alert_time
                ON alert_matches(alert_id, notified_at DESC);

            CREATE TABLE IF NOT EXISTS user_interests (
                user_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (user_id, category),
                FOREIGN KEY (user_id) REFERENCES users(telegram_id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_matches_user_time
                ON alert_matches(user_id, notified_at DESC);
            """
        )
        # Migração segura: adiciona coluna category em offers se o banco já existia
        cols = {
            row["name"]
            for row in self.conn.execute("PRAGMA table_info(offers)").fetchall()
        }
        if "category" not in cols:
            self.conn.execute("ALTER TABLE offers ADD COLUMN category TEXT NOT NULL DEFAULT 'outros'")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_offers_category ON offers(category)")
            # Classifica ofertas já existentes no banco
            existing_rows = self.conn.execute(
                "SELECT id, title, store, source_name, raw_text FROM offers"
            ).fetchall()
            for r in existing_rows:
                cat = classify_offer(r["title"], r["store"], r["source_name"], r["raw_text"] or "")
                self.conn.execute("UPDATE offers SET category = ? WHERE id = ?", (cat, r["id"]))
        else:
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_offers_category ON offers(category)")
        self.conn.commit()

    def _upsert_user_sync(self, telegram_id: int, username: str = "", first_name: str = "") -> None:
        now = utc_now_iso()
        self.conn.execute(
            """
            INSERT INTO users (telegram_id, username, first_name, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(telegram_id) DO UPDATE SET
                username = CASE WHEN excluded.username != '' THEN excluded.username ELSE users.username END,
                first_name = CASE WHEN excluded.first_name != '' THEN excluded.first_name ELSE users.first_name END
            """,
            (telegram_id, username or "", first_name or "", now),
        )
        self.conn.commit()

    def _enrich_alert_sync(self, alert: dict[str, Any]) -> dict[str, Any]:
        alert_id = alert["id"]
        row = self.conn.execute(
            "SELECT COUNT(*) AS cnt FROM alert_matches WHERE alert_id = ?",
            (alert_id,),
        ).fetchone()
        total_matches = int(row["cnt"]) if row else 0

        week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat(timespec="seconds")
        best_row = self.conn.execute(
            """
            SELECT o.id, o.title, o.price, o.store, o.url, o.created_at, m.notified_at
            FROM alert_matches m
            JOIN offers o ON o.id = m.offer_id
            WHERE m.alert_id = ?
              AND o.price IS NOT NULL
              AND m.notified_at >= ?
            ORDER BY o.price ASC, m.notified_at DESC
            LIMIT 1
            """,
            (alert_id, week_ago),
        ).fetchone()
        best_week = dict(best_row) if best_row else None

        alert["match_count"] = total_matches
        alert["offers_count"] = total_matches
        alert["best_week_offer"] = best_week
        return alert

    def _get_alert_sync(self, alert_id: int, user_id: int | None = None) -> dict[str, Any] | None:
        if user_id is not None:
            row = self.conn.execute(
                "SELECT * FROM alerts WHERE id = ? AND user_id = ?",
                (alert_id, user_id),
            ).fetchone()
        else:
            row = self.conn.execute("SELECT * FROM alerts WHERE id = ?", (alert_id,)).fetchone()
        if row is None:
            return None
        return self._enrich_alert_sync(dict(row))

    async def upsert_user(
        self,
        telegram_id: int,
        username: str = "",
        first_name: str = "",
    ) -> None:
        async with self._lock:
            self._upsert_user_sync(telegram_id, username, first_name)

    async def create_alert(
        self,
        user_id: int,
        name: str,
        keywords: str,
        max_price: float,
        min_price: float | None = None,
    ) -> dict[str, Any]:
        async with self._lock:
            self._upsert_user_sync(user_id)
            now = utc_now_iso()
            clean_name = name.strip()
            clean_keywords = (keywords or clean_name).strip()
            cursor = self.conn.execute(
                """
                INSERT INTO alerts (user_id, name, keywords, min_price, max_price, active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (user_id, clean_name, clean_keywords, min_price, round(float(max_price), 2), now, now),
            )
            self.conn.commit()
            alert = self._get_alert_sync(int(cursor.lastrowid), user_id=user_id)
            assert alert is not None
            return alert

    async def get_alert(self, alert_id: int, user_id: int | None = None) -> dict[str, Any] | None:
        async with self._lock:
            return self._get_alert_sync(alert_id, user_id=user_id)

    async def list_alerts(self, user_id: int, include_inactive: bool = False) -> list[dict[str, Any]]:
        async with self._lock:
            sql = "SELECT * FROM alerts WHERE user_id = ?"
            if not include_inactive:
                sql += " AND active = 1"
            sql += " ORDER BY id DESC"
            rows = self.conn.execute(sql, (user_id,)).fetchall()
            return [self._enrich_alert_sync(dict(row)) for row in rows]

    async def list_all_active_alerts(self) -> list[dict[str, Any]]:
        async with self._lock:
            rows = self.conn.execute("SELECT * FROM alerts WHERE active = 1 ORDER BY id ASC").fetchall()
            return [dict(row) for row in rows]

    async def update_alert(
        self,
        alert_id: int,
        user_id: int,
        *,
        name: str | None = None,
        keywords: str | None = None,
        min_price: float | None = None,
        max_price: float | None = None,
        clear_min_price: bool = False,
        active: bool | None = None,
    ) -> dict[str, Any] | None:
        async with self._lock:
            existing = self._get_alert_sync(alert_id, user_id=user_id)
            if not existing:
                return None

            new_name = name.strip() if name is not None and name.strip() else existing["name"]
            new_keywords = keywords.strip() if keywords is not None and keywords.strip() else existing["keywords"]
            new_max = round(float(max_price), 2) if max_price is not None else existing["max_price"]
            if clear_min_price:
                new_min = None
            elif min_price is not None:
                new_min = round(float(min_price), 2)
            else:
                new_min = existing["min_price"]
            new_active = int(active) if active is not None else existing["active"]

            self.conn.execute(
                """
                UPDATE alerts
                SET name = ?, keywords = ?, min_price = ?, max_price = ?, active = ?, updated_at = ?
                WHERE id = ? AND user_id = ?
                """,
                (new_name, new_keywords, new_min, new_max, new_active, utc_now_iso(), alert_id, user_id),
            )
            self.conn.commit()
            return self._get_alert_sync(alert_id, user_id=user_id)

    async def delete_alert(self, alert_id: int, user_id: int) -> bool:
        async with self._lock:
            cur = self.conn.execute(
                "DELETE FROM alerts WHERE id = ? AND user_id = ?",
                (alert_id, user_id),
            )
            self.conn.commit()
            return cur.rowcount > 0

    async def count_active_alerts(self, user_id: int) -> int:
        async with self._lock:
            row = self.conn.execute(
                "SELECT COUNT(*) AS c FROM alerts WHERE user_id = ? AND active = 1",
                (user_id,),
            ).fetchone()
            return int(row["c"]) if row else 0

    async def set_user_alerts_active(self, user_id: int, active: bool) -> int:
        async with self._lock:
            cur = self.conn.execute(
                "UPDATE alerts SET active = ?, updated_at = ? WHERE user_id = ?",
                (1 if active else 0, utc_now_iso(), user_id),
            )
            self.conn.commit()
            return cur.rowcount

    async def save_offer(self, offer: OfferInput) -> tuple[dict[str, Any], bool]:
        """Salva oferta se ainda não existir. Retorna (oferta_dict, foi_criada)."""
        async with self._lock:
            existing = self.conn.execute(
                "SELECT * FROM offers WHERE fingerprint = ?",
                (offer.fingerprint,),
            ).fetchone()
            if existing is not None:
                return dict(existing), False

            now = utc_now_iso()
            category = classify_offer(offer.title, offer.store, offer.source_name, offer.raw_text)
            cur = self.conn.execute(
                """
                INSERT INTO offers (fingerprint, title, price, store, url, source_type, source_name, raw_text, image_url, category, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    offer.fingerprint,
                    offer.title,
                    offer.price,
                    offer.store,
                    offer.url,
                    offer.source_type,
                    offer.source_name,
                    offer.raw_text,
                    offer.image_url,
                    category,
                    now,
                ),
            )
            self.conn.commit()
            saved = self.conn.execute("SELECT * FROM offers WHERE id = ?", (cur.lastrowid,)).fetchone()
            assert saved is not None
            return dict(saved), True

    async def record_match(self, alert_id: int, offer_id: int, user_id: int) -> bool:
        """Registra match único entre alerta e oferta. Retorna True se é novo."""
        async with self._lock:
            try:
                self.conn.execute(
                    """
                    INSERT INTO alert_matches (alert_id, offer_id, user_id, notified_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (alert_id, offer_id, user_id, utc_now_iso()),
                )
                self.conn.commit()
                return True
            except sqlite3.IntegrityError:
                return False

    async def get_alert_offers(
        self,
        alert_id: int,
        user_id: int,
        limit: int = 40,
    ) -> list[dict[str, Any]]:
        async with self._lock:
            rows = self.conn.execute(
                """
                SELECT o.*, m.notified_at
                FROM alert_matches m
                JOIN offers o ON o.id = m.offer_id
                JOIN alerts a ON a.id = m.alert_id
                WHERE m.alert_id = ? AND a.user_id = ?
                ORDER BY m.notified_at DESC
                LIMIT ?
                """,
                (alert_id, user_id, limit),
            ).fetchall()
            return [dict(row) for row in rows]

    async def get_user_interests(self, user_id: int) -> list[str]:
        async with self._lock:
            rows = self.conn.execute(
                "SELECT category FROM user_interests WHERE user_id = ? ORDER BY category ASC",
                (user_id,),
            ).fetchall()
            return [row["category"] for row in rows if row["category"] in CATEGORY_BY_SLUG]

    async def set_user_interests(self, user_id: int, categories: list[str]) -> list[str]:
        valid = sorted({c.lower().strip() for c in categories if c.lower().strip() in CATEGORY_BY_SLUG})
        async with self._lock:
            self._upsert_user_sync(user_id)
            self.conn.execute("DELETE FROM user_interests WHERE user_id = ?", (user_id,))
            now = utc_now_iso()
            for slug in valid:
                self.conn.execute(
                    "INSERT INTO user_interests (user_id, category, created_at) VALUES (?, ?, ?)",
                    (user_id, slug, now),
                )
            self.conn.commit()
            return valid

    async def toggle_user_interest(self, user_id: int, category: str) -> list[str]:
        slug = category.lower().strip()
        if slug not in CATEGORY_BY_SLUG:
            return await self.get_user_interests(user_id)
        async with self._lock:
            self._upsert_user_sync(user_id)
            exists = self.conn.execute(
                "SELECT 1 FROM user_interests WHERE user_id = ? AND category = ?",
                (user_id, slug),
            ).fetchone()
            if exists:
                self.conn.execute(
                    "DELETE FROM user_interests WHERE user_id = ? AND category = ?",
                    (user_id, slug),
                )
            else:
                self.conn.execute(
                    "INSERT INTO user_interests (user_id, category, created_at) VALUES (?, ?, ?)",
                    (user_id, slug, utc_now_iso()),
                )
            self.conn.commit()
            rows = self.conn.execute(
                "SELECT category FROM user_interests WHERE user_id = ? ORDER BY category ASC",
                (user_id,),
            ).fetchall()
            return [row["category"] for row in rows if row["category"] in CATEGORY_BY_SLUG]

    async def get_recent_offers(
        self,
        hours: int = 48,
        limit: int = 60,
        query: str = "",
        categories: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        async with self._lock:
            since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
            params: list[Any] = [since]
            sql = "SELECT * FROM offers WHERE created_at >= ?"
            if categories:
                clean_cats = [c.lower().strip() for c in categories if c.strip()]
                if clean_cats:
                    placeholders = ",".join("?" for _ in clean_cats)
                    sql += f" AND category IN ({placeholders})"
                    params.extend(clean_cats)
            if query.strip():
                like = f"%{query.strip()}%"
                sql += " AND (title LIKE ? OR store LIKE ? OR source_name LIKE ?)"
                params.extend([like, like, like])
            sql += " ORDER BY created_at DESC LIMIT ?"
            params.append(limit)
            rows = self.conn.execute(sql, params).fetchall()
            return [dict(row) for row in rows]

    async def get_user_missed_offers(
        self,
        user_id: int,
        hours: int = 48,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        async with self._lock:
            since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
            rows = self.conn.execute(
                """
                SELECT o.*, a.name AS alert_name, a.max_price AS alert_max_price, m.notified_at
                FROM alert_matches m
                JOIN offers o ON o.id = m.offer_id
                JOIN alerts a ON a.id = m.alert_id
                WHERE m.user_id = ? AND m.notified_at >= ?
                ORDER BY m.notified_at DESC
                LIMIT ?
                """,
                (user_id, since, limit),
            ).fetchall()
            return [dict(row) for row in rows]

    async def get_stats(self, user_id: int | None = None) -> dict[str, int]:
        async with self._lock:
            total_offers = int(self.conn.execute("SELECT COUNT(*) AS c FROM offers").fetchone()["c"])
            if user_id is not None:
                total_alerts = int(
                    self.conn.execute(
                        "SELECT COUNT(*) AS c FROM alerts WHERE user_id = ? AND active = 1",
                        (user_id,),
                    ).fetchone()["c"]
                )
            else:
                total_alerts = int(
                    self.conn.execute("SELECT COUNT(*) AS c FROM alerts WHERE active = 1").fetchone()["c"]
                )
            return {"total_offers": total_offers, "total_alerts": total_alerts}
