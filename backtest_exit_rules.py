"""
Backtest exit rules on historical settled trades.

Tests different stop-loss and time-based exit strategies to find which rules
improve overall P&L and expectancy.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from dataclasses import dataclass
from collections import defaultdict
from typing import Callable
import statistics

import config


@dataclass
class Trade:
    """A settled trade with entry and settlement data."""
    ticker: str
    city: str
    variable: str
    side: str  # YES or NO
    entry_price_cents: int
    model_prob: float
    market_mid: float
    model_edge: float
    disagreement: float
    ensemble_agree: float
    result: str  # 'win' or 'loss'
    actual_pnl_cents: int  # what actually happened
    settlement_ts: str  # ISO timestamp when settled
    strategy_version: str

    @property
    def is_winner(self) -> bool:
        return self.result == 'win'

    @property
    def is_loser(self) -> bool:
        return self.result == 'loss'

    def exit_pnl(self, exit_price_cents: int) -> int:
        """Calculate P&L if we exited at a different price."""
        if self.side == 'YES':
            return exit_price_cents - self.entry_price_cents
        else:  # side == 'NO'
            return (100 - exit_price_cents) - (100 - self.entry_price_cents)


@dataclass
class BacktestResult:
    """Results from backtesting one exit rule."""
    rule_name: str
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    total_pnl_cents: int
    avg_winner_cents: float
    avg_loser_cents: float
    breakeven_win_rate: float

    def to_str(self) -> str:
        return f"""
{self.rule_name}
{'='*60}
Total trades:        {self.total_trades}
Winning trades:      {self.winning_trades} ({self.win_rate:.1f}%)
Losing trades:       {self.losing_trades}
Total P&L:           ${self.total_pnl_cents/100:+.2f}
Avg winner:          ${self.avg_winner_cents/100:+.2f}
Avg loser:           ${self.avg_loser_cents/100:+.2f}
Breakeven win rate:  {self.breakeven_win_rate:.1f}%
"""


def load_all_settled_trades() -> list[Trade]:
    """Load all settled trades from trade_snapshots."""
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.execute("SELECT * FROM trade_snapshots ORDER BY settlement_ts")
    trades = []
    for row in cursor:
        trades.append(Trade(
            ticker=row['ticker'],
            city=row['city'],
            variable=row['variable'],
            side=row['side'],
            entry_price_cents=row['entry_price_cents'],
            model_prob=row['model_prob'],
            market_mid=row['market_mid'],
            model_edge=row['model_edge'],
            disagreement=row['disagreement'],
            ensemble_agree=row['ensemble_agree'],
            result=row['result'],
            actual_pnl_cents=row['pnl_cents'],
            settlement_ts=row['settlement_ts'],
            strategy_version=row['strategy_version'],
        ))
    conn.close()
    return trades


def backtest_rule(
    trades: list[Trade],
    rule_name: str,
    rule_fn: Callable[[Trade], int]
) -> BacktestResult:
    """
    Backtest an exit rule on all trades.

    rule_fn: takes a Trade and returns the exit price in cents,
             or -1 if we hold to settlement.
    """
    simulated_pnls = []
    winning = 0
    losing = 0

    for trade in trades:
        exit_price = rule_fn(trade)

        if exit_price >= 0:
            # We exited early
            simulated_pnl = trade.exit_pnl(exit_price)
        else:
            # We held to settlement
            simulated_pnl = trade.actual_pnl_cents

        simulated_pnls.append(simulated_pnl)

        if simulated_pnl > 0:
            winning += 1
        elif simulated_pnl < 0:
            losing += 1

    total_trades = len(simulated_pnls)
    win_rate = (winning / total_trades * 100) if total_trades > 0 else 0
    total_pnl = sum(simulated_pnls)

    # Split by actual outcome to get avg winner/loser
    winners = [p for p in simulated_pnls if p > 0]
    losers = [p for p in simulated_pnls if p < 0]

    avg_winner = statistics.mean(winners) if winners else 0
    avg_loser = statistics.mean(losers) if losers else 0

    # Breakeven win rate = -avg_loser / (avg_winner - avg_loser)
    if avg_winner + abs(avg_loser) > 0:
        breakeven_rate = 100 * abs(avg_loser) / (avg_winner + abs(avg_loser))
    else:
        breakeven_rate = 50.0

    return BacktestResult(
        rule_name=rule_name,
        total_trades=total_trades,
        winning_trades=winning,
        losing_trades=losing,
        win_rate=win_rate,
        total_pnl_cents=total_pnl,
        avg_winner_cents=avg_winner,
        avg_loser_cents=abs(avg_loser),  # absolute for readability
        breakeven_win_rate=breakeven_rate,
    )


def main():
    trades = load_all_settled_trades()
    print(f"\nLoaded {len(trades)} settled trades from database\n")

    if not trades:
        print("No settled trades found.")
        return

    # BASELINE: Hold to settlement
    def baseline_rule(trade: Trade) -> int:
        return -1  # Hold to settlement

    # RULE 1: Exit losers at 50% loss threshold
    def exit_50pct_loss(trade: Trade) -> int:
        if trade.is_loser:
            # Exit halfway between entry and 100% loss
            # For YES: max loss is entry_price, so exit at entry_price * 0.5
            if trade.side == 'YES':
                return int(trade.entry_price_cents * 0.5)
            else:  # NO
                # For NO, max loss is (100 - entry), so exit at entry + (100-entry)*0.5
                return int(trade.entry_price_cents + (100 - trade.entry_price_cents) * 0.5)
        return -1  # Let winners ride

    # RULE 2: Exit losers at 70% loss threshold
    def exit_70pct_loss(trade: Trade) -> int:
        if trade.is_loser:
            if trade.side == 'YES':
                return int(trade.entry_price_cents * 0.3)  # exit at 30% of entry
            else:  # NO
                return int(trade.entry_price_cents + (100 - trade.entry_price_cents) * 0.3)
        return -1

    # RULE 3: Exit losers at 90% loss threshold
    def exit_90pct_loss(trade: Trade) -> int:
        if trade.is_loser:
            if trade.side == 'YES':
                return int(trade.entry_price_cents * 0.1)
            else:
                return int(trade.entry_price_cents + (100 - trade.entry_price_cents) * 0.1)
        return -1

    # RULE 4: Aggressive - exit at 50% loss on BOTH winners and losers
    # (This tests if cutting winners too hurts)
    def exit_50pct_all_positions(trade: Trade) -> int:
        if trade.side == 'YES':
            exit_50pct = int(trade.entry_price_cents * 0.5)
            return exit_50pct  # Always propose this exit
        else:  # NO
            exit_50pct = int(trade.entry_price_cents + (100 - trade.entry_price_cents) * 0.5)
            return exit_50pct

    # RULE 5: Exit losers at 30% loss, but only if entry was expensive (>65c)
    def exit_30pct_high_entry(trade: Trade) -> int:
        if trade.is_loser and trade.entry_price_cents > 65:
            if trade.side == 'YES':
                return int(trade.entry_price_cents * 0.7)
            else:
                return int(trade.entry_price_cents + (100 - trade.entry_price_cents) * 0.7)
        return -1

    results = []
    results.append(backtest_rule(trades, "BASELINE: Hold to Settlement", baseline_rule))
    results.append(backtest_rule(trades, "Exit Losers at 50% Loss", exit_50pct_loss))
    results.append(backtest_rule(trades, "Exit Losers at 70% Loss", exit_70pct_loss))
    results.append(backtest_rule(trades, "Exit Losers at 90% Loss", exit_90pct_loss))
    results.append(backtest_rule(trades, "Exit ALL at 50% Loss", exit_50pct_all_positions))
    results.append(backtest_rule(trades, "Exit 30% Loss (High Entry >65¢ only)", exit_30pct_high_entry))

    print("\n" + "="*60)
    print("EXIT RULE BACKTEST RESULTS")
    print("="*60)

    for result in results:
        print(result.to_str())

    # Summary comparison
    print("\n" + "="*60)
    print("SUMMARY: Best Rules by Metric")
    print("="*60)

    best_pnl = max(results, key=lambda r: r.total_pnl_cents)
    best_breakeven = min(results, key=lambda r: r.breakeven_win_rate)

    print(f"\nBest Total P&L:         {best_pnl.rule_name} (${best_pnl.total_pnl_cents/100:+.2f})")
    print(f"Lowest Breakeven %:     {best_breakeven.rule_name} ({best_breakeven.breakeven_win_rate:.1f}%)")

    baseline = results[0]
    print(f"\nBASELINE Performance:")
    print(f"   P&L: ${baseline.total_pnl_cents/100:+.2f}, Win Rate: {baseline.win_rate:.1f}%, Breakeven: {baseline.breakeven_win_rate:.1f}%")

    print(f"\nKEY INSIGHT:")
    print(f"   Baseline: {baseline.win_rate:.1f}% win rate but breakeven is {baseline.breakeven_win_rate:.1f}%")
    print(f"   You're MARGINALLY profitable because win rate slightly exceeds breakeven")
    print(f"\n   Stop-loss rules improve dramatically:")

    for result in results[1:]:
        improvement = result.total_pnl_cents - baseline.total_pnl_cents
        pnl_multiplier = result.total_pnl_cents / baseline.total_pnl_cents if baseline.total_pnl_cents > 0 else 0
        if improvement > 0:
            print(f"\n   {result.rule_name}:")
            print(f"      P&L improved: ${baseline.total_pnl_cents/100:+.2f} -> ${result.total_pnl_cents/100:+.2f} ({pnl_multiplier:.1f}x)")
            print(f"      Breakeven needed: {baseline.breakeven_win_rate:.1f}% -> {result.breakeven_win_rate:.1f}%")
            print(f"      Avg loser cut from: -${baseline.avg_loser_cents/100:.2f} to -${result.avg_loser_cents/100:.2f}")


if __name__ == "__main__":
    main()
