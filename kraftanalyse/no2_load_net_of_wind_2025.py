"""NO2 load net of available wind generation, observed weekly data only.
Run: python -m kraftanalyse.no2_load_net_of_wind_2025
Offshore annual availability response already contains all returned 2025 data.
Reuse it without downloading again; the XML parser excludes consumption series.
"""
import json
import hashlib
import pandas as pd
import matplotlib.dates as mdates
from entsoe.mappings import PSRTYPE_MAPPINGS
from .config import ROOT
from .intervals import parse_xml, aggregate
from .no2_mfrr_afrr_comparison import plt, style
from io import BytesIO

OUT=ROOT/'outputs/analysis_2024_2026/no2_load_net_of_available_wind_2025'
HOURLY=ROOT/'Data/processed/hourly_2024_2025/combined_hourly_2024_2025.csv'
WIND=ROOT/'Data/processed/wind_actual_no2_2025_hourly.csv'
OFFSHORE=ROOT/'Data/raw/entsoe/NO_2/offshore_availability_checks/20261020T114112Z/year.xml'
TZ='Europe/Oslo'
START=pd.Timestamp('2025-01-01',tz=TZ)
END=pd.Timestamp('2026-01-01',tz=TZ)


def save(fig,name):
    fig.tight_layout()
    for ext in ('png','pdf'):
        buf=BytesIO();fig.savefig(buf,format=ext,dpi=220,bbox_inches='tight')
        temp=OUT/f'.export.{ext}.tmp';temp.write_bytes(buf.getvalue());temp.replace(OUT/f'{name}.{ext}')
    plt.close(fig)


def run():
    hashes={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in (HOURLY,WIND,OFFSHORE)}
    meta=json.loads((ROOT/'outputs/hourly_2024_2025/tables/column_sources.json').read_text())
    assert meta['load_actual_no2_mw']['area']=='NO2' and meta['load_actual_no2_mw']['unit']=='MW'
    for d in ('up','down'):
        info=meta[f'mfrr_{d}_price_eur_mw']
        assert info['area']=='NO2' and info['product']==f'mFRR CM {d.title()}' and info['unit']=='EUR/MW per delivery hour'
    # Verify existing onshore raw metadata, independently of its filename.
    import xml.etree.ElementTree as ET
    onroot=ROOT/'Data/raw/entsoe/NO_2/wind_actual_MW_5946cd35b9f6'
    for path in onroot.glob('*.xml'):
        root=ET.parse(path).getroot()
        for ts in root.findall('{*}TimeSeries'):
            if ts.find('{*}outBiddingZone_Domain.mRID') is not None: continue
            assert ts.findtext('{*}inBiddingZone_Domain.mRID')=='10YNO-2--------T'
            assert ts.findtext('.//{*}psrType')=='B19'
            assert ts.findtext('{*}quantity_Measure_Unit.name')=='MAW'
    psr=next(k for k,v in PSRTYPE_MAPPINGS.items() if v=='Wind Offshore')
    root=ET.parse(OFFSHORE).getroot()
    assert root.findtext('{*}type')=='A75' and root.findtext('{*}process.processType')=='A16'
    spec=dict(method='query_generation',kwargs={'psr_type':psr},unit='MW',column='offshore_wind_mw',expected_domain='10YNO-2--------T')
    native=parse_xml(OFFSHORE.read_text(),spec)
    offshore=aggregate(native,START.tz_convert('UTC'),END.tz_convert('UTC'),'1h')
    offshore.name='offshore_wind_mw';offshore.index.name='timestamp'
    native.to_csv(ROOT/'Data/interim/NO_2_2025/wind_offshore_actual_MW_intervals.csv',index=False)
    offshore.to_csv(ROOT/'Data/processed/wind_offshore_actual_no2_2025_hourly_partial.csv')
    mapping={'load_actual_no2_mw':'actual_load_mw','mfrr_up_price_eur_mw':'mfrr_up_price_eur_mw_h','mfrr_down_price_eur_mw':'mfrr_down_price_eur_mw_h'}
    hourly=pd.read_csv(HOURLY,usecols=['time_utc',*mapping])
    hourly.index=pd.to_datetime(hourly.pop('time_utc'),utc=True).dt.tz_convert(TZ)
    assert hourly.index.is_unique
    hourly=hourly.rename(columns=mapping).reindex(pd.date_range(START,END,freq='h',inclusive='left'))
    wind=pd.read_csv(WIND,index_col=0);wind.index=pd.to_datetime(wind.index,utc=True).tz_convert(TZ)
    assert wind.index.is_unique
    hourly['onshore_wind_mw']=wind.wind_actual_MW.reindex(hourly.index)
    hourly['offshore_wind_mw']=offshore.reindex(hourly.index)
    # Arithmetic propagates missing offshore observations, never substitutes zero.
    hourly['total_available_wind_mw']=hourly.onshore_wind_mw+hourly.offshore_wind_mw
    hourly['load_net_of_wind_mw']=hourly.actual_load_mw-hourly.total_available_wind_mw
    # Same complete Monday-week / >=95% hourly coverage rule as NO2 event analysis.
    # One-hour inputs have equal duration; offshore hourly means require 100% coverage.
    grouped=hourly.resample('W-MON',closed='left',label='left')
    weekly=grouped.mean();ends=weekly.index+pd.DateOffset(weeks=1)
    hours=pd.Series((ends.tz_convert('UTC')-weekly.index.tz_convert('UTC')).total_seconds()/3600,index=weekly.index)
    weekly=weekly.where(grouped.count().div(hours,axis=0)>=.95)
    weekly=weekly.loc[(weekly.index>=START)&(ends<=END)]
    weekly.index.name='week_start'
    OUT.mkdir(parents=True,exist_ok=True)
    weekly.to_csv(OUT/'weekly_no2_load_net_of_available_wind_2025.csv')
    results=[]
    for direction,word in [('up','upward'),('down','downward')]:
        price=f'mfrr_{direction}_price_eur_mw_h'
        fig,axes=plt.subplots(3,1,sharex=True,figsize=(12,8))
        fig.suptitle(f'NO2 mFRR {word} capacity price and system conditions, 2025')
        # Temporary display only; analytical weekly values remain untouched.
        display=weekly[[price,'onshore_wind_mw','actual_load_mw']].interpolate(method='time',limit_area='inside')
        axes[0].plot(weekly.index,display[price],color='#286887',lw=1.6)
        axes[0].set_ylabel(f'mFRR CM {direction.title()} capacity price\n[EUR/MW/h]')
        for col,label,color in [('onshore_wind_mw','Onshore wind','#38917b')]:
            axes[1].plot(weekly.index,display[col],label=label,color=color,lw=1.6)
        axes[1].set_ylabel('NO2 wind generation [MW]');axes[1].legend()
        axes[2].plot(weekly.index,display.actual_load_mw,color='#80649c',lw=1.6)
        axes[2].set_ylabel('NO2 actual load [MW]');axes[2].set_xlabel('Month')
        for ax in axes: style(ax);ax.set_xlim(START,END)
        axes[2].xaxis.set_major_locator(mdates.MonthLocator(tz=TZ));axes[2].xaxis.set_major_formatter(mdates.DateFormatter('%b',tz=TZ))
        save(fig,f'figure_no2_mfrr_{direction}_system_conditions_2025')
        pair=weekly[['load_net_of_wind_mw',price]].dropna()
        x,y=pair.iloc[:,0],pair.iloc[:,1]
        result=dict(direction=direction,pearson_r=x.corr(y),spearman_rho=x.rank().corr(y.rank()),n=len(pair))
        results.append(result)
        fig,ax=plt.subplots(figsize=(11,5))
        ax.scatter(x,y,color='#286887',alpha=.8,s=34)
        ax.set(title=f'NO2 mFRR {word} capacity price versus load net of available wind generation, 2025',xlabel='NO2 load net of available wind generation [MW]',ylabel=f'NO2 mFRR {direction.title()} capacity price [EUR/MW/h]')
        ax.text(.03,.97,f"Pearson r = {result['pearson_r']:.3f} | Spearman ρ = {result['spearman_rho']:.3f} | n = {len(pair)}",transform=ax.transAxes,va='top',bbox=dict(facecolor='white',edgecolor='none',alpha=.9))
        style(ax);save(fig,f'figure_no2_mfrr_{direction}_vs_load_net_of_available_wind_2025')
    pd.DataFrame(results).to_csv(OUT/'correlations_no2_load_net_of_available_wind_2025.csv',index=False)
    print(pd.DataFrame(results).to_string(index=False))
    print('Offshore native resolution seconds:',native.resolution_s.unique(),'hours:',offshore.count(),'/ 8760; first:',offshore.first_valid_index(),'last:',offshore.last_valid_index())
    for col in weekly:print(col,'missing weeks',weekly.index[weekly[col].isna()].strftime('%Y-%m-%d').tolist())
    print('Negative net-of-wind hours/weeks:',int(hourly.load_net_of_wind_mw.lt(0).sum()),int(weekly.load_net_of_wind_mw.lt(0).sum()))
    assert hashes=={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in hashes}

if __name__=='__main__':run()
