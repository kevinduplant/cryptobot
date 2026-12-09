import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "user_data" / "strategies"))

from IchimokuStrongStrategy import entry_signals  # noqa: E402
from PlaygroundStrategy import DEFAULT_SCENARIO, entry_condition, exit_condition, merge  # noqa: E402


def frame(n: int = 300, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 100 + rng.normal(0, 1, n).cumsum()
    df = pd.DataFrame({
        "close": close,
        "strength": rng.integers(0, 6, n),
        "cloud_top": close - rng.normal(0, 2, n),
        "cloud_bottom": close - 5,
        "kijun": close - rng.normal(0, 1, n),
        "tenkan": close - rng.normal(0, 1, n),
        "ema_trend": close - rng.normal(0, 3, n),
        "ema200": None,
        "rsi": rng.uniform(10, 90, n),
        "adx": rng.uniform(5, 50, n),
        "macd": rng.normal(0, 1, n),
        "macdsignal": rng.normal(0, 1, n),
        "st_dir": rng.choice([-1, 1], n),
        "volume": rng.uniform(1, 10, n),
        "volume_avg": 5.0,
        "daily_trend_up": rng.choice([True, False], n),
        "ema_exit": close - rng.normal(0, 1, n),
    })
    df["ema200"] = df["ema_trend"]
    return df


def test_merge_keeps_defaults_and_overrides_nested():
    merged = merge(DEFAULT_SCENARIO, {"entry": {"adx_min": 20}})
    assert merged["entry"]["adx_min"] == 20
    assert merged["entry"]["ema_trend"] == 200
    assert DEFAULT_SCENARIO["entry"]["adx_min"] == 0


def test_default_scenario_matches_ichimoku_strong():
    df = frame()
    full, half = entry_signals(df)
    playground = entry_condition(df, DEFAULT_SCENARIO["entry"])
    assert playground.tolist() == (full | half).tolist()


def test_each_filter_only_removes_entries():
    df = frame()
    base = entry_condition(df, DEFAULT_SCENARIO["entry"])
    for override in ({"adx_min": 25}, {"macd": "bullish"}, {"rsi_min": 50, "rsi_max": 70},
                     {"supertrend": True}, {"volume_above_avg": True}, {"daily_ema": 21}):
        filtered = entry_condition(df, merge(DEFAULT_SCENARIO, {"entry": override})["entry"])
        assert not (filtered & ~base).any(), override


def test_no_filter_is_rejected():
    entry = merge(DEFAULT_SCENARIO, {"entry": {"ichimoku_min_strength": 0, "require_above_cloud": False, "ema_trend": 0}})["entry"]
    with pytest.raises(ValueError):
        entry_condition(frame(), entry)


def test_unknown_exit_rule_is_rejected():
    with pytest.raises(ValueError):
        exit_condition(frame(), {"rules": ["below_moon"], "rsi_above": 75})


def test_exit_rules_are_ored():
    df = frame()
    cloud = exit_condition(df, {"rules": ["below_cloud"], "rsi_above": 75})
    both = exit_condition(df, {"rules": ["below_cloud", "rsi_above"], "rsi_above": 75})
    assert (both >= cloud).all()
    assert both.sum() >= cloud.sum()


@pytest.mark.parametrize("path", sorted((ROOT / "user_data" / "scenarios").glob("*.json")))
def test_scenario_files_are_valid(path):
    cfg = json.loads(path.read_text())
    assert "scenario" in cfg and cfg["scenario"].get("description")
    scenario = merge(DEFAULT_SCENARIO, cfg["scenario"])
    entry_condition(frame(), scenario["entry"])
    exit_condition(frame(), scenario["exit"])


def test_below_exit_ema_rule():
    df = frame()
    out = exit_condition(df, {"rules": ["below_exit_ema"], "rsi_above": 75, "ema": 20})
    assert out.tolist() == (df["close"] < df["ema_exit"]).tolist()
