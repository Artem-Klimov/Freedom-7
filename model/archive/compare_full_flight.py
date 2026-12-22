"""Compare the calibrated model with its reference flight; report limits honestly."""
import csv,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'model'))
sys.path.insert(0,str(ROOT/'src'))
from run_storage import resolve_run_file
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from full_flight import simulate,FIELDS,geometry,environment,rhs


def main():
    out=ROOT/'model/archive/results';out.mkdir(exist_ok=True)
    p=json.loads((ROOT/'model/archive/full_flight_parameters.json').read_text(encoding='utf-8'))
    model=np.array(simulate(p,.05));half=np.array(simulate(p,.025));coarse=np.array(simulate(p,.1))
    with resolve_run_file('validation-20261213-222303').open() as f:raw=list(csv.DictReader(f))
    t=np.array([float(r['t_s']) for r in raw])-p['clock']['recorder_minus_launch_s']
    good=t>=0;t=t[good]
    cols={key:np.array([float(r[key]) for r in raw])[good] for key in ['altitude_m','vertical_speed_m_s','surface_speed_m_s','mass_kg','thrust_n','g_force_g']}
    values={k:np.interp(t,model[:,0],model[:,FIELDS.index(k)]) for k in cols}
    # Supported capsule after computed contact: h=terrain, v=0. Not a simulated impact pulse.
    for k in ['vertical_speed_m_s','surface_speed_m_s','thrust_n']:values[k][t>model[-1,0]]=0
    values['g_force_g'][t>model[-1,0]]=p['body']['mu_m3_s2']/(p['body']['radius_m']+p['initial']['landing_ground_asl_m'])**2/9.80665
    masks={k:np.ones(len(t),dtype=bool) for k in cols}
    for at in p['events_s'].values():masks['mass_kg']&=abs(t-at)>.4
    stats={}
    for k in cols:
        delta=values[k]-cols[k];select=masks[k]
        stats[k]={'mae':float(np.mean(abs(delta[select]))),'rmse':float(np.sqrt(np.mean(delta[select]**2))),'max_abs':float(np.max(abs(delta[select]))),'n':int(select.sum())}
    apex=model[np.argmax(model[:,1])];ref_apex=max(cols['altitude_m'])
    def summary(a):
        x=a[np.argmax(a[:,1])];return {'apogee_m':float(x[1]),'apogee_t_s':float(x[0]),'contact_t_s':float(a[-1,0]),'contact_vertical_speed_m_s':float(a[-1,2]),'final_mass_kg':float(a[-1,4])}
    summary_data={'status':'calibration/reconstruction on the SAME reference run; no independent validation',
       'reference_run':p['reference_run'],'calibrated_parameters':['effective drag profiles','booster drag scale from cutoff speed','pressure from engine thrust','effective RCS flow'],
       'assumptions':['prescribed control event times','approximate exponential density','ideal attitude tracking','phenomenological canopy inflation','prescribed landing terrain'],
       'model':summary(model),'reference':{'apogee_m':float(ref_apex),'apogee_t_s':p['events_s']['apogee'],'touchdown_t_s':p['events_s']['touchdown']},'errors':stats,
       'step_refinement':{'dt_0.1':summary(coarse),'dt_0.05':summary(model),'dt_0.025':summary(half)}}
    (out/'comparison.json').write_text(json.dumps(summary_data,ensure_ascii=False,indent=2),encoding='utf-8')
    with (out/'comparison.csv').open('w',newline='',encoding='utf-8') as f:
        writer=csv.writer(f);writer.writerow(['t_s']+[f'{k}_{which}' for k in cols for which in ['ksp','model','delta']])
        for i,time in enumerate(t):writer.writerow([time]+[v for k in cols for v in [cols[k][i],values[k][i],values[k][i]-cols[k][i]]])
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10})
    def plot(keys,labels,name):
        fig,axes=plt.subplots(len(keys),1,figsize=(10,3*len(keys)),sharex=True)
        for ax,k,label in zip(np.atleast_1d(axes),keys,labels):
            factor=1000 if k=='altitude_m' else 1
            ax.plot(t,cols[k]/factor,label='KSP',lw=1.7)
            ax.plot(t,values[k]/factor,label='Модель (калибровка)',lw=1.3,ls='--')
            ax.set_ylabel(label);ax.grid(alpha=.3);ax.legend(loc='best')
            for key in ['booster_cutoff','capsule_separation','retrofire','main_parachute_command']:
                ax.axvline(p['events_s'][key],color='gray',alpha=.25,lw=.8)
        np.atleast_1d(axes)[-1].set_xlabel('Время от команды запуска, с')
        fig.suptitle('Freedom 7 — Кербин/BDB: сравнение на калибровочном полёте')
        fig.tight_layout();fig.savefig(out/name,dpi=150);plt.close(fig)
    plot(['altitude_m','vertical_speed_m_s'],['Высота, км','Вертикальная скорость, м/с'],'trajectory.png')
    plot(['mass_kg','thrust_n','g_force_g'],['Масса, кг','Тяга, Н','Перегрузка, g₀'],'mass-thrust-load.png')
    fig,axes=plt.subplots(2,1,figsize=(10,6),sharex=True)
    for ax,k in zip(axes,['altitude_m','vertical_speed_m_s']):
        ax.plot(t,values[k]-cols[k]);ax.axhline(0,color='gray',lw=.8);ax.grid(alpha=.3)
    axes[0].set_ylabel('Ошибка высоты, м');axes[1].set_ylabel('Ошибка скорости, м/с');axes[1].set_xlabel('Время, с')
    fig.tight_layout();fig.savefig(out/'errors.png',dpi=150);plt.close(fig)
    # Numerical checks independent of trajectory fitting.
    assert abs(model[-1,4]-p['masses']['final_kg'])<.02,'Mass balance failed'
    assert all(0<=v<=1 for row in model for v in row[7:]),'Canopy state outside [0,1]'
    assert all(0<=v<=1 for row in model for v in row[8:]),'Canopy state outside [0,1]'
    assert abs(summary(half)['apogee_m']-summary(model)['apogee_m'])<5,'Apogee step convergence failed'
    assert abs(half[-1,0]-model[-1,0])<2,'Contact step convergence failed'
    # Gravity alone: instantaneous specific mechanical energy derivative must vanish.
    import copy,math
    vacuum=copy.deepcopy(p);vacuum['body']['atmosphere_depth_m']=0
    state=[0.,800000.,150.,200.,750.,0.,0.,0.]
    derivative=rhs(400,state,vacuum)
    energy_rate=state[2]*derivative[2]+state[3]*derivative[3]+vacuum['body']['mu_m3_s2']*(state[0]*state[2]+state[1]*state[3])/math.hypot(*state[:2])**3
    assert abs(energy_rate)<1e-8,'Gravity energy identity failed'
    print(json.dumps({'model':summary_data['model'],'ref':summary_data['reference'],'checks':'mass balance, bounded opening, step refinement, vacuum energy identity passed'},ensure_ascii=False))


if __name__=='__main__':main()
