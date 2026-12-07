"""Generador de reportes multi-formato (Excel, CSV, Markdown y HTML interactivo)."""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from buscador.models import EnergySpec, EvaluatedOffer, SearchRunInput

_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

_HEADER_FILL = PatternFill(start_color="1E3A5F", end_color="1E3A5F", fill_type="solid")
_HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
_LINK_FONT = Font(name="Calibri", size=11, color="0563C1", underline="single")
_ARS_FORMAT = "$#,##0"
_PCT_FORMAT = '0.00"%"'
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def format_ars(amount: float) -> str:
    """Formatea un monto en pesos argentinos usando separador de miles con punto."""
    return f"${round(amount):,}".replace(",", ".")


def _format_kwh_number(kwh_value: float) -> str:
    if float(kwh_value).is_integer():
        return str(int(kwh_value))
    return f"{kwh_value:.2f}".rstrip("0").rstrip(".")


def format_energy_consumption(spec: EnergySpec | None) -> str:
    """Formatea el consumo energético oficial de etiqueta sin estimación en ARS."""
    if spec is not None and spec.kwh_value is not None:
        return f"{_format_kwh_number(spec.kwh_value)} {spec.kwh_unit}"
    if spec is not None and spec.status == "not_published":
        return "No publicado"
    return "Pendiente"


def _format_energy_with_class(spec: EnergySpec | None) -> str:
    base = format_energy_consumption(spec)
    if spec is not None and spec.energy_class:
        return f"{base} ({spec.energy_class})"
    return base


def _sanitize_spreadsheet_text(value: str) -> str:
    """Neutraliza posible inyección de fórmulas en Excel/CSV anteponiendo apóstrofe."""
    if not value:
        return value
    stripped = value.lstrip(" \t\r\n")
    if value.startswith(_FORMULA_PREFIXES) or stripped.startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value


def _escape_md_cell(value: str) -> str:
    """Escapa pipes y saltos de línea para mantener válidas las tablas Markdown."""
    return value.replace("|", "\\|").replace("\r", " ").replace("\n", " ")


@dataclass(frozen=True)
class ModelComparisonRow:
    """Resumen comparativo por SKU canónico entre distintas tiendas."""

    canonical_sku: str
    brand: str
    is_preferred_brand: bool
    energy_spec: EnergySpec | None
    offer_count: int
    best_store: str
    best_vp: float
    best_option: str
    best_url: str
    second_store: str | None
    second_vp: float | None
    second_url: str | None
    gap_ars: float | None
    gap_pct: float | None


def _sort_evaluated(offers: list[EvaluatedOffer]) -> list[EvaluatedOffer]:
    return sorted(
        offers,
        key=lambda item: (
            item.best_vp,
            item.cash_vp,
            item.offer.store_name.lower(),
            item.canonical_sku,
        ),
    )


def _build_model_comparisons(
    valid_offers: list[EvaluatedOffer],
) -> list[ModelComparisonRow]:
    grouped: dict[str, list[EvaluatedOffer]] = defaultdict(list)
    for item in valid_offers:
        grouped[item.canonical_sku].append(item)

    comparisons: list[ModelComparisonRow] = []
    for sku, items in grouped.items():
        ordered = _sort_evaluated(items)
        best = ordered[0]
        second = ordered[1] if len(ordered) >= 2 else None
        gap_ars = (second.best_vp - best.best_vp) if second is not None else None
        gap_pct = (
            (gap_ars / best.best_vp) * 100.0
            if (gap_ars is not None and best.best_vp > 0.0)
            else (0.0 if gap_ars is not None else None)
        )
        energy_spec = next(
            (o.energy_spec for o in ordered if o.energy_spec is not None),
            None,
        )
        comparisons.append(
            ModelComparisonRow(
                canonical_sku=sku,
                brand=best.offer.brand,
                is_preferred_brand=best.is_preferred_brand,
                energy_spec=energy_spec,
                offer_count=len(ordered),
                best_store=best.offer.store_name,
                best_vp=best.best_vp,
                best_option=best.best_option_label,
                best_url=best.offer.url,
                second_store=second.offer.store_name if second is not None else None,
                second_vp=second.best_vp if second is not None else None,
                second_url=second.offer.url if second is not None else None,
                gap_ars=gap_ars,
                gap_pct=gap_pct,
            )
        )

    comparisons.sort(key=lambda row: (row.best_vp, row.canonical_sku))
    return comparisons


def _alert_label(item: EvaluatedOffer) -> str:
    if item.history_summary is None:
        return "sin_historial"
    return item.history_summary["alert_label"]


def _style_worksheet(
    ws: Worksheet,
    headers: list[str],
    currency_cols: set[int],
    percent_cols: set[int],
    url_cols: set[int],
) -> None:
    ws.freeze_panes = "A2"
    if ws.max_row >= 1:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{ws.max_row}"

    for col_idx in range(1, len(headers) + 1):
        header_cell = ws.cell(row=1, column=col_idx)
        header_cell.fill = _HEADER_FILL
        header_cell.font = _HEADER_FONT
        header_cell.alignment = Alignment(horizontal="center", vertical="center")

    for row_idx in range(2, ws.max_row + 1):
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            if col_idx in currency_cols and isinstance(cell.value, (int, float)):
                cell.number_format = _ARS_FORMAT
            elif col_idx in percent_cols and isinstance(cell.value, (int, float)):
                cell.number_format = _PCT_FORMAT
            elif col_idx in url_cols and isinstance(cell.value, str) and cell.value.startswith(("http://", "https://")):
                cell.hyperlink = cell.value
                cell.font = _LINK_FONT

    for col_idx in range(1, len(headers) + 1):
        max_len = len(str(headers[col_idx - 1]))
        for row_idx in range(2, ws.max_row + 1):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is None:
                continue
            text_len = len(str(val))
            if text_len > max_len:
                max_len = text_len
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 3, 12), 52)


def _write_excel_report(
    run_input: SearchRunInput,
    valid_offers: list[EvaluatedOffer],
    discarded_offers: list[EvaluatedOffer],
    comparisons: list[ModelComparisonRow],
    target_path: Path,
) -> None:
    wb = Workbook()
    try:
        # Hoja 1: Ranking_VP
        ws_rank = wb.active
        assert ws_rank is not None
        ws_rank.title = "Ranking_VP"
        rank_headers = [
            "Ranking",
            "SKU Canónico",
            "Marca",
            "Marca Preferida",
            "Título",
            "Tienda",
            "Capacidad",
            "Inverter",
            "No Frost",
            "Consumo Etiqueta",
            "Clase Energética",
            "Precio Lista",
            "Precio Contado",
            "Envío ARS",
            "Estado Envío",
            "VP Contado",
            "Mejor VP",
            "Mejor Opción",
            "Mejor VP Cuotas",
            "Ahorro vs Contado (ARS)",
            "Ahorro vs Contado (%)",
            "Estado Histórico",
            "Mín. Histórico VP",
            "Delta vs Mín. (%)",
            "Verificación",
            "URL",
        ]
        ws_rank.append(rank_headers)
        for idx, item in enumerate(valid_offers, start=1):
            hist = item.history_summary
            spec = item.energy_spec
            energy_class_cell = (
                _sanitize_spreadsheet_text(spec.energy_class)
                if (spec and spec.energy_class)
                else "-"
            )
            ws_rank.append(
                [
                    idx,
                    _sanitize_spreadsheet_text(item.canonical_sku),
                    _sanitize_spreadsheet_text(item.offer.brand),
                    "Sí" if item.is_preferred_brand else "No",
                    _sanitize_spreadsheet_text(item.offer.title),
                    _sanitize_spreadsheet_text(item.offer.store_name),
                    f"{item.offer.capacity_value:g} {item.offer.capacity_unit}",
                    "Sí" if item.offer.is_inverter else "No",
                    "Sí" if item.offer.is_no_frost else "No",
                    _sanitize_spreadsheet_text(format_energy_consumption(spec)),
                    energy_class_cell,
                    item.offer.list_price,
                    item.offer.cash_price,
                    item.offer.shipping.cost_ars,
                    item.offer.shipping.status,
                    round(item.cash_vp, 2),
                    round(item.best_vp, 2),
                    _sanitize_spreadsheet_text(item.best_option_label),
                    round(item.best_installment_vp, 2) if item.best_installment_vp is not None else None,
                    round(item.savings_vs_cash_ars, 2),
                    round(item.savings_vs_cash_pct, 2),
                    _alert_label(item),
                    round(hist["historical_min_vp"], 2) if (hist and hist["historical_min_vp"] is not None) else None,
                    round(hist["delta_vs_min_pct"], 2) if (hist and hist["delta_vs_min_pct"] is not None) else None,
                    _sanitize_spreadsheet_text(item.offer.verification_status),
                    item.offer.url,
                ]
            )
        _style_worksheet(
            ws_rank,
            rank_headers,
            currency_cols={12, 13, 14, 16, 17, 19, 20, 23},
            percent_cols={21, 24},
            url_cols={26},
        )

        # Hoja 2: Comparativa_Modelos
        ws_comp = wb.create_sheet("Comparativa_Modelos")
        comp_headers = [
            "SKU Canónico",
            "Marca",
            "Marca Preferida",
            "Consumo Etiqueta",
            "Clase Energética",
            "Cantidad Ofertas",
            "Mejor Tienda",
            "Mejor VP",
            "Mejor Opción",
            "Mejor URL",
            "Segunda Mejor Tienda",
            "Segunda Mejor VP",
            "Segunda URL",
            "Brecha (ARS)",
            "Brecha (%)",
        ]
        ws_comp.append(comp_headers)
        for comp in comparisons:
            comp_spec = comp.energy_spec
            comp_class_cell = (
                _sanitize_spreadsheet_text(comp_spec.energy_class)
                if (comp_spec and comp_spec.energy_class)
                else "-"
            )
            ws_comp.append(
                [
                    _sanitize_spreadsheet_text(comp.canonical_sku),
                    _sanitize_spreadsheet_text(comp.brand),
                    "Sí" if comp.is_preferred_brand else "No",
                    _sanitize_spreadsheet_text(format_energy_consumption(comp_spec)),
                    comp_class_cell,
                    comp.offer_count,
                    _sanitize_spreadsheet_text(comp.best_store),
                    round(comp.best_vp, 2),
                    _sanitize_spreadsheet_text(comp.best_option),
                    comp.best_url,
                    _sanitize_spreadsheet_text(comp.second_store) if comp.second_store else "-",
                    round(comp.second_vp, 2) if comp.second_vp is not None else None,
                    comp.second_url or "",
                    round(comp.gap_ars, 2) if comp.gap_ars is not None else None,
                    round(comp.gap_pct, 2) if comp.gap_pct is not None else None,
                ]
            )
        _style_worksheet(
            ws_comp,
            comp_headers,
            currency_cols={8, 12, 14},
            percent_cols={15},
            url_cols={10, 13},
        )

        # Hoja 3: Detalle_Financiero
        ws_fin = wb.create_sheet("Detalle_Financiero")
        fin_headers = [
            "SKU Canónico",
            "Válida",
            "Tienda",
            "Marca",
            "Título",
            "Opción de Pago",
            "Medio de Pago",
            "Cuotas",
            "Valor Cuota",
            "Total Nominal",
            "Reintegro ARS",
            "Envío ARS",
            "Valor Presente (VP)",
            "Es Mejor Opción",
            "URL",
        ]
        ws_fin.append(fin_headers)
        for item in valid_offers + discarded_offers:
            for opt in item.option_breakdown:
                ws_fin.append(
                    [
                        _sanitize_spreadsheet_text(item.canonical_sku),
                        "Sí" if item.matches_filters else "No",
                        _sanitize_spreadsheet_text(item.offer.store_name),
                        _sanitize_spreadsheet_text(item.offer.brand),
                        _sanitize_spreadsheet_text(item.offer.title),
                        _sanitize_spreadsheet_text(opt.label),
                        _sanitize_spreadsheet_text(opt.payment_method),
                        opt.installments,
                        round(opt.installment_amount, 2),
                        round(opt.nominal_total, 2),
                        round(opt.cashback_ars, 2),
                        round(opt.shipping_cost, 2),
                        round(opt.present_value, 2),
                        "Sí" if opt.label == item.best_option_label else "No",
                        item.offer.url,
                    ]
                )
        _style_worksheet(
            ws_fin,
            fin_headers,
            currency_cols={9, 10, 11, 12, 13},
            percent_cols=set(),
            url_cols={15},
        )

        # Hoja 4: Revision_Manual_y_Descartados
        ws_rev = wb.create_sheet("Revision_Manual_y_Descartados")
        rev_headers = [
            "Tipo",
            "Tienda",
            "ID Tienda",
            "Marca",
            "SKU Canónico",
            "Título",
            "Precio Contado",
            "Mejor VP",
            "Motivos / Razón",
            "URL",
        ]
        ws_rev.append(rev_headers)
        for store in run_input.manual_review_stores:
            ws_rev.append(
                [
                    "Revisión Manual",
                    _sanitize_spreadsheet_text(store.store_name),
                    _sanitize_spreadsheet_text(store.store_id),
                    "-",
                    "-",
                    "-",
                    None,
                    None,
                    _sanitize_spreadsheet_text(store.reason),
                    store.url,
                ]
            )
        for item in discarded_offers:
            ws_rev.append(
                [
                    "Oferta Descartada",
                    _sanitize_spreadsheet_text(item.offer.store_name),
                    _sanitize_spreadsheet_text(item.offer.store_id),
                    _sanitize_spreadsheet_text(item.offer.brand),
                    _sanitize_spreadsheet_text(item.canonical_sku),
                    _sanitize_spreadsheet_text(item.offer.title),
                    item.offer.cash_price,
                    round(item.best_vp, 2),
                    _sanitize_spreadsheet_text("; ".join(item.filter_reasons)),
                    item.offer.url,
                ]
            )
        _style_worksheet(
            ws_rev,
            rev_headers,
            currency_cols={7, 8},
            percent_cols=set(),
            url_cols={10},
        )

        wb.save(target_path)
    finally:
        wb.close()


def _write_csv_report(
    valid_offers: list[EvaluatedOffer],
    discarded_offers: list[EvaluatedOffer],
    target_path: Path,
) -> None:
    headers = [
        "ranking",
        "es_valida",
        "canonical_sku",
        "marca",
        "marca_preferida",
        "titulo",
        "tienda",
        "capacidad",
        "inverter",
        "no_frost",
        "consumo_kwh",
        "unidad_kwh",
        "clase_energetica",
        "estado_consumo",
        "en_stock",
        "precio_lista",
        "precio_contado",
        "envio_ars",
        "estado_envio",
        "vp_contado",
        "mejor_vp",
        "mejor_opcion",
        "mejor_vp_cuotas",
        "ahorro_vs_contado_ars",
        "ahorro_vs_contado_pct",
        "estado_historico",
        "min_historico_vp",
        "delta_vs_min_pct",
        "motivos_descarte",
        "url",
    ]

    with target_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)

        all_ordered = [(idx, item) for idx, item in enumerate(valid_offers, start=1)] + [
            (None, item) for item in discarded_offers
        ]
        for rank_idx, item in all_ordered:
            hist = item.history_summary
            spec = item.energy_spec
            kwh_cell = (
                _format_kwh_number(spec.kwh_value)
                if (spec is not None and spec.kwh_value is not None)
                else ""
            )
            unit_cell = _sanitize_spreadsheet_text(spec.kwh_unit) if spec is not None else ""
            class_cell = (
                _sanitize_spreadsheet_text(spec.energy_class)
                if (spec is not None and spec.energy_class)
                else ""
            )
            status_cell = _sanitize_spreadsheet_text(spec.status) if spec is not None else "pending"
            writer.writerow(
                [
                    rank_idx if rank_idx is not None else "",
                    "SI" if item.matches_filters else "NO",
                    _sanitize_spreadsheet_text(item.canonical_sku),
                    _sanitize_spreadsheet_text(item.offer.brand),
                    "SI" if item.is_preferred_brand else "NO",
                    _sanitize_spreadsheet_text(item.offer.title),
                    _sanitize_spreadsheet_text(item.offer.store_name),
                    f"{item.offer.capacity_value:g} {item.offer.capacity_unit}",
                    "SI" if item.offer.is_inverter else "NO",
                    "SI" if item.offer.is_no_frost else "NO",
                    kwh_cell,
                    unit_cell,
                    class_cell,
                    status_cell,
                    "SI" if item.offer.in_stock else "NO",
                    item.offer.list_price if item.offer.list_price is not None else "",
                    f"{item.offer.cash_price:.2f}",
                    f"{item.offer.shipping.cost_ars:.2f}",
                    item.offer.shipping.status,
                    f"{item.cash_vp:.2f}",
                    f"{item.best_vp:.2f}",
                    _sanitize_spreadsheet_text(item.best_option_label),
                    f"{item.best_installment_vp:.2f}" if item.best_installment_vp is not None else "",
                    f"{item.savings_vs_cash_ars:.2f}",
                    f"{item.savings_vs_cash_pct:.2f}",
                    _alert_label(item),
                    f"{hist['historical_min_vp']:.2f}" if (hist and hist["historical_min_vp"] is not None) else "",
                    f"{hist['delta_vs_min_pct']:.2f}" if (hist and hist["delta_vs_min_pct"] is not None) else "",
                    _sanitize_spreadsheet_text("; ".join(item.filter_reasons)),
                    item.offer.url,
                ]
            )


def _write_markdown_report(
    run_input: SearchRunInput,
    valid_offers: list[EvaluatedOffer],
    discarded_offers: list[EvaluatedOffer],
    comparisons: list[ModelComparisonRow],
    target_path: Path,
) -> None:
    lines: list[str] = [
        f"# Reporte de Precios — {run_input.category.capitalize()} (`{run_input.run_id}`)",
        "",
        "## Parámetros de la corrida",
        "",
        f"- **Categoría**: `{run_input.category}`",
        f"- **Fecha / Hora**: `{run_input.timestamp_iso}`",
        f"- **Código Postal (CABA)**: `{run_input.cp}`",
        f"- **Tasa de descuento mensual**: `{run_input.monthly_rate * 100:.2f}%`",
        f"- **Ofertas evaluadas**: {len(valid_offers) + len(discarded_offers)} ({len(valid_offers)} válidas, {len(discarded_offers)} descartadas)",
        f"- **Tiendas para revisión manual**: {len(run_input.manual_review_stores)}",
        "",
        "## Top 10 Ofertas por Valor Presente (VP)",
        "",
    ]

    if not valid_offers:
        lines.append("_No se encontraron ofertas válidas que cumplan los filtros técnicos._")
    else:
        lines.extend(
            [
                "| # | SKU | Producto y Link | Marca | Consumo | Tienda | Mejor Opción de Pago | Mejor VP | Contado | Envío | Histórico |",
                "|---:|---|---|---|---|---|---|---:|---:|---|---|",
            ]
        )
        for idx, item in enumerate(valid_offers[:10], start=1):
            brand_tag = "Marca preferida" if item.is_preferred_brand else "Otra marca"
            ship_text = (
                "Gratis (`free`)"
                if item.offer.shipping.status == "free" and item.offer.shipping.cost_ars == 0.0
                else f"{format_ars(item.offer.shipping.cost_ars)} (`{item.offer.shipping.status}`)"
            )
            alert = _alert_label(item)
            sku_clean = _escape_md_cell(item.canonical_sku)
            title_clean = _escape_md_cell(item.offer.title)
            brand_clean = _escape_md_cell(item.offer.brand)
            energy_clean = _escape_md_cell(_format_energy_with_class(item.energy_spec))
            store_clean = _escape_md_cell(item.offer.store_name)
            option_clean = _escape_md_cell(item.best_option_label)
            lines.append(
                f"| {idx} | `{sku_clean}` | [{title_clean}]({item.offer.url}) | "
                f"{brand_clean} ({brand_tag}) | {energy_clean} | {store_clean} | "
                f"{option_clean} | **{format_ars(item.best_vp)}** | "
                f"{format_ars(item.offer.cash_price)} | {ship_text} | `{alert}` |"
            )

    if comparisons:
        lines.extend(
            [
                "",
                "## Comparativa por SKU entre tiendas",
                "",
                "| SKU Canónico | Consumo | Ofertas | Mejor Tienda | Mejor VP | Segunda Tienda | Segundo VP | Brecha ARS | Brecha % |",
                "|---|---|---:|---|---:|---|---:|---:|---:|",
            ]
        )
        for comp in comparisons:
            energy_clean = _escape_md_cell(_format_energy_with_class(comp.energy_spec))
            second_store = _escape_md_cell(comp.second_store) if comp.second_store else "—"
            second_vp = format_ars(comp.second_vp) if comp.second_vp is not None else "—"
            gap_ars = format_ars(comp.gap_ars) if comp.gap_ars is not None else "—"
            gap_pct = f"{comp.gap_pct:.2f}%" if comp.gap_pct is not None else "—"
            lines.append(
                f"| `{_escape_md_cell(comp.canonical_sku)}` | {energy_clean} | {comp.offer_count} | {_escape_md_cell(comp.best_store)} | "
                f"{format_ars(comp.best_vp)} | {second_store} | {second_vp} | {gap_ars} | {gap_pct} |"
            )

    lines.extend(["", "## Tiendas para Revisión Manual", ""])
    if not run_input.manual_review_stores:
        lines.append("_Ninguna tienda requirió revisión manual en esta corrida._")
    else:
        lines.extend(
            [
                "| Tienda | ID | Motivo | Link |",
                "|---|---|---|---|",
            ]
        )
        for store in run_input.manual_review_stores:
            link_md = f"[Abrir]({store.url})" if store.url else "—"
            lines.append(
                f"| {_escape_md_cell(store.store_name)} | `{_escape_md_cell(store.store_id)}` | "
                f"{_escape_md_cell(store.reason)} | {link_md} |"
            )

    if discarded_offers:
        lines.extend(["", "## Ofertas Descartadas por Filtros", ""])
        for item in discarded_offers:
            reasons = _escape_md_cell("; ".join(item.filter_reasons))
            lines.append(
                f"- **{_escape_md_cell(item.offer.store_name)}** — "
                f"[{_escape_md_cell(item.offer.title)}]({item.offer.url}): {reasons}"
            )

    lines.append("")
    target_path.write_text("\n".join(lines), encoding="utf-8")


def _write_html_report(
    run_input: SearchRunInput,
    valid_offers: list[EvaluatedOffer],
    discarded_offers: list[EvaluatedOffer],
    comparisons: list[ModelComparisonRow],
    target_path: Path,
) -> None:
    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "j2", "xml"]),
    )
    env.filters["format_ars"] = format_ars
    env.filters["format_energy_consumption"] = format_energy_consumption
    template = env.get_template("report.html.j2")

    rank_map = {id(item): idx for idx, item in enumerate(valid_offers, start=1)}
    all_offers = valid_offers + discarded_offers

    offers_payload: list[dict[str, Any]] = []
    for item in all_offers:
        spec = item.energy_spec
        offers_payload.append(
            {
                "rank": rank_map.get(id(item)),
                "matches_filters": item.matches_filters,
                "filter_reasons": item.filter_reasons,
                "canonical_sku": item.canonical_sku,
                "brand": item.offer.brand,
                "is_preferred_brand": item.is_preferred_brand,
                "title": item.offer.title,
                "url": item.offer.url,
                "store_name": item.offer.store_name,
                "capacity_value": item.offer.capacity_value,
                "capacity_display": f"{item.offer.capacity_value:g} {item.offer.capacity_unit}",
                "consumo_kwh": spec.kwh_value if spec is not None else None,
                "consumo_label": format_energy_consumption(spec),
                "energy_class": (
                    spec.energy_class if (spec is not None and spec.energy_class) else None
                ),
                "cash_price": item.offer.cash_price,
                "shipping_cost": item.offer.shipping.cost_ars,
                "shipping_status": item.offer.shipping.status,
                "best_vp": item.best_vp,
                "cash_vp": item.cash_vp,
                "best_option_label": item.best_option_label,
                "savings_vs_cash_pct": item.savings_vs_cash_pct,
                "alert_label": _alert_label(item),
                "option_breakdown": [
                    {
                        "label": opt.label,
                        "payment_method": opt.payment_method,
                        "installments": opt.installments,
                        "nominal_total": opt.nominal_total,
                        "cashback_ars": opt.cashback_ars,
                        "present_value": opt.present_value,
                    }
                    for opt in item.option_breakdown
                ],
            }
        )

    summary = {
        "valid_count": len(valid_offers),
        "discarded_count": len(discarded_offers),
        "total_count": len(all_offers),
        "unique_skus": len({item.canonical_sku for item in valid_offers}),
        "preferred_count": sum(1 for item in valid_offers if item.is_preferred_brand),
        "lowest_vp": valid_offers[0].best_vp if valid_offers else None,
        "lowest_vp_label": (
            f"{valid_offers[0].canonical_sku} en {valid_offers[0].offer.store_name}"
            if valid_offers
            else None
        ),
    }

    filter_options = {
        "brands": sorted({item.offer.brand for item in all_offers}),
        "stores": sorted({item.offer.store_name for item in all_offers}),
        "shipping_statuses": sorted({item.offer.shipping.status for item in all_offers}),
    }

    rendered = template.render(
        run=run_input,
        summary=summary,
        filter_options=filter_options,
        offers_json=offers_payload,
        model_comparisons=comparisons,
        manual_reviews=run_input.manual_review_stores,
    )
    target_path.write_text(rendered, encoding="utf-8")


def _extract_report_date(timestamp_iso: str) -> str:
    """Extrae la fecha ``YYYY-MM-DD`` desde ``timestamp_iso`` con fallback a hoy."""
    raw = timestamp_iso.strip()
    try:
        normalized = raw.replace("Z", "+00:00") if raw.endswith("Z") else raw
        return datetime.fromisoformat(normalized).date().isoformat()
    except ValueError:
        return date.today().isoformat()


def generate_reports(
    run_input: SearchRunInput,
    evaluated_offers: list[EvaluatedOffer],
    output_dir: Path,
) -> dict[str, Path]:
    """Genera los 4 reportes (Excel, CSV, Markdown y HTML interactivo) en ``output_dir``."""
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    valid_offers = _sort_evaluated([o for o in evaluated_offers if o.matches_filters])
    discarded_offers = _sort_evaluated([o for o in evaluated_offers if not o.matches_filters])
    comparisons = _build_model_comparisons(valid_offers)

    report_date = _extract_report_date(run_input.timestamp_iso)
    base_name = f"reporte_{run_input.category}_{report_date}"

    xlsx_path = out_path / f"{base_name}.xlsx"
    csv_path = out_path / f"{base_name}.csv"
    md_path = out_path / f"{base_name}.md"
    html_path = out_path / f"{base_name}.html"

    _write_excel_report(run_input, valid_offers, discarded_offers, comparisons, xlsx_path)
    _write_csv_report(valid_offers, discarded_offers, csv_path)
    _write_markdown_report(run_input, valid_offers, discarded_offers, comparisons, md_path)
    _write_html_report(run_input, valid_offers, discarded_offers, comparisons, html_path)

    return {
        "xlsx": xlsx_path,
        "csv": csv_path,
        "md": md_path,
        "html": html_path,
    }
