"""Plotter de siste fem hele dagene med modellbaserte data fra Open-Meteo.

Installer: python -m pip install requests matplotlib
Kjør: python plot_vaer.py
Kjør uten vindu: python plot_vaer.py --no-show
"""

import argparse
from datetime import datetime
from pathlib import Path

import matplotlib
import requests

BYER = {
    "Oslo": (59.9139, 10.7522),
    "Bergen": (60.3913, 5.3221),
    "Trondheim": (63.4305, 10.3951),
    "Stavanger": (58.9700, 5.7331),
    "Tromsø": (69.6492, 18.9553),
}


def hent_vaer():
    """Hent fem avsluttede kalenderdøgn i tidssonen Europe/Oslo."""
    response = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": ",".join(str(pos[0]) for pos in BYER.values()),
            "longitude": ",".join(str(pos[1]) for pos in BYER.values()),
            "daily": "temperature_2m_mean,precipitation_sum",
            "timezone": "Europe/Oslo",
            "past_days": 5,
            "forecast_days": 0,
        },
        timeout=60,
    )
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, list) or len(data) != len(BYER):
        raise ValueError("API-et returnerte ikke data for alle byene.")
    resultater = {}
    for by, sted in zip(BYER, data):
        daily = sted["daily"]
        for felt in ("time", "temperature_2m_mean", "precipitation_sum"):
            verdier = daily.get(felt, [])
            if len(verdier) != 5 or any(v is None for v in verdier):
                raise ValueError(f"Ufullstendige data for {by}: {felt}")
        resultater[by] = daily
    return resultater


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-show", action="store_true", help="Lagre PNG uten å åpne vindu")
    args = parser.parse_args()
    if args.no_show:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    try:
        vaer = hent_vaer()
    except (requests.RequestException, ValueError, KeyError) as exc:
        raise SystemExit(f"Kunne ikke hente værdata: {exc}") from exc

    fig, (temp_ax, regn_ax) = plt.subplots(2, 1, figsize=(11, 8), sharex=True)
    bredde = 0.15
    for i, (by, daily) in enumerate(vaer.items()):
        farge = f"C{i}"
        temp_ax.plot(range(5), daily["temperature_2m_mean"], marker="o", label=by, color=farge)
        posisjoner = [dag + (i - (len(BYER) - 1) / 2) * bredde for dag in range(5)]
        regn_ax.bar(posisjoner, daily["precipitation_sum"], width=bredde, label=by, color=farge)

    datoer = [datetime.fromisoformat(d) for d in next(iter(vaer.values()))["time"]]
    temp_ax.set_ylabel("Døgnmiddeltemperatur (°C)")
    temp_ax.legend(ncol=len(BYER), loc="best")
    regn_ax.set_ylabel("Nedbør (mm per døgn)")
    regn_ax.set_ylim(bottom=0)
    regn_ax.set_xticks(range(5), [d.strftime("%d.%m") for d in datoer])
    regn_ax.set_xlabel("Dato (norsk tid)")
    for ax in (temp_ax, regn_ax):
        ax.grid(axis="y", alpha=0.3)
        ax.set_axisbelow(True)
    fig.suptitle(f"Været i norske storbyer: {datoer[0]:%d.%m.%Y}–{datoer[-1]:%d.%m.%Y}")
    fig.text(0.5, 0.015, "Kilde: Open-Meteo • Modellbaserte værdata • Nedbør inkluderer regn og snø (vannekvivalent)", ha="center", fontsize=9)
    fig.tight_layout(rect=(0, 0.04, 1, 0.95))
    output = Path(__file__).resolve().with_name("vaer_siste_5_dager.png")
    fig.savefig(output, dpi=180)
    print(f"Lagret figur: {output}")
    if not args.no_show:
        plt.show()
    plt.close(fig)


if __name__ == "__main__":
    main()
