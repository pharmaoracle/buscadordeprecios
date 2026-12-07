"""Tests unitarios para persistencia histórica SQLite y detección de falsos descuentos."""

from __future__ import annotations

from pathlib import Path

import pytest

from buscador.models import EvaluatedOffer, OfferRecord, SearchRunInput, ShippingInfo
from buscador.storage import PriceHistoryStore


def _make_evaluated(
    store_id: str,
    store_name: str,
    best_vp: float,
    canonical_sku: str = "SAMSUNG RT32K5930SL",
    matches_filters: bool = True,
    in_stock: bool = True,
) -> EvaluatedOffer:
    offer = OfferRecord(
        store_id=store_id,
        store_name=store_name,
        category="heladeras",
        brand="Samsung",
        model="RT32K5930SL",
        title="Heladera Samsung RT32K5930SL 321L Inverter No Frost",
        url=f"https://www.{store_id}.com/p/rt32",
        capacity_value=321.0,
        capacity_unit="L",
        is_inverter=True,
        is_no_frost=True,
        in_stock=in_stock,
        cash_price=best_vp,
        shipping=ShippingInfo(cost_ars=0.0, status="free", cp="1425"),
    )
    return EvaluatedOffer(
        offer=offer,
        canonical_sku=canonical_sku,
        matches_filters=matches_filters,
        filter_reasons=[],
        is_preferred_brand=True,
        best_option_label="Contado/Transferencia",
        best_vp=best_vp,
        cash_vp=best_vp,
        best_installment_vp=None,
        savings_vs_cash_ars=0.0,
        savings_vs_cash_pct=0.0,
    )


def _make_run(run_id: str, timestamp_iso: str, offers_count: int = 1) -> SearchRunInput:
    return SearchRunInput(
        run_id=run_id,
        timestamp_iso=timestamp_iso,
        category="heladeras",
        cp="1425",
        monthly_rate=0.015,
        offers=[],
        manual_review_stores=[],
    )


def test_three_runs_trend_min_stable_and_inflated(tmp_path: Path) -> None:
    db_path = tmp_path / "history" / "prices.db"
    store = PriceHistoryStore(db_path)
    sku = "SAMSUNG RT32K5930SL"

    # Corrida 1: sin historial previo -> VP = 1.000.000
    trend_1 = store.analyze_price_trend(sku, 1_000_000.0, current_run_id="run-1")
    assert trend_1["previous_runs_count"] == 0
    assert trend_1["historical_min_vp"] is None
    assert trend_1["alert_label"] == "sin_historial"
    store.save_run(
        _make_run("run-1", "2026-12-01T10:00:00Z"),
        [_make_evaluated("fravega", "Frávega", 1_000_000.0, sku)],
    )

    # Corrida 2: baja a mínimo histórico -> VP = 900.000
    trend_2 = store.analyze_price_trend(sku, 900_000.0, current_run_id="run-2")
    assert trend_2["previous_runs_count"] == 1
    assert trend_2["historical_min_vp"] == pytest.approx(1_000_000.0)
    assert trend_2["delta_vs_min_pct"] == pytest.approx(-10.0)
    assert trend_2["alert_label"] == "minimo_historico"
    store.save_run(
        _make_run("run-2", "2026-12-03T10:00:00Z"),
        [_make_evaluated("cetrogar", "Cetrogar", 900_000.0, sku)],
    )

    # Corrida 3a: precio estable dentro del +10% sobre mínimo (945.000 = +5% vs 900k)
    trend_stable = store.analyze_price_trend(sku, 945_000.0, current_run_id="run-3")
    assert trend_stable["previous_runs_count"] == 2
    assert trend_stable["historical_min_vp"] == pytest.approx(900_000.0)
    assert trend_stable["historical_avg_vp"] == pytest.approx(950_000.0)
    assert trend_stable["delta_vs_min_pct"] == pytest.approx(5.0)
    assert trend_stable["alert_label"] == "en_rango"

    # Corrida 3b: suba artificial (+18% sobre mínimo 900.000 -> 1.062.000)
    trend_inflated = store.analyze_price_trend(sku, 1_062_000.0, current_run_id="run-3")
    assert trend_inflated["delta_vs_min_pct"] == pytest.approx(18.0)
    assert trend_inflated["alert_label"] == "posible_precio_inflado"
    store.save_run(
        _make_run("run-3", "2026-12-05T10:00:00Z"),
        [_make_evaluated("fravega", "Frávega", 1_062_000.0, sku)],
    )

    history = store.get_sku_history(sku)
    assert len(history) == 3
    assert [h["run_id"] for h in history] == ["run-1", "run-2", "run-3"]
    assert [h["best_vp"] for h in history] == [1_000_000.0, 900_000.0, 1_062_000.0]


def test_save_run_is_idempotent_by_run_id(tmp_path: Path) -> None:
    db_path = tmp_path / "idempotent.db"
    store = PriceHistoryStore(db_path)
    sku = "LG WD11VVC4S6"

    run_input = _make_run("run-dup", "2026-12-06T12:00:00Z")
    store.save_run(run_input, [_make_evaluated("lg_store", "LG Store", 1_300_000.0, sku)])
    # Re-guardar el mismo run_id con precio actualizado no debe duplicar filas
    store.save_run(run_input, [_make_evaluated("lg_store", "LG Store", 1_250_000.0, sku)])

    history = store.get_sku_history(sku)
    assert len(history) == 1
    assert history[0]["best_vp"] == pytest.approx(1_250_000.0)


def test_analyze_trend_excludes_current_run_even_after_save(tmp_path: Path) -> None:
    db_path = tmp_path / "exclude_current.db"
    store = PriceHistoryStore(db_path)
    sku = "WHIRLPOOL WRM39CKD"

    store.save_run(
        _make_run("run-a", "2026-12-01T10:00:00Z"),
        [_make_evaluated("fravega", "Frávega", 850_000.0, sku)],
    )
    store.save_run(
        _make_run("run-b", "2026-12-02T10:00:00Z"),
        [_make_evaluated("rodo", "Rodó", 1_000_000.0, sku)],
    )

    trend = store.analyze_price_trend(sku, 1_000_000.0, current_run_id="run-b")
    assert trend["previous_runs_count"] == 1
    assert trend["historical_min_vp"] == pytest.approx(850_000.0)
    assert trend["alert_label"] == "posible_precio_inflado"


def test_analyze_price_trend_exact_alert_boundaries(tmp_path: Path) -> None:
    store = PriceHistoryStore(tmp_path / "boundaries.db")
    sku = "SAMSUNG RT32K5930SL"
    store.save_run(
        _make_run("run-1", "2026-12-01T10:00:00Z"),
        [_make_evaluated("fravega", "Frávega", 1_000_000.0, sku)],
    )

    at_min = store.analyze_price_trend(sku, 1_000_000.0, current_run_id="run-2")
    assert at_min["delta_vs_min_pct"] == pytest.approx(0.0)
    assert at_min["alert_label"] == "minimo_historico"

    at_ten_pct = store.analyze_price_trend(sku, 1_100_000.0, current_run_id="run-2")
    assert at_ten_pct["delta_vs_min_pct"] == pytest.approx(10.0)
    assert at_ten_pct["alert_label"] == "en_rango"

    above_ten_pct = store.analyze_price_trend(sku, 1_100_001.0, current_run_id="run-2")
    assert above_ten_pct["delta_vs_min_pct"] > 10.0
    assert above_ten_pct["alert_label"] == "posible_precio_inflado"


def test_analyze_price_trend_with_current_run_id_none(tmp_path: Path) -> None:
    store = PriceHistoryStore(tmp_path / "no_exclude.db")
    sku = "LG WD11VVC4S6"
    store.save_run(
        _make_run("run-1", "2026-12-01T10:00:00Z"),
        [_make_evaluated("fravega", "Frávega", 800_000.0, sku)],
    )
    store.save_run(
        _make_run("run-2", "2026-12-02T10:00:00Z"),
        [_make_evaluated("cetrogar", "Cetrogar", 1_000_000.0, sku)],
    )

    trend = store.analyze_price_trend(sku, 850_000.0, current_run_id=None)
    assert trend["previous_runs_count"] == 2
    assert trend["historical_min_vp"] == pytest.approx(800_000.0)
    assert trend["historical_avg_vp"] == pytest.approx(900_000.0)
    assert trend["alert_label"] == "en_rango"


def test_get_sku_history_for_non_existent_sku(tmp_path: Path) -> None:
    store = PriceHistoryStore(tmp_path / "empty.db")
    assert store.get_sku_history("SKU_INEXISTENTE") == []


def test_analyze_price_trend_excludes_out_of_stock_and_filtered(tmp_path: Path) -> None:
    store = PriceHistoryStore(tmp_path / "filtered.db")
    sku = "SAMSUNG RT32K5930SL"

    store.save_run(
        _make_run("run-oos", "2026-12-01T10:00:00Z"),
        [_make_evaluated("fravega", "Frávega", 500_000.0, sku, in_stock=False)],
    )
    store.save_run(
        _make_run("run-unmatched", "2026-12-02T10:00:00Z"),
        [_make_evaluated("rodo", "Rodó", 400_000.0, sku, matches_filters=False)],
    )
    store.save_run(
        _make_run("run-valid", "2026-12-03T10:00:00Z"),
        [_make_evaluated("cetrogar", "Cetrogar", 1_000_000.0, sku)],
    )

    trend_valid_only = store.analyze_price_trend(sku, 950_000.0, current_run_id="run-new")
    assert trend_valid_only["previous_runs_count"] == 1
    assert trend_valid_only["historical_min_vp"] == pytest.approx(1_000_000.0)
    assert trend_valid_only["alert_label"] == "minimo_historico"

    trend_all = store.analyze_price_trend(
        sku, 950_000.0, current_run_id="run-new", only_valid_in_stock=False
    )
    assert trend_all["previous_runs_count"] == 3
    assert trend_all["historical_min_vp"] == pytest.approx(400_000.0)
    assert trend_all["alert_label"] == "posible_precio_inflado"


def test_list_sku_summaries_picks_min_vp_within_latest_run(tmp_path: Path) -> None:
    store = PriceHistoryStore(tmp_path / "summaries.db")
    sku_a = "SAMSUNG RT32K5930SL"
    sku_b = "LG WD11VVC4S6"

    # Corrida 1 para SKU A
    store.save_run(
        _make_run("run-1", "2026-12-01T10:00:00Z"),
        [
            _make_evaluated("cetrogar", "Cetrogar", 950_000.0, sku_a),
            _make_evaluated("fravega", "Frávega", 900_000.0, sku_a),
        ],
    )

    # Corrida 2 (mismo timestamp_iso para múltiples tiendas):
    # la oferta más barata válida se inserta PRIMERO y la más cara DESPUÉS,
    # más una oferta sin stock más barata que no debe alterar el VP válido.
    store.save_run(
        _make_run("run-2", "2026-12-05T10:00:00Z"),
        [
            _make_evaluated("fravega", "Frávega", 880_000.0, sku_a, in_stock=True),
            _make_evaluated("cetrogar", "Cetrogar", 1_050_000.0, sku_a, in_stock=True),
            _make_evaluated("rodo", "Rodó", 700_000.0, sku_a, in_stock=False),
            _make_evaluated("lg_store", "LG Store", 1_200_000.0, sku_b, in_stock=False),
            _make_evaluated("oncity", "OnCity", 1_300_000.0, sku_b, in_stock=False),
        ],
    )

    summaries = store.list_sku_summaries()
    assert len(summaries) == 2

    by_sku = {item["canonical_sku"]: item for item in summaries}
    summary_a = by_sku[sku_a]
    assert summary_a["latest_timestamp_iso"] == "2026-12-05T10:00:00Z"
    assert summary_a["latest_best_vp"] == pytest.approx(880_000.0)
    assert summary_a["historical_min_vp"] == pytest.approx(880_000.0)
    assert summary_a["runs_count"] == 2
    assert summary_a["snapshots_count"] == 5

    # SKU B solo tiene ofertas sin stock -> fallback a sku_rows eligiendo el mínimo del último timestamp
    summary_b = by_sku[sku_b]
    assert summary_b["latest_best_vp"] == pytest.approx(1_200_000.0)
    assert summary_b["historical_min_vp"] == pytest.approx(1_200_000.0)
    assert summary_b["runs_count"] == 1
    assert summary_b["snapshots_count"] == 2
