"""Transparent rule-based consumption forecasting for MediBridge AI.

Uses historical daily usage (moving averages and recent 7-day vs prior 7-day trend)
to estimate upcoming demand and days until stockout without external AI APIs.
"""

import math
from typing import Any


def compute_forecast(
    current_quantity: int,
    min_threshold: int,
    unit: str,
    history_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute a transparent rule-based demand forecast from daily usage history."""
    if not history_rows:
        # Fallback baseline when no historical consumption exists yet
        baseline_daily = max(1.0, round(min_threshold / 10.0, 1))
        forecast_7d = math.ceil(baseline_daily * 7)
        forecast_14d = math.ceil(baseline_daily * 14)
        days_left = round(current_quantity / baseline_daily, 1) if baseline_daily > 0 else 999.0
        reorder_qty = max(0, forecast_14d + min_threshold - current_quantity)
        risk = _classify_risk(days_left, current_quantity, min_threshold)
        return {
            "method": "Rule-based baseline (no 14-day history recorded yet)",
            "history_days": 0,
            "avg_daily_14d": baseline_daily,
            "avg_daily_7d": baseline_daily,
            "trend_pct": 0.0,
            "projected_daily_rate": baseline_daily,
            "forecast_7d_units": forecast_7d,
            "forecast_14d_units": forecast_14d,
            "days_until_stockout": days_left,
            "recommended_reorder_qty": reorder_qty,
            "risk_level": risk,
            "explanation": (
                f"No daily usage logs exist yet for this item. Using a conservative baseline "
                f"of {baseline_daily} {unit}/day (10% of the {min_threshold} {unit} minimum threshold), "
                f"current stock ({current_quantity} {unit}) covers ~{days_left} days."
            ),
            "daily_series": [],
        }

    usages = [int(r["units_used"]) for r in history_rows]
    n = len(usages)
    avg_all = sum(usages) / n

    recent_slice = usages[-7:] if n >= 7 else usages
    avg_recent = sum(recent_slice) / len(recent_slice)

    if n >= 14:
        prior_slice = usages[-14:-7]
        avg_prior = sum(prior_slice) / len(prior_slice)
    elif n > 7:
        prior_slice = usages[:-7]
        avg_prior = sum(prior_slice) / len(prior_slice)
    else:
        avg_prior = avg_recent

    if avg_prior > 0:
        trend_pct = ((avg_recent - avg_prior) / avg_prior) * 100.0
    else:
        trend_pct = 0.0

    # Weighted moving average (60% recent 7d, 40% overall) + dampened trend factor
    base_rate = (0.6 * avg_recent) + (0.4 * avg_all)
    dampened_multiplier = 1.0 + max(-0.25, min(0.35, (trend_pct / 100.0) * 0.5))
    projected_rate = max(0.5, round(base_rate * dampened_multiplier, 2))

    forecast_7d = math.ceil(projected_rate * 7)
    forecast_14d = math.ceil(projected_rate * 14)
    days_left = round(current_quantity / projected_rate, 1) if projected_rate > 0 else 999.0
    reorder_qty = max(0, forecast_14d + min_threshold - current_quantity)
    risk = _classify_risk(days_left, current_quantity, min_threshold)

    trend_word = "increasing" if trend_pct > 5 else ("decreasing" if trend_pct < -5 else "stable")
    explanation = (
        f"Based on {n} days of recorded usage, average consumption is {avg_all:.1f} {unit}/day "
        f"(last 7 days: {avg_recent:.1f}/day, {trend_word} by {trend_pct:+.1f}% vs prior period). "
        f"Weighted projected rate is {projected_rate:.1f} {unit}/day, meaning {current_quantity} {unit} "
        f"will last ~{days_left} days. Estimated 7-day need: {forecast_7d} {unit}; "
        f"14-day need: {forecast_14d} {unit}."
    )
    if reorder_qty > 0:
        explanation += f" Recommended replenishment: {reorder_qty} {unit} to cover 14 days plus safety buffer."

    return {
        "method": "Rule-based weighted moving average + 7-day trend",
        "history_days": n,
        "avg_daily_14d": round(avg_all, 2),
        "avg_daily_7d": round(avg_recent, 2),
        "trend_pct": round(trend_pct, 1),
        "projected_daily_rate": projected_rate,
        "forecast_7d_units": forecast_7d,
        "forecast_14d_units": forecast_14d,
        "days_until_stockout": days_left,
        "recommended_reorder_qty": reorder_qty,
        "risk_level": risk,
        "explanation": explanation,
        "daily_series": [
            {"date": r["usage_date"], "units_used": int(r["units_used"])} for r in history_rows
        ],
    }


def _classify_risk(days_left: float, current_quantity: int, min_threshold: int) -> str:
    if current_quantity == 0 or days_left <= 3:
        return "critical"
    if days_left <= 7 or current_quantity < min_threshold:
        return "high"
    if days_left <= 14:
        return "moderate"
    return "healthy"
