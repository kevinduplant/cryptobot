"""
IchimokuStrategy + DCA (dollar-cost averaging) on drawdown.

Same entry/exit/cap as IchimokuStrategy. When an open trade drops by `dca_drop` from its
average entry, buy one more fixed stake, up to `max_dca_orders` extra buys per trade.
Only added while the price is still above the Kijun-sen: if the trend is broken, no more buys.
"""

from datetime import datetime

from pandas import DataFrame

from freqtrade.persistence import Trade
from IchimokuStrategy import IchimokuStrategy


class IchimokuDcaStrategy(IchimokuStrategy):
    position_adjustment_enable = True
    max_entry_position_adjustment = 2

    dca_drop = -0.05
    dca_stake_ratio = 1.0

    def adjust_trade_position(
        self, trade: Trade, current_time: datetime, current_rate: float, current_profit: float,
        min_stake: float | None, max_stake: float, current_entry_rate: float,
        current_exit_rate: float, current_entry_profit: float, current_exit_profit: float, **kwargs,
    ) -> float | None:
        if trade.nr_of_successful_entries - 1 >= self.max_entry_position_adjustment:
            return None
        if current_profit > self.dca_drop:
            return None

        dataframe, _ = self.dp.get_analyzed_dataframe(trade.pair, self.timeframe)
        last = dataframe.iloc[-1]
        if last["close"] <= last["kijun"]:
            return None

        stake = self.config.get("stake_amount", 0)
        if not isinstance(stake, (int, float)) or stake <= 0:
            return None
        amount = stake * self.dca_stake_ratio
        if max_stake is not None:
            amount = min(amount, max_stake)
        if min_stake is not None and amount < min_stake:
            return None
        return amount
