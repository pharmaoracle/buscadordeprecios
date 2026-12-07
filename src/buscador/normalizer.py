"""Normalización de SKUs/modelos y validación técnica de filtros."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from buscador.config import ProductProfile
from buscador.models import OfferRecord

DEFAULT_PREFERRED_BRANDS: tuple[str, ...] = (
    "LG",
    "Samsung",
    "Electrolux",
    "Whirlpool",
    "BGH",
    "Drean",
)

# Tokens que combinan letras y números pero NO son códigos de modelo
_NON_MODEL_TOKENS: frozenset[str] = frozenset(
    {
        "R600A",
        "R134A",
        "R410A",
        "R32",
        "MP3",
        "USB2",
        "H2O",
        "WIFI6",
        "A1",
        "A2",
        "A3",
        "V1",
        "V2",
        "2D",
        "3D",
        "4K",
    }
)

# Palabras comerciales / colores que no aportan al identificador de producto
_NOISE_WORDS: frozenset[str] = frozenset(
    {
        "HELADERA",
        "HELADERAS",
        "LAVASECARROPAS",
        "LAVARROPAS",
        "SECARROPAS",
        "NO",
        "FROST",
        "NOFROST",
        "INVERTER",
        "DIGITAL",
        "TWIN",
        "COOLING",
        "PLUS",
        "AI",
        "DD",
        "WIFI",
        "SMART",
        "CON",
        "DE",
        "PARA",
        "EN",
        "Y",
        "EL",
        "LA",
        "LOS",
        "LAS",
        "INOX",
        "ACERO",
        "ACERADA",
        "PLATEADA",
        "PLATEADO",
        "SILVER",
        "NEGRA",
        "NEGRO",
        "BLACK",
        "BLANCA",
        "BLANCO",
        "WHITE",
        "GRIS",
        "GREY",
        "GRAY",
        "TITANIUM",
        "EVOX",
        "PLATINUM",
        "GRAFITO",
        "GRAPHITE",
        "LTS",
        "LT",
        "LITROS",
        "LITRO",
        "KG",
        "KGS",
        "KILOS",
        "RPM",
        "EFICIENCIA",
        "ENERGETICA",
        "CLASE",
        "FREEZER",
        "AUTOMATICO",
        "AUTOMATICA",
        "CARGA",
        "FRONTAL",
    }
)

_MODEL_REGEX = re.compile(
    r"\b([A-Z]{1,6}(?:[-][A-Z0-9]+|[0-9])[A-Z0-9-]{1,16})(?:[/-](?:BG|AR|ZS|AP|XBG|AG|CL))*\b"
)
_REGIONAL_SUFFIX_REGEX = re.compile(r"(?:[/-](?:BG|AR|ZS|AP|XBG|AG|CL))+$")
_CAPACITY_REGEX = re.compile(
    r"\b(\d+(?:[.,]\d+)?)(?:\s*/\s*\d+(?:[.,]\d+)?)?\s*(LITROS?|LTS?|L|KGS?|KG|KILOS?)\b"
)


def _to_ascii_upper(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return ascii_text.upper().strip()


def _brand_tokens(brand: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[A-Z0-9]+", _to_ascii_upper(brand)))


def _clean_brand(brand: str) -> str:
    tokens = _brand_tokens(brand)
    return "_".join(tokens) if tokens else "GENERICA"


def _strip_regional_suffix(token: str) -> str:
    cleaned = _REGIONAL_SUFFIX_REGEX.sub("", token)
    return cleaned.strip("-/")


def _strip_brand_from_text(text_upper: str, brand_tokens: Sequence[str]) -> str:
    cleaned = text_upper
    if len(brand_tokens) > 1:
        phrase_pattern = r"[^A-Z0-9]+".join(re.escape(tok) for tok in brand_tokens)
        cleaned = re.sub(
            rf"(?<![A-Z0-9]){phrase_pattern}(?![A-Z0-9])", " ", cleaned
        )
    for token in brand_tokens:
        cleaned = re.sub(
            rf"(?<![A-Z0-9-]){re.escape(token)}(?![A-Z0-9-])", " ", cleaned
        )
    return cleaned


def _extract_model_code(text: str, brand_tokens: Sequence[str]) -> str | None:
    upper = _to_ascii_upper(text)
    # Quitar marca (simple o multipalabra) para evitar confundirla con código de modelo
    upper_no_brand = _strip_brand_from_text(upper, brand_tokens)

    candidates: list[str] = []
    for match in _MODEL_REGEX.finditer(upper_no_brand):
        raw_token = match.group(1)
        cleaned = _strip_regional_suffix(raw_token)
        # Mantener guion interno si existe y quitar separadores residuales en los bordes
        cleaned_compact = cleaned.replace("-", "")
        if len(cleaned_compact) < 4:
            continue
        if not any(ch.isdigit() for ch in cleaned_compact):
            continue
        if not any(ch.isalpha() for ch in cleaned_compact):
            continue
        if cleaned_compact in _NON_MODEL_TOKENS:
            continue
        # Descartar tokens de capacidad o especificaciones tipo L320 o W1200 si hubiera
        if re.fullmatch(r"(?:KG|LTS|LT|L|W|V|HZ)\d+", cleaned_compact):
            continue
        candidates.append(cleaned)

    if not candidates:
        return None
    # Preferir el candidato más largo/específico manteniendo orden ante empate
    return max(candidates, key=lambda item: len(item.replace("-", "")))


def _extract_capacity_slug(title: str) -> str | None:
    upper = _to_ascii_upper(title)
    match = _CAPACITY_REGEX.search(upper)
    if not match:
        return None
    number_raw = match.group(1).replace(",", ".")
    if number_raw.endswith(".0"):
        number_raw = number_raw[:-2]
    number_slug = number_raw.replace(".", "_")
    unit_raw = match.group(2)
    unit = "KG" if unit_raw.startswith("K") else "L"
    return f"{number_slug}{unit}"


def normalize_sku(brand: str, model: str | None, title: str) -> str:
    """Estandariza el SKU canónico a partir de marca, modelo y título.

    Prioriza el código alfanumérico de modelo limpiando sufijos comerciales/regionales
    (ej. ``/BG``, ``-AR``) y aplica un fallback determinista ``BRAND_CAPACITY_SLUG``
    cuando no existe un código de modelo identificable.
    """
    brand_tokens = _brand_tokens(brand)
    brand_clean = "_".join(brand_tokens) if brand_tokens else "GENERICA"

    if model and model.strip():
        extracted_from_model = _extract_model_code(model, brand_tokens)
        if extracted_from_model:
            return f"{brand_clean} {extracted_from_model}"

    extracted_from_title = _extract_model_code(title, brand_tokens)
    if extracted_from_title:
        return f"{brand_clean} {extracted_from_title}"

    cap_slug = _extract_capacity_slug(title)
    if cap_slug:
        return f"{brand_clean}_{cap_slug}"

    title_upper = _to_ascii_upper(title)
    brand_token_set = set(brand_tokens)
    words = [
        word
        for word in re.findall(r"[A-Z0-9]+", title_upper)
        if word not in brand_token_set and word not in _NOISE_WORDS
    ]
    slug = "_".join(words[:4]) if words else "SIN_MODELO"
    return f"{brand_clean}_{slug}"


def validate_offer_filters(
    offer: OfferRecord,
    profile: ProductProfile,
    preferred_brands: Sequence[str] = DEFAULT_PREFERRED_BRANDS,
) -> tuple[bool, list[str], bool]:
    """Valida una oferta contra el perfil técnico y marca prioritaria.

    Returns:
        Tupla ``(matches_filters, reasons, is_preferred_brand)``.
    """
    reasons: list[str] = []

    if offer.capacity_unit != profile.capacity_unit:
        reasons.append(
            f"Unidad incompatible: {offer.capacity_unit} (esperado {profile.capacity_unit})"
        )
    else:
        min_cap = profile.effective_min()
        max_cap = profile.effective_max()
        if offer.capacity_value < min_cap or offer.capacity_value > max_cap:
            reasons.append(
                f"Capacidad {offer.capacity_value:g} {offer.capacity_unit} "
                f"fuera de rango [{min_cap:g}, {max_cap:g}] {profile.capacity_unit}"
            )

    if profile.require_inverter and not offer.is_inverter:
        reasons.append("No es tecnología Inverter (requerido)")

    if profile.require_no_frost and not offer.is_no_frost:
        reasons.append("No es No Frost (requerido)")

    if not offer.in_stock:
        reasons.append("Sin stock disponible")

    normalized_preferred = {b.strip().lower() for b in preferred_brands if b.strip()}
    is_preferred_brand = offer.brand.strip().lower() in normalized_preferred

    return (len(reasons) == 0, reasons, is_preferred_brand)
