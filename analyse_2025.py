"""NO2: datainnhenting for valgt år og eksisterende analyser for 2024–2025."""
import argparse


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    germany = commands.add_parser("germany-day-ahead", help="DE-LU day-ahead fra 2024, original oppløsning og QA")
    germany.add_argument("--offline", action="store_true")
    germany.add_argument("--snapshot", help="Gjenbruk et eksisterende snapshot med faste datogrenser")
    collect = commands.add_parser("collect-reserves", help="Kun innhenting og QA: NO2 day-ahead og mFRR/aFRR for valgt år")
    collect.add_argument("--year", type=int, required=True)
    collect.add_argument("--offline", action="store_true", help="Gjenbygg valgt snapshot uten nettverk")
    collect.add_argument("--snapshot", help="Snapshot-ID fra tidligere kjøring; påkrevd offline")
    download = commands.add_parser("download", help="Hent ENTSO-E og lag timefiler")
    download.add_argument("--product", choices=["all", "day-ahead", "wind"], default="all")
    download.add_argument("--offline", action="store_true", help="Bruk bare lokale ENTSO-E-uttak")
    download.add_argument("--chunk-days", type=int, choices=range(1, 15), default=14)
    commands.add_parser("analyse", help="Behandle lokale kilder og lag figurer; bruker ikke nettverk")
    hourly = commands.add_parser("hourly", help="Last og reservekapasitet 2024–2025: timetabell og figurer")
    hourly.add_argument("--offline", action="store_true", help="Bruk bare eksisterende råuttak")
    stop_after = hourly.add_mutually_exclusive_group()
    stop_after.add_argument("--download-only", action="store_true", help="Hent kilder, uten sammenstilling og figurer")
    stop_after.add_argument("--build-only", action="store_true", help="Hent og bygg timetabell, uten figurer")
    hourly.add_argument("--producer-share", type=float, default=None, help="Illustrativ andel mellom 0 og 1")
    commands.add_parser("national-mfrr", help="Nasjonal mFRR-verdi 2025 fra lokal Statnett-fil")
    commands.add_parser("load-overview", help="NO2 last og mFRR Up: nye time-/døgnfigurer fra eksisterende timefil")
    commands.add_parser("day-ahead-overview", help="NO2 day-ahead og mFRR Up fra eksisterende timefil")
    args = parser.parse_args(argv)

    if args.command == "germany-day-ahead":
        from kraftanalyse.germany_data import run
        return run(offline=args.offline, snapshot=args.snapshot)

    if args.command == "collect-reserves":
        from kraftanalyse.reserve_dataset import run
        return run(args.year, offline=args.offline, snapshot=args.snapshot)

    if args.command == "day-ahead-overview":
        from kraftanalyse.hourly_plots import no2_load_capacity_overview
        no2_load_capacity_overview(day_ahead=True)
        return 0

    if args.command == "load-overview":
        from kraftanalyse.hourly_plots import no2_load_capacity_overview
        no2_load_capacity_overview()
        return 0

    if args.command == "national-mfrr":
        from kraftanalyse.hourly_data import national_mfrr_2025
        national_mfrr_2025()
        return 0

    if args.command == "hourly":
        from kraftanalyse.hourly_data import run
        return run(offline=args.offline, download_only=args.download_only,
                   build_only=args.build_only, producer_share=args.producer_share)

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
