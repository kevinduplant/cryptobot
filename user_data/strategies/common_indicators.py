"""Indicator helpers shared by several strategies (not a strategy itself)."""

import numpy as np
import talib.abstract as ta
from pandas import DataFrame, Series


def supertrend(df: DataFrame, period: int = 10, multiplier: float = 3.0) -> Series:
    """Returns +1 in uptrend, -1 in downtrend. Uses only past and current candles."""
    atr = ta.ATR(df, timeperiod=period).to_numpy()
    hl2 = ((df["high"] + df["low"]) / 2).to_numpy()
    close = df["close"].to_numpy()
    upper = hl2 + multiplier * atr
    lower = hl2 - multiplier * atr
    final_upper = np.full(len(df), np.nan)
    final_lower = np.full(len(df), np.nan)
    direction = np.zeros(len(df))
    for i in range(len(df)):
        if np.isnan(atr[i]):
            continue
        if i == 0 or np.isnan(final_upper[i - 1]):
            final_upper[i], final_lower[i], direction[i] = upper[i], lower[i], 1
            continue
        final_upper[i] = upper[i] if upper[i] < final_upper[i - 1] or close[i - 1] > final_upper[i - 1] else final_upper[i - 1]
        final_lower[i] = lower[i] if lower[i] > final_lower[i - 1] or close[i - 1] < final_lower[i - 1] else final_lower[i - 1]
        if direction[i - 1] == -1 and close[i] > final_upper[i - 1]:
            direction[i] = 1
        elif direction[i - 1] == 1 and close[i] < final_lower[i - 1]:
            direction[i] = -1
        else:
            direction[i] = direction[i - 1]
    return Series(direction, index=df.index)


def ichimoku_strength(df: DataFrame) -> Series:
    """Number of the 5 classic Ichimoku confirmations that are true. Needs add_ichimoku columns."""
    return (
        (df["close"] > df["cloud_top"]).astype(int)
        + (df["tenkan"] > df["kijun"]).astype(int)
        + (df["close"] > df["kijun"]).astype(int)
        + (df["future_span_a"] > df["future_span_b"]).astype(int)
        + (df["close"] > df["close"].shift(26)).astype(int)
    )
