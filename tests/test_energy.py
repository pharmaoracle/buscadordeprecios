"""Tests unitarios para el catálogo persistente de consumo energético."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from buscador.energy import (
    EnergyCatalog,
    find_missing_energy_skus,
    load_energy_catalog,
    lookup_energy_spec,
    save_energy_catalog,
    upsert_energy_spec,
)
from buscador.models import EnergySpec, EvaluatedOffer, OfferRecord, ShippingInfo

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REAL_ENERGY_PATH = PROJECT_ROOT / "config" / "energy_specs.yaml"


def _make_evaluated_offer(
    canonical_sku: str,
    *,
    matches_filters: bool = True,
) -> EvaluatedOffer:
    offer = OfferRecord(
        store_id="fravega",
        store_name="Frávega",
        category="heladeras",
        brand="BGH",
        model=canonical_sku.split()[-1],
        title=f"Heladera {canonical_sku}",
        url="https://www.fravega.com/p/test",
        capacity_value=338.0,
        capacity_unit="L",
        is_inverter=True,
        is_no_frost=True,
        in_stock=True,
        cash_price=950_000.0,
        shipping=ShippingInfo(cost_ars=0.0, status="free", cp="1425"),
    )
    return EvaluatedOffer(
        offer=offer,
        canonical_sku=canonical_sku,
        matches_filters=matches_filters,
        filter_reasons=[] if matches_filters else ["Descartada"],
        is_preferred_brand=True,
        best_option_label="Contado / 1 pago",
        best_vp=950_000.0,
        cash_vp=950_000.0,
        best_installment_vp=None,
        savings_vs_cash_ars=0.0,
        savings_vs_cash_pct=0.0,
    )


def test_load_real_energy_catalog_has_all_10_models() -> None:
    catalog = load_energy_catalog(REAL_ENERGY_PATH)
    expected_skus = {
        "BGH BRT330I4A",
        "BGH BRT330I1A",
        "BGH BRC330I1A",
        "DREAN RZN356PXARX0",
        "DREAN RZN356FXARX0",
        "SAMSUNG RT29K507JS8",
        "SAMSUNG RT32K5070WW",
        "SAMSUNG RT32K5930SL",
        "LG VB33BPM",
        "WHIRLPOOL WRM41MK",
    }
    assert set(catalog.specs.keys()) == expected_skus

    bgh = lookup_energy_spec(catalog, "  bgh brt330i4a ")
    assert bgh is not None
    assert bgh.kwh_value == 234.0
    assert bgh.kwh_unit == "kWh/año"
    assert bgh.energy_class == "B"
    assert bgh.status == "verified"

    whirlpool = lookup_energy_spec(catalog, "WHIRLPOOL WRM41MK")
    assert whirlpool is not None
    assert whirlpool.kwh_value is None
    assert whirlpool.energy_class == "C"
    assert whirlpool.status == "not_published"


def test_load_energy_catalog_missing_file_returns_empty(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.yaml"
    catalog = load_energy_catalog(missing)
    assert catalog.version == "1.0"
    assert catalog.specs == {}


def test_upsert_and_save_energy_spec(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "energy_specs.yaml"
    spec1 = EnergySpec(
        kwh_value=245,
        kwh_unit="kWh/año",
        energy_class="A",
        status="verified",
        source="oficial.com",
        verified_at="2026-12-07",
        notes="Test model",
    )
    cat1 = upsert_energy_spec(target, "  electrolux ib45s ", spec1)
    assert target.exists()
    assert "ELECTROLUX IB45S" in cat1.specs

    spec2 = EnergySpec(
        kwh_value=250.5,
        kwh_unit="kWh/año",
        energy_class="B",
        status="verified",
        source="tienda.com",
        verified_at="2026-12-08",
    )
    upsert_energy_spec(target, "ELECTROLUX IB45S", spec2)

    reloaded = load_energy_catalog(target)
    saved = lookup_energy_spec(reloaded, "electrolux ib45s")
    assert saved is not None
    assert saved.kwh_value == 250.5
    assert saved.energy_class == "B"

    # save_energy_catalog ordena claves y normaliza a mayúsculas
    cat_manual = EnergyCatalog(
        specs={
            "z_brand z100": spec1,
            "a_brand a100": spec2,
        }
    )
    save_energy_catalog(cat_manual, target)
    raw_yaml = target.read_text(encoding="utf-8")
    assert raw_yaml.index("A_BRAND A100") < raw_yaml.index("Z_BRAND Z100")


def test_find_missing_energy_skus_skips_verified_not_published_and_discarded() -> None:
    catalog = EnergyCatalog(
        specs={
            "BGH BRT330I4A": EnergySpec(kwh_value=234, status="verified"),
            "WHIRLPOOL WRM41MK": EnergySpec(
                kwh_value=None, energy_class="C", status="not_published"
            ),
            "LG PEND100": EnergySpec(kwh_value=None, status="pending"),
        }
    )
    offers = [
        _make_evaluated_offer("BGH BRT330I4A", matches_filters=True),
        _make_evaluated_offer("WHIRLPOOL WRM41MK", matches_filters=True),
        _make_evaluated_offer("LG PEND100", matches_filters=True),
        _make_evaluated_offer("SAMSUNG NEW999", matches_filters=True),
        _make_evaluated_offer("SAMSUNG NEW999", matches_filters=True),
        _make_evaluated_offer("PHILCO DISC100", matches_filters=False),
    ]
    missing = find_missing_energy_skus(offers, catalog)
    assert missing == ["LG PEND100", "SAMSUNG NEW999"]


def test_energy_spec_validation_rejects_invalid_kwh() -> None:
    with pytest.raises(ValidationError):
        EnergySpec(kwh_value=0)
    with pytest.raises(ValidationError):
        EnergySpec(kwh_value=-10)
    with pytest.raises(ValidationError):
        EnergySpec(kwh_value=float("nan"))
    with pytest.raises(ValidationError):
        EnergySpec(kwh_value=float("inf"))
