"""
Ichimoku + daily trend strategy, BTC only, spot, long, 4h. Default strategy of the bot.

Entry, on the candle where the Ichimoku state first becomes strong (strength >= 4 out of 5
and close above the cloud, see common_indicators.ichimoku_strength), only if the last closed
daily candle is above its EMA21 (daily trend regime). Always 100 USDT (capped by the wallet).
Exit: 4h close below EMA20. Hard stop -8 %. At most one new entry per 6 hours.

Why (research 2026-12, scripts in README "IchimokuTrendStrategy"): ~100k parameter/indicator
combinations simulated on BTC 2018-2026. The daily trend filter is what keeps the bot flat in
bear markets (2018, 2022, 2025-2026), the EMA20 exit cuts losers faster than the cloud exit.
Every neighbour setting (daily EMA 14-40, exit EMA 15-50) is also positive on 2025 and 2026.
"""

from datetime import datetime, timedelta

import talib.abstract as ta
from pandas import DataFrame, Series

from common_indicators import ichimoku_strength
from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy, merge_informative_pair
from IchimokuStrategy import add_ichimoku

STAKE = 100.0
DAILY_EMA = 21
EXIT_EMA = 20
MIN_STRENGTH = 4


def entry_signal(df: DataFrame) -> Series:
    strong = (df["strength"] >= MIN_STRENGTH) & (df["close"] > df["cloud_top"])
    fresh = strong & ~strong.shift(1, fill_value=False)
    return fresh & df["daily_trend_up"].fillna(False).astype(bool)


def exit_signal(df: DataFrame) -> Series:
    return df["close"] < df["ema_exit"]


class IchimokuTrendStrategy(IStrategy):
    INTERFACE_VERSION = 3

    timeframe = "4h"
    can_short = False
    # Ichimoku needs 52 + 26 candles; also used as daily startup for the daily EMA21
    startup_candle_count = 300
    process_only_new_candles = True

    minimal_roi = {"0": 100}
    stoploss = -0.08
    use_exit_signal = True

    # Max one new entry per this many hours (rolling window, not calendar)
    entry_window_hours = 6

    def informative_pairs(self):
        return [(pair, "1d") for pair in self.dp.current_whitelist()]

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        df = add_ichimoku(dataframe)
        df["strength"] = ichimoku_strength(df)
        df["ema_exit"] = ta.EMA(df, timeperiod=EXIT_EMA)
        daily = self.dp.get_pair_dataframe(pair=metadata["pair"], timeframe="1d")[["date", "close"]].copy()
        daily["ema"] = ta.EMA(daily["close"], timeperiod=DAILY_EMA)
        # merge_informative_pair only exposes a daily candle once it is closed (no lookahead)
        df = merge_informative_pair(df, daily, self.timeframe, "1d", ffill=True)
        df["daily_trend_up"] = df["close_1d"] > df["ema_1d"]
        return df

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        entry = entry_signal(dataframe) & (dataframe["volume"] > 0)
        dataframe.loc[entry, ["enter_long", "enter_tag"]] = (1, "ichimoku_daily_trend")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        exit_ = exit_signal(dataframe) & (dataframe["volume"] > 0)
        dataframe.loc[exit_, ["exit_long", "exit_tag"]] = (1, f"below_ema{EXIT_EMA}")
        return dataframe

    def custom_stake_amount(
        self, pair: str, current_time: datetime, current_rate: float, proposed_stake: float,
        min_stake: float | None, max_stake: float, leverage: float, entry_tag: str | None,
        side: str, **kwargs,
    ) -> float:
        return min(STAKE, max_stake)

    def confirm_trade_entry(
        self, pair: str, order_type: str, amount: float, rate: float, time_in_force: str,
        current_time: datetime, entry_tag: str | None, side: str, **kwargs,
    ) -> bool:
        if pair.split("/")[0] != "BTC":
            return False
        since = current_time - timedelta(hours=self.entry_window_hours)
        return len(Trade.get_trades_proxy(open_date=since)) == 0
