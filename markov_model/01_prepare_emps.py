
from pathlib import Path

import numpy as np
import pandas as pd

# Prosjektets rotmappe
ROOT = Path(__file__).resolve().parents[1]

INPUT = ROOT / "Data/raw/emps/krv-vestsyd.csv"
OUTPUT = ROOT / "Data/processed/emps"

# 1. Les inn originale 3-timerspriser
prices = pd.read_csv(
    INPUT,
    sep=";",
    decimal=",",
    header=None,
)

# 2. Kontroller datagrunnlaget
assert prices.shape == (2912, 58), "Uventet dimensjon"
assert prices.notna().all().all(), "Manglende prisverdier"
assert np.isfinite(prices.to_numpy()).all(), "Ugyldige priser"

prices.columns = [f"scenario_{i:02d}" for i in range(1, 59)]

print("Antall tidssteg:", len(prices))
print("Antall scenarioer:", len(prices.columns))
print("Minste pris:", prices.min().min())
print("Høyeste pris:", prices.max().max())

# 3. Aggreger 56 tre-timersintervaller per uke
# Forutsetter kronologisk rekkefølge og 52 uker.
weekly_prices = prices.groupby(
    np.arange(len(prices)) // 56
).mean()

weekly_prices.index = np.arange(1, 53)
weekly_prices.index.name = "week"

# 4. Lagre ukentlige priser
OUTPUT.mkdir(parents=True, exist_ok=True)

weekly_prices.to_csv(
    OUTPUT / "emps_weekly_prices.csv"
)

print("\nUkentlige priser:")
print(weekly_prices.head(10))
print("\nDimensjon:", weekly_prices.shape)
