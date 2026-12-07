"""Tests unitarios exhaustivos para el motor financiero de Valor Presente (VP)."""

from __future__ import annotations

import pytest

from buscador.finance import (
    calculate_cash_vp,
    calculate_effective_cashback,
    calculate_installments_vp,
    evaluate_offer_finances,
)
from buscador.models import CashbackPromo, InstallmentPlan, OfferRecord, ShippingInfo


def _make_offer(
    cash_price: float,
    plans: list[InstallmentPlan] | None = None,
    shipping_cost: float = 0.0,
    cash_promo: CashbackPromo | None = None,
) -> OfferRecord:
    return OfferRecord(
        store_id="fravega",
        store_name="Frávega",
        category="heladeras",
        brand="Samsung",
        model="RT32K5930SL",
        title="Heladera Samsung RT32K5930SL 321L Inverter No Frost",
        url="https://www.fravega.com/p/samsung-rt32",
        capacity_value=321.0,
        capacity_unit="L",
        is_inverter=True,
        is_no_frost=True,
        cash_price=cash_price,
        cash_promo=cash_promo,
        installment_plans=plans or [],
        shipping=ShippingInfo(
            cost_ars=shipping_cost,
            status="free" if shipping_cost == 0.0 else "confirmed",
            cp="1425",
        ),
    )


def test_effective_cashback_with_and_without_cap() -> None:
    promo_no_cap = CashbackPromo(
        label="15% MODO",
        percent=15.0,
        cap_ars=None,
        payment_method="MODO",
    )
    promo_capped = CashbackPromo(
        label="20% Galicia Tope 50k",
        percent=20.0,
        cap_ars=50_000.0,
        payment_method="Galicia",
    )

    assert calculate_effective_cashback(1_000_000.0, None) == 0.0
    assert calculate_effective_cashback(1_000_000.0, promo_no_cap) == pytest.approx(150_000.0)
    assert calculate_effective_cashback(1_000_000.0, promo_capped) == pytest.approx(50_000.0)
    assert calculate_effective_cashback(100_000.0, promo_capped) == pytest.approx(20_000.0)


@pytest.mark.parametrize("n_installments", [1, 3, 6, 12, 18])
def test_installments_vp_exact_formula_at_1_5_pct(n_installments: int) -> None:
    installment_amount = 100_000.0
    rate = 0.015
    expected = sum(installment_amount / ((1.0 + rate) ** k) for k in range(1, n_installments + 1))

    actual = calculate_installments_vp(
        installments=n_installments,
        installment_amount=installment_amount,
        monthly_rate=rate,
    )

    assert actual == pytest.approx(expected, rel=1e-12)


def test_installments_vp_zero_rate_and_custom_rate() -> None:
    vp_zero = calculate_installments_vp(
        installments=12,
        installment_amount=100_000.0,
        monthly_rate=0.0,
        shipping_cost=15_000.0,
    )
    assert vp_zero == pytest.approx(1_215_000.0)

    rate_custom = 0.025
    expected_custom = sum(100_000.0 / ((1.0 + rate_custom) ** k) for k in range(1, 7)) + 15_000.0
    vp_custom = calculate_installments_vp(
        installments=6,
        installment_amount=100_000.0,
        monthly_rate=rate_custom,
        shipping_cost=15_000.0,
    )
    assert vp_custom == pytest.approx(expected_custom, rel=1e-12)


def test_cash_vp_includes_shipping_and_cashback() -> None:
    promo = CashbackPromo(
        label="10% MODO Tope 30k",
        percent=10.0,
        cap_ars=30_000.0,
        payment_method="MODO",
    )
    vp = calculate_cash_vp(cash_price=1_000_000.0, shipping_cost=25_000.0, promo=promo)
    assert vp == pytest.approx(995_000.0)


def test_12_csi_beats_10_pct_off_cash_when_rate_high_enough() -> None:
    # Precio lista = 1.200.000 -> 12 CSI de 100.000
    # Con r = 0.02 (2% mensual), factor VP 12 cuotas = 10.57534 -> VP = 1.057.534
    # Contado 10% off = 1.080.000 -> 12 CSI gana a 10% off contado!
    offer = _make_offer(
        cash_price=1_080_000.0,
        plans=[
            InstallmentPlan(
                installments=12,
                installment_amount=100_000.0,
                payment_method="Visa Galicia",
                interest_free=True,
            )
        ],
    )
    result = evaluate_offer_finances(offer, monthly_rate=0.02)

    assert result["best_vp"] < result["cash_vp"]
    assert "12 cuotas" in result["best_option_label"]
    assert result["savings_vs_cash_ars"] == pytest.approx(
        result["cash_vp"] - result["best_vp"]
    )
    assert result["savings_vs_cash_pct"] > 0.0


def test_10_pct_off_cash_beats_12_csi_at_1_5_pct_rate() -> None:
    # Precio lista = 1.200.000 -> 12 CSI de 100.000
    # Con r = 0.015 (1.5% mensual), VP 12 cuotas = 1.090.750,52
    # Contado 10% off = 1.080.000 -> Contado gana a 12 CSI!
    offer = _make_offer(
        cash_price=1_080_000.0,
        plans=[
            InstallmentPlan(
                installments=12,
                installment_amount=100_000.0,
                payment_method="Santander",
                interest_free=True,
            )
        ],
    )
    result = evaluate_offer_finances(offer, monthly_rate=0.015)

    assert result["best_option_label"] == "Contado/Transferencia"
    assert result["best_vp"] == pytest.approx(1_080_000.0)
    assert result["best_installment_vp"] > result["cash_vp"]
    assert result["savings_vs_cash_ars"] == 0.0
    assert result["savings_vs_cash_pct"] == 0.0


def test_evaluate_offer_with_modo_cap_and_shipping() -> None:
    modo_promo = CashbackPromo(
        label="MODO Galicia 20% tope $60.000",
        percent=20.0,
        cap_ars=60_000.0,
        payment_method="MODO Galicia",
    )
    offer = _make_offer(
        cash_price=1_100_000.0,
        shipping_cost=18_000.0,
        plans=[
            InstallmentPlan(
                installments=6,
                installment_amount=200_000.0,
                payment_method="MODO Galicia",
                interest_free=True,
                promo=modo_promo,
            ),
            InstallmentPlan(
                installments=12,
                installment_amount=100_000.0,
                payment_method="Visa Santander",
                interest_free=True,
            ),
        ],
    )
    result = evaluate_offer_finances(offer, monthly_rate=0.015)
    breakdown = result["option_breakdown"]

    assert len(breakdown) == 3
    assert breakdown[0].present_value <= breakdown[1].present_value <= breakdown[2].present_value
    # 6 cuotas * 200k al 1.5% + 18k envío - 60k tope MODO
    expected_6 = calculate_installments_vp(6, 200_000.0, 0.015, 18_000.0, modo_promo)
    assert result["best_vp"] == pytest.approx(expected_6)


def test_validation_errors_on_invalid_inputs() -> None:
    with pytest.raises(ValueError):
        calculate_installments_vp(0, 100_000.0, 0.015)
    with pytest.raises(ValueError):
        calculate_installments_vp(6, -10.0, 0.015)
    with pytest.raises(ValueError):
        calculate_installments_vp(6, 100_000.0, -0.01)
    with pytest.raises(ValueError):
        calculate_cash_vp(0.0)
