from __future__ import annotations

import sqlite3
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from .execution_models import ExcelArtifact


class ExcelHistoryService:
    """Historial local y compartido de Excel generados.

    La base SQLite vive en data/history/. Cualquier usuario que acceda al mismo
    servidor ve el mismo historial, sin cuentas ni autenticación.
    """

    def __init__(
        self,
        db_path: str | Path = "data/history/netpolizas_history.db",
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS excel_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    company TEXT NOT NULL,
                    name TEXT NOT NULL,
                    path TEXT NOT NULL UNIQUE,
                    size_bytes INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    registered_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_excel_history_company
                ON excel_history(company)
                """
            )

    def register(
        self,
        company: str,
        files: list[ExcelArtifact],
    ) -> None:
        if not files:
            return

        now = datetime.now().isoformat()
        with self._connect() as connection:
            for artifact in files:
                path = str(Path(artifact.path).resolve())
                connection.execute(
                    """
                    INSERT INTO excel_history (
                        company,
                        name,
                        path,
                        size_bytes,
                        created_at,
                        registered_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(path) DO UPDATE SET
                        company = excluded.company,
                        name = excluded.name,
                        size_bytes = excluded.size_bytes,
                        created_at = excluded.created_at,
                        registered_at = excluded.registered_at
                    """,
                    (
                        company.strip().lower(),
                        artifact.name,
                        path,
                        artifact.size_bytes,
                        artifact.created_at,
                        now,
                    ),
                )

    def list(
        self,
        company: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        query = """
            SELECT id, company, name, path, size_bytes, created_at, registered_at
            FROM excel_history
        """
        params: list[Any] = []

        if company:
            query += " WHERE company = ?"
            params.append(company.strip().lower())

        query += " ORDER BY datetime(created_at) DESC LIMIT ?"
        params.append(max(1, min(limit, 500)))

        with self._connect() as connection:
            rows = connection.execute(query, params).fetchall()

        existing: list[dict[str, Any]] = []
        missing_ids: list[int] = []

        for row in rows:
            path = Path(row["path"])
            if not path.is_file():
                missing_ids.append(int(row["id"]))
                continue

            existing.append(
                {
                    "id": int(row["id"]),
                    "company": row["company"],
                    "name": row["name"],
                    "size_bytes": int(row["size_bytes"]),
                    "created_at": row["created_at"],
                    "registered_at": row["registered_at"],
                }
            )

        if missing_ids:
            placeholders = ",".join("?" for _ in missing_ids)
            with self._connect() as connection:
                connection.execute(
                    f"DELETE FROM excel_history WHERE id IN ({placeholders})",
                    missing_ids,
                )

        return existing

    def resolve_path(self, history_id: int) -> Path | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT path FROM excel_history WHERE id = ?",
                (history_id,),
            ).fetchone()

        if row is None:
            return None

        path = Path(row["path"]).resolve()
        return path if path.is_file() else None

    def prune_missing(self) -> None:
        self.list(limit=500)
