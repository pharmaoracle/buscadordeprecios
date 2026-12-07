"""Tests unitarios para carga y validación de configuración."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from buscador.config import (
    REQUIRED_STORE_CATEGORIES,
    ProductProfile,
    SearchProfilesConfig,
    StoreConfig,
    StoresCatalog,
    load_search_profiles,
    load_stores_catalog,
)
from buscador.models import OfferRecord, ShippingInfo

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STORES_YAML = PROJECT_ROOT / "config" / "stores.yaml"
PROFILES_YAML = PROJECT_ROOT / "config" / "search_profiles.yaml"


def test_load_real_stores_catalog() -> None:
    catalog = load_stores_catalog(STORES_YAML)

    assert len(catalog.stores) >= 25
    present_categories = {store.category for store in catalog.stores}
    assert present_categories == REQUIRED_STORE_CATEGORIES


def test_banking_stores_only_galicia_and_santander() -> None:
    catalog = load_stores_catalog(STORES_YAML)
    banking_stores = catalog.filter_stores(category="tiendas_bancarias", only_enabled=False)
    banking_ids = {store.id for store in banking_stores}

    assert banking_ids == {"tienda_galicia", "tienda_santander"}


def test_load_real_search_profiles() -> None:
    config = load_search_profiles(PROFILES_YAML)

    assert config.default_cp == "1425"
    assert config.default_monthly_rate == pytest.approx(0.015)
    assert config.preferred_brands == [
        "LG",
        "Samsung",
        "Electrolux",
        "Whirlpool",
        "BGH",
        "Drean",
    ]

    heladeras = config.profiles["heladeras"]
    assert heladeras.capacity_unit == "L"
    assert heladeras.effective_min() == pytest.approx(270.0)
    assert heladeras.effective_max() == pytest.approx(374.0)
    assert heladeras.require_inverter is True
    assert heladeras.require_no_frost is True

    lavasecarropas = config.profiles["lavasecarropas"]
    assert lavasecarropas.capacity_unit == "kg"
    assert lavasecarropas.effective_min() == pytest.approx(9.9)
    assert lavasecarropas.effective_max() == pytest.approx(14.3)
    assert lavasecarropas.require_inverter is True
    assert lavasecarropas.require_no_frost is False


def test_duplicate_store_id_rejected(tmp_path: Path) -> None:
    bad_yaml = tmp_path / "stores_dup.yaml"
    categories = [
        "retail_electro",
        "supermercados",
        "tiendas_oficiales",
        "marketplace",
        "tiendas_bancarias",
        "agregadores_apoyo",
    ]
    lines = ['version: "1.0"', "stores:"]
    for idx, cat in enumerate(categories):
        store_id = "dup_id" if idx < 2 else f"store_{idx}"
        lines.extend(
            [
                f"  - id: {store_id}",
                f"    name: Store {idx}",
                f"    category: {cat}",
                f"    base_url: https://example{idx}.com",
                "    search_urls:",
                f"      heladeras: https://example{idx}.com/h",
                f"      lavasecarropas: https://example{idx}.com/l",
                "    batch_id: 1",
            ]
        )
    bad_yaml.write_text("\n".join(lines), encoding="utf-8")

    with pytest.raises(ValidationError, match="duplicados"):
        load_stores_catalog(bad_yaml)


def test_missing_required_category_rejected(tmp_path: Path) -> None:
    bad_yaml = tmp_path / "stores_missing_cat.yaml"
    bad_yaml.write_text(
        """
version: "1.0"
stores:
  - id: fravega
    name: Frávega
    category: retail_electro
    base_url: https://www.fravega.com
    search_urls:
      heladeras: https://www.fravega.com/h
      lavasecarropas: https://www.fravega.com/l
    batch_id: 1
""",
        encoding="utf-8",
    )

    with pytest.raises(ValidationError, match="categorías obligatorias"):
        load_stores_catalog(bad_yaml)


def test_missing_file_raises_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_stores_catalog(tmp_path / "does_not_exist.yaml")


def _make_valid_catalog_stores() -> list[StoreConfig]:
    categories = [
        ("retail_electro", 1, True),
        ("supermercados", 1, False),
        ("tiendas_oficiales", 2, True),
        ("marketplace", 2, True),
        ("tiendas_bancarias", 3, True),
        ("agregadores_apoyo", 3, True),
    ]
    return [
        StoreConfig(
            id=f"store_{idx}",
            name=f"Store {idx}",
            category=cat,  # type: ignore[arg-type]
            base_url=f"https://example{idx}.com",
            search_urls={
                "heladeras": f"https://example{idx}.com/h",
                "lavasecarropas": f"https://example{idx}.com/l",
            },
            batch_id=batch_id,
            enabled=enabled,
        )
        for idx, (cat, batch_id, enabled) in enumerate(categories)
    ]


def test_filter_stores_by_batch_id_and_only_enabled() -> None:
    catalog = StoresCatalog(stores=_make_valid_catalog_stores())

    batch_1_enabled = catalog.filter_stores(batch_id=1, only_enabled=True)
    batch_1_all = catalog.filter_stores(batch_id=1, only_enabled=False)

    assert [s.id for s in batch_1_enabled] == ["store_0"]
    assert [s.id for s in batch_1_all] == ["store_0", "store_1"]


def test_invalid_url_and_whitespace_strings_rejected() -> None:
    with pytest.raises(ValidationError, match="http:// o https://"):
        StoreConfig(
            id="fravega",
            name="Frávega",
            category="retail_electro",
            base_url="https://",
            search_urls={
                "heladeras": "https://www.fravega.com/h",
                "lavasecarropas": "https://www.fravega.com/l",
            },
            batch_id=1,
        )

    with pytest.raises(ValidationError, match="http:// o https://"):
        OfferRecord(
            store_id="fravega",
            store_name="Frávega",
            category="heladeras",
            brand="Samsung",
            title="Heladera Samsung 321L",
            url="https://",
            capacity_value=321.0,
            capacity_unit="L",
            is_inverter=True,
            is_no_frost=True,
            cash_price=1_000_000.0,
            shipping=ShippingInfo(cost_ars=0.0, status="free", cp="1425"),
        )

    with pytest.raises(ValidationError):
        StoreConfig(
            id="   ",
            name="Frávega",
            category="retail_electro",
            base_url="https://www.fravega.com",
            search_urls={
                "heladeras": "https://www.fravega.com/h",
                "lavasecarropas": "https://www.fravega.com/l",
            },
            batch_id=1,
        )

    with pytest.raises(ValidationError):
        ProductProfile(
            name="   ",
            capacity_unit="L",
            nominal_min=300.0,
            nominal_max=340.0,
        )


def test_product_profile_rejects_nominal_max_less_than_min() -> None:
    with pytest.raises(ValidationError, match="nominal_max"):
        ProductProfile(
            name="Heladeras",
            capacity_unit="L",
            nominal_min=350.0,
            nominal_max=300.0,
        )


def test_search_profiles_rejects_missing_required_profile() -> None:
    with pytest.raises(ValidationError, match="Faltan perfiles obligatorios"):
        SearchProfilesConfig(
            preferred_brands=["Samsung"],
            profiles={
                "heladeras": ProductProfile(
                    name="Heladeras",
                    capacity_unit="L",
                    nominal_min=300.0,
                    nominal_max=340.0,
                )
            },
        )
