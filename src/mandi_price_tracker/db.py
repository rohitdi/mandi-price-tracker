"""SQLite storage for mandi price history and API cache metadata."""

from pathlib import Path
import sqlite3


class MandiStore:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        if str(db_path) != ":memory:":
            db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def close(self) -> None:
        self.conn.close()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS prices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                state TEXT NOT NULL,
                district TEXT NOT NULL,
                market TEXT NOT NULL,
                commodity TEXT NOT NULL,
                variety TEXT NOT NULL DEFAULT '',
                arrival_date TEXT NOT NULL,
                min_price REAL NOT NULL,
                max_price REAL NOT NULL,
                modal_price REAL NOT NULL,
                UNIQUE(state, district, market, commodity, variety, arrival_date)
            );
            CREATE INDEX IF NOT EXISTS idx_prices_lookup ON prices(state, district, market, commodity);
            CREATE TABLE IF NOT EXISTS sync_meta (
                key TEXT PRIMARY KEY,
                fetched_at REAL NOT NULL,
                status TEXT NOT NULL,
                message TEXT NOT NULL
            );
            """
        )
        self.conn.commit()

    def upsert_records(self, records: list[dict]) -> int:
        count = 0
        for r in records:
            self.conn.execute(
                """
                INSERT INTO prices (state, district, market, commodity, variety, arrival_date, min_price, max_price, modal_price)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(state, district, market, commodity, variety, arrival_date) DO UPDATE SET
                    min_price = excluded.min_price,
                    max_price = excluded.max_price,
                    modal_price = excluded.modal_price
                """,
                (
                    r["state"],
                    r["district"],
                    r["market"],
                    r["commodity"],
                    r.get("variety", ""),
                    r["arrival_date"],
                    float(r["min_price"]),
                    float(r["max_price"]),
                    float(r["modal_price"]),
                ),
            )
            count += 1
        self.conn.commit()
        return count

    def search_prices(
        self,
        state: str = "",
        district: str = "",
        market: str = "",
        commodity: str = "",
        limit: int = 200,
    ) -> list[dict]:
        clauses: list[str] = []
        params: list[object] = []
        for col, val in (("state", state), ("district", district), ("market", market), ("commodity", commodity)):
            if val.strip():
                clauses.append(f"LOWER({col}) LIKE LOWER(?)")
                params.append(f"%{val.strip()}%")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            f"SELECT state, district, market, commodity, variety, arrival_date, min_price, max_price, modal_price "
            f"FROM prices {where} ORDER BY arrival_date DESC, state, market LIMIT ?"
        )
        params.append(limit)
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def get_trend(self, commodity: str, market: str = "") -> list[dict]:
        clauses = ["LOWER(commodity) = LOWER(?)"]
        params: list[object] = [commodity.strip()]
        if market.strip():
            clauses.append("LOWER(market) = LOWER(?)")
            params.append(market.strip())
        sql = (
            "SELECT arrival_date, ROUND(AVG(min_price), 1) AS min_price, "
            "ROUND(AVG(max_price), 1) AS max_price, ROUND(AVG(modal_price), 1) AS modal_price "
            f"FROM prices WHERE {' AND '.join(clauses)} GROUP BY arrival_date ORDER BY arrival_date ASC"
        )
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def list_filters(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for col in ("state", "district", "market", "commodity"):
            rows = self.conn.execute(f"SELECT DISTINCT {col} FROM prices ORDER BY {col}").fetchall()
            out[col + "s"] = [r[0] for r in rows]
        return out

    def get_last_sync(self, key: str = "agmarknet") -> dict | None:
        row = self.conn.execute(
            "SELECT fetched_at, status, message FROM sync_meta WHERE key = ?",
            (key,),
        ).fetchone()
        return dict(row) if row else None

    def set_last_sync(self, status: str, message: str, fetched_at: float, key: str = "agmarknet") -> None:
        self.conn.execute(
            """
            INSERT INTO sync_meta (key, fetched_at, status, message)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET fetched_at = excluded.fetched_at, status = excluded.status, message = excluded.message
            """,
            (key, fetched_at, status, message),
        )
        self.conn.commit()
