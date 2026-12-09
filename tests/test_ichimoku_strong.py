import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "user_data" / "strategies"))

from IchimokuStrongStrategy import entry_signals, exit_signal  # noqa: E402


def frame(strength, close, ema200=90.0, cloud_top=95.0, cloud_bottom=85.0) -> pd.DataFrame:
    n = len(strength)
    return pd.DataFrame({
        "strength": strength,
        "close": close,
        "ema200": [ema200] * n,
        "cloud_top": [cloud_top] * n,
        "cloud_bottom": [cloud_bottom] * n,
    })


def test_full_stake_on_fresh_5_of_5():
    df = frame([3, 5, 5], [100, 100, 100])
    full, half = entry_signals(df)
    assert full.tolist() == [False, True, False]
    assert not half.any()


def test_half_stake_on_fresh_4_of_5():
    df = frame([2, 4, 5], [100, 100, 100])
    full, half = entry_signals(df)
    assert half.tolist() == [False, True, False]
    # Going from 4 to 5 is not a new strong state: no second entry
    assert not full.any()


def test_below_ema200_blocks_entry():
    df = frame([3, 5], [100, 100], ema200=120.0)
    full, half = entry_signals(df)
    assert not full.any() and not half.any()


def test_close_must_be_above_cloud():
    df = frame([3, 5], [90, 90])
    full, half = entry_signals(df)
    assert not full.any() and not half.any()


def test_exit_below_cloud_bottom_only():
    df = frame([5, 5, 5], [100, 90, 80])
    assert exit_signal(df).tolist() == [False, False, True]
