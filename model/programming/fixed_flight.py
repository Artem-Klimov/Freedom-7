"""Независимый прогноз полёта: фиксированные физические параметры и расчётные события автопилота."""
import argparse,copy,csv,json,math
from pathlib import Path
from full_flight import geometry,observed,rk4,FIELDS


# Основной офлайн-решатель: константы отдельного опорного опыта, заданная отсечка и шаг.
# Самостоятельно определяет события, не обращается к игре или текущему CSV.
def simulate_fixed(constants,cutoff=125.,dt=.05,ground_altitude=None,max_time=1800.):
    if constants.get('mode')!='fixed_constants':raise ValueError('Ожидался файл фиксированных констант physics_constants.json.')
    if not 0<dt<=.2 or not 0<cutoff<500:raise ValueError('Недопустимый шаг интегрирования или время отсечки.')
    # Глубокая копия отделяет рабочие параметры и события от исходного словаря. Константы остаются
    # неизменными.
    p=copy.deepcopy(constants)
    if ground_altitude is not None:p['initial']['landing_ground_asl_m']=float(ground_altitude)
    # Длительность тяги ограничена запасом топлива: даже если задан таймер больше, двигатель
    # выключится при исчерпании.
    fuel_time=p['main_engine']['initial_propellant_kg']/p['main_engine']['flow_kg_s']
    cutoff=min(cutoff,fuel_time)
    # inf означает ещё не назначенное событие, а не физически бесконечное время. Время апогея и
    # зависимых команд будет вычислено.
    infinity=float('inf')
    e={'booster_cutoff':cutoff,'escape_tower_jettison':cutoff,'capsule_separation':cutoff+10.5,
       'apogee':infinity,'retrofire':infinity,'retropack_jettison':infinity,
       'drogue_command':infinity,'main_parachute_command':infinity,'landing_bag_command':infinity}
    p['events_s']=e
    radius=p['body']['radius_m']+p['initial']['altitude_asl_m']
    # Начало на оси Oy; инерциальная скорость содержит вращение площадки, тогда как относительно
    # поверхности скорость нулевая. Масса и доли раскрытия заданы начальными условиями.
    y=[0.,radius,p['body']['omega_rad_s']*radius,0.,p['masses']['initial_kg'],0.,0.,0.]
    t=0.;rows=[observed(t,y,p)];events=[{'t_s':0.,'event':'liftoff_command','altitude_m':rows[-1][1]}];done=set()
    # Гибридная модель: между событиями ОДУ, в момент отделения — скачок массы при непрерывной
    # скорости. done не позволяет обработать одну команду дважды.
    def apply(name,time,state):
        nonlocal done
        if name in done:return
        done.add(name);e[name]=time
        if name=='escape_tower_jettison':state[4]-=p['masses']['tower_drop_kg']
        # Масса сбрасывается до фиксированной массы капсулы: остаток топлива носителя не переносится
        # в неё.
        elif name=='capsule_separation':state[4]=p['masses']['capsule_at_separation_kg']
        elif name=='apogee':e['retrofire']=time+3
        elif name=='retrofire':e['retropack_jettison']=time+60
        elif name=='retropack_jettison':state[4]-=p['masses']['retropack_drop_kg']
        elif name=='main_parachute_command':state[4]-=p['masses']['nose_drop_kg']
        events.append({'t_s':time,'event':name,'altitude_m':math.hypot(*state[:2])-p['body']['radius_m']})
    while t<max_time:
        # Известные временные границы не перескакиваем одним шагом; сокращаем шаг до ближайшего
        # события или конца ретроимпульса.
        future=[at for name,at in e.items() if name not in done and math.isfinite(at) and at>t+1e-8]
        if math.isfinite(e['retrofire']):future.append(e['retrofire']+p['retro']['burn_s'])
        future=[at for at in future if at>t+1e-8]
        step=min(dt,(min(future)-t) if future else dt,max_time-t)
        old=observed(t,y,p);new=rk4(t,y,step,p);now=t+step
        for i in [5,6,7]:new[i]=max(0.,min(1.,new[i]))
        current=observed(now,new,p)
        # Самостоятельно находим смену знака вертикальной скорости, интерполируем долю последнего
        # шага и уточняем момент апогея.
        if 'apogee' not in done and 'capsule_separation' in done and old[2]>0>=current[2]:
            fraction=old[2]/(old[2]-current[2]);step*=fraction
            new=rk4(t,y,step,p);now=t+step;apply('apogee',now,new)
        # Скачок массы не является расходом топлива: после отделения остаётся капсула фиксированной массы.
        for name in ['booster_cutoff','escape_tower_jettison','capsule_separation','retrofire','retropack_jettison']:
            if name not in done and now>=e[name]-1e-8:apply(name,now,new)
        # Парашютные команды вычисляются по высоте AGL и полной расчётной скорости; не берутся из
        # журнала игры.
        current=observed(now,new,p);agl=current[1]-p['initial']['landing_ground_asl_m']
        if 'retropack_jettison' in done and 'drogue_command' not in done and current[2]<0 and 0<agl<=6400 and current[3]<=230:
            apply('drogue_command',now,new)
        if 'drogue_command' in done and 'main_parachute_command' not in done and current[2]<0 and 0<agl<=3050 and current[3]<=95:
            apply('main_parachute_command',now,new)
        if 'main_parachute_command' in done and 'landing_bag_command' not in done and current[2]<0 and 0<agl<=1000 and current[3]<=25:
            apply('landing_bag_command',now,new)
        # Контакт уточняем внутри последнего шага интерполяцией; удар и движение после посадки не
        # моделируются.
        if 'capsule_separation' in done and current[2]<0 and agl<=0:
            ground=p['initial']['landing_ground_asl_m']
            fraction=(old[1]-ground)/(old[1]-current[1]);now=t+fraction*step
            new=[a+fraction*(b-a) for a,b in zip(y,new)]
            apply('touchdown',now,new);rows.append(observed(now,new,p))
            return rows,events,p
        rows.append(observed(now,new,p));t,y=now,new
    raise RuntimeError('Модель не достигла поверхности за отведённое время.')


# Сохраняем расчётную траекторию и отдельно найденные самой моделью события.
def write_model(folder,rows,events):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    for filename,columns,data in [('model.csv',FIELDS,rows),('model-events.csv',['t_s','event','altitude_m'],[[e['t_s'],e['event'],e['altitude_m']] for e in events])]:
        with (folder/filename).open('w',encoding='utf-8',newline='') as f:
            writer=csv.writer(f);writer.writerow(columns);writer.writerows(data)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--constants',type=Path,default=Path(__file__).resolve().parents[1]/'physics/physics_constants.json')
    parser.add_argument('--cutoff',type=float,default=125)
    parser.add_argument('--dt',type=float,default=.05)
    parser.add_argument('--ground-altitude',type=float)
    parser.add_argument('--out',type=Path,default=Path(__file__).resolve().parents[1]/'physics/results/fixed-125')
    args=parser.parse_args();constants=json.loads(args.constants.read_text(encoding='utf-8'))
    rows,events,_=simulate_fixed(constants,args.cutoff,args.dt,args.ground_altitude)
    write_model(args.out,rows,events)
    apex=max(rows,key=lambda a:a[1]);print(f'Модель: апогей {apex[1]/1000:.3f} км на {apex[0]:.2f} с; касание поверхности на {rows[-1][0]:.2f} с')


if __name__=='__main__':main()
