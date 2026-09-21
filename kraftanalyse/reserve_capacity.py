"""ENTSO-E A81: innkjøpt reservekapasitet, aldri aktivert balanseenergi.

Originale ZIP-svar beholdes. Bare validerte timeprodukter brukes i analysen.
FCR-uttaket lagres til kontroll, fordi API-et ikke identifiserer D-1/D-2 entydig.
"""
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import pandas as pd
from entsoe import EntsoeRawClient
from entsoe.exceptions import NoMatchingDataError
from requests import RequestException

from .config import ROOT, get_key
from .fetch import json_write, request_with_retry

DOMAIN = "10YNO-2--------T"
PROCESSES = {"mfrr": "A47", "afrr": "A51", "fcr": "A52"}
DIRECTIONS = {"A01": "up", "A02": "down", "A03": "symmetric"}
COLUMNS = ["time_utc", "direction", "price_eur_mw", "volume_mw"]


def parse_capacity(payload, process):
    """Les nyeste dokumentrevisjon, og ekspander kun eksplisitte A03-trinn.

    For timeprodukter er EUR/MW pr. leveransetime beløpet per MW for timen.
    Andre oppløsninger avvises inntil oppgjørsenheten er avklart.
    """
    documents = {}
    with ZipFile(BytesIO(payload)) as archive:
        for name in archive.namelist():
            if not name.lower().endswith(".xml"):
                continue
            root = ET.fromstring(archive.read(name))
            for node in root.iter():
                node.tag = node.tag.split("}")[-1]
            identity = root.findtext("mRID") or name
            revision = int(root.findtext("revisionNumber", "1"))
            if identity not in documents or revision > documents[identity][0]:
                documents[identity] = (revision, root)
    rows, metadata = [], []
    for identity, (revision, root) in documents.items():
        if root.findtext("type") != "A81" or root.findtext("process.processType") != process:
            raise ValueError("Uventet dokument-/reservetype i kapasitetsuttak.")
        if root.findtext("area_Domain.mRID") != DOMAIN:
            raise ValueError("Kapasitetsuttaket gjelder ikke NO2.")
        metadata.append(dict(document_id=identity, revision=revision,
                             created=root.findtext("createdDateTime"),
                             allocation_decision=root.findtext("allocationDecision_DateAndOrTime.dateTime")))
        for ts in root.findall("TimeSeries"):
            expected = {"businessType": "B95", "type_MarketAgreement.type": "A01",
                        "currency_Unit.name": "EUR", "quantity_Measure_Unit.name": "MAW"}
            if any(ts.findtext(tag) != value for tag, value in expected.items()):
                raise ValueError("Uventet forretningstype, kontrakt eller enhet i kapasitet.")
            direction = DIRECTIONS.get(ts.findtext("flowDirection.direction"))
            if direction is None:
                raise ValueError("Ukjent reserveretning.")
            curve = ts.findtext("curveType", "A01")
            if curve not in {"A01", "A03"}:
                raise ValueError("Ukjent kapasitetskurve.")
            for period in ts.findall("Period"):
                start = pd.Timestamp(period.findtext("timeInterval/start"))
                end = pd.Timestamp(period.findtext("timeInterval/end"))
                step = pd.Timedelta(period.findtext("resolution"))
                if step != pd.Timedelta(hours=1) or start.tzinfo is None or end.tzinfo is None:
                    raise ValueError("Kapasitetspris krever bekreftet timeoppløsning.")
                if (end-start) % step or start.value % step.value:
                    raise ValueError("Ujustert kapasitetsintervall.")
                points = sorted(period.findall("Point"), key=lambda p: int(p.findtext("position")))
                positions = [int(p.findtext("position")) for p in points]
                if len(set(positions)) != len(positions):
                    raise ValueError("Dupliserte kapasitetsposisjoner.")
                for i, point in enumerate(points):
                    left = start + (positions[i]-1)*step
                    right = (start+(positions[i+1]-1)*step if i+1 < len(points) else end) if curve == "A03" else left+step
                    if not start <= left < right <= end:
                        raise ValueError("Kapasitetspunkt utenfor perioden.")
                    price = point.findtext("procurement_Price.amount")
                    volume = point.findtext("quantity")
                    for timestamp in pd.date_range(left, right, freq="h", inclusive="left"):
                        rows.append((timestamp, direction, float(price) if price is not None else float("nan"),
                                     float(volume) if volume is not None else float("nan")))
    frame = pd.DataFrame(rows, columns=COLUMNS)
    duplicates = int(frame.duplicated().sum())
    frame = frame.drop_duplicates()
    # API-et kan inneholde flere klareringer av samme leveransetime, med
    # forskjellige dokument-ID-er. Ikke gjett at den siste erstatter de andre.
    # Sett bare de berørte timene utenfor analysen; behold resten av bolken.
    conflicting = frame.duplicated(["time_utc", "direction"], keep=False)
    excluded = frame.loc[conflicting].copy()
    frame = validate_capacity(frame.loc[~conflicting])
    frame.attrs["excluded_conflicts"] = excluded.to_dict("records")
    frame.attrs["identical_duplicates_removed"] = duplicates
    return frame, metadata


def validate_capacity(frame):
    frame = frame.copy()
    frame["time_utc"] = pd.to_datetime(frame.time_utc, utc=True)
    if frame.time_utc.isna().any() or frame.time_utc.ne(frame.time_utc.dt.floor("h")).any():
        raise ValueError("Kapasitetstidspunkter må være gyldige hele UTC-timer.")
    frame = frame.drop_duplicates()
    if frame.duplicated(["time_utc", "direction"]).any():
        raise ValueError("Motstridende kapasitetsserier; ikke summer eller velg én vilkårlig.")
    if (frame.volume_mw < 0).any() or frame[["price_eur_mw", "volume_mw"]].isin([float("inf"), -float("inf")]).any().any():
        raise ValueError("Ugyldig kapasitet/pris.")
    return frame.sort_values(["time_utc", "direction"]).reset_index(drop=True)


def download_capacity(cfg, family, offline=False):
    process = PROCESSES[family]
    folder = cfg["raw_root"] / "NO_2" / f"capacity_{family}_A81_A01"
    folder.mkdir(parents=True, exist_ok=True)
    frames, records = [], []
    client = None
    left = cfg["start_ts"]
    while left < cfg["end_ts"]:
        right = min(left + pd.Timedelta(days=cfg["chunk_days"]), cfg["end_ts"])
        offset = 0
        while True:
            stem = f"{left:%Y%m%dT%H%M}_{right:%Y%m%dT%H%M}_{offset}"
            raw, meta = folder / f"{stem}.zip", folder / f"{stem}.json"
            record = dict(family=family, start=left.isoformat(), end=right.isoformat(),
                          process=process, document="A81", contract="A01", area=DOMAIN,
                          offset=offset, downloaded_at=datetime.now(timezone.utc).isoformat())
            count = 0
            try:
                if raw.exists():
                    payload = raw.read_bytes()
                    if meta.exists():
                        record.update(json.loads(meta.read_text(encoding="utf-8")))
                elif meta.exists() and json.loads(meta.read_text(encoding="utf-8")).get("status") == "no_matching_data":
                    records.append(json.loads(meta.read_text(encoding="utf-8")))
                    break
                elif offline:
                    record["status"] = "not_cached"
                    records.append(record)
                    break
                else:
                    if client is None:
                        client = EntsoeRawClient(api_key=get_key(), timeout=45, retry_count=1, retry_delay=3)
                    print(f"Henter kapasitet {family}: {left:%Y-%m-%d}–{right:%Y-%m-%d}", flush=True)
                    payload = request_with_retry(client.query_contracted_reserve_prices_procured_capacity,
                                                "NO_2", start=left, end=right, process_type=process,
                                                type_marketagreement_type="A01", offset=offset)
                    with raw.open("xb") as handle:
                        handle.write(payload)
                    record.update(status="downloaded", path=str(raw.relative_to(ROOT)),
                                  sha256=hashlib.sha256(payload).hexdigest())
                    json_write(meta, record)
                with ZipFile(BytesIO(payload)) as archive:
                    count = sum(n.lower().endswith(".xml") for n in archive.namelist())
                frame, documents = parse_capacity(payload, process)
                excluded = frame.attrs.get("excluded_conflicts", [])
                duplicate_count = frame.attrs.get("identical_duplicates_removed", 0)
                frames.append(frame.loc[(frame.time_utc >= left) & (frame.time_utc < right)])
                record.update(rows=len(frames[-1]), documents=documents, identical_duplicates_removed=duplicate_count)
                if excluded:
                    record.update(status="conflicting_observations_excluded", excluded_conflicts=excluded)
            except NoMatchingDataError:
                record["status"] = "no_matching_data"
                json_write(meta, record)
            except RequestException as exc:
                status = getattr(getattr(exc, "response", None), "status_code", None)
                record.update(status="request_error", http_status=status)
                if status in {401, 403, 429}:
                    raise RuntimeError(f"ENTSO-E HTTP {status}; stoppet uten å logge URL/nøkkel.") from None
            except (ValueError, KeyError) as exc:
                record.update(status="validation_error", detail=str(exc))
            records.append(record)
            if count < 100 or record["status"] not in {"downloaded", "conflicting_observations_excluded"}:
                break
            offset += 100
        left = right
    combined = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS)
    return validate_capacity(combined), records
