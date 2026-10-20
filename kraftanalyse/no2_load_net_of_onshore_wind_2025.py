"""Onshore-only revision, using existing observed weekly means; no downloads."""
import hashlib
import pandas as pd
from .no2_load_net_of_wind_2025 import OUT, save, plt, style


def run():
    source=OUT/'weekly_no2_load_net_of_available_wind_2025.csv'
    digest=hashlib.sha256(source.read_bytes()).hexdigest()
    # Read only the required columns: offshore availability cannot select weeks.
    cols=['week_start','actual_load_mw','onshore_wind_mw','mfrr_up_price_eur_mw_h','mfrr_down_price_eur_mw_h']
    data=pd.read_csv(source,usecols=cols)
    dates=pd.to_datetime(data.week_start,utc=True).dt.tz_convert('Europe/Oslo')
    assert dates.is_unique and dates.dt.year.eq(2025).all()
    data['load_net_of_onshore_wind_mw']=data.actual_load_mw-data.onshore_wind_mw
    data=data[['week_start','actual_load_mw','onshore_wind_mw','load_net_of_onshore_wind_mw',*cols[-2:]]]
    print('Observed weeks:',data.drop(columns='week_start').count().to_dict())
    pairs={d:data[['actual_load_mw','onshore_wind_mw','load_net_of_onshore_wind_mw',f'mfrr_{d}_price_eur_mw_h']].dropna() for d in ('up','down')}
    print('Paired n:',{d:len(p) for d,p in pairs.items()})
    assert all(len(p)>25 for p in pairs.values()), 'Unexpectedly small sample; diagnose before plotting.'
    print('Negative weekly net load:',int(data.load_net_of_onshore_wind_mw.lt(0).sum()))
    for col in cols[1:]:print('Missing',col,data.loc[data[col].isna(),'week_start'].tolist())
    results=[]
    for direction,word in [('up','upward'),('down','downward')]:
        pair=pairs[direction];x=pair.load_net_of_onshore_wind_mw;y=pair[f'mfrr_{direction}_price_eur_mw_h']
        row=dict(direction=direction,pearson_r=x.corr(y),spearman_rho=x.rank().corr(y.rank()),n=len(pair));results.append(row)
        fig,ax=plt.subplots(figsize=(11,5))
        ax.scatter(x,y,color='#286887',alpha=.8,s=34)
        ax.set(title=f'NO2 mFRR {word} capacity price versus load net of onshore wind generation, 2025',xlabel='NO2 load net of onshore wind generation [MW]',ylabel=f'NO2 mFRR {direction.title()} capacity price [EUR/MW/h]')
        ax.text(.03,.97,f"Pearson r = {row['pearson_r']:.3f} | Spearman ρ = {row['spearman_rho']:.3f} | n = {len(pair)}",transform=ax.transAxes,va='top',bbox=dict(facecolor='white',edgecolor='none',alpha=.9))
        style(ax);save(fig,f'figure_no2_mfrr_{direction}_vs_load_net_of_onshore_wind_2025')
    data.to_csv(OUT/'weekly_no2_load_net_of_onshore_wind_2025.csv',index=False)
    pd.DataFrame(results).to_csv(OUT/'correlations_no2_load_net_of_onshore_wind_2025.csv',index=False)
    assert digest==hashlib.sha256(source.read_bytes()).hexdigest()
    print(pd.DataFrame(results).to_string(index=False))


if __name__=='__main__':run()
