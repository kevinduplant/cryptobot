"""
Benchmark: EMA 4/9/20 crossover, ported from legacy/strategies/cyberbot.js.
"""

import talib.abstract as ta
from pandas import DataFrame

from freqtrade.strategy import IStrategy
from technical import qtpylib


class CyberbotStrategy(IStrategy):
    INTERFACE_VERSION = 3

    timeframe = "5m"
    can_short = False
    startup_candle_count = 200
    process_only_new_candles = True

    minimal_roi = {"0": 100}
    stoploss = -0.10
    use_exit_signal = True

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema4"] = ta.EMA(dataframe, timeperiod=4)
        dataframe["ema9"] = ta.EMA(dataframe, timeperiod=9)
        dataframe["ema20"] = ta.EMA(dataframe, timeperiod=20)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        df = dataframe
        cross_9 = qtpylib.crossed_above(df["ema4"], df["ema9"])
        cross_20 = qtpylib.crossed_above(df["ema4"], df["ema20"])
        double_cross = (
            (df["ema4"].shift(1) < df["ema9"].shift(1))
            & (df["ema4"].shift(1) < df["ema20"].shift(1))
            & (df["ema4"] >= df["ema9"])
            & (df["ema4"] >= df["ema20"])
        )
        cross_20_rsi_up = cross_20 & (df["rsi"] > df["rsi"].shift(1))
        cross_9_above_20 = cross_9 & (df["rsi"] >= 50) & (df["ema4"] >= df["ema20"]) & (df["ema9"] >= df["ema20"])

        df.loc[
            (double_cross | cross_20_rsi_up | cross_9_above_20) & (df["volume"] > 0),
            "enter_long",
        ] = 1
        return df

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            qtpylib.crossed_below(dataframe["ema4"], dataframe["ema9"]) & (dataframe["volume"] > 0),
            "exit_long",
        ] = 1
        return dataframe
