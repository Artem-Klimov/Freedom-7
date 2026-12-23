"""Одна команда: фиксированная физическая модель → выбранный полёт KSP → графики сравнения."""
import argparse,csv,hashlib,json,math,sys
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'model/programming'))
from run_storage import resolve_run_file
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from fixed_flight import simulate_fixed,write_model
from full_flight import FIELDS


# Проверяем наличие нужных столбцов, непустую таблицу, конечность всех чисел и строго возрастающее
# время. Это структурная проверка, не гарантия физической достоверности.
def load_csv(path):
    with Path(path).open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        required={'t_s','altitude_m','vertical_speed_m_s','surface_speed_m_s','mass_kg','thrust_n','g_force_g'}
        if not required<=set(reader.fieldnames or []):raise ValueError(f'{path}: отсутствуют столбцы {required-set(reader.fieldnames or [])}')
        rows=list(reader)
    if not rows:raise ValueError('Файл телеметрии пуст.')
    for r in rows:
        for key in required:
            if not math.isfinite(float(r[key])):raise ValueError(f'Неконечное числовое значение в столбце {key}')
    if any(float(b['t_s'])<=float(a['t_s']) for a,b in zip(rows,rows[1:])):raise ValueError('Время в телеметрии не возрастает строго.')
    return rows


# Выбираем запись явно или последний завершённый полёт. При --latest читаем CSV и проверяем
# landed/splashed, но не передаём измеренную траекторию в решатель.
def select_run(value,latest):
    if value:
        return resolve_run_file(value)
    if not latest:raise ValueError('Укажите CSV через --run или используйте --latest.')
    candidates=[]
    for p in (ROOT/'runs').rglob('*-telemetry.csv'):
        try:
            rows=load_csv(p)
            if rows[-1].get('situation') not in ['landed','splashed']:continue
            meta=p.with_name(p.name.replace('-telemetry.csv','-run.json'))
            data=json.loads(meta.read_text(encoding='utf-8-sig')) if meta.exists() else {}
            stamp=datetime.fromisoformat(data['started_at']).timestamp() if data.get('started_at') else p.stat().st_mtime
            candidates.append((stamp,p))
        except (ValueError,KeyError,json.JSONDecodeError):continue
    if not candidates:raise ValueError('Завершённый полёт не найден. Укажите его через --run.')
    return max(candidates,key=lambda x:x[0])[1]


# Нули регистратора и автопилота различны. Восстанавливаем сдвиг по пересечениям высот нескольких
# событий. При неоднозначности можно задать --time-offset вручную.
def align_clock(raw,events,explicit):
    if explicit is not None:return explicit,'explicit --time-offset'
    if not events:raise ValueError('При отсутствии событий укажите --time-offset (время регистратора минус время от старта).')
    t=np.array([float(r['t_s']) for r in raw]);h=np.array([float(r['altitude_m']) for r in raw]);estimates=[]
    # Согласование времени влияет только на измерения; рассчитанный сдвиг не передаётся в simulate_fixed.
    for event in events:
        if event['event'] not in ['booster_cutoff','capsule_separation','retropack_jettison','drogue_command','main_parachute_command']:continue
        target=float(event['altitude_m']);event_t=float(event['t_s'])
        guesses=np.where(abs(h-target)<max(500,abs(float(event.get('vertical_speed_m_s',0)))*2))[0]
        for i in guesses:
            if i+1>=len(t) or h[i+1]==h[i]:continue
            if (h[i]-target)*(h[i+1]-target)<=0:
                recorder=t[i]+(target-h[i])*(t[i+1]-t[i])/(h[i+1]-h[i])
                offset=recorder-event_t
                if 0<=offset<=max(3600,t[-1]-event_t):estimates.append(offset)
    if not estimates:raise ValueError('Не удалось согласовать шкалы времени. Укажите --time-offset.')
    # Возможны несколько пересечений одной высоты. Искомый общий сдвиг определяется по самой плотной группе оценок.
    # Одна высота может встречаться на подъёме и спуске. Выбираем самую плотную группу сдвигов при
    # допуске 0,4 с, берём медиану; единственное совпадение недостаточно.
    clusters=[[x for x in estimates if abs(x-v)<.4] for v in estimates]
    best=max(clusters,key=len)
    if len(best)<2:raise ValueError('Сдвиг времени неоднозначен; используйте --time-offset.')
    return float(np.median(best)),f'event altitude alignment, {len(best)} consistent estimates'


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',help='путь к CSV или префикс полёта')
    parser.add_argument('--latest',action='store_true',help='последний завершённый записанный полёт')
    parser.add_argument('--constants',type=Path,default=ROOT/'model/physics/physics_constants.json')
    parser.add_argument('--cutoff',type=float,help='заданное время отсечки; иначе берётся из предстартовых метаданных полёта')
    parser.add_argument('--events',type=Path)
    parser.add_argument('--time-offset',type=float)
    parser.add_argument('--ground-altitude',type=float,help='заданная известная высота поверхности над уровнем моря; по умолчанию фиксирована по опорному полёту')
    parser.add_argument('--dt',type=float,default=.05)
    parser.add_argument('--out',type=Path)
    args=parser.parse_args(argv)
    telemetry=select_run(args.run,args.latest)
    prefix=telemetry.name.removesuffix('-telemetry.csv').removesuffix('.csv')
    # Из предзапускового JSON разрешено брать заданный таймер. Это вход управления, не измеренная
    # траектория.
    meta_path=telemetry.with_name(telemetry.name.replace('-telemetry.csv','-run.json'))
    meta=json.loads(meta_path.read_text(encoding='utf-8-sig')) if meta_path!=telemetry and meta_path.exists() else {}
    cutoff=args.cutoff if args.cutoff is not None else meta.get('requested_cutoff_s')
    if cutoff is None:parser.error('Укажите --cutoff: в метаданных полёта нет предстартовой настройки таймера.')
    out=args.out or ROOT/'model/physics/results'/f'fixed-{prefix}'
    before=args.constants.read_bytes();constants=json.loads(before.decode('utf-8-sig'))
    # Важное разделение: в расчёт входят только фиксированные константы и заданные параметры управления.
    # Фиксированный расчёт получает только константы, отсечку, шаг и при необходимости заранее
    # известную высоту грунта. Текущие высоты, скорости и времена событий не используются для
    # настройки.
    rows,model_events,scenario=simulate_fixed(constants,float(cutoff),args.dt,args.ground_altitude)
    write_model(out,rows,model_events)
    model=np.array(rows)
    raw=load_csv(telemetry)
    ep=resolve_run_file(args.events, '-events.csv') if args.events else telemetry.with_name(telemetry.name.replace('-telemetry.csv','-events.csv'))
    if ep==telemetry:ep=Path('/not-an-events-file')
    events=[]
    if ep.is_file():
        with ep.open(encoding='utf-8-sig',newline='') as event_file:events=list(csv.DictReader(event_file))
    # Согласование часов применяется к измерениям, не к собственной траектории модели. Для основного
    # опыта сдвиг около 1,299911 с.
    offset,alignment=align_clock(raw,events,args.time_offset)
    time=np.array([float(r['t_s'])-offset for r in raw]);valid=time>=0;time=time[valid]
    names=['altitude_m','vertical_speed_m_s','surface_speed_m_s','mass_kg','thrust_n','g_force_g']
    actual={k:np.array([float(r[k]) for r in raw])[valid] for k in names}
    # Игровые измерения и RK4 имеют разные временные сетки; np.interp линейно переносит расчёт на
    # моменты игровых строк.
    predicted={k:np.interp(time,model[:,0],model[:,FIELDS.index(k)]) for k in names}
    # После контакта интерполяция сохраняет крайнее значение; для скорости, тяги и перегрузки
    # используются отдельные замены. Это не модель движения после посадки.
    contact=model[-1,0]
    for k in ['vertical_speed_m_s','surface_speed_m_s','thrust_n']:predicted[k][time>contact]=0
    predicted['g_force_g'][time>contact]=scenario['body']['mu_m3_s2']/(scenario['body']['radius_m']+scenario['initial']['landing_ground_asl_m'])**2/9.80665
    # Ошибка = модель − KSP. MAE — среднее |ошибка|, RMSE — корень среднего квадрата (чувствителен к
    # большим промахам), max_abs — худшая точка.
    stats={}
    for k in names:
        mask=np.ones(len(time),dtype=bool)
        # Для массы исключаем точки в пределах 0,4 с от событий обоих журналов: разрывы при
        # отделениях смещены во времени. Для других величин исключений нет.
        if k=='mass_kg':
            for event in [*events,*model_events]:mask&=abs(time-float(event['t_s']))>.4
        difference=predicted[k]-actual[k]
        stats[k]={'mae':float(np.mean(abs(difference[mask]))),'rmse':float(np.sqrt(np.mean(difference[mask]**2))),'max_abs':float(np.max(abs(difference[mask]))),'n':int(mask.sum())}
    # Сравниваем собственные времена и высоты событий с игровым журналом. Они не обязаны совпадать.
    source_events={e['event']:e for e in events}
    with (out/'events-comparison.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.writer(f);writer.writerow(['event','model_t_s','ksp_t_s','delta_t_s','model_altitude_m','ksp_altitude_m'])
        for event in model_events:
            ref=source_events.get(event['event']);rt=float(ref['t_s']) if ref else None
            writer.writerow([event['event'],event['t_s'],rt,event['t_s']-rt if ref else None,event['altitude_m'],ref['altitude_m'] if ref else None])
    # CSV содержит обе траектории на общей шкале и разность для каждой величины; исходный игровой
    # CSV не меняется.
    with (out/'comparison.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.writer(f);writer.writerow(['t_s']+[f'{k}_{which}' for k in names for which in ['ksp','model','delta']])
        for i,t in enumerate(time):writer.writerow([t]+[v for k in names for v in [actual[k][i],predicted[k][i],predicted[k][i]-actual[k][i]]])
    apex=model[np.argmax(model[:,1])]
    reference=constants.get('empirical_reference_run')
    # Сводка сохраняет происхождение констант, ошибки, апогей, контакт и настройку отсечки. Ошибка
    # апогея не характеризует всю траекторию.
    report={'mode':'fixed_parameters_no_current_flight_fitting','constants_version':constants['version'],
      'constants_sha256':hashlib.sha256(before).hexdigest(),'empirical_reference_run':reference,
      'compared_run':prefix,'same_as_reference':prefix==reference,
      'control':{'requested_cutoff_s':float(cutoff),'source':'CLI' if args.cutoff is not None else 'prelaunch metadata'},
      'clock':{'offset_s':offset,'method':alignment},'ground_asl_m':scenario['initial']['landing_ground_asl_m'],
      'model':{'apogee_m':float(apex[1]),'apogee_t_s':float(apex[0]),'contact_t_s':float(contact),'contact_speed_m_s':float(model[-1,3])},
      'ksp':{'apogee_m':float(max(actual['altitude_m'])),'last_recorded_time_s':float(time[-1]),'touchdown_t_s':float(source_events['touchdown']['t_s']) if 'touchdown' in source_events else None},
      'errors':stats,'note':'No current-flight fit. Approximate physics, ideal attitude and flat prescribed ground; this is not a blind prospective validation.'}
    (out/'summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    # Побайтовый снимок набора параметров позволяет воспроизвести расчёт.
    (out/'constants-snapshot.json').write_bytes(before)
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10})
    # Графики демонстрируют форму и расположение событий: высота/скорость, масса/тяга/перегрузка.
    # График ошибок дополняет их количественными разностями.
    def figure(keys,labels,filename):
        fig,axes=plt.subplots(len(keys),1,figsize=(10,3*len(keys)),sharex=True)
        for ax,key,label in zip(np.atleast_1d(axes),keys,labels):
            scale=1000 if key=='altitude_m' else 1
            ax.plot(time,actual[key]/scale,label='KSP: выбранный полёт',lw=1.5)
            ax.plot(model[:,0],model[:,FIELDS.index(key)]/scale,'--',label='Расчёт: фиксированные параметры',lw=1.2)
            ax.set_ylabel(label);ax.grid(alpha=.3);ax.legend(loc='best',fontsize=8)
            for event in model_events:
                if event['event'] in ['booster_cutoff','capsule_separation','apogee','main_parachute_command']:ax.axvline(event['t_s'],color='gray',alpha=.25,lw=.7)
        np.atleast_1d(axes)[-1].set_xlabel('Время от запуска, с')
        fig.suptitle(f'Freedom 7: {prefix}\nКонстанты {constants["version"]}; опорный полёт {reference}',fontsize=10)
        fig.tight_layout();fig.savefig(out/filename,dpi=150);plt.close(fig)
    figure(['altitude_m','vertical_speed_m_s'],['Высота, км','Вертикальная скорость, м/с'],'trajectory.png')
    figure(['mass_kg','thrust_n','g_force_g'],['Масса, кг','Тяга, Н','Перегрузка, g₀'],'mass-thrust-load.png')
    fig,axes=plt.subplots(2,1,figsize=(10,6),sharex=True)
    for ax,key in zip(axes,['altitude_m','vertical_speed_m_s']):ax.plot(time,predicted[key]-actual[key]);ax.grid(alpha=.3);ax.axhline(0,color='gray',lw=.8)
    axes[0].set_ylabel('Ошибка высоты, м');axes[1].set_ylabel('Ошибка скорости, м/с');axes[1].set_xlabel('Время, с')
    fig.tight_layout();fig.savefig(out/'errors.png',dpi=150);plt.close(fig)
    # Сравнение не должно изменять фиксированные коэффициенты; проверка целостности констант после
    # анализа.
    assert args.constants.read_bytes()==before,'Сравнение не должно изменять константы.'
    print(f'Полёт: {prefix}; константы: {constants["version"]}; без автоматического подбора')
    print(f'Апогей: расчёт {apex[1]/1000:.3f} км / KSP {report["ksp"]["apogee_m"]/1000:.3f} км')
    print(f'Результаты: {out}')
    return report


if __name__=='__main__':main()
