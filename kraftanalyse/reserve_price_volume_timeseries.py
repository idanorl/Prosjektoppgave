"""Four offline weekly capacity price/volume figures; no analytical writes.
Run: python -m kraftanalyse.reserve_price_volume_timeseries
Short internal gaps are bridged in display only. Exports replace these four figure files only.
"""
import hashlib,json
from io import BytesIO
import pandas as pd
import matplotlib.dates as mdates
from .no2_mfrr_afrr_comparison import SOURCE,OUT,ROOT,TZ,plt


def bridges(series, blocked_dates=()):
    """Return bounded <=2-week runs; never partially fill a longer gap."""
    missing=series.isna().to_numpy();segments=[];i=0
    display=series.interpolate(method='time',limit_area='inside')
    while i<len(series):
        if not missing[i]:i+=1;continue
        j=i
        while j<len(series) and missing[j]:j+=1
        if i>0 and j<len(series) and j-i<=2:
            left,right=series.index[i-1],series.index[j]
            if not any(left<=d<=right for d in blocked_dates):segments.append(display.iloc[i-1:j+1])
        i=j
    return segments


def run():
    products=('mfrr','afrr')
    directions=('up','down')
    digest=hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    data=pd.read_csv(SOURCE);data.index=pd.DatetimeIndex(pd.to_datetime(data.pop('week_start'),utc=True).dt.tz_convert(TZ))
    assert data.index.is_unique and data.index.is_monotonic_increasing
    assert data.index.equals(pd.date_range(data.index.min(),data.index.max(),freq='W-MON'))
    meta=json.loads((ROOT/'outputs/hourly_2024_2025/tables/column_sources.json').read_text())
    fonts={'font.size':11,'axes.titlesize':12,'axes.labelsize':11,'pdf.fonttype':42}
    with plt.rc_context(fonts):
        for product in products:
            for direction in directions:
                key=f'{product}_{direction}';label=('mFRR' if product=='mfrr' else 'aFRR')+' CM '+direction.title()
                cols=[key+'_price',key+'_procured_volume']
                for field,unit in [('price_eur_mw','EUR/MW per delivery hour'),('volume_mw','MW')]:
                    m=meta[key+'_'+field];assert m['area']=='NO2' and m['product']==label and m['unit']==unit
                frame=data[cols]
                first=frame.dropna(how='all').index.min()
                blocked=[pd.Timestamp('2025-02-12',tz=TZ)] if product=='mfrr' else []
                fig,axes=plt.subplots(2,1,sharex=True,figsize=(12,6.5))
                fig.suptitle(f'{label} — Weekly Capacity Prices and Procured Volumes\nNO2, 2024–2026',fontsize=14)
                for ax,col,color,ylabel,panel in zip(axes,cols,['#155b59','#597f9a'],['Capacity price (EUR/MW/h)','Procured capacity (MW)'],['(a) Capacity price','(b) Procured capacity']):
                    s=frame[col];ax.plot(s.index,s,color=color,lw=1.6)
                    segments=bridges(s,blocked)
                    filled=[]
                    for seg in segments:
                        # Continuous display only; source observations remain unchanged.
                        ax.plot(seg.index,seg,color=color,lw=1.6,ls='-')
                        filled.extend(seg.index[1:-1].strftime('%Y-%m-%d'))
                    print(col,'valid',s.count(),'missing',s.index[s.isna()].strftime('%Y-%m-%d').tolist(),'display bridges',filled)
                    ax.set_ylabel(ylabel);ax.set_title(panel,loc='left');ax.grid(axis='y',alpha=.18)
                    ax.spines[['top','right']].set_visible(False);ax.margins(y=.08)
                    for year in (2025,2026):ax.axvline(pd.Timestamp(f'{year}-01-01',tz=TZ),color='#999999',ls=':',lw=.8)
                    ax.set_xlim(first,data.index.max()+pd.Timedelta(days=3))
                months=[3,6,9,12] if product=='mfrr' else [1,4,7,10]
                axes[1].xaxis.set_major_locator(mdates.MonthLocator(bymonth=months,tz=TZ))
                axes[1].xaxis.set_major_formatter(mdates.DateFormatter('%b\n%Y',tz=TZ))
                fig.tight_layout()
                for ext in ('png','pdf'):
                    buf=BytesIO();fig.savefig(buf,format=ext,dpi=300,bbox_inches='tight')
                    path=OUT/f'{key}_price_volume_weekly_2024_2026.{ext}'
                    temporary=path.with_suffix(path.suffix+'.tmp')
                    temporary.write_bytes(buf.getvalue())
                    temporary.replace(path)
                plt.close(fig)
    assert digest==hashlib.sha256(SOURCE.read_bytes()).hexdigest()


if __name__=='__main__':run()
