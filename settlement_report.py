"""
Automated settlement reports for each settled trade.

When a trade settles, generates a report showing:
- MFE/MAE with timing
- Time underwater
- Forecast revisions
- Whether various exit rules would have helped

These reports accumulate into empirical trading insights.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from collections import defaultdict
import statistics

import config


def generate_settlement_report(ticker: str) -> dict:
    """
    Generate a comprehensive report for a settled trade.
    Returns dict with all metrics and backtest results.
    """
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row

    # Get settlement info
    settlement = conn.execute(
        "SELECT * FROM settlements WHERE ticker = ? ORDER BY ts DESC LIMIT 1",
        (ticker,),
    ).fetchone()

    if not settlement:
        conn.close()
        return {"ticker": ticker, "error": "not_settled"}

    # Get all snapshots for this trade
    snapshots = conn.execute(
        "SELECT * FROM position_snapshots WHERE ticker = ? ORDER BY ts",
        (ticker,),
    ).fetchall()

    conn.close()

    if not snapshots:
        return {
            "ticker": ticker,
            "error": "no_snapshots",
            "settlement_result": dict(settlement),
        }

    snapshots_list = [dict(s) for s in snapshots]

    # Extract basic info
    entry_snap = snapshots_list[0]
    final_snap = snapshots_list[-1]

    entry_price = entry_snap.get("entry_price_cents", 0)
    entry_ts = entry_snap.get("entry_ts", "")
    side = entry_snap.get("side", "")
    final_pnl = settlement.get("pnl_cents", 0)
    is_winner = settlement.get("result", "") == "win"

    # Calculate MFE and MAE
    pnls = [s.get("unrealized_pnl_cents", 0) for s in snapshots_list]
    mfe = max(pnls) if pnls else 0
    mae = min(pnls) if pnls else 0

    # Find when MFE and MAE occurred
    mfe_idx = pnls.index(mfe) if mfe in pnls else 0
    mae_idx = pnls.index(mae) if mae in pnls else 0
    mfe_time = snapshots_list[mfe_idx].get("ts", "")
    mae_time = snapshots_list[mae_idx].get("ts", "")

    # Calculate time metrics
    entry_dt = datetime.fromisoformat(entry_ts.replace('Z', '+00:00'))
    now = datetime.fromisoformat(final_snap.get("ts", "").replace('Z', '+00:00'))
    total_seconds = (now - entry_dt).total_seconds()

    # Time underwater (when PnL was negative)
    underwater_periods = []
    underwater_start = None
    for snap in snapshots_list:
        pnl = snap.get("unrealized_pnl_cents", 0)
        if pnl < 0 and not underwater_start:
            underwater_start = snap.get("ts", "")
        elif pnl >= 0 and underwater_start:
            underwater_end = snap.get("ts", "")
            underwater_duration = (
                datetime.fromisoformat(underwater_end.replace('Z', '+00:00')) -
                datetime.fromisoformat(underwater_start.replace('Z', '+00:00'))
            ).total_seconds()
            underwater_periods.append(underwater_duration)
            underwater_start = None

    total_underwater_seconds = sum(underwater_periods)

    # Forecast revisions
    forecast_temps = [s.get("forecast_temp", None) for s in snapshots_list if s.get("forecast_temp")]
    forecast_revisions = 0
    if len(forecast_temps) > 1:
        for i in range(1, len(forecast_temps)):
            if forecast_temps[i] and forecast_temps[i-1]:
                if abs(forecast_temps[i] - forecast_temps[i-1]) > 0.1:  # 0.1°F change
                    forecast_revisions += 1

    # Model probability changes
    model_probs = [s.get("current_model_prob", s.get("entry_model_prob")) for s in snapshots_list]
    model_changes = 0
    if len(model_probs) > 1:
        for i in range(1, len(model_probs)):
            if abs(model_probs[i] - model_probs[i-1]) > 0.05:  # 5% change
                model_changes += 1

    # Test various exit rules
    exit_rules = backtest_exit_rules(snapshots_list)

    report = {
        "ticker": ticker,
        "side": side,
        "entry_price_cents": entry_price,
        "settlement_result": "WIN" if is_winner else "LOSS",
        "final_pnl_cents": final_pnl,
        "mfe_cents": mfe,
        "mae_cents": mae,
        "mfe_time": mfe_time,
        "mae_time": mae_time,
        "total_duration_seconds": int(total_seconds),
        "total_underwater_seconds": int(total_underwater_seconds),
        "forecast_revisions": forecast_revisions,
        "model_probability_changes": model_changes,
        "snapshots_count": len(snapshots_list),
        "exit_rules": exit_rules,
    }

    return report


def backtest_exit_rules(snapshots: list[dict]) -> dict:
    """Test different exit rules on this trade's price path."""
    pnls = [s.get("unrealized_pnl_cents", 0) for s in snapshots]
    results = {}

    # Rule: 20% loss
    for i, pnl in enumerate(pnls):
        entry_pnl = pnls[0]
        loss_percent = abs(pnl) / abs(entry_pnl) if entry_pnl != 0 else 0
        if pnl < 0 and loss_percent >= 0.20:
            results["20% loss stop"] = {
                "would_help": pnl < pnls[-1],
                "exit_pnl_cents": pnl,
                "final_pnl_cents": pnls[-1],
                "saved_cents": pnls[-1] - pnl if pnl < 0 else 0,
            }
            break
    else:
        results["20% loss stop"] = {"would_help": False, "reason": "never hit"}

    # Rule: 30% loss
    for i, pnl in enumerate(pnls):
        entry_pnl = pnls[0]
        loss_percent = abs(pnl) / abs(entry_pnl) if entry_pnl != 0 else 0
        if pnl < 0 and loss_percent >= 0.30:
            results["30% loss stop"] = {
                "would_help": pnl < pnls[-1],
                "exit_pnl_cents": pnl,
                "final_pnl_cents": pnls[-1],
                "saved_cents": pnls[-1] - pnl if pnl < 0 else 0,
            }
            break
    else:
        results["30% loss stop"] = {"would_help": False, "reason": "never hit"}

    # Rule: 2 hour time stop
    two_hours_seconds = 2 * 3600
    for snap in snapshots:
        if snap.get("seconds_since_entry", 0) >= two_hours_seconds:
            pnl_at_2h = snap.get("unrealized_pnl_cents", 0)
            results["2-hour stop"] = {
                "would_help": pnl_at_2h > pnls[-1],
                "exit_pnl_cents": pnl_at_2h,
                "final_pnl_cents": pnls[-1],
                "saved_cents": pnls[-1] - pnl_at_2h if pnl_at_2h > pnls[-1] else 0,
            }
            break
    else:
        results["2-hour stop"] = {"would_help": False, "reason": "never reached 2h"}

    # Rule: trailing stop (50¢ trail)
    trailing_high = pnls[0]
    for i, pnl in enumerate(pnls):
        if pnl > trailing_high:
            trailing_high = pnl
        elif (trailing_high - pnl) >= 50:  # Gave back 50¢
            results["50c trailing stop"] = {
                "would_help": pnl > pnls[-1],
                "exit_pnl_cents": pnl,
                "final_pnl_cents": pnls[-1],
                "saved_cents": pnls[-1] - pnl if pnl > pnls[-1] else 0,
            }
            break
    else:
        results["50c trailing stop"] = {"would_help": False, "reason": "never gave back 50c"}

    # Rule: model confidence drop (>10% drop in model prob)
    entry_model_prob = snapshots[0].get("entry_model_prob", 0.5)
    for snap in snapshots[1:]:
        current_prob = snap.get("current_model_prob", entry_model_prob)
        prob_drop = entry_model_prob - current_prob
        if prob_drop > 0.10:
            pnl = snap.get("unrealized_pnl_cents", 0)
            results["model confidence drop"] = {
                "would_help": pnl > pnls[-1],
                "prob_drop": prob_drop,
                "exit_pnl_cents": pnl,
                "final_pnl_cents": pnls[-1],
                "saved_cents": pnls[-1] - pnl if pnl > pnls[-1] else 0,
            }
            break
    else:
        results["model confidence drop"] = {"would_help": False, "reason": "no large drop"}

    return results


def format_report(report: dict) -> str:
    """Format a settlement report for display."""
    if "error" in report:
        return f"{report['ticker']}: {report['error']}"

    outcome = report.get("settlement_result", "?")
    ticker = report.get("ticker", "?")
    entry_price = report.get("entry_price_cents", 0)
    final_pnl = report.get("final_pnl_cents", 0)
    mfe = report.get("mfe_cents", 0)
    mae = report.get("mae_cents", 0)
    duration = report.get("total_duration_seconds", 0)
    underwater = report.get("total_underwater_seconds", 0)
    forecasts = report.get("forecast_revisions", 0)

    lines = [
        f"\n{ticker.upper()} [{outcome}]",
        f"{'='*60}",
        f"Entry: {entry_price}¢",
        f"Final P&L: ${final_pnl/100:+.2f}",
        f"MFE: ${mfe/100:+.2f} (best unrealized)",
        f"MAE: ${mae/100:+.2f} (worst unrealized)",
        f"Duration: {duration//3600}h {(duration%3600)//60}m",
        f"Underwater: {underwater//3600}h {(underwater%3600)//60}m",
        f"Forecast revisions: {forecasts}",
    ]

    exit_rules = report.get("exit_rules", {})
    if exit_rules:
        lines.append("\nExit rule backtest:")
        for rule, result in exit_rules.items():
            if "would_help" in result:
                status = "WOULD HELP" if result["would_help"] else "no help"
                if "saved_cents" in result and result["saved_cents"] > 0:
                    saved = result["saved_cents"]
                    lines.append(f"  {rule}: {status} (save ${saved/100:.2f})")
                else:
                    lines.append(f"  {rule}: {status}")

    return "\n".join(lines)


def main():
    """Generate and display reports for recently settled trades."""
    conn = sqlite3.connect(config.DB_PATH)
    cursor = conn.execute(
        "SELECT DISTINCT ticker FROM settlements ORDER BY ts DESC LIMIT 10"
    )
    tickers = [row[0] for row in cursor.fetchall()]
    conn.close()

    if not tickers:
        print("No settled trades found.")
        return

    print(f"\nGenerated settlement reports for {len(tickers)} recent trades\n")

    for ticker in tickers:
        report = generate_settlement_report(ticker)
        formatted = format_report(report)
        print(formatted)


if __name__ == "__main__":
    main()
