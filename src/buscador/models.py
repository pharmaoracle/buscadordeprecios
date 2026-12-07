"""Esquemas Pydantic de entrada, oferta y evaluación financiera."""

from __future__ import annotations

import math
from typing import Literal, TypedDict

from pydantic import BaseModel, Field, field_validator

from buscador.validators import HttpUrlStr, NonEmptyStr, validate_http_url


class CashbackPromo(BaseModel):
    """Promoción de reintegro porcentual con tope opcional."""

    label: NonEmptyStr
    percent: float = Field(ge=0.0, le=100.0)
    cap_ars: float | None = Field(default=None, ge=0.0)
    payment_method: NonEmptyStr
    conditions: str = ""


class InstallmentPlan(BaseModel):
    """Plan de financiación en cuotas."""

    installments: int = Field(ge=1)
    installment_amount: float = Field(gt=0.0)
    payment_method: NonEmptyStr
    interest_free: bool = True
    promo: CashbackPromo | None = None


class ShippingInfo(BaseModel):
    """Información de costo y estado de envío a domicilio en CABA."""

    cost_ars: float = Field(default=0.0, ge=0.0)
    status: Literal["confirmed", "estimated", "free", "pending"]
    cp: NonEmptyStr = "1425"


class OfferRecord(BaseModel):
    """Registro normalizado de una publicación relevada en una tienda."""

    store_id: NonEmptyStr
    store_name: NonEmptyStr
    category: Literal["heladeras", "lavasecarropas"]
    brand: NonEmptyStr
    model: str | None = None
    title: NonEmptyStr
    url: HttpUrlStr
    capacity_value: float = Field(gt=0.0)
    capacity_unit: Literal["L", "kg"]
    is_inverter: bool
    is_no_frost: bool = False
    in_stock: bool = True
    list_price: float | None = Field(default=None, gt=0.0)
    cash_price: float = Field(gt=0.0)
    cash_promo: CashbackPromo | None = None
    installment_plans: list[InstallmentPlan] = Field(default_factory=list)
    shipping: ShippingInfo
    verification_status: NonEmptyStr = "verified"
    notes: str = ""


class ManualReviewStore(BaseModel):
    """Tienda que requirió revisión manual (login, CAPTCHA o bloqueo)."""

    store_id: NonEmptyStr
    store_name: NonEmptyStr
    reason: NonEmptyStr
    url: str = ""

    @field_validator("url")
    @classmethod
    def _validate_optional_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            return ""
        return validate_http_url(cleaned, "url")


class SearchRunInput(BaseModel):
    """Entrada completa de una corrida de búsqueda de ofertas."""

    run_id: NonEmptyStr
    timestamp_iso: NonEmptyStr
    category: Literal["heladeras", "lavasecarropas"]
    cp: NonEmptyStr = "1425"
    monthly_rate: float = Field(default=0.015, ge=0.0)
    offers: list[OfferRecord] = Field(default_factory=list)
    manual_review_stores: list[ManualReviewStore] = Field(default_factory=list)


class PaymentOptionEvaluation(BaseModel):
    """Resultado financiero de una modalidad de pago específica."""

    label: NonEmptyStr
    payment_method: NonEmptyStr
    installments: int = Field(ge=1)
    installment_amount: float = Field(gt=0.0)
    nominal_total: float = Field(gt=0.0)
    cashback_ars: float = Field(ge=0.0)
    shipping_cost: float = Field(ge=0.0)
    present_value: float


class FinancialEvaluation(TypedDict):
    """Resultado completo de la evaluación financiera en Valor Presente (VP)."""

    option_breakdown: list[PaymentOptionEvaluation]
    best_option_label: str
    best_vp: float
    cash_vp: float
    best_installment_vp: float | None
    savings_vs_cash_ars: float
    savings_vs_cash_pct: float


class PriceSnapshotRecord(TypedDict):
    """Registro histórico de un snapshot de precio almacenado en SQLite."""

    run_id: str
    timestamp_iso: str
    canonical_sku: str
    store_id: str
    store_name: str
    category: str
    brand: str
    title: str
    url: str
    list_price: float | None
    cash_price: float
    cash_vp: float
    best_vp: float
    best_option_label: str
    matches_filters: bool
    in_stock: bool


class PriceTrendSummary(TypedDict):
    """Resumen histórico y alerta de sobreprecio para un SKU canónico."""

    previous_runs_count: int
    historical_min_vp: float | None
    historical_avg_vp: float | None
    delta_vs_min_pct: float | None
    alert_label: Literal[
        "sin_historial",
        "minimo_historico",
        "en_rango",
        "posible_precio_inflado",
    ]


class EnergySpec(BaseModel):
    """Especificación oficial de consumo energético de etiqueta para un SKU canónico."""

    kwh_value: float | None = Field(default=None, gt=0)
    kwh_unit: str = Field(default="kWh/año")
    energy_class: str | None = None
    status: Literal["verified", "not_published", "pending"] = "verified"
    source: str = ""
    verified_at: str = ""
    notes: str = ""

    @field_validator("kwh_value")
    @classmethod
    def _validate_finite_kwh(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError(f"kwh_value debe ser un número finito positivo ({value}).")
        return value


class EvaluatedOffer(BaseModel):
    """Oferta enriquecida con SKU canónico, filtros, evaluación VP e historial."""

    offer: OfferRecord
    canonical_sku: NonEmptyStr
    matches_filters: bool
    filter_reasons: list[str] = Field(default_factory=list)
    is_preferred_brand: bool
    best_option_label: NonEmptyStr
    best_vp: float
    cash_vp: float
    best_installment_vp: float | None = None
    savings_vs_cash_ars: float
    savings_vs_cash_pct: float
    option_breakdown: list[PaymentOptionEvaluation] = Field(default_factory=list)
    history_summary: PriceTrendSummary | None = None
    energy_spec: EnergySpec | None = None
