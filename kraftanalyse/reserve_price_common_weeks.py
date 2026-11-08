"""Common observed ISO-week-number comparison; preserves original full samples.
Run: python -m kraftanalyse.reserve_price_common_weeks
Boundary weeks whose ISO year differs from their Monday calendar year are
excluded from the common sample to avoid duplicate week 1 within a calendar year.
"""
import hashlib
import numpy as np
import pandas as pd
from .reserve_price_distributions import SOURCE, OUT, TZ


def stats(x):
    return dict(n=len(x),mean=x.mean(),median=x.median(),p90=x.quantile(.9),p95=x.quantile(.95),max=x.max())


def run():
    original=OUT/'no2_reserve_price_distribution_summary_2024_2026.csv'
    hashes={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in (SOURCE,original)}
    data=pd.read_csv(SOURCE)
    dates=pd.to_datetime(data.week_start,utc=True).dt.tz_convert(TZ)
    iso=dates.dt.isocalendar()
    data['calendar_year']=dates.dt.year
    data['iso_year']=iso.year
    data['iso_week']=iso.week
    prior=pd.read_csv(original)
    rows=[]
    for product,direction in [('mFRR','Up'),('mFRR','Down'),('aFRR','Up'),('aFRR','Down')]:
        col=f'{product.lower()}_{direction.lower()}_price'
        valid=data.loc[data.calendar_year.eq(data.iso_year)&data[col].notna()]
        common=sorted(set.intersection(*(set(valid.loc[valid.calendar_year.eq(y),'iso_week']) for y in (2024,2025,2026))))
        assert common
        for year in (2024,2025,2026):
            full=data.loc[data.calendar_year.eq(year),col].dropna()
            subset=valid.loc[valid.calendar_year.eq(year)&valid.iso_week.isin(common)]
            assert len(subset)==len(common) and subset.iso_week.is_unique
            baseline=prior.loc[prior['product'].eq(product)&prior.direction.eq(direction)&prior.year.eq(year)].iloc[0]
            row=dict(product=product,direction=direction,year=year,common_iso_weeks=','.join(map(str,common)),excluded_within_range=','.join(str(w) for w in range(min(common),max(common)+1) if w not in common),unit='EUR/MW/h',common_year_basis='Monday calendar year = ISO year; intersect observed ISO week numbers')
            for key,value in stats(full).items():
                assert np.isclose(value,baseline[key])
                row['full_'+key]=value
            for key,value in stats(subset[col]).items():row['common_'+key]=value
            rows.append(row)
    result=pd.DataFrame(rows)
    result.to_csv(OUT/'no2_reserve_price_common_weeks_comparison_2024_2026.csv',index=False)
    assert hashes=={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in hashes}
    print(result.drop(columns=['unit','common_year_basis','common_iso_weeks','excluded_within_range']).round(3).to_string(index=False))
    print(result[['product','direction','common_iso_weeks']].drop_duplicates().to_string(index=False))


if __name__=='__main__':run()
