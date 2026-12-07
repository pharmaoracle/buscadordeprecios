"""Motor financiero de Valor Presente (VP) y comparación de cuotas."""

from __future__ import annotations

from buscador.models import (
    CashbackPromo,
    FinancialEvaluation,
    OfferRecord,
    PaymentOptionEvaluation,
)


def calculate_effective_cashback(
    base_amount: float,
    promo: CashbackPromo | None,
) -> float:
    """Calcula el reintegro efectivo en ARS respetando el tope si existe."""
    if base_amount < 0.0:
        raise ValueError(f"base_amount no puede ser negativo: {base_amount}")
    if promo is None:
        return 0.0
    raw_cashback = base_amount * promo.percent / 100.0
    if promo.cap_ars is not None:
        return min(raw_cashback, promo.cap_ars)
    return raw_cashback


def calculate_cash_vp(
    cash_price: float,
    shipping_cost: float = 0.0,
    promo: CashbackPromo | None = None,
) -> float:
    """Calcula el Valor Presente del pago contado/transferencia en t=0."""
    if cash_price <= 0.0:
        raise ValueError(f"cash_price debe ser positivo: {cash_price}")
    if shipping_cost < 0.0:
        raise ValueError(f"shipping_cost no puede ser negativo: {shipping_cost}")

    cashback = calculate_effective_cashback(cash_price, promo)
    return cash_price + shipping_cost - cashback


def calculate_installments_vp(
    installments: int,
    installment_amount: float,
    monthly_rate: float = 0.015,
    shipping_cost: float = 0.0,
    promo: CashbackPromo | None = None,
) -> float:
    """Calcula el Valor Presente de un plan de cuotas (1ra cuota a 30 días).

    Fórmula:
        VP = sum_{k=1..N} C / (1 + r)^k + envio - reintegro
    """
    if installments < 1:
        raise ValueError(f"installments debe ser >= 1: {installments}")
    if installment_amount <= 0.0:
        raise ValueError(f"installment_amount debe ser > 0: {installment_amount}")
    if monthly_rate < 0.0:
        raise ValueError(f"monthly_rate no puede ser negativo: {monthly_rate}")
    if shipping_cost < 0.0:
        raise ValueError(f"shipping_cost no puede ser negativo: {shipping_cost}")

    nominal_total = installments * installment_amount
    cashback = calculate_effective_cashback(nominal_total, promo)

    if monthly_rate == 0.0:
        discounted_installments = nominal_total
    else:
        discounted_installments = sum(
            installment_amount / ((1.0 + monthly_rate) ** k)
            for k in range(1, installments + 1)
        )

    return discounted_installments + shipping_cost - cashback


def evaluate_offer_finances(
    offer: OfferRecord,
    monthly_rate: float = 0.015,
) -> FinancialEvaluation:
    """Evalúa contado y todos los planes de cuotas de una oferta, ordenados por VP."""
    if monthly_rate < 0.0:
        raise ValueError(f"monthly_rate no puede ser negativo: {monthly_rate}")

    shipping_cost = offer.shipping.cost_ars
    options: list[PaymentOptionEvaluation] = []

    cash_cashback = calculate_effective_cashback(offer.cash_price, offer.cash_promo)
    cash_vp = calculate_cash_vp(
        cash_price=offer.cash_price,
        shipping_cost=shipping_cost,
        promo=offer.cash_promo,
    )
    cash_label = (
        f"Contado/Transferencia ({offer.cash_promo.label})"
        if offer.cash_promo is not None
        else "Contado/Transferencia"
    )
    cash_method = (
        offer.cash_promo.payment_method
        if offer.cash_promo is not None
        else "contado_transferencia"
    )
    options.append(
        PaymentOptionEvaluation(
            label=cash_label,
            payment_method=cash_method,
            installments=1,
            installment_amount=offer.cash_price,
            nominal_total=offer.cash_price,
            cashback_ars=cash_cashback,
            shipping_cost=shipping_cost,
            present_value=cash_vp,
        )
    )

    installment_vps: list[float] = []
    for plan in offer.installment_plans:
        nominal_total = plan.installments * plan.installment_amount
        plan_cashback = calculate_effective_cashback(nominal_total, plan.promo)
        plan_vp = calculate_installments_vp(
            installments=plan.installments,
            installment_amount=plan.installment_amount,
            monthly_rate=monthly_rate,
            shipping_cost=shipping_cost,
            promo=plan.promo,
        )
        installment_vps.append(plan_vp)

        kind = "sin interés" if plan.interest_free else "fijas"
        base_label = f"{plan.installments} cuotas {kind} - {plan.payment_method}"
        plan_label = (
            f"{base_label} ({plan.promo.label})" if plan.promo is not None else base_label
        )
        options.append(
            PaymentOptionEvaluation(
                label=plan_label,
                payment_method=plan.payment_method,
                installments=plan.installments,
                installment_amount=plan.installment_amount,
                nominal_total=nominal_total,
                cashback_ars=plan_cashback,
                shipping_cost=shipping_cost,
                present_value=plan_vp,
            )
        )

    options.sort(key=lambda opt: (opt.present_value, opt.installments, opt.label))
    best = options[0]
    best_installment_vp = min(installment_vps) if installment_vps else None
    savings_vs_cash_ars = max(0.0, cash_vp - best.present_value)
    savings_vs_cash_pct = (
        (savings_vs_cash_ars / cash_vp) * 100.0 if cash_vp > 0.0 else 0.0
    )

    return FinancialEvaluation(
        option_breakdown=options,
        best_option_label=best.label,
        best_vp=best.present_value,
        cash_vp=cash_vp,
        best_installment_vp=best_installment_vp,
        savings_vs_cash_ars=savings_vs_cash_ars,
        savings_vs_cash_pct=savings_vs_cash_pct,
    )
