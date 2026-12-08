
"""NO2: faktisk forbruk og dagen-for-prognose fra ENTSO-E.
Historisk prototype. Bruk analyse_2025.py for den aktive årsanalysen.
Kjor separat: python archive/legacy/analyse_entsoe.py
Avhengigheter: entsoe-py pandas matplotlib
Nokkel: ENTSOE_API_KEY, eller api_key i eksisterende Test_entsoe.py.
"""
import ast
import os
from pathlib import Path
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.ticker import FuncFormatter
from entsoe import EntsoePandasClient
from entsoe.exceptions import NoMatchingDataError

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "Data" / "entsoe_no2"
START = pd.Timestamp("2025-09-06", tz="Europe/Oslo")
END = pd.Timestamp("2026-09-06", tz="Europe/Oslo")

def get_key():
    key = os.environ.get("ENTSOE_API_KEY")
    if key:
        return key
    # Les kun konstanten; ikke kjor pris-skriptet.
    tree = ast.parse((ROOT / "Test_entsoe.py").read_text(encoding="utf-8-sig"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "api_key" for t in node.targets):
            return ast.literal_eval(node.value)
    raise ValueError("Sett ENTSOE_API_KEY.")

def fetch(client, name, method):
    chunks = []
    left = START
    while left < END:
        right = min(left + pd.Timedelta(days=14), END)
        cache = OUT / f"{name}_{left:%Y%m%d}_{right:%Y%m%d}.csv"
        if cache.exists():
            frame = pd.read_csv(cache, index_col=0)
            frame.index = pd.to_datetime(frame.index, utc=True)
        else:
            print(f"Henter {name}: {left:%Y-%m-%d} til {right:%Y-%m-%d}", flush=True)
            try:
                frame = method("NO_2", start=left, end=right)
            except NoMatchingDataError:
                print("Ingen publiserte data for perioden.", flush=True)
                left = right
                continue
            if isinstance(frame, pd.Series):
                frame = frame.to_frame()
            frame = frame.loc[(frame.index >= left) & (frame.index < right)]
            frame.to_csv(cache)
        if frame.shape[1] != 1:
            raise ValueError(f"Uventede kolonner for {name}")
        chunks.append(frame.iloc[:, 0])
        left = right
    if not chunks:
        return pd.Series(dtype=float, name=name, index=pd.DatetimeIndex([], tz="UTC"))
    series = pd.concat(chunks).sort_index()
    series = series[~series.index.duplicated(keep="last")]
    series.index = series.index.tz_convert("UTC")
    return series.rename(name)

def hourly(series):
    # Kvartérgrid gir lik tidsvekt ved blandet time-/kvartersopplosning.
    # En verdi fylles maksimalt ut sin opprinnelige tidsopplosning.
    if series.empty:
        return series
    diffs = series.index.to_series().diff().dt.total_seconds().div(60)
    steps = diffs.dropna()
    if not steps.isin([15, 30, 60]).any():
        raise ValueError("Ukjent tidsopplosning")
    parts = []
    # Velg opplosning per UTC-dogn; hull beholdes.
    for _, day in series.groupby(series.index.floor("D")):
        delta = day.index.to_series().diff().dt.total_seconds().div(60).dropna()
        valid = delta[delta.isin([15, 30, 60])]
        minutes = int(valid.min()) if len(valid) else 15
        for offset in range(0, minutes, 15):
            copy = day.copy()
            copy.index = copy.index + pd.Timedelta(minutes=offset)
            parts.append(copy)
    q = pd.concat(parts).sort_index()
    q = q[~q.index.duplicated(keep="first")]
    mean = q.resample("h").mean()
    return mean.where(q.resample("h").count() == 4)

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    client = EntsoePandasClient(api_key=get_key(), timeout=45, retry_count=2, retry_delay=3)
    actual = fetch(client, "faktisk_MW", client.query_load)
    forecast = fetch(client, "prognose_MW", client.query_load_forecast)
    grid = pd.date_range(START.tz_convert("UTC"), END.tz_convert("UTC"), freq="h", inclusive="left")
    df = pd.concat([hourly(actual), hourly(forecast)], axis=1).reindex(grid)
    df.index = df.index.tz_convert("Europe/Oslo")
    df.index.name = "tid"
    df.to_csv(OUT / "timeverdier.csv")
    a = df["faktisk_MW"].dropna()
    pairs = df.dropna()
    if a.empty:
        raise ValueError("Ingen faktiske forbruksdata i perioden.")
    daily = df.resample("D").mean()
    coverage = df.notna().resample("D").mean()
    daily = daily.where(coverage >= 0.9)
    daily.to_csv(OUT / "dognmiddel.csv")
    error = pairs["prognose_MW"] - pairs["faktisk_MW"]
    mae = error.abs().mean()
    wape = 100 * error.abs().sum() / pairs["faktisk_MW"].abs().sum() if len(pairs) else float("nan")
    peak = a.idxmax()
    lines = [
        "NO2 - samlet stromforbruk og dagen-for-prognose",
        f"Onsket periode: {START:%d.%m.%Y} til {(END-pd.Timedelta(days=1)):%d.%m.%Y}",
        f"Faktiske data tilgjengelig: {a.index.min()} til {a.index.max()}",
        f"Datadekning faktisk: {len(a)}/{len(df)} timer ({len(a)/len(df):.1%})",
        f"Datadekning prognose: {df.prognose_MW.count()}/{len(df)} timer",
        f"Gjennomsnittlig forbruk: {a.mean():.0f} MW",
        f"Hoyeste timemiddel: {a.max():.0f} MW, {peak}",
        f"Energi over dekkede timer: {a.sum()/1e6:.3f} TWh",
        f"Sammenlignbare timer: {len(pairs)}",
        f"Gjennomsnittlig absolutt prognosefeil (MAE): {mae:.1f} MW",
        f"Absolutt feil / samlet faktisk forbruk (WAPE): {wape:.2f} %",
        f"Bias (prognose minus faktisk): {error.mean():.1f} MW",
        "",
        "MW er gjennomsnittlig effekt; MW ganger en time gir MWh.",
        "Manglende timer fylles ikke. Dognmiddel krever minst 90 % dekning.",
        "Dognprofiler er gjennomsnitt over tilgjengelige timer, ikke arsaksforklaringer.",
        "Tidssone: Europe/Oslo, inkludert sommer-/vintertid.",
        "Kilde: ENTSO-E Transparency Platform, A65/A16 og A65/A01.",
    ]
    (OUT / "analyse.txt").write_text("\n".join(lines), encoding="utf-8")
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
    fig, axs = plt.subplots(2, 2, figsize=(16, 10))
    ax = axs[0, 0]
    ax.plot(daily.index, daily.faktisk_MW / 1000, color="#176b87", alpha=.4, lw=1, label="Døgnmiddel")
    ax.plot(daily.index, daily.faktisk_MW.rolling(7, min_periods=7).mean() / 1000, color="#176b87", lw=2, label="7-dagers gjennomsnitt")
    ax.set(title="1. Hvordan varierer forbruket gjennom året?", ylabel="Forbruk (GW)")
    # Vis hver måned med norske månedsnavn og årstall.
    months = ("jan", "feb", "mar", "apr", "mai", "jun",
              "jul", "aug", "sep", "okt", "nov", "des")
    tz = daily.index.tz
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=1, tz=tz))
    def month_label(value, position):
        date = mdates.num2date(value, tz=tz)
        return f"{months[date.month - 1]} {date.year}"
    ax.xaxis.set_major_formatter(FuncFormatter(month_label))
    ax.grid(axis="x", alpha=.15)
    ax.legend()
    ax = axs[0, 1]
    for weekend, label, color in [(False, "Mandag–fredag", "#176b87"), (True, "Lørdag–søndag", "#e58b36")]:
        s = a[(a.index.dayofweek >= 5) == weekend]
        profile = s.groupby(s.index.hour).mean().reindex(range(24))
        ax.plot(profile.index, profile / 1000, marker=".", label=label, color=color)
    ax.set(title="2. Når på døgnet bruker vi mest strøm?", xlabel="Klokkeslett (norsk tid)", ylabel="Gjennomsnittlig forbruk (GW)", xticks=range(0, 24, 3))
    ax.legend()
    ax = axs[1, 0]
    if len(pairs):
        last = pairs.index.max()
        week = df.loc[(df.index > last-pd.Timedelta(days=7)) & (df.index <= last)]
        ax.plot(week.index, week.faktisk_MW/1000, label="Faktisk", color="#176b87")
        ax.plot(week.index, week.prognose_MW/1000, label="Dagen-før-prognose", color="#e58b36", ls="--")
        ax.legend()
    ax.set(title="3. Prognose mot faktisk – siste tilgjengelige uke", ylabel="Forbruk (GW)")
    ax = axs[1, 1]
    if len(error):
        ax.hist(error/1000, bins=55, color="#176b87", alpha=.8)
        ax.axvline(0, color="black", lw=1)
        ax.text(.97, .95, f"MAE: {mae:.0f} MW\nWAPE: {wape:.1f} %\n{len(pairs):,} sammenlignede timer", transform=ax.transAxes, ha="right", va="top")
    ax.set(title="4. Hvor mye bommer prognosen?", xlabel="Prognose − faktisk (GW): minus = for lav prognose", ylabel="Antall timer")
    for ax in axs.flat:
        ax.grid(axis="y", alpha=.2)
    for ax in (axs[0, 0], axs[1, 0]):
        ax.tick_params(axis="x", rotation=25)
    fig.suptitle(f"Strømforbruk i NO2 (Sørvest-Norge)\n{a.index.min():%d.%m.%Y}–{a.index.max():%d.%m.%Y}  |  Snitt {a.mean()/1000:.2f} GW  |  Maks {a.max()/1000:.2f} GW  |  Datadekning {len(a)/len(df):.1%}", fontsize=17)
    fig.text(.5, .015, "Kilde: ENTSO-E Transparency Platform • Norsk tid • Hull i data beholdes • 1 GW = 1 000 MW", ha="center")
    fig.tight_layout(rect=(0, .04, 1, .92))
    fig.savefig(OUT / "oversikt.png", dpi=170)
    fig.savefig(OUT / "oversikt.pdf")
    plt.close(fig)
    print("\n".join(lines), flush=True)
    print(f"Resultater lagret i {OUT}", flush=True)

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Unnga at HTTP-feil skriver API-nokkelen fra URL-en til terminalen.
        print(f"Analysen stoppet ({type(exc).__name__}).", flush=True)
        response = getattr(exc, "response", None)
        if response is not None:
            print(f"HTTP {response.status_code}: {response.text[:1800].replace(get_key(), chr(42)*3)}", flush=True)
        else:
            print(str(exc).replace(get_key(), "***"), flush=True)
        raise SystemExit(1)


