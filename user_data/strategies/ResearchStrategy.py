"""
Research harness: one strategy, many variants, selected with the config key `research_variant`.
Used only to compare indicator families in backtests; not meant to be run live.
"""

import talib.abstract as ta
from pandas import DataFrame, Series
from technical import qtpylib

from common_indicators import supertrend
from freqtrade.strategy import IStrategy
from IchimokuStrategy import add_ichimoku


class ResearchStrategy(IStrategy):
    INTERFACE_VERSION = 3

    timeframe = "4h"
    can_short = False
    startup_candle_count = 250
    process_only_new_candles = True

    minimal_roi = {"0": 100}
    stoploss = -0.08
    use_exit_signal = True

    @property
    def variant(self) -> str:
        return self.config.get("research_variant", "ichi_kijun")

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        df = add_ichimoku(dataframe)
        df["strength"] = (
            (df["close"] > df["cloud_top"]).astype(int)
            + (df["tenkan"] > df["kijun"]).astype(int)
            + (df["close"] > df["kijun"]).astype(int)
            + (df["future_span_a"] > df["future_span_b"]).astype(int)
            + (df["close"] > df["close"].shift(26)).astype(int)
        )
        df["ema50"] = ta.EMA(df, timeperiod=50)
        df["ema200"] = ta.EMA(df, timeperiod=200)
        df["rsi"] = ta.RSI(df, timeperiod=14)
        df["adx"] = ta.ADX(df, timeperiod=14)
        macd = ta.MACD(df, fastperiod=12, slowperiod=26, signalperiod=9)
        df["macd"] = macd["macd"]
        df["macdsignal"] = macd["macdsignal"]
        df["st_dir"] = supertrend(df)
        df["dc_high"] = df["high"].rolling(20).max().shift(1)
        df["dc_low"] = df["low"].rolling(10).min().shift(1)
        return df

    def _signals(self, df: DataFrame) -> tuple[Series, Series]:
        v = self.variant
        strong = (df["strength"] >= 4) & (df["close"] > df["cloud_top"])
        fresh_strong = strong & ~strong.shift(1, fill_value=False)

        if v == "ichi_kijun":
            return fresh_strong, (df["close"] < df["kijun"]) | (df["close"] < df["cloud_bottom"])
        if v == "ichi_cloud":
            return fresh_strong, df["close"] < df["cloud_bottom"]
        if v == "ichi_tk_adx":
            entry = qtpylib.crossed_above(df["tenkan"], df["kijun"]) & (df["close"] > df["cloud_top"]) & (df["adx"] > 20)
            return entry, qtpylib.crossed_below(df["tenkan"], df["kijun"])
        if v == "ichi_ema200":
            return fresh_strong & (df["close"] > df["ema200"]), df["close"] < df["cloud_bottom"]
        if v == "ema_cross":
            return qtpylib.crossed_above(df["ema50"], df["ema200"]), qtpylib.crossed_below(df["ema50"], df["ema200"])
        if v == "supertrend":
            up = df["st_dir"] == 1
            return up & ~up.shift(1, fill_value=False), (df["st_dir"] == -1)
        if v == "supertrend_ema200":
            up = (df["st_dir"] == 1) & (df["close"] > df["ema200"])
            return up & ~up.shift(1, fill_value=False), (df["st_dir"] == -1)
        if v == "donchian":
            return df["close"] > df["dc_high"], df["close"] < df["dc_low"]
        if v == "macd_ema200":
            entry = qtpylib.crossed_above(df["macd"], df["macdsignal"]) & (df["close"] > df["ema200"])
            return entry, qtpylib.crossed_below(df["macd"], df["macdsignal"])
        if v == "rsi_dip_trend":
            entry = qtpylib.crossed_above(df["rsi"], 30) & (df["close"] > df["ema200"])
            return entry, qtpylib.crossed_above(df["rsi"], 60) | (df["close"] < df["ema200"] * 0.97)
        raise ValueError(f"unknown research_variant {v}")

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        entry, _ = self._signals(dataframe)
        dataframe.loc[entry & (dataframe["volume"] > 0), ["enter_long", "enter_tag"]] = (1, self.variant)
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        _, exit_ = self._signals(dataframe)
        dataframe.loc[exit_ & (dataframe["volume"] > 0), ["exit_long", "exit_tag"]] = (1, "signal_exit")
        return dataframe
