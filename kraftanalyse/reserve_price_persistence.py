"""Calendar-week lag correlations and descriptive tertile transitions; no model.
Run: python -m kraftanalyse.reserve_price_persistence
Pearson ACF-style estimates use pairwise-complete lagged samples, not the
fixed-denominator classical ACF estimator. Spearman uses ranks of each pair.
Pooled thresholds are exact sample tertiles (linear interpolation), fixed
across years per product. Missing weeks are never bridged. Annual lag-1 pairs
must have both endpoints in the same local week-start calendar year.
"""
import hashlib
import numpy as np
import pandas as pd
from .reserve_price_distributions import SOURCE, OUT, TZ, START, END, plt, style, save

STATES=['Low','Medium','High']


def run():
    digest=hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    data=pd.read_csv(SOURCE)
    dates=pd.to_datetime(data.pop('week_start'),utc=True).dt.tz_convert(TZ)
    data.index=pd.DatetimeIndex(dates)
    assert data.index.is_unique and data.index.dayofweek.min()==data.index.dayofweek.max()==0
    assert (data.index>=START).all() and (data.index+pd.DateOffset(weeks=1)<=END).all()
    # Reindex before shift: one row is exactly one local calendar week, including DST.
    grid=pd.date_range(data.index.min(),data.index.max(),freq='W-MON')
    data=data.reindex(grid)
    correlations=[]; thresholds=[]; transitions=[]
    fig,axes=plt.subplots(2,2,sharex=True,sharey=True,figsize=(10,6.5))
    for ax,(product,direction) in zip(axes.flat,[('mFRR','Up'),('mFRR','Down'),('aFRR','Up'),('aFRR','Down')]):
        price=data[f'{product.lower()}_{direction.lower()}_price']
        pooled=[]
        for lag in range(1,9):
            pairs=pd.concat([price.shift(lag).rename('previous'),price.rename('current')],axis=1).dropna()
            groups=[('2024_2026_all',pairs)]
            if lag==1:
                for year in (2024,2025,2026):
                    prev_year=(pairs.index-pd.DateOffset(weeks=lag)).year
                    groups.append((str(year) if year!=2026 else '2026_partial',pairs[(pairs.index.year==year)&(prev_year==year)]))
            for period,pair in groups:
                enough=len(pair)>=3 and pair.previous.nunique()>1 and pair.current.nunique()>1
                r=pair.previous.corr(pair.current) if enough else np.nan
                rho=pair.previous.rank().corr(pair.current.rank()) if enough else np.nan
                correlations.append(dict(product=product,direction=direction,period=period,lag_weeks=lag,n=len(pair),pearson_r=r,spearman_rho=rho))
                if period=='2024_2026_all':pooled.append(r)
        ax.vlines(range(1,9),0,pooled,color='#286887',lw=2)
        ax.plot(range(1,9),pooled,'o',color='#286887',ms=5)
        ax.axhline(0,color='gray',lw=.8);ax.set_ylim(-1,1);ax.set_xticks(range(1,9))
        ax.set(title=f'{product} CM {direction}',xlabel='Lag [weeks]',ylabel='Pearson lag correlation');style(ax)
        q1,q2=price.quantile([1/3,2/3])
        state=pd.Series(pd.NA,index=grid,dtype='string')
        state.loc[price.lt(q1)]='Low'
        state.loc[price.ge(q1)&price.lt(q2)]='Medium'
        state.loc[price.ge(q2)]='High'
        thresholds.append(dict(product=product,direction=direction,n=int(price.count()),q33_333=q1,q66_667=q2,unit='EUR/MW/h',low_n=int(state.eq('Low').sum()),medium_n=int(state.eq('Medium').sum()),high_n=int(state.eq('High').sum()),rule='Low < q1; q1 <= Medium < q2; High >= q2'))
        pairs=pd.concat([state.shift(1).rename('from_state'),state.rename('to_state')],axis=1).dropna()
        counts=pd.crosstab(pairs.from_state,pairs.to_state).reindex(index=STATES,columns=STATES,fill_value=0)
        assert counts.to_numpy().sum()==len(pairs)
        for a in STATES:
            n=int(counts.loc[a].sum())
            for b in STATES:
                transitions.append(dict(product=product,direction=direction,from_state=a,to_state=b,count=int(counts.loc[a,b]),from_state_n=n,total_transitions=len(pairs),probability=counts.loc[a,b]/n if n else np.nan))
        print(product,direction,'thresholds',round(q1,3),round(q2,3),'transitions',len(pairs))
        print(counts.div(counts.sum(axis=1).replace(0,np.nan),axis=0).round(3).to_string())
    fig.suptitle('Weekly NO2 reserve capacity price persistence, 2024–2026')
    save(fig,'figure_no2_reserve_price_persistence_2024_2026')
    for name,rows in [('lag_correlations',correlations),('state_thresholds',thresholds),('state_transitions',transitions)]:
        pd.DataFrame(rows).to_csv(OUT/f'no2_reserve_price_{name}_2024_2026.csv',index=False)
    assert digest==hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    result=pd.DataFrame(correlations)
    print(result[result.lag_weeks.eq(1)].round(3).to_string(index=False))


if __name__=='__main__':run()
