"""Én inngang for NO2/2025. Kjør med --help for kommandooversikt."""
import argparse


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    download = commands.add_parser("download", help="Hent ENTSO-E og lag timefiler")
    download.add_argument("--product", choices=["all", "day-ahead", "wind"], default="all")
    download.add_argument("--offline", action="store_true", help="Bruk bare lokale ENTSO-E-uttak")
    download.add_argument("--chunk-days", type=int, choices=range(1, 15), default=14)
    commands.add_parser("analyse", help="Behandle lokale kilder og lag figurer; bruker ikke nettverk")
    args = parser.parse_args(argv)

    # Importer først etter argumenttolking: --help trenger ikke analysepakkene.
    if args.command == "download":
        from kraftanalyse.download_entsoe_2025 import download_data

        products = {
            "all": ["da_price", "wind_actual", "wind_forecast"],
            "day-ahead": ["da_price"],
            "wind": ["wind_actual", "wind_forecast"],
        }
        return download_data(products[args.product], offline=args.offline, chunk_days=args.chunk_days)

    from kraftanalyse.analyse_correlations_2025 import main as analyse_local_data

    # Denne kommandoen oppdaterer også bearbeidede Statnett- og NVE-filer.
    analyse_local_data()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
