"""Two offline exploratory figures. Reads existing intervals; writes outputs only."""
import hashlib
from io import BytesIO
import json
from zoneinfo import ZoneInfo
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd
from .config import ROOT
from .intervals import clean_intervals

TZ='Europe/Berlin'  # Same calendar/DST rules as Europe/Oslo in 2024–2025.
START=pd.Timestamp('2024-01-01',tz=TZ)
END=pd.Timestamp('2026-01-01',tz=TZ)
OUTPUT=ROOT/'outputs/germany_no2_exploratory_2024_2025'
NO2_DA=ROOT/'Data/interim/hourly_2024_2025/da_price_no2_eur_mwh_intervals.csv'
NO2=ROOT/'Data/processed/hourly_2024_2025/combined_hourly_2024_2025.csv'
DE_DA=ROOT/'Data/processed/germany/20261015T134701878104Z/day_ahead_de_lu.csv'
DE_CAP=[ROOT/f'Data/processed/germany/capacity_prices_{year}/{snapshot}/tennet_capacity_prices_{year}.csv'
        for year,snapshot in [(2024,'20261016T114418848167Z'),(2025,'20261016T120306010436Z')]]
META=ROOT/'outputs/hourly_2024_2025/tables/column_sources.json'


def weekly(frame,start=START,end=END):
    """Integrate interval/week overlap; require 100% of a full calendar week.

    Overlap allocation does not change source product boundaries. Flagged
    intervals remain flagged and are counted in every week they contribute to.
    """
    data=clean_intervals(frame)
    boundaries=pd.date_range(start,end+pd.DateOffset(days=7),freq='W-MON',tz=TZ)
    rows=[]
    for left,right in zip(boundaries[:-1],boundaries[1:]):
        if left>=end:
            break
        lu,ru=left.tz_convert('UTC'),right.tz_convert('UTC')
        clipped_end=min(ru,end.tz_convert('UTC'))
        part=data[(data.start<clipped_end)&(data.end>lu)].copy()
        seconds=(part.end.clip(upper=clipped_end)-part.start.clip(lower=lu)).dt.total_seconds()
        valid=part.value.notna()
        covered=seconds[valid].sum()
        expected=(ru-lu).total_seconds()
        observed=(part.loc[valid,'value']*seconds[valid]).sum()/covered if covered else np.nan
        full=bool(np.isclose(covered,expected) and right<=end)
        flags=part.get('quality_flag',pd.Series('ok',index=part.index)).ne('ok') & valid
        rows.append(dict(week_start_local=left.isoformat(),week_end_local=right.isoformat(),
            observed_mean=observed,weekly_price=observed if full else np.nan,
            covered_hours=covered/3600,expected_hours=expected/3600,
            coverage_fraction=covered/expected,full_week=full,
            partial_calendar_boundary=right>end,flagged_source_intervals=int(flags.sum())))
    return pd.DataFrame(rows)


def run(figures_only=False):
    paths=[NO2_DA,NO2,DE_DA,*DE_CAP,META]
    hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    meta=json.loads(META.read_text())
    assert meta['mfrr_up_price_eur_mw']['product']=='mFRR CM Up'
    assert meta['mfrr_up_price_eur_mw']['unit']=='EUR/MW per delivery hour'
    assert meta['da_price_no2_eur_mwh']['unit']=='EUR/MWh'
    no2_da=pd.read_csv(NO2_DA)[['start','end','value']]
    de_da=pd.read_csv(DE_DA)
    assert de_da.unit.eq('EUR/MWh').all()
    de_da=de_da.rename(columns={'delivery_start_utc':'start','delivery_end_utc':'end','price_eur_mwh':'value'})[['start','end','value']]
    no2=pd.read_csv(NO2,usecols=['time_utc','mfrr_up_price_eur_mw'])
    no2['start']=pd.to_datetime(no2.time_utc,utc=True)
    no2['end']=no2.start+pd.Timedelta('1h')
    no2=no2.rename(columns={'mfrr_up_price_eur_mw':'value'})[['start','end','value']]
    de_cap=pd.concat([pd.read_csv(p) for p in DE_CAP],ignore_index=True)
    de_cap=de_cap[(de_cap['product']=='mFRR')&(de_cap.direction=='Up')].copy()
    assert de_cap.price_unit.eq('EUR/MW/h').all()
    assert de_cap.control_area_eic.eq('10YDE-EON------1').all()
    assert de_cap.business_type.eq('B95').all() and de_cap.price_category.eq('A06').all()
    de_cap=de_cap.rename(columns={'delivery_start_utc':'start','delivery_end_utc':'end','price':'value'})[['start','end','value','quality_flag']]
    series={'day_ahead_no2':(no2_da,[NO2_DA],'EUR/MWh'),
            'day_ahead_de_lu':(de_da,[DE_DA],'EUR/MWh'),
            'mfrr_up_no2':(no2,[NO2],'EUR/MW per delivery hour'),
            'mfrr_up_tennet':(de_cap,DE_CAP,'EUR/MW/h')}
    weekly_data={};quality=[]
    for name,(frame,sources,unit) in series.items():
        frame=clean_intervals(frame)
        frame=frame[(frame.start<END.tz_convert('UTC'))&(frame.end>START.tz_convert('UTC'))]
        w=weekly(frame);weekly_data[name]=w
        valid=frame.dropna(subset=['value'])
        quality.append(dict(series=name,source_files=';'.join(str(p.relative_to(ROOT)) for p in sources),
            first_observation_start=valid.start.min(),last_observation_end=valid.end.max(),source_unit=unit,
            plotted_weeks=int(w.full_week.sum()),missing_weeks=int((w.covered_hours==0).sum()),
            partial_weeks=int(((w.covered_hours>0)&~w.full_week).sum()),
            boundary_partial_weeks=int(w.partial_calendar_boundary.sum()),
            flagged_source_intervals=int(valid.get('quality_flag',pd.Series('ok',index=valid.index)).ne('ok').sum()),
            aggregation='Duration-weighted interval overlap, local Monday–Monday; plot only 100% complete weeks'))
    OUTPUT.mkdir(parents=True,exist_ok=True)
    for number,kind,keys,labels,title,ylabel in [
        (1,'day_ahead',['day_ahead_no2','day_ahead_de_lu'],['NO2','DE-LU'],
         'Day-ahead electricity prices in NO2 and DE-LU, 2024–2025','Day-ahead price [EUR/MWh]'),
        (2,'mfrr_up',['mfrr_up_no2','mfrr_up_tennet'],['NO2 mFRR CM Up','Germany (TenneT) mFRR capacity Up'],
         'mFRR upward reserve capacity prices in NO2 and Germany, 2024–2025','mFRR capacity price [EUR/MW/h]')]:
        combined=weekly_data[keys[0]][['week_start_local','week_end_local']].copy()
        fig,ax=plt.subplots(figsize=(12,4.5))
        for key,label,color in zip(keys,labels,['#286887','#b56838']):
            w=weekly_data[key]
            for col in w.columns.difference(['week_start_local','week_end_local']):
                combined[f'{key}_{col}']=w[col]
            dates=pd.to_datetime(w.week_start_local,utc=True).dt.tz_convert(TZ)
            # Display only: fill single missing weeks bracketed by observations.
            # Analytical weekly values remain untouched; longer/edge gaps remain.
            observed=w.weekly_price
            isolated=observed.isna() & observed.shift(1).notna() & observed.shift(-1).notna()
            display=observed.copy()
            display.loc[isolated]=observed.interpolate(method='linear',limit_area='inside').loc[isolated]
            missing=observed.isna()
            runs=missing.groupby(missing.ne(missing.shift()).cumsum()).sum()
            print(f'{key}: {int(isolated.sum())} isolated plotting gaps filled; '
                  f'long missing runs retained: {runs[runs>1].tolist()}')
            ax.plot(dates,display,label=label,color=color,linewidth=1.6)
        if not figures_only:
            combined.to_csv(OUTPUT/f'weekly_{kind}_no2_de_2024_2025.csv',index=False)
        ax.set(title=title,ylabel=ylabel,xlim=(START,END),xlabel='Month')
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3,tz=ZoneInfo(TZ)))
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%b\n%Y',tz=ZoneInfo(TZ)))
        ax.grid(alpha=.18);ax.spines[['top','right']].set_visible(False)
        ax.legend(frameon=False);fig.tight_layout()
        for suffix in ['png','pdf']:
            buffer=BytesIO()
            fig.savefig(buffer,format=suffix,dpi=220,bbox_inches='tight')
            (OUTPUT/f'figure_{number}_{kind}_no2_de_2024_2025.{suffix}').write_bytes(buffer.getvalue())
        plt.close(fig)
    if not figures_only:
        pd.DataFrame(quality).to_csv(OUTPUT/'source_coverage_qa.csv',index=False)
    assert hashes=={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    if not figures_only:
        (OUTPUT/'input_manifest.json').write_text(json.dumps(hashes,indent=2),encoding='utf-8')
    print(pd.DataFrame(quality).to_string(index=False))
    print('Outputs:',OUTPUT)


if __name__=='__main__':
    run()
