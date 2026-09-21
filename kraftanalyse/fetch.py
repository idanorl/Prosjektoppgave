"""Nedlasting med uendrede XML-uttak, metadata og kontrollert parallellitet."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import time

import pandas as pd
from entsoe import EntsoeRawClient
from entsoe.exceptions import NoMatchingDataError
from requests import HTTPError, RequestException

from .config import ROOT, get_key, specifications
from .intervals import clean_intervals, parse_xml


def request_with_retry(method, *args, attempts=3, **kwargs):
    """Begrensede nye forsøk for nettverksfeil/429/5xx, ikke feil parametere."""
    for attempt in range(attempts):
        try:
            return method(*args, **kwargs)
        except RequestException as exc:
            response = getattr(exc, "response", None)
            status = response.status_code if response is not None else None
            if status is not None and status not in {429, 500, 502, 503, 504}:
                raise
            if attempt == attempts - 1:
                raise
            delay = 2 ** (attempt + 1)
            if response is not None:
                try:
                    delay = min(30, max(delay, float(response.headers.get("Retry-After", 0))))
                except ValueError:
                    pass
            print(f"Midlertidig ENTSO-E-feil ({status or 'nettverk'}). Nytt forsøk om {delay:g} s.", flush=True)
            time.sleep(delay)


def json_write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def legacy_load(spec, left, right):
    """Gjenbruk bare komplette, regelmessige kvartersuttak fra prototypen.

    Disse er CSV-kopier, ikke originale XML-filer. Proveniens merkes eksplisitt.
    """
    prefix = {"load_actual": "faktisk_MW", "load_forecast": "prognose_MW"}.get(spec["product"])
    if not prefix:
        return None, None
    l, r = left.tz_convert("Europe/Oslo"), right.tz_convert("Europe/Oslo")
    source = ROOT / "Data" / "entsoe_no2" / f"{prefix}_{l:%Y%m%d}_{r:%Y%m%d}.csv"
    if not source.exists():
        return None, None
    old = pd.read_csv(source, index_col=0)
    old.index = pd.to_datetime(old.index, utc=True)
    expected = pd.date_range(left, right, freq="15min", inclusive="left")
    if old.shape[1] != 1 or not old.index.equals(expected):
        return None, None
    intervals = pd.DataFrame({"start": old.index, "end": old.index + pd.Timedelta(minutes=15),
                              "value": old.iloc[:, 0].to_numpy(), "resolution_s": 900})
    return intervals, source


def fetch_one(cfg, spec, offline=False):
    signature = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:12]
    raw_root = cfg.get("raw_root", ROOT / "Data" / "raw" / "entsoe")
    folder = raw_root / cfg["area"] / f"{spec['column']}_{signature}"
    folder.mkdir(parents=True, exist_ok=True)
    frames, manifest = [], []
    client = None
    left = cfg["start_ts"]
    while left < cfg["end_ts"]:
        right = min(left + pd.Timedelta(days=cfg["chunk_days"]), cfg["end_ts"])
        stem = f"{left:%Y%m%dT%H%M}_{right:%Y%m%dT%H%M}"
        raw, imported, meta = folder / f"{stem}.xml", folder / f"{stem}.csv", folder / f"{stem}.json"
        record = dict(column=spec["column"], start=left.isoformat(), end=right.isoformat(),
                      unit=spec["unit"], source="ENTSO-E", query=spec,
                      downloaded_at=datetime.now(timezone.utc).isoformat())
        try:
            if raw.exists():
                frame = parse_xml(raw.read_text(encoding="utf-8"), spec)
                record.update(json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {})
            elif imported.exists():
                frame = clean_intervals(pd.read_csv(imported))
                record.update(json.loads(meta.read_text(encoding="utf-8")))
            else:
                frame, source = legacy_load(spec, left, right) if cfg.get("allow_legacy", True) else (None, None)
                if frame is not None:
                    frame.to_csv(imported, index=False)
                    record.update(status="legacy_csv", path=str(imported.relative_to(ROOT)),
                                  original_path=str(source.relative_to(ROOT)),
                                  resolution_basis="15 min inferred from complete regular legacy CSV; original XML unavailable",
                                  sha256=hashlib.sha256(imported.read_bytes()).hexdigest())
                    json_write(meta, record)
                elif meta.exists() and json.loads(meta.read_text(encoding="utf-8")).get("status") == "no_matching_data":
                    record.update(json.loads(meta.read_text(encoding="utf-8")))
                    manifest.append(record)
                    left = right
                    continue
                elif offline:
                    record["status"] = "not_cached"
                    manifest.append(record)
                    left = right
                    continue
                else:
                    if client is None:
                        client = EntsoeRawClient(api_key=get_key(), timeout=45, retry_count=1, retry_delay=3)
                    print(f"Henter {spec['column']}: {left:%Y-%m-%d}–{right:%Y-%m-%d}", flush=True)
                    text = request_with_retry(getattr(client, spec["method"]), *spec["args"], start=left, end=right, **spec["kwargs"])
                    # Skriv kun første uttak. Oppdaterte rådata krever ny snapshot-mappe.
                    with raw.open("x", encoding="utf-8") as handle:
                        handle.write(text)
                    record.update(status="downloaded", path=str(raw.relative_to(ROOT)),
                                  sha256=hashlib.sha256(raw.read_bytes()).hexdigest())
                    json_write(meta, record)
                    frame = parse_xml(text, spec)
            # Døgn-/ukeprodukter kan returnere data utenfor forespurt intervall.
            frame = frame.loc[(frame.end > left) & (frame.start < right)].copy()
            frame["start"] = frame.start.clip(lower=left)
            frame["end"] = frame.end.clip(upper=right)
            frames.append(frame)
            record["rows"] = len(frame)
        except NoMatchingDataError:
            record["status"] = "no_matching_data"
            json_write(meta, record)
        except HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            # URL-er fra Requests kan inneholde nøkkelen. Ikke logg unntaksteksten.
            if status in {401, 403, 429}:
                raise RuntimeError(f"ENTSO-E HTTP {status}: tilgang eller rategrense; innhenting avbrutt.") from None
            record.update(status="http_error", http_status=status)
        except RequestException:
            record.update(status="network_error")
        except (ValueError, KeyError) as exc:
            record.update(status="validation_error", detail=str(exc))
        manifest.append(record)
        json_write(folder / "latest_attempt.json", manifest)
        left = right
    empty = pd.DataFrame(columns=["start", "end", "value", "resolution_s"])
    combined = clean_intervals(pd.concat(frames, ignore_index=True) if frames else empty)
    return spec, combined, manifest


def fetch_all(cfg, offline=False, workers=3):
    specs = specifications(cfg)
    results = []
    with ThreadPoolExecutor(max_workers=workers) as executor:
        jobs = [executor.submit(fetch_one, cfg, spec, offline) for spec in specs]
        for job in jobs:
            results.append(job.result())
    json_write(cfg["output"] / "tables" / "download_manifest.json", [r for _, _, rows in results for r in rows])
    return results
