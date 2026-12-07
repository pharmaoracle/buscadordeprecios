"""Catálogo persistente de especificaciones de consumo energético oficial."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator

from buscador.models import EnergySpec, EvaluatedOffer


class EnergyCatalog(BaseModel):
    """Catálogo persistente de consumo energético indexado por SKU canónico."""

    version: str = "1.0"
    specs: dict[str, EnergySpec] = Field(default_factory=dict)

    @field_validator("specs")
    @classmethod
    def _normalize_specs_keys(
        cls, value: dict[str, EnergySpec]
    ) -> dict[str, EnergySpec]:
        normalized: dict[str, EnergySpec] = {}
        for raw_key, spec in value.items():
            key = raw_key.strip().upper()
            if not key:
                raise ValueError("El SKU canónico en energy_specs no puede estar vacío.")
            if key in normalized:
                raise ValueError(f"SKU canónico duplicado en energy_specs: {key!r}")
            normalized[key] = spec
        return normalized


def load_energy_catalog(path: Path | str) -> EnergyCatalog:
    """Carga el catálogo energético desde YAML; retorna vacío si el archivo no existe."""
    resolved = Path(path)
    if not resolved.exists():
        return EnergyCatalog()
    raw_text = resolved.read_text(encoding="utf-8")
    data = yaml.safe_load(raw_text)
    if data is None:
        return EnergyCatalog()
    if not isinstance(data, dict):
        raise ValueError(
            f"El archivo YAML {resolved} debe contener un mapeo en la raíz."
        )
    return EnergyCatalog.model_validate(data)


def save_energy_catalog(catalog: EnergyCatalog, path: Path | str) -> None:
    """Persiste el catálogo energético en YAML UTF-8 con claves ordenadas."""
    resolved = Path(path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    payload = catalog.model_dump(mode="json")
    yaml_text = yaml.safe_dump(
        payload,
        allow_unicode=True,
        sort_keys=True,
        default_flow_style=False,
    )
    resolved.write_text(yaml_text, encoding="utf-8")


def lookup_energy_spec(
    catalog: EnergyCatalog, canonical_sku: str
) -> EnergySpec | None:
    """Busca una especificación energética por SKU canónico (case-insensitive)."""
    key = canonical_sku.strip().upper()
    if not key:
        return None
    return catalog.specs.get(key)


def find_missing_energy_skus(
    evaluated_offers: list[EvaluatedOffer],
    catalog: EnergyCatalog,
) -> list[str]:
    """Retorna SKUs válidos únicos pendientes de relevamiento energético.

    Solo incluye ofertas que cumplen los filtros técnicos (``matches_filters=True``)
    y que están ausentes del catálogo o tienen ``status == "pending"``.
    Los SKUs con estado ``"verified"`` o ``"not_published"`` no se consideran faltantes.
    """
    missing: set[str] = set()
    for item in evaluated_offers:
        if not item.matches_filters:
            continue
        sku_key = item.canonical_sku.strip().upper()
        spec = lookup_energy_spec(catalog, sku_key)
        if spec is None or spec.status == "pending":
            missing.add(sku_key)
    return sorted(missing)


def upsert_energy_spec(
    path: Path | str,
    canonical_sku: str,
    spec: EnergySpec,
) -> EnergyCatalog:
    """Inserta o actualiza la especificación energética de un SKU y guarda el YAML."""
    sku_key = canonical_sku.strip().upper()
    if not sku_key:
        raise ValueError("canonical_sku no puede estar vacío.")
    catalog = load_energy_catalog(path)
    updated_specs = dict(catalog.specs)
    updated_specs[sku_key] = spec
    updated_catalog = EnergyCatalog(version=catalog.version, specs=updated_specs)
    save_energy_catalog(updated_catalog, path)
    return updated_catalog
