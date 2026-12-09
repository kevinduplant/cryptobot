"""
Ichimoku-only strategy (long, spot). No other indicator.

Entry needs all five classic confirmations at once, on a fresh transition:
  1. price above the cloud (Kumo)
  2. Tenkan-sen above Kijun-sen
  3. price above Kijun-sen
  4. projected (future) cloud bullish: Senkou A > Senkou B
  5. Chikou confirmation: price above the price `displacement` candles ago
Exit when price closes below the Kijun-sen.

No lookahead: the cloud is the value computed `displacement` candles ago, the
"future cloud" is the current unshifted value, and the Chikou span is checked
against past prices instead of shifting the close backwards.
"""

from datetime import datetime, timedelta

from pandas import DataFrame, Series

from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy

CONVERSION = 9
BASE = 26
SPAN_B = 52
DISPLACEMENT = 26


def add_ichimoku(df: DataFrame) -> DataFrame:
    def midpoint(period: int) -> Series:
        return (df["high"].rolling(period).max() + df["low"].rolling(period).min()) / 2

    df["tenkan"] = midpoint(CONVERSION)
    df["kijun"] = midpoint(BASE)
    # Projected cloud (what the cloud will look like in `displacement` candles)
    df["future_span_a"] = (df["tenkan"] + df["kijun"]) / 2
    df["future_span_b"] = midpoint(SPAN_B)
    # Cloud drawn at the current candle = computed `displacement` candles ago
    df["span_a"] = df["future_span_a"].shift(DISPLACEMENT)
    df["span_b"] = df["future_span_b"].shift(DISPLACEMENT)
    df["cloud_top"] = df[["span_a", "span_b"]].max(axis=1, skipna=False)
    df["cloud_bottom"] = df[["span_a", "span_b"]].min(axis=1, skipna=False)
    return df


def entry_setup(df: DataFrame) -> Series:
    return (
        (df["close"] > df["cloud_top"])
        & (df["tenkan"] > df["kijun"])
        & (df["close"] > df["kijun"])
        & (df["future_span_a"] > df["future_span_b"])
        & (df["close"] > df["close"].shift(DISPLACEMENT))
    )


def entry_signal(df: DataFrame) -> Series:
    setup = entry_setup(df)
    # Only the candle where the full setup first becomes true
    return setup & ~setup.shift(1, fill_value=False)


class IchimokuStrategy(IStrategy):
    INTERFACE_VERSION = 3

    # Ichimoku is designed for slow charts. Backtests: 1d and 4h trend well, 1h/5m drown in fees.
    timeframe = "1d"
    can_short = False
    # 52 + 26 candles for the cloud, plus margin. All indicators are rolling (no recursion).
    startup_candle_count = 120
    process_only_new_candles = True

    minimal_roi = {"0": 100}
    stoploss = -0.08
    use_exit_signal = True

    # Hard cap on new positions per UTC day, across all pairs. When BTC and ETH signal on the
    # same candle, the first pair in the whitelist order wins (BTC/USDT).
    max_entries_per_day = 1

    def confirm_trade_entry(
        self, pair: str, order_type: str, amount: float, rate: float, time_in_force: str,
        current_time: datetime, entry_tag: str | None, side: str, **kwargs,
    ) -> bool:
        day_start = current_time.replace(hour=0, minute=0, second=0, microsecond=0)
        # open_date filter is strict (>): step back 1s so a trade opened at exactly 00:00 counts.
        opened_today = Trade.get_trades_proxy(open_date=day_start - timedelta(seconds=1))
        return len(opened_today) < self.max_entries_per_day

    @property
    def protections(self):
        return [{"method": "CooldownPeriod", "stop_duration_candles": 2}]

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return add_ichimoku(dataframe)

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            entry_signal(dataframe) & (dataframe["volume"] > 0),
            ["enter_long", "enter_tag"],
        ] = (1, "ichimoku_full_setup")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (dataframe["close"] < dataframe["kijun"]) & (dataframe["volume"] > 0),
            ["exit_long", "exit_tag"],
        ] = (1, "close_below_kijun")
        return dataframe
