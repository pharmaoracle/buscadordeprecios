"""Persistencia histórica en SQLite y detección de falsos descuentos."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TypedDict

from buscador.models import (
    EvaluatedOffer,
    PriceSnapshotRecord,
    PriceTrendSummary,
    SearchRunInput,
)


class SkuHistorySummary(TypedDict):
    """Resumen agregado por SKU canónico registrado en SQLite."""

    canonical_sku: str
    category: str
    brand: str
    runs_count: int
    snapshots_count: int
    latest_timestamp_iso: str
    latest_best_vp: float
    historical_min_vp: float


class PriceHistoryStore:
    """Almacén SQLite para corridas de precios y análisis de tendencia por SKU."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY,
                    timestamp_iso TEXT NOT NULL,
                    category TEXT NOT NULL,
                    cp TEXT NOT NULL,
                    monthly_rate REAL NOT NULL,
                    offers_count INTEGER NOT NULL,
                    manual_review_count INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS price_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    timestamp_iso TEXT NOT NULL,
                    canonical_sku TEXT NOT NULL,
                    store_id TEXT NOT NULL,
                    store_name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    brand TEXT NOT NULL,
                    title TEXT NOT NULL,
                    url TEXT NOT NULL,
                    list_price REAL,
                    cash_price REAL NOT NULL,
                    cash_vp REAL NOT NULL,
                    best_vp REAL NOT NULL,
                    best_option_label TEXT NOT NULL,
                    matches_filters INTEGER NOT NULL,
                    in_stock INTEGER NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES runs(run_id)
                );

                CREATE INDEX IF NOT EXISTS idx_snapshots_sku_store_ts
                    ON price_snapshots (canonical_sku, store_id, timestamp_iso);

                CREATE INDEX IF NOT EXISTS idx_snapshots_run_id
                    ON price_snapshots (run_id);
                """
            )

    def save_run(
        self,
        run_input: SearchRunInput,
        evaluated_offers: list[EvaluatedOffer],
    ) -> None:
        """Guarda una corrida y sus snapshots de forma idempotente por ``run_id``."""
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM price_snapshots WHERE run_id = ?",
                (run_input.run_id,),
            )
            conn.execute(
                """
                INSERT INTO runs (
                    run_id, timestamp_iso, category, cp,
                    monthly_rate, offers_count, manual_review_count
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    timestamp_iso = excluded.timestamp_iso,
                    category = excluded.category,
                    cp = excluded.cp,
                    monthly_rate = excluded.monthly_rate,
                    offers_count = excluded.offers_count,
                    manual_review_count = excluded.manual_review_count
                """,
                (
                    run_input.run_id,
                    run_input.timestamp_iso,
                    run_input.category,
                    run_input.cp,
                    run_input.monthly_rate,
                    len(evaluated_offers),
                    len(run_input.manual_review_stores),
                ),
            )

            rows = [
                (
                    run_input.run_id,
                    run_input.timestamp_iso,
                    item.canonical_sku,
                    item.offer.store_id,
                    item.offer.store_name,
                    item.offer.category,
                    item.offer.brand,
                    item.offer.title,
                    item.offer.url,
                    item.offer.list_price,
                    item.offer.cash_price,
                    item.cash_vp,
                    item.best_vp,
                    item.best_option_label,
                    int(item.matches_filters),
                    int(item.offer.in_stock),
                )
                for item in evaluated_offers
            ]
            conn.executemany(
                """
                INSERT INTO price_snapshots (
                    run_id, timestamp_iso, canonical_sku, store_id, store_name,
                    category, brand, title, url, list_price, cash_price,
                    cash_vp, best_vp, best_option_label, matches_filters, in_stock
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

    def get_sku_history(self, canonical_sku: str) -> list[PriceSnapshotRecord]:
        """Devuelve el historial cronológico de snapshots para un SKU canónico."""
        with self._connect() as conn:
            cursor = conn.execute(
                """
                SELECT
                    run_id, timestamp_iso, canonical_sku, store_id, store_name,
                    category, brand, title, url, list_price, cash_price,
                    cash_vp, best_vp, best_option_label, matches_filters, in_stock
                FROM price_snapshots
                WHERE canonical_sku = ?
                ORDER BY timestamp_iso ASC, id ASC
                """,
                (canonical_sku,),
            )
            rows = cursor.fetchall()

        return [
            PriceSnapshotRecord(
                run_id=row["run_id"],
                timestamp_iso=row["timestamp_iso"],
                canonical_sku=row["canonical_sku"],
                store_id=row["store_id"],
                store_name=row["store_name"],
                category=row["category"],
                brand=row["brand"],
                title=row["title"],
                url=row["url"],
                list_price=row["list_price"],
                cash_price=row["cash_price"],
                cash_vp=row["cash_vp"],
                best_vp=row["best_vp"],
                best_option_label=row["best_option_label"],
                matches_filters=bool(row["matches_filters"]),
                in_stock=bool(row["in_stock"]),
            )
            for row in rows
        ]

    def analyze_price_trend(
        self,
        canonical_sku: str,
        current_vp: float,
        current_run_id: str | None = None,
        only_valid_in_stock: bool = True,
    ) -> PriceTrendSummary:
        """Analiza si el VP actual representa mínimo histórico, rango normal o posible sobreprecio.

        Returns:
            Diccionario ``PriceTrendSummary`` con ``previous_runs_count``,
            ``historical_min_vp``, ``historical_avg_vp``, ``delta_vs_min_pct``
            y ``alert_label``.
        """
        query = """
            SELECT run_id, best_vp
            FROM price_snapshots
            WHERE canonical_sku = ?
        """
        params: list[str] = [canonical_sku]
        if only_valid_in_stock:
            query += " AND in_stock = 1 AND matches_filters = 1"
        if current_run_id is not None:
            query += " AND run_id != ?"
            params.append(current_run_id)

        with self._connect() as conn:
            previous_rows = conn.execute(query, params).fetchall()

        if not previous_rows:
            return PriceTrendSummary(
                previous_runs_count=0,
                historical_min_vp=None,
                historical_avg_vp=None,
                delta_vs_min_pct=None,
                alert_label="sin_historial",
            )

        previous_runs_count = len({row["run_id"] for row in previous_rows})
        vps = [float(row["best_vp"]) for row in previous_rows]
        historical_min_vp = min(vps)
        historical_avg_vp = sum(vps) / len(vps)

        if historical_min_vp > 0.0:
            delta_vs_min_pct = (
                (current_vp - historical_min_vp) / historical_min_vp
            ) * 100.0
        else:
            delta_vs_min_pct = 0.0

        if current_vp <= historical_min_vp:
            alert_label = "minimo_historico"
        elif delta_vs_min_pct > 10.0:
            alert_label = "posible_precio_inflado"
        else:
            alert_label = "en_rango"

        return PriceTrendSummary(
            previous_runs_count=previous_runs_count,
            historical_min_vp=historical_min_vp,
            historical_avg_vp=historical_avg_vp,
            delta_vs_min_pct=delta_vs_min_pct,
            alert_label=alert_label,
        )

    def list_sku_summaries(self) -> list[SkuHistorySummary]:
        """Lista todos los SKUs registrados con su último VP y mínimo histórico."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    canonical_sku,
                    category,
                    brand,
                    run_id,
                    timestamp_iso,
                    best_vp,
                    matches_filters,
                    in_stock
                FROM price_snapshots
                ORDER BY canonical_sku ASC, timestamp_iso ASC, id ASC
                """
            ).fetchall()

        grouped: dict[str, list[sqlite3.Row]] = {}
        for row in rows:
            grouped.setdefault(str(row["canonical_sku"]), []).append(row)

        summaries: list[SkuHistorySummary] = []
        for sku, sku_rows in grouped.items():
            valid_rows = [
                r for r in sku_rows if bool(r["matches_filters"]) and bool(r["in_stock"])
            ]
            target_rows = valid_rows if valid_rows else sku_rows
            latest_ts = str(target_rows[-1]["timestamp_iso"])
            latest_candidates = [
                r for r in target_rows if str(r["timestamp_iso"]) == latest_ts
            ]
            latest_row = min(latest_candidates, key=lambda r: float(r["best_vp"]))
            summaries.append(
                SkuHistorySummary(
                    canonical_sku=sku,
                    category=str(latest_row["category"]),
                    brand=str(latest_row["brand"]),
                    runs_count=len({str(r["run_id"]) for r in sku_rows}),
                    snapshots_count=len(sku_rows),
                    latest_timestamp_iso=latest_ts,
                    latest_best_vp=float(latest_row["best_vp"]),
                    historical_min_vp=min(float(r["best_vp"]) for r in target_rows),
                )
            )

        summaries.sort(key=lambda item: (item["historical_min_vp"], item["canonical_sku"]))
        return summaries
