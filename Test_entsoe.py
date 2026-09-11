from entsoe import EntsoePandasClient #Betyr at du henter ut en ferdiglaget klasse fra pakken entsoe-py
import pandas as pd #Bibliotek for tidsserier og tabeller
import os
from dotenv import load_dotenv

load_dotenv()

api_key = os.getenv("ENTSOE_API_KEY")

client = EntsoePandasClient(api_key=api_key) #Oppretter en klient/forbindelse som kan hente data fra ENTSO-E API

country_code ="NO_2" #Område vi vil hente data fra

#Tidsperiode:
start = pd.Timestamp("2025-01-01", tz="Europe/Oslo")
end = pd.Timestamp("2025-01-02", tz="Europe/Oslo")

prices = client.query_day_ahead_prices(country_code, start=start, end=end) #Henter timepriser for valgt område og tidsperiode

print(prices) #Printer ut timepriser

