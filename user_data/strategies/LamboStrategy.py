"""
Lambo: multi-indicator scoring strategy, ported from the legacy JS bot
(legacy/strategies/lambo.js) with its signal bugs fixed.

Each candle gets a `long_score` (bullish evidence) and a `short_score`
(bearish evidence). Spot only: enter long when `long_score` is high, exit when
it collapses or when `short_score` is high. Hard stop and take-profit are
expressed in ATR from the entry price.
"""

from datetime import datetime

import talib.abstract as ta
from pandas import DataFrame, Series

from freqtrade.persistence import Trade
from freqtrade.strategy import (
    DecimalParameter,
    IntParameter,
    IStrategy,
    stoploss_from_absolute,
)
from technical import qtpylib


def add_ichimoku(df: DataFrame, conversion=9, base=26, span=52, displacement=26) -> None:
    # Cloud shifted forward by `displacement`: the value at row t only uses data up to t.
    # The chikou span (close shifted backwards) is deliberately not computed: it is lookahead.
    def midpoint(period):
        return (df["high"].rolling(period).max() + df["low"].rolling(period).min()) / 2

    df["tenkan"] = midpoint(conversion)
    df["kijun"] = midpoint(base)
    df["span_a"] = ((df["tenkan"] + df["kijun"]) / 2).shift(displacement)
    df["span_b"] = midpoint(span).shift(displacement)


def long_signals(df: DataFrame) -> dict[str, tuple[float, Series]]:
    cloud_top = df[["span_a", "span_b"]].max(axis=1)
    return {
        # Trend states
        "macd_bullish": (1, df["macd"] > df["macdsignal"]),
        "macd_hist_rising": (0.5, (df["macdhist"] > 0) & (df["macdhist"] > df["macdhist"].shift(1))),
        "ema7_above_ema14": (1, df["ema7"] > df["ema14"]),
        "roc_positive": (1, df["roc"] > 0),
        "above_kijun": (1, df["close"] > df["kijun"]),
        "above_cloud": (1, df["close"] > cloud_top),
        "cloud_bullish": (1, df["span_a"] > df["span_b"]),
        "psar_below_price": (1, df["sar"] < df["close"]),
        "ao_positive": (1, df["ao"] > 0),
        "stoch_k_above_d": (1, df["stoch_k"] > df["stoch_d"]),
        "adx_trend_up": (1, (df["adx"] > 25) & (df["plus_di"] > df["minus_di"])),
        "heikinashi_green": (1, df["ha_close"] > df["ha_open"]),
        # Triggers
        "rsi_cross_30": (1, qtpylib.crossed_above(df["rsi"], 30)),
        "rsi_cross_50": (1, qtpylib.crossed_above(df["rsi"], 50)),
        "stoch_oversold": (1, df["stoch_k"] < 20),
        "bb_lower_reclaim": (1, qtpylib.crossed_above(df["close"], df["bb_lower"])),
        # Candlestick patterns (TA-Lib: +100 bullish, -100 bearish)
        "cdl_engulfing": (1, df["cdl_engulfing"] > 0),
        "cdl_harami": (1, df["cdl_harami"] > 0),
        "cdl_marubozu": (1, df["cdl_marubozu"] > 0),
        "cdl_spinningtop": (1, df["cdl_spinningtop"] > 0),
        "cdl_hammer": (1, df["cdl_hammer"] != 0),
        "cdl_invertedhammer": (1, df["cdl_invertedhammer"] != 0),
        "cdl_dragonflydoji": (1, df["cdl_dragonflydoji"] != 0),
        "cdl_piercing": (1, df["cdl_piercing"] != 0),
        "cdl_morningdojistar": (0.5, df["cdl_morningdojistar"] != 0),
        "cdl_morningstar": (1, df["cdl_morningstar"] != 0),
        "cdl_3whitesoldiers": (1, df["cdl_3whitesoldiers"] != 0),
    }


def short_signals(df: DataFrame) -> dict[str, tuple[float, Series]]:
    cloud_bottom = df[["span_a", "span_b"]].min(axis=1)
    return {
        # Trend states
        "macd_bearish": (1, df["macd"] < df["macdsignal"]),
        "ema7_below_ema14": (1, df["ema7"] < df["ema14"]),
        "roc_negative": (1, df["roc"] < 0),
        "below_kijun": (1, df["close"] < df["kijun"]),
        "below_cloud": (1, df["close"] < cloud_bottom),
        "cloud_bearish": (1, df["span_a"] < df["span_b"]),
        "psar_above_price": (1, df["sar"] > df["close"]),
        "ao_negative": (1, df["ao"] < 0),
        "stoch_k_below_d": (1, df["stoch_k"] < df["stoch_d"]),
        "adx_trend_down": (1, (df["adx"] > 25) & (df["minus_di"] > df["plus_di"])),
        "heikinashi_red": (1, df["ha_close"] < df["ha_open"]),
        # Triggers
        "rsi_overbought": (1, df["rsi"] >= 75),
        "stoch_overbought": (1, df["stoch_k"] > 80),
        "bb_upper_reject": (1, qtpylib.crossed_below(df["close"], df["bb_upper"])),
        "bb_lower_break": (1, qtpylib.crossed_below(df["close"], df["bb_lower"])),
        # Candlestick patterns
        "cdl_engulfing": (1, df["cdl_engulfing"] < 0),
        "cdl_harami": (1, df["cdl_harami"] < 0),
        "cdl_marubozu": (1, df["cdl_marubozu"] < 0),
        "cdl_spinningtop": (1, df["cdl_spinningtop"] < 0),
        "cdl_abandonedbaby": (1, df["cdl_abandonedbaby"] < 0),
        "cdl_hangingman": (1, df["cdl_hangingman"] != 0),
        "cdl_shootingstar": (1, df["cdl_shootingstar"] != 0),
        "cdl_gravestonedoji": (1, df["cdl_gravestonedoji"] != 0),
        "cdl_darkcloudcover": (1, df["cdl_darkcloudcover"] != 0),
        "cdl_eveningdojistar": (0.5, df["cdl_eveningdojistar"] != 0),
        "cdl_eveningstar": (1, df["cdl_eveningstar"] != 0),
        "cdl_3blackcrows": (1, df["cdl_3blackcrows"] != 0),
    }


def score(signals: dict[str, tuple[float, Series]]) -> Series:
    return sum(weight * condition.fillna(False).astype(float) for weight, condition in signals.values())


class LamboStrategy(IStrategy):
    INTERFACE_VERSION = 3

    timeframe = "5m"
    can_short = False
    # EMA/ADX/Heikin-Ashi are recursive: keep a long warmup so values are stable.
    startup_candle_count = 400
    process_only_new_candles = True

    # Exits are driven by signals + ATR stop/target; ROI is disabled.
    minimal_roi = {"0": 100}
    # Hard floor in case ATR is unavailable; the ATR stop is normally much tighter.
    stoploss = -0.10
    use_custom_stoploss = True
    use_exit_signal = True
    exit_profit_only = False

    buy_threshold = IntParameter(6, 20, default=13, space="buy", optimize=True)
    exit_threshold = IntParameter(0, 10, default=5, space="sell", optimize=True)
    sell_threshold = IntParameter(6, 20, default=13, space="sell", optimize=True)
    atr_stop_mult = DecimalParameter(1.0, 8.0, default=5.0, decimals=1, space="sell", optimize=True)
    atr_take_profit_mult = DecimalParameter(1.0, 10.0, default=2.0, decimals=1, space="sell", optimize=True)

    @property
    def protections(self):
        return [
            {"method": "CooldownPeriod", "stop_duration_candles": 3},
            {
                "method": "StoplossGuard",
                "lookback_period_candles": 288,
                "trade_limit": 3,
                "stop_duration_candles": 72,
                "only_per_pair": False,
            },
            {
                "method": "MaxDrawdown",
                "lookback_period_candles": 576,
                "trade_limit": 5,
                "stop_duration_candles": 144,
                "max_allowed_drawdown": 0.15,
            },
        ]

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        df = dataframe

        df["rsi"] = ta.RSI(df, timeperiod=14)

        macd = ta.MACD(df, fastperiod=5, slowperiod=8, signalperiod=3)
        df["macd"] = macd["macd"]
        df["macdsignal"] = macd["macdsignal"]
        df["macdhist"] = macd["macdhist"]

        df["adx"] = ta.ADX(df, timeperiod=14)
        df["plus_di"] = ta.PLUS_DI(df, timeperiod=14)
        df["minus_di"] = ta.MINUS_DI(df, timeperiod=14)
        df["atr"] = ta.ATR(df, timeperiod=14)
        df["sar"] = ta.SAR(df, acceleration=0.02, maximum=0.2)
        df["roc"] = ta.ROC(df, timeperiod=14)

        stoch = ta.STOCH(df, fastk_period=14, slowk_period=3, slowd_period=3)
        df["stoch_k"] = stoch["slowk"]
        df["stoch_d"] = stoch["slowd"]

        bb = qtpylib.bollinger_bands(df["close"], window=14, stds=2)
        df["bb_lower"] = bb["lower"]
        df["bb_upper"] = bb["upper"]

        df["ema7"] = ta.EMA(df, timeperiod=7)
        df["ema14"] = ta.EMA(df, timeperiod=14)
        df["ao"] = qtpylib.awesome_oscillator(df, fast=5, slow=34)

        add_ichimoku(df)

        ha = qtpylib.heikinashi(df)
        df["ha_open"] = ha["open"]
        df["ha_close"] = ha["close"]

        for name in (
            "engulfing", "harami", "marubozu", "spinningtop", "hammer",
            "invertedhammer", "dragonflydoji", "piercing", "morningdojistar",
            "morningstar", "abandonedbaby", "hangingman", "shootingstar",
            "gravestonedoji", "darkcloudcover", "eveningdojistar", "eveningstar",
        ):
            df[f"cdl_{name}"] = getattr(ta, f"CDL{name.upper()}")(df)
        df["cdl_3whitesoldiers"] = ta.CDL3WHITESOLDIERS(df)
        df["cdl_3blackcrows"] = ta.CDL3BLACKCROWS(df)

        df["long_score"] = score(long_signals(df))
        df["short_score"] = score(short_signals(df))
        return df

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (dataframe["long_score"] >= self.buy_threshold.value)
            & (dataframe["rsi"] < 70)
            & (dataframe["volume"] > 0),
            ["enter_long", "enter_tag"],
        ] = (1, "lambo_score")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (
                (dataframe["long_score"] <= self.exit_threshold.value)
                | (dataframe["short_score"] >= self.sell_threshold.value)
            )
            & (dataframe["volume"] > 0),
            ["exit_long", "exit_tag"],
        ] = (1, "lambo_score")
        return dataframe

    def _entry_atr(self, pair: str, trade: Trade) -> float | None:
        atr = trade.get_custom_data("entry_atr")
        if atr is None:
            dataframe, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
            signal_candles = dataframe.loc[dataframe["date"] < trade.open_date_utc, "atr"].dropna()
            if signal_candles.empty:
                return None
            atr = float(signal_candles.iat[-1])
            trade.set_custom_data("entry_atr", atr)
        return atr

    def custom_stoploss(
        self, pair: str, trade: Trade, current_time: datetime, current_rate: float,
        current_profit: float, after_fill: bool, **kwargs,
    ) -> float | None:
        atr = self._entry_atr(pair, trade)
        if atr is None:
            return None
        stop_price = trade.open_rate - self.atr_stop_mult.value * atr
        return stoploss_from_absolute(stop_price, current_rate, is_short=trade.is_short, leverage=trade.leverage)

    def custom_exit(
        self, pair: str, trade: Trade, current_time: datetime, current_rate: float,
        current_profit: float, **kwargs,
    ) -> str | None:
        atr = self._entry_atr(pair, trade)
        if atr is not None and current_rate >= trade.open_rate + self.atr_take_profit_mult.value * atr:
            return "atr_take_profit"
        return None
