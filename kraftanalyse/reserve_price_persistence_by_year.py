"""Within-year transitions with unchanged STEP 3 thresholds; offline only.
Run: python -m kraftanalyse.reserve_price_persistence_by_year
Year = local week-start calendar year. row_n < 10 is flagged descriptively,
not a significance test. Pooled comparator includes year-boundary transitions.
"""
import hashlib
import numpy as np
import pandas as pd
from .reserve_price_persistence import SOURCE, OUT, TZ, STATES, plt, save


def run():
    thresholds_path=OUT/'no2_reserve_price_state_thresholds_2024_2026.csv'
    pooled_path=OUT/'no2_reserve_price_state_transitions_2024_2026.csv'
    paths=[SOURCE,thresholds_path,pooled_path]
    hashes={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    thresholds=pd.read_csv(thresholds_path);pooled=pd.read_csv(pooled_path)
    data=pd.read_csv(SOURCE)
    data.index=pd.DatetimeIndex(pd.to_datetime(data.pop('week_start'),utc=True).dt.tz_convert(TZ))
    assert data.index.is_unique
    grid=pd.date_range(data.index.min(),data.index.max(),freq='W-MON')
    data=data.reindex(grid)
    rows=[]
    fig,axes=plt.subplots(2,2,figsize=(11,7))
    for ax,t in zip(axes.flat,thresholds.itertuples(index=False)):
        price=data[f'{t.product.lower()}_{t.direction.lower()}_price']
        state=pd.Series(pd.NA,index=grid,dtype='string')
        state.loc[price.lt(t.q33_333)]='Low'
        state.loc[price.ge(t.q33_333)&price.lt(t.q66_667)]='Medium'
        state.loc[price.ge(t.q66_667)]='High'
        pairs=pd.concat([state.shift(1).rename('from_state'),state.rename('to_state')],axis=1).dropna()
        base=pooled[pooled['product'].eq(t.product)&pooled.direction.eq(t.direction)]
        all_counts=pd.crosstab(pairs.from_state,pairs.to_state).reindex(index=STATES,columns=STATES,fill_value=0)
        for r in base.itertuples(): assert all_counts.loc[r.from_state,r.to_state]==r.count
        probabilities=np.full((3,4),np.nan);sizes=np.zeros((3,4),dtype=int)
        for j,year in enumerate((2024,2025,2026)):
            annual=pairs[(pairs.index.year==year)&((pairs.index-pd.DateOffset(weeks=1)).year==year)]
            counts=pd.crosstab(annual.from_state,annual.to_state).reindex(index=STATES,columns=STATES,fill_value=0)
            assert counts.to_numpy().sum()==len(annual)
            for i,a in enumerate(STATES):
                n=int(counts.loc[a].sum());sizes[i,j]=n
                probabilities[i,j]=counts.loc[a,a]/n if n else np.nan
                for b in STATES:
                    rows.append(dict(product=t.product,direction=t.direction,year=year,from_state=a,to_state=b,count=int(counts.loc[a,b]),probability=counts.loc[a,b]/n if n else np.nan,row_n=n))
        for i,a in enumerate(STATES):
            r=base[base.from_state.eq(a)&base.to_state.eq(a)].iloc[0]
            probabilities[i,3]=r.probability;sizes[i,3]=int(r.from_state_n)
        cmap=plt.get_cmap('Blues').copy();cmap.set_bad('#e6e6e6')
        im=ax.imshow(np.ma.masked_invalid(probabilities),vmin=0,vmax=1,cmap=cmap,aspect='auto')
        for i in range(3):
            for j in range(4):
                n=sizes[i,j];p=probabilities[i,j]
                label=f'{100*p:.0f}%\nn={n}{"*" if n<10 else ""}' if n else 'NA\nn=0*'
                ax.text(j,i,label,ha='center',va='center',fontsize=10,color='white' if p>.6 else 'black')
        ax.set_xticks(range(4),['2024','2025','2026 partial','Pooled'])
        ax.set_yticks(range(3),[f'{s} → {s}' for s in STATES])
        ax.set_title(f'{t.product} CM {t.direction}',loc='left')
    fig.suptitle('NO2 weekly price-state persistence within years')
    fig.text(.5,.01,'Fixed global tertiles. * Fewer than 10 outgoing transitions; NA = no observed transitions from that state.',ha='center',fontsize=9)
    fig.subplots_adjust(left=.12,right=.9,bottom=.12,top=.90,hspace=.35,wspace=.4)
    # Existing save calls tight_layout; reserve footnote space using a layout rectangle.
    fig.tight_layout(rect=(0,.045,1,.95))
    save(fig,'figure_no2_reserve_price_persistence_by_year_2024_2026')
    result=pd.DataFrame(rows)
    assert len(result)==108
    for _,g in result.groupby(['product','direction','year','from_state']):
        if g.row_n.iloc[0]: assert np.isclose(g.probability.sum(),1)
        else: assert g.probability.isna().all()
    result.to_csv(OUT/'no2_reserve_price_transitions_by_year_2024_2026.csv',index=False)
    assert hashes=={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    print(result[result.from_state.eq(result.to_state)].round(3).to_string(index=False))


if __name__=='__main__':run()
