"""Validadores reutilizables para esquemas Pydantic de configuración y ofertas."""

from __future__ import annotations

from typing import Annotated
from urllib.parse import urlparse

from pydantic import AfterValidator


def strip_non_empty(value: str) -> str:
    """Elimina espacios extremos y rechaza cadenas vacías o solo espacios."""
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("El campo de texto no puede estar vacío.")
    return cleaned


def validate_http_url(url: str, field_name: str = "url") -> str:
    """Valida que una URL sea HTTP/HTTPS y contenga un host (netloc) no vacío."""
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(
            f"{field_name} debe ser una URL http:// o https:// válida: {url!r}"
        )
    return cleaned


NonEmptyStr = Annotated[str, AfterValidator(strip_non_empty)]
HttpUrlStr = Annotated[str, AfterValidator(validate_http_url)]
