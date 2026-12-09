import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "user_data" / "strategies"))

from IchimokuStrategy import add_ichimoku, entry_setup, entry_signal  # noqa: E402


def candles(close: np.ndarray) -> pd.DataFrame:
    return pd.DataFrame({"open": close, "high": close * 1.005, "low": close * 0.995, "close": close})


def range_then_rally() -> pd.DataFrame:
    flat = 100 + np.sin(np.linspace(0, 12, 120)) * 2
    rally = np.linspace(flat[-1], flat[-1] * 1.8, 120)
    return candles(np.concatenate([flat, rally]))


def test_no_signal_during_warmup():
    df = add_ichimoku(range_then_rally())
    # Senkou B needs 52 candles + 26 displacement: first valid cloud is at index 77
    assert df["cloud_top"].iloc[:77].isna().all()
    assert df["cloud_top"].iloc[77:].notna().all()
    assert not entry_setup(df).iloc[:77].any()


def test_rally_after_range_triggers_signal():
    df = add_ichimoku(range_then_rally())
    assert entry_signal(df).any()


def test_signal_fires_only_on_transition():
    df = add_ichimoku(range_then_rally())
    signal = entry_signal(df)
    assert not (signal & signal.shift(1, fill_value=False)).any()
    # Setup stays true during the rally but only the first candle is a signal
    assert entry_setup(df).sum() > signal.sum()


def test_no_signal_in_downtrend():
    df = add_ichimoku(candles(np.linspace(200, 50, 300)))
    assert not entry_signal(df).any()


def test_price_inside_cloud_blocks_entry():
    df = add_ichimoku(range_then_rally())
    df["close"] = df["cloud_bottom"] + (df["cloud_top"] - df["cloud_bottom"]) / 2
    assert not entry_setup(df).any()


def test_no_lookahead():
    rng = np.random.default_rng(1)
    close = 100 + rng.normal(0, 1.5, 400).cumsum()
    base = candles(close)
    changed = base.copy()
    changed.loc[300:, ["high", "low", "close"]] *= 2.5

    a = add_ichimoku(base.copy())
    b = add_ichimoku(changed)
    cols = ["tenkan", "kijun", "span_a", "span_b", "cloud_top", "cloud_bottom"]
    pd.testing.assert_frame_equal(a.loc[:299, cols], b.loc[:299, cols])
    assert (entry_signal(a).loc[:299] == entry_signal(b).loc[:299]).all()
