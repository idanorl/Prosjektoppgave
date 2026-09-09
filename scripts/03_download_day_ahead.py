from pathlib import Path
import os

import pandas as pd
from dotenv import load_dotenv
from entsoe import EntsoePandasClient
from entsoe.exceptions import NoMatchingDataError
from requests.exceptions import HTTPError


# -----------------------------
# 1. Innstillinger
# -----------------------------

load_dotenv()

api_key = os.getenv("ENTSOE_API_KEY")

if api_key is None:
    raise ValueError("Fant ikke ENTSOE_API_KEY i .env")

client = EntsoePandasClient(
    api_key=api_key,
    timeout=90,
    retry_count=3,
    retry_delay=5
)

country_code = "NO_2"

start = pd.Timestamp(
    "2025-01-01",
    tz="Europe/Oslo"
)

end = pd.Timestamp(
    "2026-01-01",
    tz="Europe/Oslo"
)

output_folder = Path("Data/raw/entsoe/day_ahead_no2_2025")
output_folder.mkdir(parents=True, exist_ok=True)


# -----------------------------
# 2. Hent data i 14-dagers bolker
# -----------------------------

chunks = []
left = start

while left < end:

    right = min(
        left + pd.Timedelta(days=7),
        end
    )

    cache_file = output_folder / (
        f"day_ahead_{left:%Y%m%d}_{right:%Y%m%d}.csv"
    )

    # Hvis bolken allerede er lastet ned, bruk lokal fil
    if cache_file.exists():

        print(
            f"Bruker lagret fil: "
            f"{left:%Y-%m-%d} til {right:%Y-%m-%d}"
        )

        prices_chunk = pd.read_csv(
            cache_file,
            index_col=0
        )

        prices_chunk.index = pd.to_datetime(
            prices_chunk.index,
            utc=True
        )

        prices_chunk = prices_chunk.iloc[:, 0]

    # Ellers hent bolken fra ENTSO-E
    else:

        print(
            f"Henter {left:%Y-%m-%d} til {right:%Y-%m-%d}"
        )

        try:
            prices_chunk = client.query_day_ahead_prices(
                country_code,
                start=left,
                end=right
            )

        except NoMatchingDataError:
            print("Ingen data for denne perioden.")
            left = right
            continue

        except HTTPError as exc:
            print(
                f"\nENTSO-E feilet for "
                f"{left:%Y-%m-%d} til {right:%Y-%m-%d}"
            )

            if exc.response is not None:
                print(
                    f"HTTP-status: "
                    f"{exc.response.status_code}"
                )

                print("Svar fra ENTSO-E:")
                print(exc.response.text[:1500])

            raise SystemExit(1)

        # Lagre bolken lokalt
        prices_chunk.to_csv(
            cache_file,
            header=["day_ahead_price_eur_mwh"]
        )

    # Legg bolken til listen
    chunks.append(prices_chunk)

    # Gå videre til neste periode
    left = right


# -----------------------------
# 3. Slå sammen alle bolkene
# -----------------------------

if not chunks:
    raise ValueError("Ingen day-ahead-data ble hentet.")

prices = pd.concat(chunks)

prices = prices.sort_index()

# Fjern eventuelle duplikater i tidsindeksen
prices = prices[
    ~prices.index.duplicated(keep="last")
]


# -----------------------------
# 4. Konverter tid til UTC
# -----------------------------

prices.index = prices.index.tz_convert("UTC")

prices.name = "day_ahead_price_eur_mwh"


# -----------------------------
# 5. Kontroller resultatet
# -----------------------------

print("\nFørste 10 observasjoner:")
print(prices.head(10))

print("\nSiste 10 observasjoner:")
print(prices.tail(10))

print("\nAntall observasjoner:")
print(len(prices))

print("\nFra:")
print(prices.index.min())

print("\nTil:")
print(prices.index.max())

print("\nTidsforskjeller mellom observasjoner:")
print(
    prices.index.to_series()
    .diff()
    .value_counts()
)


# -----------------------------
# 6. Lagre samlet råuttak
# -----------------------------

output_file = output_folder / "day_ahead_no2_2025.csv"

prices.to_csv(
    output_file,
    header=True
)

print(f"\nLagret til: {output_file}")