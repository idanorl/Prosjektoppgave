"""Valgfri systemtilstand/scenarioanalyse: python analyse_system_state.py --offline.

Bruk analyse_2025.py for sammenligningen mellom Statnett, NVE og ENTSO-E."""
from kraftanalyse.pipeline import main


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Requests-feil kan inneholde autentiseringsnøkkel i URL.
        from requests import RequestException
        if isinstance(exc, RequestException):
            print("Nettverksfeil mot datakilden. API-nøkkelen er ikke skrevet til logg.")
        else:
            print(f"Analysen stoppet: {type(exc).__name__}: {exc}")
        raise SystemExit(1)
