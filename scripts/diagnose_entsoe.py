"""Sammenlign første 7-dagers forespørsel uten å logge API-nøkkel/URL."""
from pathlib import Path
import json
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pandas as pd
from dotenv import load_dotenv
from entsoe import EntsoePandasClient, EntsoeRawClient
from kraftanalyse.config import ROOT, get_key


def main():
    load_dotenv(ROOT / ".env")
    key = get_key()
    rows = []
    for name, cls in [("PandasClient", EntsoePandasClient), ("RawClient", EntsoeRawClient)]:
        client = cls(api_key=key, timeout=45, retry_count=1)
        calls = []
        original = client._base_request
        def trace(params, start, end):
            calls.append({"start": str(start), "end": str(end), "documentType": params.get("documentType")})
            return original(params=params, start=start, end=end)
        client._base_request = trace
        row = {"client": name, "requests": calls}
        try:
            result = client.query_day_ahead_prices("NO_2", start=pd.Timestamp("2025-01-01", tz="Europe/Oslo"),
                                                 end=pd.Timestamp("2025-01-08", tz="Europe/Oslo"))
            row.update(status="ok", size=len(result))
        except Exception as exc:
            response = getattr(exc, "response", None)
            row.update(status=type(exc).__name__)
            if response is not None:
                row["http_status"] = response.status_code
                try:
                    root = ET.fromstring(response.text)
                    row["reason"] = [n.text.replace(key, "***") for n in root.iter() if n.tag.split("}")[-1] == "text" and n.text]
                except ET.ParseError:
                    row["reason"] = "Svar var ikke XML."
        rows.append(row)
        print(json.dumps(row, ensure_ascii=True), flush=True)
    output = ROOT / "outputs" / "review_2025"
    output.mkdir(parents=True, exist_ok=True)
    (output / "entsoe_diagnostic.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
