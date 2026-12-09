"""
Benchmark: Bollinger/RSI mean reversion, ported from legacy/strategies/meanReversion.js.
"""

import talib.abstract as ta
from pandas import DataFrame

from freqtrade.strategy import IStrategy
from technical import qtpylib


class MeanReversionStrategy(IStrategy):
    INTERFACE_VERSION = 3

    timeframe = "5m"
    can_short = False
    startup_candle_count = 100
    process_only_new_candles = True

    minimal_roi = {"0": 100}
    stoploss = -0.10
    use_exit_signal = True

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        bb = qtpylib.bollinger_bands(dataframe["close"], window=14, stds=2)
        dataframe["bb_lower"] = bb["lower"]
        dataframe["bb_upper"] = bb["upper"]
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        df = dataframe
        reclaim_lower = qtpylib.crossed_above(df["close"], df["bb_lower"])
        rsi_rising_below_lower = (
            (df["rsi"] > df["rsi"].shift(1)) & (df["rsi"] <= 70) & (df["close"] <= df["bb_lower"])
        )
        df.loc[(reclaim_lower | rsi_rising_below_lower) & (df["volume"] > 0), "enter_long"] = 1
        return df

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (dataframe["rsi"] >= 70) & (dataframe["close"] >= dataframe["bb_upper"]) & (dataframe["volume"] > 0),
            "exit_long",
        ] = 1
        return dataframe
