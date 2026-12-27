"""Однократная подготовка версионированного набора констант по опорному полёту с отсечкой 100 с."""
import copy,json,math,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]


# Явная подготовка фиксированного набора по отдельному опорному полёту 100 с. Обычное сравнение этот
# инструмент не вызывает.
def main():
    temporary=ROOT/'model/physics/.reference100.json'
    subprocess.run([sys.executable,str(ROOT/'model/programming/prepare_full_flight.py'),
                    '--reference-run','validation-20261210-163716','--out',str(temporary)],check=True)
    p=json.loads(temporary.read_text(encoding='utf-8'))
    # Берём только параметры среды, аппарата и аэродинамики, не копируем измеренные времена событий.
    frozen={key:copy.deepcopy(p[key]) for key in ['body','atmosphere','initial','masses','main_engine','retro','aerodynamics']}
    frozen.update(version='fixed-ksp-bdb-v1',mode='fixed_constants',
        empirical_reference_run='validation-20261210-163716',
        empirical_reference_sha256=p['sources_sha256'],
        note='Hardware and environment parameters are fixed; effective drag was identified on the SEPARATE 100 s reference. No 125 s measurements or recorded event times are stored here.')
    # Фиксируем номинальный массовый расход BDB вместо расхода, подогнанного по выбранному полёту.
    frozen['main_engine']['flow_kg_s']=p['main_engine']['nominal_flow_kg_s']
    frozen['main_engine']['flow_note']='Fixed nominal BDB flow, not estimated from the compared flight.'
    # Independent idealization: use strictly radial thrust rather than carrying over a tilt
    # estimated from reference-flight pitch telemetry.
    frozen['main_engine']['tilt_west_deg']=0.0
    frozen['main_engine']['tilt_note']='Idealized radial thrust; zero tilt is an assumption, not a measured nozzle alignment.'
    frozen['initial']['note']='Initial conditions and default flat ground from the separate 100 s reference. Override ground explicitly for a different known terrain; no compared-flight data is read.'
    # Масса при отделении носителя — фиксированная характеристика полезной нагрузки, а не скачок, подбираемый отдельно для каждого полёта.
    for key in ['booster_drop_kg','final_kg']:frozen['masses'].pop(key,None)
    # Удаляем зависимости и цель старой калибровки, привязанные к измерениям отдельного полёта.
    frozen['aerodynamics'].pop('capsule_cds_by_altitude',None)
    frozen['aerodynamics'].pop('cutoff_speed_calibration_target_m_s',None)
    # Продолжаем профиль давления выше области опорных измерений экспонентой. Это приближение, не
    # текущая телеметрия.
    pressure=frozen['atmosphere']['pressure_atm_table'][:-1]
    last_h,last_p=pressure[-1]
    for h in range(int(last_h)+500,70000,500):pressure.append([h,last_p*math.exp(-(h-last_h)/5600)])
    pressure.append([70000,0])
    frozen['atmosphere']['pressure_atm_table']=pressure
    frozen['atmosphere']['note']='Fixed density approximation and pressure profile from the 100 s reference; above its coverage pressure is extrapolated exponentially. Not a current-flight measurement.'
    frozen['origins']={
        'body':'Standard Kerbin constants; approximate exponential density assumed.',
        'main_engine':'BDB Redstone_A7 218/249 s and 160 kN vacuum, nominal flow.',
        'retro':'BDB 3 x 3.3 kN, craft 3 x 1.69 units SolidFuel.',
        'masses':'Measured hardware configurations of the separate 100 s reference.',
        'aerodynamics':'Effective coefficients and drag scale calibrated ONLY on the separate 100 s reference; outside its speed range constant endpoint extrapolation.',
        'inflation':'Fixed phenomenological time constants, not literal BDB drag coefficients.',
        'initial':'100 s reference site height and initial conditions; ground height is a scenario assumption.'}
    # Сохраняем версию, происхождение и хеши исходников констант; изменение этого файла — отдельная
    # осознанная калибровка.
    path=ROOT/'model/physics/physics_constants.json'
    path.write_bytes((json.dumps(frozen,ensure_ascii=False,indent=2)+'\n').encode('utf-8'))
    print('Фиксированные опорные константы сохранены:',path)


if __name__=='__main__':main()
