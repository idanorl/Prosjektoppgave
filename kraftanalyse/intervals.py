"""Les eksplisitte XML-intervaller og aggreger med tidsvekting, uten gapfylling."""
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd


def parse_xml(text, spec):
    root = ET.fromstring(text)
    for node in root.iter():
        node.tag = node.tag.split("}")[-1]
    if spec.get("expected_domain"):
        domains = {n.text for n in root.iter() if n.tag.endswith("Domain.mRID")}
        if domains != {spec["expected_domain"]}:
            raise ValueError("XML-domene samsvarer ikke med valgt geografi.")
    rows = []
    for ts in root.findall(".//TimeSeries"):
        # outBiddingZone i produksjonsserier beskriver forbruk/pumping.
        if spec["method"] == "query_generation" and ts.find("outBiddingZone_Domain.mRID") is not None:
            continue
        psr = ts.findtext(".//psrType")
        if spec["kwargs"].get("psr_type") and psr != spec["kwargs"]["psr_type"]:
            raise ValueError("Produksjonstypen i XML samsvarer ikke med forespørselen.")
        if spec["unit"] == "EUR/MWh":
            unit = ts.findtext("currency_Unit.name", "") + "/" + ts.findtext("price_Measure_Unit.name", "")
            unit = unit.replace("MWH", "MWh")
            field = "price.amount"
        else:
            unit = ts.findtext("quantity_Measure_Unit.name", "").replace("MAW", "MW").replace("MWH", "MWh")
            field = "quantity"
        if unit != spec["unit"]:
            raise ValueError(f"Uventet enhet for {spec['column']}: {unit!r}; forventet {spec['unit']}")
        curve = ts.findtext("curveType", "A01")
        if curve not in {"A01", "A03"}:
            raise ValueError(f"Kurvetype {curve} støttes ikke; rådata beholdes.")
        for period in ts.findall("Period"):
            begin = pd.Timestamp(period.findtext("timeInterval/start"))
            stop = pd.Timestamp(period.findtext("timeInterval/end"))
            step = pd.Timedelta(period.findtext("resolution"))
            if begin.tzinfo is None or stop.tzinfo is None or step <= pd.Timedelta(0):
                raise ValueError("Ugyldig tidsintervall i XML.")
            points = sorted((int(p.findtext("position")), p.findtext(field)) for p in period.findall("Point"))
            if len({p[0] for p in points}) != len(points):
                raise ValueError("Dupliserte posisjoner i XML.")
            for i, (pos, value) in enumerate(points):
                start = begin + (pos - 1) * step
                # A03 er trinnkurve: gyldig til neste eksplisitte punkt.
                end = min(stop, begin + (points[i + 1][0] - 1) * step) if curve == "A03" and i + 1 < len(points) else (stop if curve == "A03" else start + step)
                if not begin <= start < end <= stop:
                    raise ValueError("Punkt utenfor oppgitt periode.")
                rows.append((start, end, float(value) if value is not None else np.nan, step.total_seconds()))
    return clean_intervals(pd.DataFrame(rows, columns=["start", "end", "value", "resolution_s"]))


def clean_intervals(frame):
    frame = frame.copy()
    for col in ["start", "end"]:
        frame[col] = pd.to_datetime(frame[col], utc=True)
    frame["value"] = pd.to_numeric(frame["value"], errors="raise")
    if np.isinf(frame["value"]).any():
        raise ValueError("Uendelige verdier i datasettet.")
    frame = frame.drop_duplicates().sort_values(["start", "end"]).reset_index(drop=True)
    if (frame["end"] <= frame["start"]).any():
        raise ValueError("Intervaller må ha positiv lengde.")
    if len(frame) > 1 and (frame["start"].iloc[1:].reset_index(drop=True) < frame["end"].iloc[:-1].reset_index(drop=True)).any():
        raise ValueError("Overlappende eller motstridende intervaller; må avklares før analyse.")
    return frame


def aggregate(frame, start, end, freq="1h", kind="mean"):
    """Kun komplette analyseintervaller. MWh summeres, MW/priser tidsvektes.

    Grovere målinger kan ikke nedskaleres til finere analyseintervaller.
    For A03 brukes den oppgitte grunnoppløsningen, ikke trinnets lengde.
    """
    step = pd.Timedelta(freq)
    if start.value % step.value or end.value % step.value:
        raise ValueError("Analyseperioden må være justert til tidsoppløsningen.")
    index = pd.date_range(start, end, freq=freq, inclusive="left")
    total = np.zeros(len(index))
    covered = np.zeros(len(index))
    for row in frame.itertuples(index=False):
        resolution = getattr(row, "resolution_s", (row.end-row.start).total_seconds())
        if pd.isna(row.value) or resolution > step.total_seconds():
            continue
        left, right = max(row.start, start), min(row.end, end)
        while left < right:
            i = int((left - start) // step)
            boundary = min(right, start + (i + 1) * step)
            seconds = (boundary - left).total_seconds()
            total[i] += row.value * (seconds if kind == "mean" else seconds / (row.end-row.start).total_seconds())
            covered[i] += seconds
            left = boundary
    values = total / step.total_seconds() if kind == "mean" else total
    values[~np.isclose(covered, step.total_seconds())] = np.nan
    return pd.Series(values, index=index)
