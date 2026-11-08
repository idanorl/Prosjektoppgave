"""Offline weekly NO2 procured-capacity price/volume dependence.
Run: python -m kraftanalyse.reserve_price_volume
Global volume tertiles use all observed volumes per product; prices are paired
only afterwards. Missing observations are never filled. Calendar year uses
local Monday date; 2026 is partial. All observations appear in the figures.
"""
import hashlib,json
import numpy as np
import pandas as pd
from .reserve_price_distributions import SOURCE,OUT,ROOT,TZ,plt,style,save


def run():
    digest=hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    data=pd.read_csv(SOURCE);dates=pd.to_datetime(data.week_start,utc=True).dt.tz_convert(TZ)
    assert dates.is_unique and dates.is_monotonic_increasing
    data['calendar_year']=dates.dt.year
    meta=json.loads((ROOT/'outputs/hourly_2024_2025/tables/column_sources.json').read_text())
    corr=[];volumes=[];conditional=[]
    f1,a1=plt.subplots(2,2,figsize=(11,8));f2,a2=plt.subplots(2,2,figsize=(11,8),sharey=True)
    colors=['#286887','#b56838','#239b76'];rng=np.random.default_rng(2026)
    for ax,bx,(product,direction) in zip(a1.flat,a2.flat,[('mFRR','Up'),('mFRR','Down'),('aFRR','Up'),('aFRR','Down')]):
        key=f'{product.lower()}_{direction.lower()}';p=key+'_price';v=key+'_procured_volume'
        for field,unit in [('volume_mw','MW'),('price_eur_mw','EUR/MW per delivery hour')]:
            m=meta[key+'_'+field];assert m['area']=='NO2' and m['unit']==unit and m['product']==f'{product} CM {direction}'
        assert data[v].dropna().ge(0).all()
        q1,q2=data[v].quantile([1/3,2/3]);assert q1<q2
        paired=data.dropna(subset=[p,v]).copy()
        paired['volume_state']=np.where(paired[v]<q1,'Low',np.where(paired[v]<q2,'Medium','High'))
        groups=[('2024_2026_all',data)]+[(str(y) if y!=2026 else '2026_partial',data[data.calendar_year.eq(y)]) for y in (2024,2025,2026)]
        for period,sub in groups:
            pair=sub.dropna(subset=[p,v]);x,y=pair[v],pair[p]
            enough=len(pair)>=3 and x.nunique()>1 and y.nunique()>1
            corr.append(dict(product=product,direction=direction,period=period,n=len(pair),pearson_r=x.corr(y) if enough else np.nan,spearman_rho=x.rank().corr(y.rank()) if enough else np.nan,first_week=pair.week_start.min(),last_week=pair.week_start.max()))
            x=sub[v].dropna()
            volumes.append(dict(product=product,direction=direction,period=period,n=len(x),mean=x.mean(),median=x.median(),p10=x.quantile(.1),p90=x.quantile(.9),min=x.min(),max=x.max(),unit='MW'))
        for year,color in zip((2024,2025,2026),colors):
            sub=paired[paired.calendar_year.eq(year)]
            ax.scatter(sub[v],sub[p],s=23,alpha=.7,color=color,label=str(year)+(' partial' if year==2026 else ''))
        total=corr[-4]
        ax.set(title=f'{product} CM {direction}',xlabel='Weekly mean procured capacity [MW]',ylabel='Weekly capacity price [EUR/MW/h]')
        ax.text(.02,.98,f"r={total['pearson_r']:.3f} | ρ={total['spearman_rho']:.3f} | n={total['n']}",transform=ax.transAxes,va='top',fontsize=9,bbox=dict(facecolor='white',edgecolor='none',alpha=.85))
        ax.legend(fontsize=8,loc='best');style(ax)
        samples=[]
        for state in ('Low','Medium','High'):
            sub=paired[paired.volume_state.eq(state)];x=sub[p];samples.append(x)
            conditional.append(dict(product=product,direction=direction,volume_state=state,n=len(x),median_price=x.median(),p90_price=x.quantile(.9),p95_price=x.quantile(.95),volume_q33_333_mw=q1,volume_q66_667_mw=q2,threshold_n=int(data[v].count()),n_2024=int(sub.calendar_year.eq(2024).sum()),n_2025=int(sub.calendar_year.eq(2025).sum()),n_2026=int(sub.calendar_year.eq(2026).sum()),rule='Low < q1; q1 <= Medium < q2; High >= q2'))
        boxes=bx.boxplot(samples,patch_artist=True,showfliers=False,widths=.5,medianprops=dict(color='black'))
        for i,(x,color,box) in enumerate(zip(samples,colors,boxes['boxes']),1):
            box.set(facecolor=color,alpha=.25);bx.scatter(i+rng.uniform(-.12,.12,len(x)),x,s=12,alpha=.55,color=color)
        bx.set_xticks([1,2,3],[f'{s}\nn={len(x)}' for s,x in zip(('Low','Medium','High'),samples)])
        bx.set(title=f'{product} CM {direction}',xlabel='Procured-capacity volume state',ylabel='Weekly capacity price [EUR/MW/h]');style(bx);bx.xaxis.grid(False)
    f1.suptitle('NO2 reserve capacity prices versus procured capacity, 2024–2026')
    f2.suptitle('NO2 capacity price distributions by procurement-volume state, 2024–2026')
    save(f1,'figure_no2_reserve_price_volume_scatter_2024_2026');save(f2,'figure_no2_reserve_price_by_volume_state_2024_2026')
    for name,rows in [('correlations',corr),('summary',volumes),('conditional_prices',conditional)]:
        pd.DataFrame(rows).to_csv(OUT/f'no2_reserve_price_volume_{name}_2024_2026.csv',index=False)
    assert hashes_unchanged(digest)
    print(pd.DataFrame(corr).round(3).to_string(index=False))
    print(pd.DataFrame(conditional).drop(columns='rule').round(3).to_string(index=False))


def hashes_unchanged(digest):
    return hashlib.sha256(SOURCE.read_bytes()).hexdigest()==digest


if __name__=='__main__':run()
