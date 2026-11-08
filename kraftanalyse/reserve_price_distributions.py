"""Observed weekly NO2 capacity-price distributions by local week-start year.
Run: python -m kraftanalyse.reserve_price_distributions
Sample std (ddof=1); linearly interpolated sample quantiles. No data filling.
2026 is partial; annual samples have different seasonal coverage.
"""
import hashlib
import json
import numpy as np
import pandas as pd
from .no2_mfrr_afrr_comparison import SOURCE, OUT, ROOT, TZ, START, END, plt, style, save


def run():
    digest=hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    data=pd.read_csv(SOURCE)
    dates=pd.to_datetime(data.week_start,utc=True).dt.tz_convert(TZ)
    assert dates.is_unique and dates.is_monotonic_increasing
    assert dates.ge(START).all() and (dates+pd.DateOffset(weeks=1)).le(END).all()
    data['calendar_year']=dates.dt.year
    meta=json.loads((ROOT/'outputs/hourly_2024_2025/tables/column_sources.json').read_text())
    fig,axes=plt.subplots(2,2,figsize=(11,7),sharey=True)
    rows=[]
    colors=['#286887','#b56838','#239b76']
    rng=np.random.default_rng(2025)
    for ax,(product,direction) in zip(axes.flat,[('mFRR','Up'),('mFRR','Down'),('aFRR','Up'),('aFRR','Down')]):
        col=f'{product.lower()}_{direction.lower()}_price'
        info=meta[col+'_eur_mw']
        assert info['area']=='NO2' and info['product']==f'{product} CM {direction}' and info['unit']=='EUR/MW per delivery hour'
        samples=[]
        for year in (2024,2025,2026):
            values=data.loc[data.calendar_year.eq(year),col].dropna()
            assert np.isfinite(values).all()
            samples.append(values)
            row=dict(product=product,direction=direction,year=year,n=len(values),mean=values.mean(),median=values.median(),std=values.std(ddof=1))
            row.update({f'p{q}':values.quantile(q/100,interpolation='linear') for q in (10,25,75,90,95)})
            row.update(max=values.max(),unit='EUR/MW/h',partial_year=year==2026,year_basis='local week-start calendar year')
            rows.append(row)
        # All weeks are drawn; whiskers are 1.5 IQR. Fliers are not duplicated.
        boxes=ax.boxplot(samples,positions=[1,2,3],widths=.48,patch_artist=True,showfliers=False,medianprops=dict(color='black',linewidth=1.4))
        for i,(values,color,box) in enumerate(zip(samples,colors,boxes['boxes']),1):
            box.set(facecolor=color,alpha=.25)
            ax.scatter(i+rng.uniform(-.12,.12,len(values)),values,s=16,color=color,alpha=.65,zorder=3)
        ax.set_xticks([1,2,3],[f'{y}{" (partial)" if y==2026 else ""}\nn={len(v)}' for y,v in zip((2024,2025,2026),samples)])
        ax.set_title(f'{product} CM {direction}',loc='left')
        ax.set_ylabel('Weekly capacity price [EUR/MW/h]');style(ax)
        ax.xaxis.grid(False)
    fig.suptitle('NO2 weekly reserve capacity price distributions, 2024–2026')
    fig.tight_layout(rect=(0,0,1,.96))
    save(fig,'figure_no2_reserve_price_distributions_2024_2026')
    summary=pd.DataFrame(rows)
    summary.to_csv(OUT/'no2_reserve_price_distribution_summary_2024_2026.csv',index=False)
    assert summary.n.sum()==data[[f'{p}_{d}_price' for p in ('mfrr','afrr') for d in ('up','down')]].count().sum()
    assert hashlib.sha256(SOURCE.read_bytes()).hexdigest()==digest
    print(summary.to_string(index=False))


if __name__=='__main__':run()
