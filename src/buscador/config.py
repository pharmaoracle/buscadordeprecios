"""Carga y validación de catálogo de tiendas y perfiles de búsqueda."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

from buscador.validators import NonEmptyStr, validate_http_url

StoreCategory = Literal[
    "retail_electro",
    "supermercados",
    "tiendas_oficiales",
    "marketplace",
    "tiendas_bancarias",
    "agregadores_apoyo",
]

REQUIRED_STORE_CATEGORIES: frozenset[str] = frozenset(
    {
        "retail_electro",
        "supermercados",
        "tiendas_oficiales",
        "marketplace",
        "tiendas_bancarias",
        "agregadores_apoyo",
    }
)

REQUIRED_SEARCH_PROFILE_KEYS: frozenset[str] = frozenset(
    {"heladeras", "lavasecarropas"}
)


class StoreConfig(BaseModel):
    """Configuración declarativa de una tienda o agregador."""

    id: NonEmptyStr
    name: NonEmptyStr
    category: StoreCategory
    base_url: str
    search_urls: dict[str, str]
    batch_id: int = Field(ge=1)
    supports_cp: bool = True
    requires_login: bool = False
    promo_notes: str = ""
    enabled: bool = True

    @field_validator("base_url")
    @classmethod
    def _validate_base_url(cls, value: str) -> str:
        return validate_http_url(value, "base_url")

    @field_validator("search_urls")
    @classmethod
    def _validate_search_urls(cls, value: dict[str, str]) -> dict[str, str]:
        missing = REQUIRED_SEARCH_PROFILE_KEYS - set(value.keys())
        if missing:
            missing_str = ", ".join(sorted(missing))
            raise ValueError(f"search_urls debe incluir: {missing_str}")
        return {
            key: validate_http_url(url, f"search_urls.{key}")
            for key, url in value.items()
        }


class StoresCatalog(BaseModel):
    """Catálogo maestro de tiendas validadas para CABA."""

    version: NonEmptyStr = "1.0"
    stores: list[StoreConfig] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_catalog(self) -> StoresCatalog:
        seen_ids: set[str] = set()
        duplicates: list[str] = []
        present_categories: set[str] = set()

        for store in self.stores:
            normalized_id = store.id.lower()
            if normalized_id in seen_ids:
                duplicates.append(store.id)
            seen_ids.add(normalized_id)
            present_categories.add(store.category)

        if duplicates:
            dup_str = ", ".join(sorted(set(duplicates)))
            raise ValueError(f"IDs de tienda duplicados: {dup_str}")

        missing_categories = REQUIRED_STORE_CATEGORIES - present_categories
        if missing_categories:
            missing_str = ", ".join(sorted(missing_categories))
            raise ValueError(
                f"Faltan categorías obligatorias en el catálogo: {missing_str}"
            )

        return self

    def filter_stores(
        self,
        category: str | None = None,
        batch_id: int | None = None,
        only_enabled: bool = True,
    ) -> list[StoreConfig]:
        """Filtra tiendas por categoría, lote y estado habilitado."""
        result: list[StoreConfig] = []
        for store in self.stores:
            if only_enabled and not store.enabled:
                continue
            if category is not None and store.category != category:
                continue
            if batch_id is not None and store.batch_id != batch_id:
                continue
            result.append(store)
        return result


class ProductProfile(BaseModel):
    """Perfil técnico de búsqueda y filtrado para una categoría."""

    name: NonEmptyStr
    capacity_unit: Literal["L", "kg"]
    nominal_min: float = Field(gt=0)
    nominal_max: float = Field(gt=0)
    tolerance_pct: float = Field(default=10.0, ge=0.0, lt=100.0)
    require_inverter: bool = True
    require_no_frost: bool = False

    @model_validator(mode="after")
    def _validate_range(self) -> ProductProfile:
        if self.nominal_max < self.nominal_min:
            raise ValueError(
                f"nominal_max ({self.nominal_max}) no puede ser menor a nominal_min ({self.nominal_min})."
            )
        return self

    def effective_min(self) -> float:
        """Límite inferior incluyendo la tolerancia porcentual."""
        return round(self.nominal_min * (1.0 - self.tolerance_pct / 100.0), 6)

    def effective_max(self) -> float:
        """Límite superior incluyendo la tolerancia porcentual."""
        return round(self.nominal_max * (1.0 + self.tolerance_pct / 100.0), 6)


class SearchProfilesConfig(BaseModel):
    """Configuración global de búsqueda, financiación y perfiles técnicos."""

    default_cp: NonEmptyStr = "1425"
    default_monthly_rate: float = Field(default=0.015, ge=0.0)
    preferred_brands: list[str] = Field(min_length=1)
    profiles: dict[str, ProductProfile] = Field(min_length=1)

    @field_validator("preferred_brands")
    @classmethod
    def _clean_brands(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value if item.strip()]
        if not cleaned:
            raise ValueError("preferred_brands debe contener al menos una marca.")
        return cleaned

    @model_validator(mode="after")
    def _validate_profiles(self) -> SearchProfilesConfig:
        missing = REQUIRED_SEARCH_PROFILE_KEYS - set(self.profiles.keys())
        if missing:
            missing_str = ", ".join(sorted(missing))
            raise ValueError(f"Faltan perfiles obligatorios: {missing_str}")
        return self


def _load_yaml_mapping(path: Path | str) -> dict[str, object]:
    resolved = Path(path)
    if not resolved.exists():
        raise FileNotFoundError(f"Archivo de configuración no encontrado: {resolved}")
    raw_text = resolved.read_text(encoding="utf-8")
    data = yaml.safe_load(raw_text)
    if not isinstance(data, dict):
        raise ValueError(
            f"El archivo YAML {resolved} debe contener un mapeo en la raíz."
        )
    return data


def load_stores_catalog(path: Path | str) -> StoresCatalog:
    """Carga y valida el catálogo maestro de tiendas desde YAML."""
    data = _load_yaml_mapping(path)
    return StoresCatalog.model_validate(data)


def load_search_profiles(path: Path | str) -> SearchProfilesConfig:
    """Carga y valida los perfiles de búsqueda desde YAML."""
    data = _load_yaml_mapping(path)
    return SearchProfilesConfig.model_validate(data)
