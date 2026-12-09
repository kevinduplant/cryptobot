import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "user_data" / "strategies"))

from IchimokuTrendStrategy import entry_signal, exit_signal  # noqa: E402


def frame(strength, close, daily_up=True, cloud_top=95.0, ema_exit=98.0) -> pd.DataFrame:
    n = len(strength)
    return pd.DataFrame({
        "strength": strength,
        "close": close,
        "cloud_top": [cloud_top] * n,
        "ema_exit": [ema_exit] * n,
        "daily_trend_up": daily_up if isinstance(daily_up, list) else [daily_up] * n,
    })


def test_entry_on_fresh_strong_state():
    df = frame([3, 4, 5], [100, 100, 100])
    # 4 -> 5 is not a new strong state: one entry only
    assert entry_signal(df).tolist() == [False, True, False]


def test_daily_downtrend_blocks_entry():
    df = frame([3, 5], [100, 100], daily_up=False)
    assert not entry_signal(df).any()


def test_missing_daily_data_blocks_entry():
    df = frame([3, 5], [100, 100], daily_up=[None, None])
    assert not entry_signal(df).any()


def test_daily_trend_must_hold_on_the_fresh_candle():
    # Ichimoku turns strong while the daily trend is down: no late entry when the daily turns up
    df = frame([3, 5, 5], [100, 100, 100], daily_up=[True, False, True])
    assert not entry_signal(df).any()


def test_close_must_be_above_cloud():
    df = frame([3, 5], [90, 90])
    assert not entry_signal(df).any()


def test_exit_below_ema():
    df = frame([5, 5, 5], [100, 98, 97])
    assert exit_signal(df).tolist() == [False, False, True]
