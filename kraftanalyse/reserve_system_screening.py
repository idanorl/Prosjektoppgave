"""Descriptive system-condition screening; existing weekly data only.
Run: python -m kraftanalyse.reserve_system_screening
Wind uses processed 2025 and Jan–early September 2026 onshore data only.
Classification: annual n>=20; weak if all eligible annual |rho|<.3;
stable if >=2 eligible years, >=2 rho>=.3 (or <=-.3), no opposite
annual rho beyond .1 and no opposite Pearson beyond .1. Otherwise unstable.
Single-year evidence is labelled unstable with insufficient-year flag.
These cutoffs are transparent descriptive choices, not significance tests.
"""
import hashlib
import numpy as np
import pandas as pd
from .reserve_price_distributions import SOURCE, OUT, TZ, ROOT
WIND=ROOT/'Data/processed/wind_actual_no2_2025_hourly.csv'
WIND26=ROOT/'Data/processed/NO_2_2025-09-06_2026-09-06_1h/system_state.csv'


def read(path):
    frame=pd.read_csv(path)
    frame.index=pd.DatetimeIndex(pd.to_datetime(frame.pop('week_start'),utc=True).dt.tz_convert(TZ))
    assert frame.index.is_unique
    return frame


def coefficients(pair):
    if len(pair)<3 or pair.iloc[:,0].nunique()<2 or pair.iloc[:,1].nunique()<2:return np.nan,np.nan
    return pair.iloc[:,0].corr(pair.iloc[:,1]),pair.iloc[:,0].rank().corr(pair.iloc[:,1].rank())


def run():
    hashes={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in (SOURCE,WIND,WIND26)}
    data=read(SOURCE)
    w25=pd.read_csv(WIND,index_col=0);w25.index=pd.to_datetime(w25.index,utc=True).tz_convert(TZ)
    w26=pd.read_csv(WIND26,index_col=0);w26.index=pd.to_datetime(w26.index,utc=True).tz_convert(TZ)
    assert w26.area.eq('NO_2').all()
    wind=pd.concat([w25.wind_actual_MW,w26.loc[w26.index.year==2026,'wind_actual_MW']])
    assert wind.index.is_unique
    grouped=wind.resample('W-MON',label='left',closed='left')
    weekly=grouped.mean();ends=weekly.index+pd.DateOffset(weeks=1)
    hours=pd.Series((ends.tz_convert('UTC')-weekly.index.tz_convert('UTC')).total_seconds()/3600,index=weekly.index)
    weekly=weekly.where(grouped.count()/hours>=.95)
    # Full local calendar weeks only; no boundary extrapolation.
    weekly=weekly.loc[(weekly.index>=wind.index.min())&(ends<=wind.index.max()+pd.Timedelta(hours=1))]
    data['onshore_wind_mw']=weekly.reindex(data.index)
    data['load_net_of_onshore_wind_mw']=data.no2_load-data.onshore_wind_mw
    rows=[];comparison=[]
    variables=['no2_load','no2_day_ahead_price','hydbal','onshore_wind_mw','procured_volume','load_net_of_onshore_wind_mw']
    for product,direction in [('mFRR','Up'),('mFRR','Down'),('aFRR','Up'),('aFRR','Down')]:
        key=f'{product.lower()}_{direction.lower()}';price=key+'_price'
        frame=data.copy();frame['procured_volume']=frame[key+'_procured_volume']
        for period,year in [('2024_2026_all',None),('2024',2024),('2025',2025),('2026_partial',2026)]:
            sub=frame if year is None else frame[frame.index.year==year]
            for variable in variables:
                pair=sub[[price,variable]].dropna();r,rho=coefficients(pair)
                rows.append(dict(product=product,direction=direction,variable=variable,period=period,n=len(pair),pearson_r=r,spearman_rho=rho))
            # Identical observed rows across all three comparisons, never separate dropna.
            matched=sub[[price,'no2_load','onshore_wind_mw','load_net_of_onshore_wind_mw']].dropna()
            for variable in ['no2_load','onshore_wind_mw','load_net_of_onshore_wind_mw']:
                r,rho=coefficients(matched[[price,variable]])
                comparison.append(dict(product=product,direction=direction,variable=variable,period=period,n=len(matched),pearson_r=r,spearman_rho=rho,first_week=str(matched.index.min()) if len(matched) else '',last_week=str(matched.index.max()) if len(matched) else ''))
    result=pd.DataFrame(rows);summary=[]
    for keys,g in result.groupby(['product','direction','variable'],sort=False):
        annual=g[(g.period!='2024_2026_all')&g.n.ge(20)&g.spearman_rho.notna()]
        rho=annual.spearman_rho;r=annual.pearson_r
        if len(annual)<2:label='unstable/sign-changing';reason='insufficient years to assess stability'
        elif rho.abs().lt(.3).all():label='weak';reason='all eligible annual absolute rho < 0.30'
        elif rho.ge(.3).sum()>=2 and rho.ge(-.1).all() and r.ge(-.1).all():label='relatively stable positive';reason='consistent annual direction with >=2 moderate rank associations'
        elif rho.le(-.3).sum()>=2 and rho.le(.1).all() and r.le(.1).all():label='relatively stable negative';reason='consistent annual direction with >=2 moderate rank associations'
        else:label='unstable/sign-changing';reason='annual strength or sign varies'
        pooled=g[g.period=='2024_2026_all'].iloc[0]
        summary.append(dict(zip(['product','direction','variable'],keys),classification=label,reason=reason,eligible_years=len(annual),pooled_n=pooled.n,pooled_pearson_r=pooled.pearson_r,pooled_spearman_rho=pooled.spearman_rho,annual_rho_min=rho.min(),annual_rho_max=rho.max(),rule='annual n>=20; moderate |rho|>=0.30; opposite-sign tolerance 0.10'))
    for name,table in [('correlations',result),('stability',pd.DataFrame(summary)),('matched_load_wind_comparison',pd.DataFrame(comparison))]:
        table.to_csv(OUT/f'no2_reserve_system_{name}_2024_2026.csv',index=False)
    assert hashes=={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in hashes}
    assert pd.DataFrame(comparison).groupby(['product','direction','period']).n.nunique().eq(1).all()
    print(result[result.variable.isin(['no2_load','no2_day_ahead_price','hydbal'])].round(3).to_string(index=False))
    print(pd.DataFrame(comparison).query("period == '2025'").round(3).to_string(index=False))
    print(pd.DataFrame(summary)[['product','direction','variable','classification']].to_string(index=False))


if __name__=='__main__':run()
