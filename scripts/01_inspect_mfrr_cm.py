from pathlib import Path
import pandas as pd

file_path = Path("Data/raw/statnett/OtherReserves-mFRR-CM-2025.csv")

# Leser råfilen og hopper over metadata-linjer som starter med #
df = pd.read_csv(
    file_path,
    comment="#"
)

# Gjør tidspunktene om fra tekst til datetime
df["Datetime Start"] = pd.to_datetime(
    df["Datetime Start"],
    dayfirst=True,
    utc=True
)

df["Datetime End"] = pd.to_datetime(
    df["Datetime End"],
    dayfirst=True,
    utc=True
)

# Filtrer ut NO2 og oppreserve
no2_up = df[
    (df["Elspot Area"] == "NO2") &
    (df["Direction"] == "Up")
].copy()

print("\nNO2 Up - første 10 rader:")
print(no2_up.head(10))

print("\nAntall rader NO2 Up:")
print(len(no2_up))

print("\nFørste tidspunkt:")
print(no2_up["Datetime Start"].min())

print("\nSiste tidspunkt:")
print(no2_up["Datetime Start"].max())

print("\nManglende verdier:")
print(no2_up.isna().sum())

print("\nDuplikater i starttid:")
print(no2_up["Datetime Start"].duplicated().sum())

# Lag en komplett forventet timeserie for 2025
expected_hours = pd.date_range(
    start="2024-12-31 23:00:00+00:00",
    end="2025-12-31 22:00:00+00:00",
    freq="h"
)

# Finn tidspunkt som burde finnes, men som ikke finnes i NO2 Up
actual_hours = pd.DatetimeIndex(no2_up["Datetime Start"])

missing_hours = expected_hours.difference(actual_hours)

print("\nAntall manglende timer:")
print(len(missing_hours))

print("\nManglende tidspunkt:")
print(missing_hours)