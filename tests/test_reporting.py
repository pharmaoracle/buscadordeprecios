"""Tests unitarios para el generador de reportes multi-formato."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from openpyxl import load_workbook

from buscador.finance import evaluate_offer_finances
from buscador.models import (
    CashbackPromo,
    EnergySpec,
    EvaluatedOffer,
    InstallmentPlan,
    ManualReviewStore,
    OfferRecord,
    PriceTrendSummary,
    SearchRunInput,
    ShippingInfo,
)
from buscador.reporting import (
    _sanitize_spreadsheet_text,
    format_ars,
    format_energy_consumption,
    generate_reports,
)


def _build_evaluated_offer(
    *,
    store_id: str,
    store_name: str,
    brand: str,
    model: str | None,
    canonical_sku: str,
    title: str,
    url: str,
    cash_price: float,
    shipping_cost: float = 0.0,
    shipping_status: str = "free",
    installment_plans: list[InstallmentPlan] | None = None,
    cash_promo: CashbackPromo | None = None,
    matches_filters: bool = True,
    filter_reasons: list[str] | None = None,
    is_preferred_brand: bool = True,
    is_inverter: bool = True,
    history_summary: PriceTrendSummary | None = None,
    energy_spec: EnergySpec | None = None,
) -> EvaluatedOffer:
    offer = OfferRecord(
        store_id=store_id,
        store_name=store_name,
        category="heladeras",
        brand=brand,
        model=model,
        title=title,
        url=url,
        capacity_value=320.0,
        capacity_unit="L",
        is_inverter=is_inverter,
        is_no_frost=True,
        in_stock=True,
        list_price=cash_price * 1.15,
        cash_price=cash_price,
        cash_promo=cash_promo,
        installment_plans=installment_plans or [],
        shipping=ShippingInfo(cost_ars=shipping_cost, status=shipping_status, cp="1425"),
    )
    fin = evaluate_offer_finances(offer, monthly_rate=0.015)
    return EvaluatedOffer(
        offer=offer,
        canonical_sku=canonical_sku,
        matches_filters=matches_filters,
        filter_reasons=filter_reasons or [],
        is_preferred_brand=is_preferred_brand,
        best_option_label=fin["best_option_label"],
        best_vp=fin["best_vp"],
        cash_vp=fin["cash_vp"],
        best_installment_vp=fin["best_installment_vp"],
        savings_vs_cash_ars=fin["savings_vs_cash_ars"],
        savings_vs_cash_pct=fin["savings_vs_cash_pct"],
        option_breakdown=fin["option_breakdown"],
        history_summary=history_summary,
        energy_spec=energy_spec,
    )


def _sample_run_and_offers() -> tuple[SearchRunInput, list[EvaluatedOffer]]:
    run_input = SearchRunInput(
        run_id="run-test-001",
        timestamp_iso="2026-12-07T14:00:00Z",
        category="heladeras",
        cp="1425",
        monthly_rate=0.015,
        offers=[],
        manual_review_stores=[
            ManualReviewStore(
                store_id="tienda_galicia",
                store_name="Tienda Galicia",
                reason="Requiere login de usuario Galicia para ver precios.",
                url="https://www.tiendagalicia.com.ar/electrodomesticos/heladeras",
            )
        ],
    )

    offer_samsung_fravega = _build_evaluated_offer(
        store_id="fravega",
        store_name="Frávega",
        brand="Samsung",
        model="RT32K5930SL",
        canonical_sku="SAMSUNG RT32K5930SL",
        title="Heladera Samsung RT32K5930SL No Frost Inverter 321L",
        url="https://www.fravega.com/p/samsung-rt32k5930sl",
        cash_price=1_100_000.0,
        shipping_cost=0.0,
        shipping_status="free",
        installment_plans=[
            InstallmentPlan(
                installments=12,
                installment_amount=95_000.0,
                payment_method="tarjeta_credito_galicia",
                interest_free=True,
                promo=CashbackPromo(
                    label="MODO Galicia 10%",
                    percent=10.0,
                    cap_ars=50_000.0,
                    payment_method="modo_galicia",
                ),
            )
        ],
        history_summary=PriceTrendSummary(
            previous_runs_count=2,
            historical_min_vp=1_050_000.0,
            historical_avg_vp=1_120_000.0,
            delta_vs_min_pct=-6.0,
            alert_label="minimo_historico",
        ),
        energy_spec=EnergySpec(
            kwh_value=260,
            kwh_unit="kWh/año",
            energy_class="C",
            status="verified",
            source="samsung.com",
            verified_at="2026-12-07",
        ),
    )

    offer_samsung_cetrogar = _build_evaluated_offer(
        store_id="cetrogar",
        store_name="Cetrogar",
        brand="Samsung",
        model="RT32K5930SL",
        canonical_sku="SAMSUNG RT32K5930SL",
        title="Heladera No Frost Samsung RT32K5930SL/BG 321 Lts",
        url="https://www.cetrogar.com.ar/samsung-rt32k5930sl",
        cash_price=1_150_000.0,
        shipping_cost=25_000.0,
        shipping_status="confirmed",
        installment_plans=[
            InstallmentPlan(
                installments=6,
                installment_amount=200_000.0,
                payment_method="tarjeta_credito",
                interest_free=True,
            )
        ],
        history_summary=PriceTrendSummary(
            previous_runs_count=1,
            historical_min_vp=1_100_000.0,
            historical_avg_vp=1_100_000.0,
            delta_vs_min_pct=6.8,
            alert_label="en_rango",
        ),
        energy_spec=EnergySpec(
            kwh_value=260,
            kwh_unit="kWh/año",
            energy_class="C",
            status="verified",
            source="samsung.com",
            verified_at="2026-12-07",
        ),
    )

    offer_hisense_valid = _build_evaluated_offer(
        store_id="oncity",
        store_name="OnCity",
        brand="Hisense",
        model="RT418N4DX",
        canonical_sku="HISENSE RT418N4DX",
        title="Heladera Hisense RT418N4DX Inverter 320L & <Test>",
        url="https://www.oncity.com/hisense-rt418n4dx",
        cash_price=950_000.0,
        shipping_cost=15_000.0,
        shipping_status="estimated",
        is_preferred_brand=False,
        energy_spec=EnergySpec(
            kwh_value=None,
            kwh_unit="kWh/año",
            energy_class="B",
            status="not_published",
            source="oncity.com",
            verified_at="2026-12-07",
        ),
    )

    offer_discarded = _build_evaluated_offer(
        store_id="rodo",
        store_name="Rodó",
        brand="Philco",
        model="PHCT320X",
        canonical_sku="PHILCO PHCT320X",
        title="Heladera Philco PHCT320X Cíclica 320L",
        url="https://www.rodo.com.ar/philco-phct320x",
        cash_price=780_000.0,
        shipping_cost=10_000.0,
        shipping_status="confirmed",
        matches_filters=False,
        filter_reasons=["No es tecnología Inverter (requerido)"],
        is_preferred_brand=False,
        is_inverter=False,
    )

    return run_input, [
        offer_samsung_cetrogar,
        offer_hisense_valid,
        offer_discarded,
        offer_samsung_fravega,
    ]


def test_generate_reports_creates_all_four_files_and_formats(tmp_path: Path) -> None:
    run_input, evaluated = _sample_run_and_offers()
    out_dir = tmp_path / "nested" / "reports"

    paths = generate_reports(run_input, evaluated, out_dir)

    assert set(paths.keys()) == {"xlsx", "csv", "md", "html"}
    assert paths["xlsx"] == out_dir / "reporte_heladeras_2026-12-07.xlsx"
    assert paths["csv"] == out_dir / "reporte_heladeras_2026-12-07.csv"
    assert paths["md"] == out_dir / "reporte_heladeras_2026-12-07.md"
    assert paths["html"] == out_dir / "reporte_heladeras_2026-12-07.html"
    for path in paths.values():
        assert path.exists()
        assert path.stat().st_size > 0

    # --- 1. Verificar Excel ---
    wb = load_workbook(paths["xlsx"])
    assert wb.sheetnames == [
        "Ranking_VP",
        "Comparativa_Modelos",
        "Detalle_Financiero",
        "Revision_Manual_y_Descartados",
    ]

    ws_rank = wb["Ranking_VP"]
    assert ws_rank.max_row == 4  # 1 header + 3 ofertas válidas
    assert ws_rank.cell(1, 1).font.bold is True
    assert ws_rank.cell(1, 10).value == "Consumo Etiqueta"
    assert ws_rank.cell(1, 11).value == "Clase Energética"
    # Verificar orden ascendente por best_vp (col 17)
    vps = [ws_rank.cell(r, 17).value for r in range(2, 5)]
    assert vps == sorted(vps)
    assert "#,##0" in ws_rank.cell(2, 17).number_format
    # Verificar valores energéticos en Ranking_VP
    rank_energy_by_sku = {
        ws_rank.cell(r, 2).value: (ws_rank.cell(r, 10).value, ws_rank.cell(r, 11).value)
        for r in range(2, 5)
    }
    assert rank_energy_by_sku["SAMSUNG RT32K5930SL"] == ("260 kWh/año", "C")
    assert rank_energy_by_sku["HISENSE RT418N4DX"] == ("No publicado", "B")
    # Verificar hyperlink clicable en URL (col 26)
    url_cell = ws_rank.cell(2, 26)
    assert url_cell.hyperlink is not None
    assert str(url_cell.hyperlink.target).startswith("https://")

    ws_comp = wb["Comparativa_Modelos"]
    assert ws_comp.max_row == 3  # 1 header + 2 SKUs válidos (HISENSE + SAMSUNG)
    assert ws_comp.cell(1, 4).value == "Consumo Etiqueta"
    assert ws_comp.cell(1, 5).value == "Clase Energética"
    comp_rows = {ws_comp.cell(r, 1).value: r for r in range(2, ws_comp.max_row + 1)}
    samsung_row = comp_rows["SAMSUNG RT32K5930SL"]
    assert ws_comp.cell(samsung_row, 4).value == "260 kWh/año"
    assert ws_comp.cell(samsung_row, 5).value == "C"
    assert ws_comp.cell(samsung_row, 6).value == 2
    assert ws_comp.cell(samsung_row, 7).value == "Frávega"
    assert ws_comp.cell(samsung_row, 11).value == "Cetrogar"
    assert ws_comp.cell(samsung_row, 14).value > 0  # Brecha ARS > 0
    assert ws_comp.cell(samsung_row, 15).value > 0  # Brecha % > 0

    ws_fin = wb["Detalle_Financiero"]
    expected_options = sum(len(item.option_breakdown) for item in evaluated)
    assert ws_fin.max_row == 1 + expected_options

    ws_rev = wb["Revision_Manual_y_Descartados"]
    assert ws_rev.max_row == 3  # 1 header + 1 manual_review + 1 discarded
    assert ws_rev.cell(2, 1).value == "Revisión Manual"
    assert ws_rev.cell(2, 2).value == "Tienda Galicia"
    assert ws_rev.cell(3, 1).value == "Oferta Descartada"
    assert "Inverter" in ws_rev.cell(3, 9).value

    # --- 2. Verificar CSV UTF-8-SIG ---
    raw_csv = paths["csv"].read_bytes()
    assert raw_csv.startswith(b"\xef\xbb\xbf")
    with paths["csv"].open("r", encoding="utf-8-sig", newline="") as handle:
        csv_rows = list(csv.DictReader(handle))
    assert len(csv_rows) == 4
    assert csv_rows[0]["ranking"] == "1"
    assert csv_rows[0]["es_valida"] == "SI"
    assert csv_rows[-1]["es_valida"] == "NO"
    assert "Inverter" in csv_rows[-1]["motivos_descarte"]
    assert any(row["tienda"] == "Frávega" for row in csv_rows)
    samsung_csv = next(r for r in csv_rows if r["canonical_sku"] == "SAMSUNG RT32K5930SL")
    assert samsung_csv["consumo_kwh"] == "260"
    assert samsung_csv["unidad_kwh"] == "kWh/año"
    assert samsung_csv["clase_energetica"] == "C"
    assert samsung_csv["estado_consumo"] == "verified"
    hisense_csv = next(r for r in csv_rows if r["canonical_sku"] == "HISENSE RT418N4DX")
    assert hisense_csv["consumo_kwh"] == ""
    assert hisense_csv["estado_consumo"] == "not_published"
    assert csv_rows[-1]["estado_consumo"] == "pending"

    # --- 3. Verificar Markdown UTF-8 sin BOM ---
    raw_md = paths["md"].read_bytes()
    assert not raw_md.startswith(b"\xef\xbb\xbf")
    md_text = raw_md.decode("utf-8")
    assert "run-test-001" in md_text
    assert "1425" in md_text
    assert "1.50%" in md_text
    assert "https://www.fravega.com/p/samsung-rt32k5930sl" in md_text
    assert "Marca preferida" in md_text
    assert "Otra marca" in md_text
    assert "Tienda Galicia" in md_text
    assert "minimo_historico" in md_text
    assert "260 kWh/año (C)" in md_text
    assert "No publicado (B)" in md_text

    # --- 4. Verificar HTML UTF-8 sin BOM ---
    raw_html = paths["html"].read_bytes()
    assert not raw_html.startswith(b"\xef\xbb\xbf")
    html_text = raw_html.decode("utf-8")
    assert html_text.startswith("<!DOCTYPE html>")
    assert 'id="filter-search"' in html_text
    assert 'id="filter-preferred"' in html_text
    assert 'id="offers-table"' in html_text
    assert 'data-key="consumo_kwh"' in html_text
    match = re.search(
        r'<script id="offers-data" type="application/json">(.*?)</script>',
        html_text,
        re.DOTALL,
    )
    assert match is not None
    embedded_offers = json.loads(match.group(1))
    assert len(embedded_offers) == 4
    samsung_html = next(
        item for item in embedded_offers if item["canonical_sku"] == "SAMSUNG RT32K5930SL"
    )
    assert samsung_html["consumo_kwh"] == 260.0
    assert samsung_html["consumo_label"] == "260 kWh/año"
    assert samsung_html["energy_class"] == "C"


def test_generate_reports_handles_empty_offers(tmp_path: Path) -> None:
    run_input = SearchRunInput(
        run_id="run-empty",
        timestamp_iso="2026-12-07T15:00:00Z",
        category="lavasecarropas",
        cp="1425",
        monthly_rate=0.015,
        offers=[],
        manual_review_stores=[],
    )
    paths = generate_reports(run_input, [], tmp_path / "empty_out")
    for path in paths.values():
        assert path.exists()

    wb = load_workbook(paths["xlsx"])
    try:
        assert wb["Ranking_VP"].max_row == 1
        assert wb["Comparativa_Modelos"].max_row == 1
        assert wb["Detalle_Financiero"].max_row == 1
        assert wb["Revision_Manual_y_Descartados"].max_row == 1
    finally:
        wb.close()


def test_reporting_sanitizes_formula_injection_and_escapes_html_and_md(tmp_path: Path) -> None:
    assert format_ars(1_150_000.0) == "$1.150.000"
    assert _sanitize_spreadsheet_text("\t=1+1") == "'\t=1+1"
    assert _sanitize_spreadsheet_text("\r=1+1") == "'\r=1+1"
    assert _sanitize_spreadsheet_text(" =1+1") == "' =1+1"
    assert _sanitize_spreadsheet_text("-") == "'-"

    valid_evil = _build_evaluated_offer(
        store_id="store_a",
        store_name="+Tienda & <Test> | A",
        brand="-Marca",
        model="EVIL100",
        canonical_sku="=SKU100",
        title="=CMD|'/C calc'!A0 & <Test> | Heladera",
        url="https://www.example.com/p/evil100",
        cash_price=1_000_000.0,
        installment_plans=[
            InstallmentPlan(
                installments=12,
                installment_amount=90_000.0,
                payment_method="tarjeta_credito",
                interest_free=True,
                promo=CashbackPromo(
                    label="@SUM(1,2) | Promo",
                    percent=10.0,
                    cap_ars=50_000.0,
                    payment_method="modo_galicia",
                ),
            )
        ],
    )
    evil_opt = valid_evil.option_breakdown[0].model_copy(
        update={"label": "=EVIL_OPTION | Promo"}
    )
    valid_evil = valid_evil.model_copy(
        update={
            "best_option_label": "=EVIL_OPTION | Promo",
            "option_breakdown": [evil_opt, *valid_evil.option_breakdown[1:]],
        }
    )
    discarded_evil = _build_evaluated_offer(
        store_id="store_b",
        store_name="@TabStore",
        brand="@Brand",
        model="DISC200",
        canonical_sku="-DISC200",
        title="-Descartada | Test",
        url="https://www.example.com/p/disc200",
        cash_price=800_000.0,
        matches_filters=False,
        filter_reasons=["=HYPERLINK(\"https://evil.test\") | Sin Inverter"],
        is_preferred_brand=False,
        is_inverter=False,
    )
    run_input = SearchRunInput(
        run_id="run-sec-001",
        timestamp_iso="2026-12-07T16:00:00Z",
        category="heladeras",
        cp="1425",
        monthly_rate=0.015,
        offers=[],
        manual_review_stores=[
            ManualReviewStore(
                store_id="=galicia",
                store_name="=Manual & <Test> | Bank",
                reason="=Bloqueo | Login",
                url="https://www.example.com/login",
            )
        ],
    )

    paths = generate_reports(run_input, [valid_evil, discarded_evil], tmp_path / "sec_out")

    wb = load_workbook(paths["xlsx"])
    try:
        ws_rank = wb["Ranking_VP"]
        assert ws_rank.cell(2, 2).value == "'=SKU100"
        assert ws_rank.cell(2, 3).value == "'-Marca"
        assert ws_rank.cell(2, 5).value == "'=CMD|'/C calc'!A0 & <Test> | Heladera"
        assert ws_rank.cell(2, 6).value == "'+Tienda & <Test> | A"
        assert ws_rank.cell(2, 18).value == "'=EVIL_OPTION | Promo"

        ws_comp = wb["Comparativa_Modelos"]
        assert ws_comp.cell(2, 1).value == "'=SKU100"
        assert ws_comp.cell(2, 7).value == "'+Tienda & <Test> | A"
        # Placeholder interno '-' no debe alterarse cuando no hay segunda tienda
        assert ws_comp.cell(2, 11).value == "-"

        ws_fin = wb["Detalle_Financiero"]
        assert ws_fin.cell(2, 3).value == "'+Tienda & <Test> | A"
        assert ws_fin.cell(2, 6).value == "'=EVIL_OPTION | Promo"

        ws_rev = wb["Revision_Manual_y_Descartados"]
        assert ws_rev.cell(2, 2).value == "'=Manual & <Test> | Bank"
        assert ws_rev.cell(2, 3).value == "'=galicia"
        assert ws_rev.cell(2, 4).value == "-"
        assert ws_rev.cell(2, 9).value == "'=Bloqueo | Login"
        assert ws_rev.cell(3, 2).value == "'@TabStore"
        assert ws_rev.cell(3, 4).value == "'@Brand"
        assert ws_rev.cell(3, 6).value == "'-Descartada | Test"
        assert str(ws_rev.cell(3, 9).value).startswith("'=")
    finally:
        wb.close()

    with paths["csv"].open("r", encoding="utf-8-sig", newline="") as handle:
        csv_rows = list(csv.DictReader(handle))
    assert csv_rows[0]["canonical_sku"] == "'=SKU100"
    assert csv_rows[0]["marca"] == "'-Marca"
    assert csv_rows[0]["titulo"].startswith("'=")
    assert csv_rows[0]["tienda"] == "'+Tienda & <Test> | A"
    assert csv_rows[0]["mejor_opcion"] == "'=EVIL_OPTION | Promo"
    assert csv_rows[1]["motivos_descarte"].startswith("'=")

    md_text = paths["md"].read_text(encoding="utf-8")
    assert "\\|" in md_text
    assert "=CMD\\|'/C calc'!A0 & <Test> \\| Heladera" in md_text
    assert "=Bloqueo \\| Login" in md_text

    html_text = paths["html"].read_text(encoding="utf-8")
    assert "&amp; &lt;Test&gt;" in html_text
    assert 'rel="noopener noreferrer"' in html_text
    assert "escapeHtml(safeHref(item.url))" in html_text
    # Formato ARS con separador de miles por punto en Jinja
    assert "$1.000.000" in html_text or "$9" in html_text
    assert "$,0" not in html_text
    assert "$1,000,000" not in html_text


def test_format_energy_consumption_variants() -> None:
    assert format_energy_consumption(None) == "Pendiente"
    assert format_energy_consumption(EnergySpec(kwh_value=234.0)) == "234 kWh/año"
    assert (
        format_energy_consumption(EnergySpec(kwh_value=1.25, kwh_unit="kWh/ciclo"))
        == "1.25 kWh/ciclo"
    )
    assert (
        format_energy_consumption(
            EnergySpec(kwh_value=None, energy_class="C", status="not_published")
        )
        == "No publicado"
    )
    assert (
        format_energy_consumption(EnergySpec(kwh_value=None, status="pending"))
        == "Pendiente"
    )
