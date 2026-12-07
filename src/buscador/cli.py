"""Interfaz de línea de comandos (CLI) para el buscador de precios."""

from __future__ import annotations

import argparse
import math
import sqlite3
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import yaml
from pydantic import ValidationError

from buscador.config import load_search_profiles, load_stores_catalog
from buscador.energy import (
    EnergyCatalog,
    find_missing_energy_skus,
    load_energy_catalog,
    lookup_energy_spec,
    upsert_energy_spec,
)
from buscador.finance import evaluate_offer_finances
from buscador.models import EnergySpec, EvaluatedOffer, SearchRunInput
from buscador.normalizer import normalize_sku, validate_offer_filters
from buscador.reporting import format_ars, generate_reports
from buscador.storage import PriceHistoryStore

DEFAULT_STORES_PATH = Path("config/stores.yaml")
DEFAULT_PROFILES_PATH = Path("config/search_profiles.yaml")
DEFAULT_ENERGY_PATH = Path("config/energy_specs.yaml")
DEFAULT_DB_PATH = Path("data/history.db")
DEFAULT_REPORTS_ROOT = Path("reports")

_STORE_CATEGORIES: tuple[str, ...] = (
    "retail_electro",
    "supermercados",
    "tiendas_oficiales",
    "marketplace",
    "tiendas_bancarias",
    "agregadores_apoyo",
)


_INVALID_WINDOWS_CHARS = frozenset('<>:"/\\|?*')


def _configure_stdio() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def _validate_safe_run_id(run_id: str) -> str:
    cleaned = run_id.strip()
    if (
        not cleaned
        or cleaned in {".", ".."}
        or ".." in cleaned
        or "/" in cleaned
        or "\\" in cleaned
        or any(ch in _INVALID_WINDOWS_CHARS or ord(ch) < 32 for ch in cleaned)
        or cleaned.endswith((".", " "))
    ):
        raise ValueError(
            f"run_id inválido para formar directorio de reportes: {run_id!r}"
        )
    return cleaned


def build_parser() -> argparse.ArgumentParser:
    """Construye el parser CLI con los subcomandos operativos."""
    parser = argparse.ArgumentParser(
        prog="python -m buscador",
        description="Pipeline de evaluación financiera (VP), historial y reportes para CABA.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # list-stores
    list_parser = subparsers.add_parser(
        "list-stores",
        help="Lista el catálogo de tiendas habilitadas y sus lotes paralelos.",
    )
    list_parser.add_argument(
        "--category",
        choices=_STORE_CATEGORIES,
        default=None,
        help="Filtra por categoría de tienda.",
    )
    list_parser.add_argument(
        "--batch",
        type=int,
        default=None,
        help="Filtra por número de lote (batch_id).",
    )
    list_parser.add_argument(
        "--stores",
        type=Path,
        default=DEFAULT_STORES_PATH,
        help=f"Ruta al YAML de tiendas (default: {DEFAULT_STORES_PATH}).",
    )

    # process-run
    process_parser = subparsers.add_parser(
        "process-run",
        help="Procesa un JSON de corrida, actualiza SQLite y genera los 4 reportes.",
    )
    process_parser.add_argument(
        "input_json",
        type=Path,
        help="Archivo JSON conforme a SearchRunInput.",
    )
    process_parser.add_argument(
        "--rate",
        type=float,
        default=None,
        help="Sobrescribe la tasa de descuento mensual (ej. 0.015 para 1.5%%).",
    )
    process_parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB_PATH,
        help=f"Ruta a la base SQLite histórica (default: {DEFAULT_DB_PATH}).",
    )
    process_parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Directorio de salida de reportes (default: reports/<run_id>).",
    )
    process_parser.add_argument(
        "--profiles",
        type=Path,
        default=DEFAULT_PROFILES_PATH,
        help=f"Ruta al YAML de perfiles técnicos (default: {DEFAULT_PROFILES_PATH}).",
    )
    process_parser.add_argument(
        "--energy",
        type=Path,
        default=DEFAULT_ENERGY_PATH,
        help=f"Ruta al YAML de consumo energético (default: {DEFAULT_ENERGY_PATH}).",
    )

    # missing-energy
    missing_energy_parser = subparsers.add_parser(
        "missing-energy",
        help="Lista los SKUs válidos de una corrida sin consumo energético verificado.",
    )
    missing_energy_parser.add_argument(
        "input_json",
        type=Path,
        help="Archivo JSON conforme a SearchRunInput.",
    )
    missing_energy_parser.add_argument(
        "--energy",
        type=Path,
        default=DEFAULT_ENERGY_PATH,
        help=f"Ruta al YAML de consumo energético (default: {DEFAULT_ENERGY_PATH}).",
    )
    missing_energy_parser.add_argument(
        "--profiles",
        type=Path,
        default=DEFAULT_PROFILES_PATH,
        help=f"Ruta al YAML de perfiles técnicos (default: {DEFAULT_PROFILES_PATH}).",
    )

    # set-energy
    set_energy_parser = subparsers.add_parser(
        "set-energy",
        help="Registra o actualiza la especificación energética oficial de un SKU.",
    )
    set_energy_parser.add_argument(
        "sku",
        type=str,
        help="SKU canónico (ej. 'BGH BRT330I4A').",
    )
    set_energy_parser.add_argument(
        "--kwh",
        type=float,
        default=None,
        help="Consumo exacto de etiqueta en kWh (ej. 234).",
    )
    set_energy_parser.add_argument(
        "--unit",
        type=str,
        default="kWh/año",
        help='Unidad del consumo de etiqueta (default: "kWh/año").',
    )
    set_energy_parser.add_argument(
        "--energy-class",
        type=str,
        default=None,
        help='Clase de eficiencia energética (ej. "B", "C", "A++").',
    )
    set_energy_parser.add_argument(
        "--status",
        choices=("verified", "not_published", "pending"),
        default="verified",
        help="Estado del dato energético (default: verified).",
    )
    set_energy_parser.add_argument(
        "--source",
        type=str,
        default="",
        help="Fuente oficial consultada (ej. bgh.com.ar).",
    )
    set_energy_parser.add_argument(
        "--notes",
        type=str,
        default="",
        help="Notas o detalle de etiqueta/ficha.",
    )
    set_energy_parser.add_argument(
        "--energy",
        type=Path,
        default=DEFAULT_ENERGY_PATH,
        help=f"Ruta al YAML de consumo energético (default: {DEFAULT_ENERGY_PATH}).",
    )

    # show-history
    history_parser = subparsers.add_parser(
        "show-history",
        help="Muestra el historial de precios guardado en SQLite.",
    )
    history_parser.add_argument(
        "--sku",
        type=str,
        default=None,
        help="SKU canónico a consultar (si se omite, lista todos los SKUs).",
    )
    history_parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB_PATH,
        help=f"Ruta a la base SQLite histórica (default: {DEFAULT_DB_PATH}).",
    )

    return parser


def _cmd_list_stores(args: argparse.Namespace) -> int:
    try:
        catalog = load_stores_catalog(args.stores)
        stores = catalog.filter_stores(category=args.category, batch_id=args.batch)
    except (FileNotFoundError, yaml.YAMLError, ValidationError, ValueError, OSError) as exc:
        print(f"Error al cargar el catálogo de tiendas: {exc}", file=sys.stderr)
        return 1

    if not stores:
        print("No se encontraron tiendas para los filtros indicados.")
        return 0

    batches = sorted({s.batch_id for s in stores})
    print(f"Tiendas habilitadas: {len(stores)} | Lotes: {', '.join(map(str, batches))}")
    print("-" * 88)
    for store in sorted(stores, key=lambda s: (s.batch_id, s.category, s.id)):
        login_tag = " [LOGIN]" if store.requires_login else ""
        cp_tag = "CP:Sí" if store.supports_cp else "CP:No"
        print(
            f"[Lote {store.batch_id}] {store.id:<18} | {store.name:<18} | "
            f"{store.category:<19} | {cp_tag}{login_tag}"
        )
    return 0


def _evaluate_run(
    run_input: SearchRunInput,
    profiles_path: Path,
    store: PriceHistoryStore | None,
    energy_catalog: EnergyCatalog | None = None,
) -> list[EvaluatedOffer]:
    profiles_cfg = load_search_profiles(profiles_path)
    if run_input.category not in profiles_cfg.profiles:
        raise ValueError(
            f"No existe perfil configurado para la categoría '{run_input.category}'."
        )
    profile = profiles_cfg.profiles[run_input.category]

    evaluated: list[EvaluatedOffer] = []
    for offer in run_input.offers:
        canonical_sku = normalize_sku(offer.brand, offer.model, offer.title)
        matches_filters, filter_reasons, is_preferred_brand = validate_offer_filters(
            offer,
            profile,
            profiles_cfg.preferred_brands,
        )
        fin = evaluate_offer_finances(offer, monthly_rate=run_input.monthly_rate)
        history_summary = (
            store.analyze_price_trend(
                canonical_sku=canonical_sku,
                current_vp=fin["best_vp"],
                current_run_id=run_input.run_id,
            )
            if store is not None
            else None
        )
        energy_spec = (
            lookup_energy_spec(energy_catalog, canonical_sku)
            if energy_catalog is not None
            else None
        )
        evaluated.append(
            EvaluatedOffer(
                offer=offer,
                canonical_sku=canonical_sku,
                matches_filters=matches_filters,
                filter_reasons=filter_reasons,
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
        )
    return evaluated


def _cmd_process_run(args: argparse.Namespace) -> int:
    input_path: Path = args.input_json
    if not input_path.exists():
        print(f"Error: archivo de entrada no encontrado: {input_path}", file=sys.stderr)
        return 1
    if not input_path.is_file():
        print(
            f"Error: la ruta de entrada no es un archivo válido: {input_path}",
            file=sys.stderr,
        )
        return 1

    if args.rate is not None and (not math.isfinite(args.rate) or args.rate < 0.0):
        print(
            f"Error: --rate debe ser un número finito no negativo ({args.rate}).",
            file=sys.stderr,
        )
        return 1

    try:
        raw_json = input_path.read_text(encoding="utf-8")
        run_input = SearchRunInput.model_validate_json(raw_json)
        if args.rate is not None:
            run_input = run_input.model_copy(update={"monthly_rate": float(args.rate)})
        if not math.isfinite(run_input.monthly_rate) or run_input.monthly_rate < 0.0:
            raise ValueError(
                f"monthly_rate debe ser un número finito no negativo ({run_input.monthly_rate})."
            )

        if args.out is not None:
            output_dir = args.out
        else:
            safe_run_id = _validate_safe_run_id(run_input.run_id)
            output_dir = DEFAULT_REPORTS_ROOT / safe_run_id
            if output_dir.resolve().parent != DEFAULT_REPORTS_ROOT.resolve():
                raise ValueError(
                    f"run_id inválido fuera de {DEFAULT_REPORTS_ROOT}: {run_input.run_id!r}"
                )

        energy_catalog = load_energy_catalog(args.energy)
        history_store = PriceHistoryStore(args.db)
        evaluated_offers = _evaluate_run(
            run_input,
            args.profiles,
            history_store,
            energy_catalog=energy_catalog,
        )
        history_store.save_run(run_input, evaluated_offers)
        report_paths = generate_reports(run_input, evaluated_offers, output_dir)
    except (
        ValidationError,
        ValueError,
        yaml.YAMLError,
        sqlite3.DatabaseError,
        OSError,
    ) as exc:
        print(f"Error al procesar la corrida: {exc}", file=sys.stderr)
        return 1

    valid_offers = sorted(
        (item for item in evaluated_offers if item.matches_filters),
        key=lambda item: (item.best_vp, item.cash_vp, item.offer.store_name.lower()),
    )
    discarded_count = len(evaluated_offers) - len(valid_offers)
    missing_energy_skus = find_missing_energy_skus(evaluated_offers, energy_catalog)

    print(
        f"Corrida '{run_input.run_id}' ({run_input.category}, CP {run_input.cp}, "
        f"tasa {run_input.monthly_rate * 100:.2f}%/mes) procesada."
    )
    print(
        f"Ofertas: {len(evaluated_offers)} totales | {len(valid_offers)} válidas | "
        f"{discarded_count} descartadas | "
        f"{len(run_input.manual_review_stores)} revisión manual"
    )
    print("\nTop 5 ofertas válidas por Valor Presente (VP):")
    if not valid_offers:
        print("  (Sin ofertas válidas)")
    else:
        for idx, item in enumerate(valid_offers[:5], start=1):
            pref = "Preferida" if item.is_preferred_brand else "Otra marca"
            print(
                f"  {idx}. {item.canonical_sku} [{item.offer.store_name}] — "
                f"VP {format_ars(item.best_vp)} ({item.best_option_label}) | "
                f"Contado {format_ars(item.offer.cash_price)} | {pref}"
            )

    print("\nReportes generados:")
    for fmt, path in report_paths.items():
        print(f"  - {fmt.upper()}: {path}")
    print(f"  - SQLite: {args.db}")

    if missing_energy_skus:
        print(
            f"\nSKUs pendientes de consumo energético ({len(missing_energy_skus)}):"
        )
        for sku in missing_energy_skus:
            print(f"  - {sku}")
    return 0


def _cmd_missing_energy(args: argparse.Namespace) -> int:
    input_path: Path = args.input_json
    if not input_path.exists():
        print(f"Error: archivo de entrada no encontrado: {input_path}", file=sys.stderr)
        return 1
    if not input_path.is_file():
        print(
            f"Error: la ruta de entrada no es un archivo válido: {input_path}",
            file=sys.stderr,
        )
        return 1

    try:
        raw_json = input_path.read_text(encoding="utf-8")
        run_input = SearchRunInput.model_validate_json(raw_json)
        energy_catalog = load_energy_catalog(args.energy)
        evaluated_offers = _evaluate_run(
            run_input,
            args.profiles,
            store=None,
            energy_catalog=energy_catalog,
        )
        missing_skus = find_missing_energy_skus(evaluated_offers, energy_catalog)
    except (ValidationError, ValueError, yaml.YAMLError, OSError) as exc:
        print(f"Error al verificar consumo energético: {exc}", file=sys.stderr)
        return 1

    if not missing_skus:
        print("Todos los SKUs válidos tienen especificación energética registrada (0 pendientes).")
        return 0

    print(f"SKUs válidos pendientes de consumo energético ({len(missing_skus)}):")
    for sku in missing_skus:
        print(f"  - {sku}")
    return 0


def _cmd_set_energy(args: argparse.Namespace) -> int:
    sku = args.sku.strip().upper()
    if not sku:
        print("Error: el SKU no puede estar vacío.", file=sys.stderr)
        return 1

    if args.kwh is not None and (not math.isfinite(args.kwh) or args.kwh <= 0.0):
        print(
            f"Error: --kwh debe ser un número finito positivo ({args.kwh}).",
            file=sys.stderr,
        )
        return 1

    try:
        spec = EnergySpec(
            kwh_value=args.kwh,
            kwh_unit=args.unit.strip() or "kWh/año",
            energy_class=args.energy_class.strip() if args.energy_class else None,
            status=args.status,
            source=args.source.strip(),
            verified_at=date.today().isoformat(),
            notes=args.notes.strip(),
        )
        upsert_energy_spec(args.energy, sku, spec)
    except (ValidationError, ValueError, yaml.YAMLError, OSError) as exc:
        print(f"Error al guardar especificación energética: {exc}", file=sys.stderr)
        return 1

    kwh_desc = f"{spec.kwh_value:g} {spec.kwh_unit}" if spec.kwh_value is not None else "sin valor kWh"
    class_desc = f" | Clase {spec.energy_class}" if spec.energy_class else ""
    print(f"Guardado '{sku}' ({kwh_desc}{class_desc} | status={spec.status}) en {args.energy}.")
    return 0


def _cmd_show_history(args: argparse.Namespace) -> int:
    db_path: Path = args.db
    if not db_path.exists():
        print(f"No existe base histórica en: {db_path}")
        return 0
    if not db_path.is_file():
        print(f"Error: la ruta de base histórica no es un archivo: {db_path}", file=sys.stderr)
        return 1

    try:
        store = PriceHistoryStore(db_path)
        if args.sku:
            records = store.get_sku_history(args.sku)
            if not records:
                print(f"Sin historial registrado para el SKU '{args.sku}'.")
                return 0
            print(f"Historial para '{args.sku}' ({len(records)} registros):")
            print("-" * 88)
            for rec in records:
                status = "Válida" if rec["matches_filters"] and rec["in_stock"] else "Descartada/SinStock"
                print(
                    f"{rec['timestamp_iso']} | {rec['run_id']:<18} | {rec['store_name']:<15} | "
                    f"VP {format_ars(rec['best_vp']):>12} | {rec['best_option_label']} [{status}]"
                )
            return 0

        summaries = store.list_sku_summaries()
    except (sqlite3.DatabaseError, OSError) as exc:
        print(f"Error al consultar la base histórica: {exc}", file=sys.stderr)
        return 1

    if not summaries:
        print("La base histórica no contiene snapshots todavía.")
        return 0

    print(f"SKUs registrados en historial: {len(summaries)}")
    print("-" * 88)
    for item in summaries:
        print(
            f"{item['canonical_sku']:<26} | {item['category']:<14} | "
            f"Último VP {format_ars(item['latest_best_vp']):>12} | "
            f"Mín. Hist. {format_ars(item['historical_min_vp']):>12} | "
            f"Corridas: {item['runs_count']}"
        )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada principal de la CLI."""
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "list-stores":
        return _cmd_list_stores(args)
    if args.command == "process-run":
        return _cmd_process_run(args)
    if args.command == "missing-energy":
        return _cmd_missing_energy(args)
    if args.command == "set-energy":
        return _cmd_set_energy(args)
    if args.command == "show-history":
        return _cmd_show_history(args)

    parser.print_help()
    return 1
