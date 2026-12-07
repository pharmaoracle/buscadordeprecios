"""Tests unitarios para normalización de SKUs y filtros técnicos."""

from __future__ import annotations

import pytest

from buscador.config import ProductProfile
from buscador.models import OfferRecord, ShippingInfo
from buscador.normalizer import normalize_sku, validate_offer_filters


def _make_profile_heladeras() -> ProductProfile:
    return ProductProfile(
        name="Heladeras",
        capacity_unit="L",
        nominal_min=300.0,
        nominal_max=340.0,
        tolerance_pct=10.0,
        require_inverter=True,
        require_no_frost=True,
    )


def _make_profile_lavasecarropas() -> ProductProfile:
    return ProductProfile(
        name="Lavasecarropas",
        capacity_unit="kg",
        nominal_min=11.0,
        nominal_max=13.0,
        tolerance_pct=10.0,
        require_inverter=True,
        require_no_frost=False,
    )


def _make_offer(**overrides: object) -> OfferRecord:
    base: dict[str, object] = {
        "store_id": "fravega",
        "store_name": "Frávega",
        "category": "heladeras",
        "brand": "Samsung",
        "model": "RT32K5930SL",
        "title": "Heladera No Frost Samsung RT32K5930SL 321L Inverter",
        "url": "https://www.fravega.com/p/heladera-samsung-rt32k5930sl",
        "capacity_value": 321.0,
        "capacity_unit": "L",
        "is_inverter": True,
        "is_no_frost": True,
        "in_stock": True,
        "cash_price": 1_200_000.0,
        "shipping": ShippingInfo(cost_ars=0.0, status="free", cp="1425"),
    }
    base.update(overrides)
    return OfferRecord.model_validate(base)


def test_normalize_sku_across_heterogeneous_store_titles() -> None:
    sku_a = normalize_sku(
        "Samsung",
        "RT32K5930SL/BG",
        "Heladera No Frost Samsung RT32K5930SL/BG Inverter 321L Plateada",
    )
    sku_b = normalize_sku(
        "SAMSUNG",
        None,
        "Heladera Twin Cooling Plus Samsung RT32K5930SL-AR 321 Litros Inox",
    )
    sku_c = normalize_sku(
        "samsung",
        "",
        "Heladera Samsung RT32K5930SL No Frost Digital Inverter",
    )

    assert sku_a == "SAMSUNG RT32K5930SL"
    assert sku_b == "SAMSUNG RT32K5930SL"
    assert sku_c == "SAMSUNG RT32K5930SL"


def test_normalize_sku_lavasecarropas_and_ignores_specs() -> None:
    sku = normalize_sku(
        "LG",
        None,
        "Lavasecarropas Inverter LG 11/7 Kg 1400RPM WD11VVC4S6/AR AI DD R600A",
    )
    assert sku == "LG WD11VVC4S6"


def test_normalize_sku_fallback_when_no_model_code() -> None:
    sku_a = normalize_sku(
        "Whirlpool",
        None,
        "Heladera No Frost Inverter Whirlpool 320 Litros Plateada",
    )
    sku_b = normalize_sku(
        "whirlpool",
        "Inverter",
        "Heladera Whirlpool 320 Lts No Frost Inox",
    )
    assert sku_a == "WHIRLPOOL_320L"
    assert sku_b == "WHIRLPOOL_320L"


def test_validate_heladeras_exact_tolerance_boundaries() -> None:
    profile = _make_profile_heladeras()

    ok_min, reasons_min, pref_min = validate_offer_filters(
        _make_offer(capacity_value=270.0), profile
    )
    ok_max, reasons_max, pref_max = validate_offer_filters(
        _make_offer(capacity_value=374.0), profile
    )
    fail_low, reasons_low, _ = validate_offer_filters(
        _make_offer(capacity_value=269.9), profile
    )
    fail_high, reasons_high, _ = validate_offer_filters(
        _make_offer(capacity_value=374.1), profile
    )

    assert ok_min is True and reasons_min == [] and pref_min is True
    assert ok_max is True and reasons_max == [] and pref_max is True
    assert fail_low is False and len(reasons_low) == 1
    assert fail_high is False and len(reasons_high) == 1


def test_validate_lavasecarropas_exact_tolerance_boundaries() -> None:
    profile = _make_profile_lavasecarropas()

    ok_min, reasons_min, _ = validate_offer_filters(
        _make_offer(
            category="lavasecarropas",
            brand="LG",
            capacity_value=9.9,
            capacity_unit="kg",
            is_no_frost=False,
        ),
        profile,
    )
    ok_max, reasons_max, _ = validate_offer_filters(
        _make_offer(
            category="lavasecarropas",
            brand="LG",
            capacity_value=14.3,
            capacity_unit="kg",
            is_no_frost=False,
        ),
        profile,
    )
    fail_low, _, _ = validate_offer_filters(
        _make_offer(
            category="lavasecarropas",
            brand="LG",
            capacity_value=9.89,
            capacity_unit="kg",
            is_no_frost=False,
        ),
        profile,
    )
    fail_high, _, _ = validate_offer_filters(
        _make_offer(
            category="lavasecarropas",
            brand="LG",
            capacity_value=14.31,
            capacity_unit="kg",
            is_no_frost=False,
        ),
        profile,
    )

    assert ok_min is True and reasons_min == []
    assert ok_max is True and reasons_max == []
    assert fail_low is False
    assert fail_high is False


def test_validate_rejects_non_inverter_and_non_no_frost() -> None:
    profile = _make_profile_heladeras()
    offer = _make_offer(is_inverter=False, is_no_frost=False)

    matches, reasons, is_pref = validate_offer_filters(offer, profile)

    assert matches is False
    assert is_pref is True
    assert any("Inverter" in reason for reason in reasons)
    assert any("No Frost" in reason for reason in reasons)


def test_validate_marks_non_preferred_brand_without_rejecting() -> None:
    profile = _make_profile_heladeras()
    offer = _make_offer(brand="Philco")

    matches, reasons, is_pref = validate_offer_filters(offer, profile)

    assert matches is True
    assert reasons == []
    assert is_pref is False


def test_validate_rejects_out_of_stock_and_unit_mismatch() -> None:
    heladeras_profile = _make_profile_heladeras()

    out_of_stock_offer = _make_offer(in_stock=False)
    matches_stock, reasons_stock, _ = validate_offer_filters(
        out_of_stock_offer, heladeras_profile
    )
    assert matches_stock is False
    assert any("Sin stock" in reason for reason in reasons_stock)

    unit_mismatch_offer = _make_offer(
        category="lavasecarropas",
        capacity_value=11.0,
        capacity_unit="kg",
        is_no_frost=True,
    )
    matches_unit, reasons_unit, _ = validate_offer_filters(
        unit_mismatch_offer, heladeras_profile
    )
    assert matches_unit is False
    assert any("Unidad incompatible" in reason for reason in reasons_unit)


def test_normalize_sku_multiword_brand_with_and_without_model() -> None:
    sku_with_model = normalize_sku(
        "General Electric",
        None,
        "Heladera General Electric GE420 Inverter No Frost",
    )
    sku_with_cap = normalize_sku(
        "General Electric",
        None,
        "Heladera General Electric 320 Litros No Frost",
    )
    sku_fallback_words = normalize_sku(
        "General Electric",
        None,
        "Heladera General Electric Dispenser Inverter",
    )

    assert sku_with_model == "GENERAL_ELECTRIC GE420"
    assert sku_with_cap == "GENERAL_ELECTRIC_320L"
    assert sku_fallback_words == "GENERAL_ELECTRIC_DISPENSER"


def test_normalize_sku_composite_capacity_11_7_kg_fallback() -> None:
    sku_composite = normalize_sku(
        "LG",
        None,
        "Lavasecarropas Inverter LG 11/7 Kg Blanco",
    )
    sku_decimal = normalize_sku(
        "Samsung",
        None,
        "Lavasecarropas Samsung 10,5/6 kg Inverter",
    )

    assert sku_composite == "LG_11KG"
    assert sku_decimal == "SAMSUNG_10_5KG"
