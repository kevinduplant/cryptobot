import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "user_data" / "strategies"))

from LamboStrategy import add_ichimoku, long_signals, score, short_signals  # noqa: E402


CDL_COLUMNS = [
    "cdl_engulfing", "cdl_harami", "cdl_marubozu", "cdl_spinningtop", "cdl_hammer",
    "cdl_invertedhammer", "cdl_dragonflydoji", "cdl_piercing", "cdl_morningdojistar",
    "cdl_morningstar", "cdl_abandonedbaby", "cdl_hangingman", "cdl_shootingstar",
    "cdl_gravestonedoji", "cdl_darkcloudcover", "cdl_eveningdojistar", "cdl_eveningstar",
    "cdl_3whitesoldiers", "cdl_3blackcrows",
]


def neutral_frame(rows: int = 3) -> pd.DataFrame:
    """Every indicator at a value that triggers no long nor short signal."""
    data = {
        "close": 100.0,
        "macd": 0.0, "macdsignal": 0.0, "macdhist": 0.0,
        "ema7": 100.0, "ema14": 100.0,
        "roc": 0.0,
        "kijun": 100.0, "span_a": 100.0, "span_b": 100.0,
        "sar": 100.0,
        "ao": 0.0,
        "stoch_k": 50.0, "stoch_d": 50.0,
        "adx": 10.0, "plus_di": 20.0, "minus_di": 20.0,
        "ha_open": 100.0, "ha_close": 100.0,
        "rsi": 55.0,
        "bb_lower": 90.0, "bb_upper": 110.0,
    }
    df = pd.DataFrame({k: [v] * rows for k, v in data.items()})
    for col in CDL_COLUMNS:
        df[col] = 0
    return df


def active(signals) -> set[str]:
    return {name for name, (_, cond) in signals.items() if bool(cond.iloc[-1])}


def test_neutral_frame_scores_zero():
    df = neutral_frame()
    assert score(long_signals(df)).iloc[-1] == 0
    assert score(short_signals(df)).iloc[-1] == 0


def test_psar_below_price_is_bullish():
    df = neutral_frame()
    df["sar"] = 95.0
    assert "psar_below_price" in active(long_signals(df))
    assert "psar_above_price" not in active(short_signals(df))


def test_price_inside_cloud_is_neither_above_nor_below():
    df = neutral_frame()
    df["span_a"] = 105.0
    df["span_b"] = 95.0
    assert "above_cloud" not in active(long_signals(df))
    assert "below_cloud" not in active(short_signals(df))

    df["close"] = 90.0
    assert "below_cloud" in active(short_signals(df))


def test_no_pattern_means_no_pattern_points():
    # Legacy bug: hammer returned an always-truthy object.
    df = neutral_frame()
    assert not any(name.startswith("cdl_") for name in active(long_signals(df)))


def test_bidirectional_pattern_sign():
    df = neutral_frame()
    df["cdl_engulfing"] = -100
    assert "cdl_engulfing" in active(short_signals(df))
    assert "cdl_engulfing" not in active(long_signals(df))


def test_rsi_cross_30_only_on_crossing_candle():
    df = neutral_frame(4)
    df["rsi"] = [25.0, 28.0, 35.0, 40.0]
    fired = long_signals(df)["rsi_cross_30"][1].tolist()
    assert fired == [False, False, True, False]


def test_roc_negative_only_counts_as_bearish():
    # Legacy bug: both ROC crossings added to the bearish score.
    df = neutral_frame()
    df["roc"] = 2.0
    assert "roc_negative" not in active(short_signals(df))
    assert "roc_positive" in active(long_signals(df))


def test_score_uses_weights():
    df = neutral_frame()
    df["cdl_morningdojistar"] = 100
    assert score(long_signals(df)).iloc[-1] == pytest.approx(0.5)


def test_ichimoku_has_no_lookahead():
    rng = np.random.default_rng(0)
    close = 100 + rng.normal(0, 1, 200).cumsum()
    df = pd.DataFrame({"high": close + 1, "low": close - 1, "close": close})
    future = df.copy()
    future.loc[150:, ["high", "low"]] *= 3

    add_ichimoku(df)
    add_ichimoku(future)
    cols = ["tenkan", "kijun", "span_a", "span_b"]
    pd.testing.assert_frame_equal(df.loc[:149, cols], future.loc[:149, cols])
