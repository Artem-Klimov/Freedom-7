"""Извлечь параметры конкретного полёта и выполнить явную калибровку эффективного сопротивления."""
import csv
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'src'))
from run_storage import resolve_run_file
import numpy as np


# Явный калибровочный инструмент, не независимая проверка. По умолчанию использует полёт 125 с для
# архивной реконструкции; для актуальных констант вызывается отдельно с опорным опытом 100 с.
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference-run',default='validation-20261213-222303')
    parser.add_argument('--out',type=Path,default=ROOT/'model/physics/results/calibration/full_flight_parameters.json')
    args=parser.parse_args()
    run=resolve_run_file(args.reference_run)
    event_path=run.with_name(run.name.replace('-telemetry.csv','-events.csv'))
    with run.open(encoding='utf-8-sig') as f:raw=list(csv.DictReader(f))
    with event_path.open(encoding='utf-8-sig') as f:events=list(csv.DictReader(f))
    keys=['t_s','altitude_m','mass_kg','vertical_speed_m_s','surface_speed_m_s','thrust_n','stage','g_force_g','pitch_deg']
    a={k:np.array([float(x[k]) for x in raw]) for k in keys}
    t=a['t_s'];h=a['altitude_m'];v=a['vertical_speed_m_s'];w=a['surface_speed_m_s'];m=a['mass_kg'];T=a['thrust_n'];st=a['stage']
    e={x['event']:float(x['t_s']) for x in events}
    # Сопоставляем высоты на монотонных участках в моменты разнесённых по времени событий; времена событий не отсчитываются от начала записи телеметрии.
    # Согласуем нули регистратора и событий по пересечениям высот и медиане оценок сдвига.
    offsets=[]
    for event in events:
        if event['event'] not in ['booster_cutoff','capsule_separation','retropack_jettison','drogue_command','main_parachute_command']:continue
        target=float(event['altitude_m']); expected=float(event['t_s'])
        ix=np.where(abs(t-(expected+1.3))<2)[0]
        for i in ix[:-1]:
            if (h[i]-target)*(h[i+1]-target)<=0 and h[i+1]!=h[i]:
                offsets.append(float(t[i]+(target-h[i])*(t[i+1]-t[i])/(h[i+1]-h[i])-expected));break
    offset=float(np.median(offsets))
    flight_t=t-offset
    q=160000/(249*9.80665)
    retro_q=9900/(230*9.80665)
    solid_kg=3*1.69*7.5
    # Оцениваем массу по трём последовательным стабильным отсчётам одинаковой ступени, чтобы скачки
    # отделения не исказили оценку.
    def settled(stage):
        ix=np.where(st==stage)[0]
        for i in ix:
            if i+2<len(m) and all(st[i:i+3]==stage) and np.ptp(m[i:i+3])<.001:return float(np.mean(m[i:i+3]))
        raise ValueError(f'Не найдена установившаяся масса для ступени {stage}')
    cap=settled(5);afterpack=settled(3);land=settled(1)
    beforepack=float(m[np.where(st==4)[0][-1]])
    before_chutes=float(m[np.where(st==3)[0][-1]])
    pack_drop=beforepack-afterpack
    rcs=max(0,(cap-solid_kg-pack_drop-before_chutes)/(e['drogue_command']-e['capsule_separation']))
    # Сохраняем номинальный расход отдельно от оценки по изменению массы измеренного запуска.
    q_nominal=q
    q=(float(m[0])-float(m[np.where(st==7)[0][-1]]))/e['booster_cutoff']
    mass_tower=float(m[np.where(st==7)[0][-1]]-settled(6))
    mass_booster=settled(6)-cap
    # Давление восстанавливается только на активном участке подъёма по известной зависимости удельного импульса двигателя от давления.
    # Давление восстанавливается по тяге основного двигателя и известной зависимости Isp, только для
    # активного подъёма.
    p_atm=(249-249*T/160000)/31
    pressure=[[0,1.0]]
    for altitude in range(500,45001,500):
        mask=(st==7)&(T>100000)&(abs(h-altitude)<350)
        if mask.any():pressure.append([altitude,float(np.clip(np.median(p_atm[mask]),0,1))])
    pressure.append([70000,0.0])
    rho=1.225*np.exp(-h/5600);g=3.5316e12/(600000+h)**2
    # Сглаживаем вертикальную скорость, затем оцениваем производную численно. Неизвестное
    # эффективное сопротивление выводим из радиального уравнения движения.
    smooth=np.convolve(np.pad(v,(3,3),mode='edge'),np.ones(7)/7,mode='valid')
    acceleration=np.gradient(smooth,t)
    denominator=rho*w*np.where(abs(v)>1,v,1)
    radial_thrust=T*np.sin(np.radians(a['pitch_deg']))
    inferred=2*(radial_thrust-m*(acceleration+g))/denominator
    # По диапазонам скоростей строим медианные оценки CdS, отбрасывая недопустимые значения. Они
    # включают ошибки приближённой атмосферы.
    boost=[];statistics=[]
    for lo,hi in [(20,180),(180,280),(280,380),(380,600),(600,1400)]:
        mask=(st==7)&(T>100000)&(v>lo)&(v<hi)&(inferred>0)&(inferred<20)&(flight_t<e['booster_cutoff']-1)&(flight_t>2)
        if mask.sum()<10:continue
        k=float(np.median(inferred[mask]));boost.append([(lo+hi)/2,k]);statistics.append({'phase':'boost','speed_bin':[lo,hi],'samples':int(mask.sum()),'median_cds_m2':k})
    capsule=[]
    for lo,hi in [(70,250),(250,500),(500,800),(800,1500)]:
        mask=(st==3)&(h<45000)&(v<-lo)&(v>-hi)&(inferred>.05)&(inferred<20)
        if mask.any():
            k=float(np.median(inferred[mask]));capsule.append([(lo+hi)/2,k]);statistics.append({'phase':'capsule','speed_bin':[lo,hi],'samples':int(mask.sum()),'median_cds_m2':k})
    capsule_height=[]
    for lo,hi in [(3000,5000),(5000,8000),(8000,12000),(12000,18000),(18000,25000),(25000,35000),(35000,45000)]:
        mask=(st==3)&(h>lo)&(h<hi)&(v<-50)&(inferred>.05)&(inferred<20)
        if mask.any():
            k=float(np.median(inferred[mask]));capsule_height.append([(lo+hi)/2,k]);statistics.append({'phase':'capsule_height','height_bin':[lo,hi],'samples':int(mask.sum()),'median_cds_m2':k})
    def median_k(stage,low,high):
        mask=(st==stage)&(v<low)&(v>high)&(inferred>0)&(inferred<1000)
        return float(np.median(inferred[mask]))
    cap_low=capsule[0][1]
    # Выделяем дополнительные эффективные площади стабилизирующего, начального и полностью
    # раскрытого основного купола из опорной записи.
    drogue=max(0.1,median_k(2,-80,-220)-cap_low)
    main_semi=max(1,median_k(1,-15,-25)-cap_low)
    main_full=max(main_semi,median_k(0,-5,-7)-cap_low)
    # Фиксируем SHA-256 исходных измерений для проверки происхождения параметров.
    source_info={path.relative_to(ROOT).as_posix():hashlib.sha256(path.read_bytes()).hexdigest() for path in [run,event_path]}
    p={
      'description':'Full KSP/BDB conditional flight model. Effective drag calibrated on reference flight, NOT independent validation.',
      'reference_run':args.reference_run,'sources_sha256':source_info,
      'clock':{'recorder_minus_launch_s':offset,'offset_estimates_s':offsets},
      'body':{'radius_m':600000,'mu_m3_s2':3.5316e12,'rotation_period_s':21549.425,'omega_rad_s':2*math.pi/21549.425,'atmosphere_depth_m':70000,'source_url':'https://forum.kerbalspaceprogram.com/topic/147393-launch-azimuth-or-how-to-tilt-your-orbit-if-youre-so-inclined/'},
      'atmosphere':{'rho0_kg_m3':1.225,'density_scale_height_m':5600,'pressure_atm_table':pressure,'note':'Exponential DENSITY is an approximation, not the exact installed KSP atmosphere. Pressure table inferred from reference main-engine thrust. CdS therefore absorbs density and aerodynamic simplifications.'},
      'initial':{'altitude_asl_m':float(h[0]),'landing_ground_asl_m':float(h[-1]),'latitude_deg':float(raw[0]['latitude_deg']),'note':'Near-equatorial 2-D approximation; terminal ground elevation prescribed from observed landing site, horizontal landing position is not validated.'},
      'masses':{'initial_kg':float(m[0]),'capsule_at_separation_kg':cap,'tower_drop_kg':mass_tower,'booster_drop_kg':mass_booster,'retropack_drop_kg':pack_drop,'nose_drop_kg':before_chutes-land,'rcs_effective_flow_kg_s':rcs,'final_kg':land,'note':'Drops measured from settled samples on either side of configuration changes. RCS effective flow inferred from mass balance, not an engine configuration.'},
      'main_engine':{'isp_sea_s':218,'isp_vac_s':249,'flow_kg_s':q,'nominal_flow_kg_s':q_nominal,'flow_note':'Effective mass-balance flow; tiny difference from nominal represents command/sampling timing uncertainty.','tilt_west_deg':float(90-np.median(a['pitch_deg'][(st==7)&(T>100000)])),'initial_propellant_kg':8500},
      'retro':{'isp_sea_s':60,'isp_vac_s':230,'thrust_vac_n':9900,'flow_kg_s':retro_q,'solid_fuel_kg':solid_kg,'burn_s':solid_kg/retro_q,'note':'Three simultaneous BDB retrorockets. Ideal velocity-opposed thrust direction; actual attitude lag not independently simulated.'},
      'events_s':e,
      'aerodynamics':{'booster_cds_by_speed':boost,'capsule_cds_by_speed':capsule,'capsule_cds_by_altitude':capsule_height,'drogue_extra_cds_m2':drogue,'main_semi_extra_cds_m2':main_semi,'main_full_extra_cds_m2':main_full,'drogue_tau_s':2.7,'main_semi_tau_s':0.6,'main_full_tau_s':2.5,'status':'Effective fitted CdS, not native KSP drag coefficients or geometric canopy areas. Opening time constants are phenomenological assumptions.'},
      'calibration_bins':statistics,
      'limitations':['Recorded event times are prescribed control inputs; not predicted by this run.','Full deployment uses 1000 m AGL and measured final terrain height. No terrain map or impact structural model.','No independent temperature, ablation, rotation dynamics, RCS directional thrust or canopy failure model.','Same-flight errors describe reconstruction quality; they do not prove predictive accuracy.']
    }
    # Дополнительная цель калибровки: вертикальная скорость в измеренный момент отсечки.
    # Ошибки на том же полёте после калибровки не являются независимой проверкой.
    from full_flight import rk4, observed
    target=float(next(x['vertical_speed_m_s'] for x in events if x['event']=='booster_cutoff'))
    # Подбираемый множитель сопротивления влияет на рассчитанную скорость к измеренному моменту
    # отсечки; это калибровка, а не прогноз.
    def cutoff_velocity(scale):
        p['aerodynamics']['booster_cds_scale']=scale
        radius=p['body']['radius_m']+p['initial']['altitude_asl_m']
        state=[0,radius,p['body']['omega_rad_s']*radius,0,p['masses']['initial_kg'],0,0,0]
        time=0.0
        while time<e['booster_cutoff']-1e-8:
            step=min(.1,e['booster_cutoff']-time);state=rk4(time,state,step,p);time+=step
        return observed(time,state,p)[2]
    left,right=.5,1.5
    if not cutoff_velocity(left)>target>cutoff_velocity(right):raise ValueError('Целевое значение калибровки отсечки не попадает в заданный интервал.')
    # Двоичный поиск множителя сопротивления по целевой скорости отсечки. Ошибки на той же записи не
    # доказывают предсказательную точность.
    for _ in range(18):
        middle=(left+right)/2
        if cutoff_velocity(middle)>target:left=middle
        else:right=middle
    p['aerodynamics']['booster_cds_scale']=(left+right)/2
    p['aerodynamics']['cutoff_speed_calibration_target_m_s']=target
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(p,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Сдвиг времени, с:', offset, '\nМассы:', p['masses'], '\nАэродинамика:', p['aerodynamics'])


if __name__=='__main__':main()
