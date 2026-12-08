"""Compare weekly NO2 day-ahead prices and procured reserve capacity."""
import pandas as pd

from .no2_mfrr_afrr_comparison import OUT, SOURCE, TZ, plt, save, style
from .reserve_system_screening import coefficients

PRODUCTS = ("mFRR Up", "mFRR Down", "aFRR Up", "aFRR Down")
YEARS = (2024, 2025, 2026)
COLORS = ("#286887", "#b56838", "#239b76")
STEM = "no2_day_ahead_reserve_volume_2024_2026"


def run():
    frame = pd.read_csv(SOURCE)
    starts = pd.to_datetime(frame["week_start"], utc=True).dt.tz_convert(TZ)
    if not starts.is_unique or not starts.dt.dayofweek.eq(0).all():
        raise ValueError("Expected one observation per Monday.")
    frame["year"] = starts.dt.year
    frame = frame.loc[frame["year"].isin(YEARS)]
    energy = "no2_day_ahead_price"
    rows = []
    fig, axes = plt.subplots(2, 2, figsize=(11, 8), sharex=True)
    for ax, product in zip(axes.flat, PRODUCTS):
        volume = product.lower().replace(" ", "_") + "_procured_volume"
        pairs = frame[["year", energy, volume]].dropna()
        r, rho = coefficients(pairs[[energy, volume]])
        for year, color in zip(YEARS, COLORS):
            group = pairs.loc[pairs["year"].eq(year), [energy, volume]]
            annual_r, annual_rho = coefficients(group)
            rows.append({"year": year, "product": product, "pearson_r": annual_r,
                         "spearman_rho": annual_rho, "n": len(group)})
            ax.scatter(group[energy], group[volume], s=23, alpha=0.7, color=color,
                       label="2026 partial" if year == 2026 else str(year))
        ax.set(title=product.replace(" ", " CM "),
               ylabel="Weekly mean procured capacity [MW]")
        ax.margins(y=0.18)
        ax.text(0.02, 0.98, f"r={r:.3f} | ρ={rho:.3f} | n={len(pairs)}",
                transform=ax.transAxes, va="top", fontsize=9,
                bbox=dict(facecolor="white", edgecolor="none", alpha=0.85))
        ax.legend(fontsize=8, loc="upper right")
        style(ax)
    for ax in axes[-1]:
        ax.set_xlabel("Weekly NO2 day-ahead price [EUR/MWh]")
    fig.suptitle("NO2 day-ahead prices and procured reserve capacity, 2024–2026")
    with plt.rc_context({"pdf.fonttype": 42}):
        save(fig, f"figure_{STEM}")
    results = pd.DataFrame(rows).set_index(["year", "product"]).sort_index()
    results.to_csv(OUT / f"{STEM}.csv")
    lines = [
        r"\begin{table}[htbp]", r"    \centering",
        r"    \caption{Annual Pearson correlations between weekly NO2 day-ahead prices",
        r"    and mean procured reserve capacity. The number of paired weeks is in",
        r"    parentheses. The 2026 sample covers part of the year.}",
        r"    \label{tab:day_ahead_reserve_volume}",
        r"    \begin{tabular}{lrrrr}", r"        \toprule",
        r"        Year & mFRR Up & mFRR Down & aFRR Up & aFRR Down \\",
        r"        \midrule",
    ]
    for year in YEARS:
        values = []
        for product in PRODUCTS:
            row = results.loc[(year, product)]
            values.append(f'${row.pearson_r:.2f}$ ({int(row.n)})')
        lines.append(f"        {year} & " + " & ".join(values) + r" \\")
    lines.extend([r"        \bottomrule", r"    \end{tabular}", r"\end{table}"])
    (OUT / f"{STEM}.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(results.round(3).to_string())


if __name__ == "__main__":
    run()
