"""Гибридная двумерная модель полёта KSP/BDB в нормальной форме Коши; автономный решатель Рунге–Кутты 4-го порядка."""
import argparse
import csv
import json
import math
from pathlib import Path

# Стандартное земное g0 применяется для Isp и безразмерной перегрузки; местное ускорение тяготения
# Кербина вычисляется отдельно.
G0 = 9.80665
FIELDS = ['t_s','altitude_m','vertical_speed_m_s','surface_speed_m_s','mass_kg',
          'thrust_n','g_force_g','drogue_fraction','main_semi_fraction','main_full_fraction']


# Линейная интерполяция между табличными значениями, вне диапазона — ближайший край. Не
# экстраполируем сопротивление бесконтрольно.
def interpolate(x, table):
    if x <= table[0][0]: return table[0][1]
    for (a, va), (b, vb) in zip(table, table[1:]):
        if x <= b: return va+(vb-va)*(x-a)/(b-a)
    return table[-1][1]


# Приближённая экспоненциальная плотность и давление по фиксированной таблице. Выше границы
# атмосферы плотность и давление нулевые; это не точная атмосфера игры.
def environment(h, p):
    a = p['atmosphere']
    if h >= p['body']['atmosphere_depth_m']: return 0.0, 0.0
    rho = a['rho0_kg_m3']*math.exp(-max(h, 0)/a['density_scale_height_m'])
    pressure = interpolate(max(h, 0), a['pressure_atm_table'])
    return rho, pressure


# Состояние Y=(x,y,vx,vy,m,zd,zs,zf). Вычисляем радиус, местные радиальное и касательное
# направления, скорость относительно вращающегося воздуха w=v−v_atm.
def geometry(y, p):
    x, yy, vx, vy = y[:4]
    r = math.hypot(x, yy)
    omega = p['body']['omega_rad_s']
    er = (x/r, yy/r)
    et = (yy/r, -x/r)
    w = (vx-omega*yy, vy+omega*x)
    return r, er, et, w, math.hypot(*w)


# Считаем негравитационные силы (тягу и сопротивление), массовый расход q, давление и плотность.
# Тяготение добавляется отдельно в rhs.
def forces(t, y, p):
    r, er, et, w, speed = geometry(y, p)
    h = r-p['body']['radius_m']
    rho, pressure = environment(h, p)
    e = p['events_s']
    main = p['main_engine']
    thrust = [0.0, 0.0]
    q = 0.0
    total_thrust = 0.0
    # До отсечки тяга T=массовый расход × g0 × Isp; Isp меняется с давлением. Тяга направлена почти
    # по местной вертикали.
    if t < e['booster_cutoff']:
        isp = main['isp_vac_s']-(main['isp_vac_s']-main['isp_sea_s'])*min(1.0,pressure)
        total_thrust = main['flow_kg_s']*G0*isp
        delta = math.radians(main['tilt_west_deg'])
        thrust = [total_thrust*(math.cos(delta)*er[i]-math.sin(delta)*et[i]) for i in range(2)]
        q += main['flow_kg_s']
    # Три тормозных двигателя моделируются общим импульсом, идеальная ориентация против
    # относительной скорости; реальное запаздывание разворота не интегрируется.
    retro = p['retro']
    if e['retrofire'] <= t < e['retrofire']+retro['burn_s']:
        isp = retro['isp_vac_s']-(retro['isp_vac_s']-retro['isp_sea_s'])*min(1.0, pressure)
        value = retro['flow_kg_s']*G0*isp
        # Идеальное удержание ориентации heatshield_forward(): тяга направлена против скорости относительно поверхности.
        direction = [-w[i]/speed for i in range(2)] if speed>1e-8 else list(er)
        thrust = [thrust[i]+value*direction[i] for i in range(2)]
        total_thrust += value
        q += retro['flow_kg_s']
    if e['capsule_separation'] <= t < e['drogue_command']:
        q += p['masses']['rcs_effective_flow_kg_s']
    # Эффективное CdS выбирается по конфигурации и скорости; это эмпирическое приближение, не
    # геометрическая площадь купола и не точные коэффициенты KSP.
    aero = p['aerodynamics']
    table = aero['booster_cds_by_speed'] if t < e['capsule_separation'] else aero['capsule_cds_by_speed']
    cds = interpolate(speed, table)
    if t >= e['capsule_separation'] and aero.get('capsule_cds_by_altitude'):
        cds = interpolate(h, aero['capsule_cds_by_altitude'])
    if t < e['capsule_separation']:
        cds *= aero.get('booster_cds_scale',1.0)
    # Плавно добавляем сопротивление от долей раскрытия. После команды основного купола вклад
    # стабилизирующего исключается.
    if t < e['main_parachute_command']:
        cds += aero['drogue_extra_cds_m2']*max(0,min(1,y[5]))
    cds += aero['main_semi_extra_cds_m2']*max(0,min(1,y[6]))
    cds += (aero['main_full_extra_cds_m2']-aero['main_semi_extra_cds_m2'])*max(0,min(1,y[7]))
    # Вектор D=−0,5·ρ·CdS·|w|·w направлен против воздуха; модуль сопротивления пропорционален
    # квадрату скорости.
    drag = [-0.5*rho*cds*speed*wi for wi in w]
    non_gravity = [thrust[i]+drag[i] for i in range(2)]
    return non_gravity, q, total_thrust, rho, pressure


# Нормальная форма Коши: восемь производных явно выражены через текущее состояние и время.
# Измеренные траектории не читаются.
def rhs(t, y, p):
    """Явная система первого порядка y'=f(t,y); измеренные точки траектории не считываются."""
    r, er, _, _, _ = geometry(y, p)
    force, q, _, _, pressure = forces(t, y, p)
    mass = y[4]
    if mass <= 0: raise ValueError('Масса должна быть положительной.')
    mu = p['body']['mu_m3_s2']
    h_agl = r-p['body']['radius_m']-p['initial']['landing_ground_asl_m']
    e = p['events_s']; a = p['aerodynamics']
    # Раскрытие описывается тремя долями 0…1 и характерными временами. Команда и полное раскрытие
    # различны: нужны давление и условия высоты. Динамика ткани, строп и разрушение не моделируются.
    d = (1-y[5])/a['drogue_tau_s'] if e['drogue_command']<=t<e['main_parachute_command'] and pressure>=0.02 and h_agl<=7000 else 0
    s = (1-y[6])/a['main_semi_tau_s'] if t>=e['main_parachute_command'] and pressure>=0.04 else 0
    f = (1-y[7])/a['main_full_tau_s'] if t>=e['main_parachute_command'] and h_agl<=1000 and pressure>=0.04 else 0
    # Производные координат — скорости, ускорения — негравитационная сила / масса плюс центральное
    # тяготение, dm/dt=−q. Остальные три производные — скорости раскрытия.
    return [y[2],y[3],force[0]/mass-mu*y[0]/r**3,force[1]/mass-mu*y[1]/r**3,-q,d,s,f]


# Один шаг Рунге–Кутты 4-го порядка: четыре оценки производной (начало, две середины, конец) и
# взвешенная сумма 1:2:2:1. Шаг интегрирования задаётся параметром dt (в модели по умолчанию 0,01 с) и не является частотой телеметрии.
def rk4(t, y, dt, p):
    k1=rhs(t,y,p)
    k2=rhs(t+dt/2,[a+dt*b/2 for a,b in zip(y,k1)],p)
    k3=rhs(t+dt/2,[a+dt*b/2 for a,b in zip(y,k2)],p)
    # В момент запланированного разрыва используем предел слева, затем применяем скачок отдельно от шага RK4.
    k4=rhs(t+dt-1e-9,[a+dt*b for a,b in zip(y,k3)],p)
    return [a+dt*(b+2*c+2*d+e)/6 for a,b,c,d,e in zip(y,k1,k2,k3,k4)]


# Переводим инерциальное состояние в сопоставимые с KSP величины: ASL, радиальная и полная
# поверхностная скорость, масса, тяга, перегрузка. Перегрузка = |негравитационная сила|/(m·g0); в
# свободном падении близка к нулю.
def observed(t, y, p):
    r, er, _, w, speed=geometry(y,p)
    f,_,thrust,_,_=forces(t,y,p)
    return [t,r-p['body']['radius_m'],w[0]*er[0]+w[1]*er[1],speed,y[4],thrust,
            math.hypot(*f)/(y[4]*G0),y[5],y[6],y[7]]


# Архивный режим калибровочного расчёта с заданными временами событий. Не является актуальной
# независимой проверкой; основной решатель — simulate_fixed.
def simulate(p, dt=0.05, max_time=1200):
    r=p['body']['radius_m']+p['initial']['altitude_asl_m']
    y=[0.0,r,p['body']['omega_rad_s']*r,0.0,p['masses']['initial_kg'],0.0,0.0,0.0]
    e=p['events_s']; m=p['masses']
    jumps={e['escape_tower_jettison']:m['tower_drop_kg'], e['capsule_separation']:m['booster_drop_kg'],
           e['retropack_jettison']:m['retropack_drop_kg'],e['main_parachute_command']:m['nose_drop_kg']}
    boundaries=sorted(set(list(e.values())+[e['retrofire']+p['retro']['burn_s']]))
    t=0.0; rows=[observed(t,y,p)]; done=set()
    while t < max_time:
        boundary=next((v for v in boundaries if v>t+1e-8),max_time)
        step=min(dt,boundary-t,max_time-t)
        if step<=1e-9: break
        new=rk4(t,y,step,p); new_t=t+step
        for i in (5,6,7): new[i]=max(0,min(1,new[i]))
        for at,drop in jumps.items():
            if abs(new_t-at)<1e-7 and at not in done:
                new[4]-=drop;done.add(at)
        before=observed(t,y,p); after=observed(new_t,new,p)
        ground=p['initial']['landing_ground_asl_m']
        if new_t>e['booster_cutoff'] and after[2]<0 and after[1]<=ground:
            fraction=(before[1]-ground)/(before[1]-after[1])
            new=[a+fraction*(b-a) for a,b in zip(y,new)]
            new_t=t+fraction*step
            rows.append(observed(new_t,new,p))
            return rows
        t,y=new_t,new
        rows.append(after)
    raise RuntimeError('Касание поверхности не произошло за отведённое время интегрирования.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--parameters',type=Path,default=Path(__file__).resolve().parents[1]/'physics/results/calibration/full_flight_parameters.json')
    parser.add_argument('--dt',type=float,default=0.01)
    parser.add_argument('--out',type=Path,default=Path(__file__).resolve().parents[1]/'physics/results/calibration/full-flight.csv')
    args=parser.parse_args()
    if not 0<args.dt<=0.2: parser.error('Для устойчивости расчёта раскрытия парашюта используйте шаг 0 < dt <= 0,2 с.')
    p=json.loads(args.parameters.read_text(encoding='utf-8'));rows=simulate(p,args.dt)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    with args.out.open('w',encoding='utf-8',newline='') as f:
        writer=csv.writer(f);writer.writerow(FIELDS);writer.writerows(rows)
    apex=max(rows,key=lambda a:a[1]);last=rows[-1]
    print(f'Апогей: {apex[1]/1000:.3f} км на {apex[0]:.2f} с; касание поверхности на {last[0]:.2f} с, вертикальная скорость {last[2]:.2f} м/с')


if __name__=='__main__':main()
