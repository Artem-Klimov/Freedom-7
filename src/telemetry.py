"""Записывать телеметрию активного полёта KSP через локальное подключение. См. README.md."""
import argparse
from run_storage import create_run_prefix
import csv
from datetime import datetime
from pathlib import Path
import time

# Схема CSV: время, ступень, состояние, высота ASL, вертикальная и полная скорость, перегрузка,
# координаты, масса, тяга, ресурсы, углы и команды. Порядок столбцов должен совпадать с порядком
# потоков.
FIELDS = (
    "t_s", "ut_s", "stage", "situation", "altitude_m", "vertical_speed_m_s",
    "surface_speed_m_s", "g_force_g", "latitude_deg", "longitude_deg",
    "mass_kg", "thrust_n", "liquid_fuel_units", "oxidizer_units",
    "pitch_deg", "heading_deg", "roll_deg", "angle_of_attack_deg",
    "pitch_input", "yaw_input", "roll_input",
)
END = {"splashed", "landed"}

# Создаём потоки kRPC вместо отдельных обычных RPC-запросов каждой величины на каждом проходе.
# Потоки обновляются сервером, но не гарантируют строгой одновременности всех значений строки.
def vessel_streams(conn, vessel):
    # Вращающаяся система Кербина — для скоростей относительно поверхности; местная система — для
    # тангажа, курса, крена и угла атаки.
    flight = vessel.flight(vessel.orbit.body.reference_frame)
    attitude = vessel.flight(vessel.surface_reference_frame)
    resources = vessel.resources
    streams = []
    for target, prop in (
        (vessel.control, "current_stage"), (vessel, "situation"),
        (flight, "mean_altitude"), (flight, "vertical_speed"),
        (flight, "speed"), (flight, "g_force"), (flight, "latitude"),
        (flight, "longitude"), (vessel, "mass"), (vessel, "thrust"),
    ):
        streams.append(conn.add_stream(getattr, target, prop))
    for resource in ("LiquidFuel", "Oxidizer"):
        streams.append(conn.add_stream(resources.amount, resource))
    for prop in ("pitch", "heading", "roll", "angle_of_attack"):
        streams.append(conn.add_stream(getattr, attitude, prop))
    for prop in ("pitch", "yaw", "roll"):
        streams.append(conn.add_stream(getattr, vessel.control, prop))
    return streams

# Непрерывная запись отдельно от автопилота. Нуль регистратора — первая строка, не команда запуска;
# при сравнении часы согласуются.
END_LABELS = {"landed": "посадка на сушу", "splashed": "приводнение"}


def record(conn, writer, output, frequency):
    space = conn.space_center
    vessel = space.active_vessel
    ut = conn.add_stream(getattr, space, "ut")
    streams = vessel_streams(conn, vessel)
    started = None
    previous_ut = None
    situation_before = None
    print(f"Запись телеметрии аппарата {vessel.name}. Можно запускать ракету. Ctrl+C останавливает запись.", flush=True)
    while True:
        active = space.active_vessel
        # При смене активного аппарата пересоздаём потоки и следуем за ним. Автопилот, напротив,
        # останавливается при неожиданной смене.
        if active != vessel:
            for stream in streams:
                stream.remove()
            vessel = active
            streams = vessel_streams(conn, vessel)
            print(f"Отслеживается аппарат: {vessel.name}", flush=True)
        now = ut()
        # Не пишем повторный отсчёт, если игровое UT не изменилось (например, на паузе).
        if now != previous_ut:
            stage, situation, *values = [stream() for stream in streams]
            state = situation.name.lower()
            if started is None:
                started = now
            writer.writerow([round(now-started, 4), round(now, 4), stage, state, *values])
            # Сбрасываем буфер Python после каждой строки. Это уменьшает потери при остановке
            output.flush()
            # Завершаем запись при переходе в landed/splashed; для landed ждём более 15 игровых
            # секунд от начала записи. Это эвристика, а не проверка длительной неподвижности.
            if situation_before is not None and situation_before not in END and state in END:
                if state == "splashed" or now-started > 15:
                    print(f"Полёт завершён: {END_LABELS.get(state, state)}.", flush=True)
                    return
            situation_before = state
            previous_ut = now
        # По умолчанию 5 Гц означает паузу 0,2 реальной секунды плюс накладные расходы; интервалы
        # игрового времени могут быть неодинаковы.
        time.sleep(1 / frequency)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hz", type=float, default=5)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--cutoff", type=float, help="запланированное время отсечки для имени папки отдельной записи (не управляет полётом)")
    args = parser.parse_args()
    if not 0 < args.hz <= 20:
        parser.error("Частота --hz должна быть больше 0 и не выше 20 Гц.")
    path = args.out
    try:
        import krpc
    except ImportError:
        parser.exit(1, "Установите клиент kRPC для Python: python -m pip install krpc==0.5.4\n")
    try:
        # Подключение клиента к локальному серверу kRPC; запись не включает двигатель.
        conn = krpc.connect(name="Freedom 7 telemetry", address="127.0.0.1")
    except OSError as error:
        parser.exit(1, f"Не удалось подключиться к kRPC. Запустите сервер в KSP и повторите попытку. {error}\n")
    try:
        path = path or Path(str(create_run_prefix("recording", args.cutoff)) + "-telemetry.csv")
        path.parent.mkdir(parents=True, exist_ok=True)
        # Режим x не перезаписывает существующий файл; newline='' корректен для CSV.
        with path.open("x", encoding="utf-8", newline="") as output:
            print(f"Файл телеметрии CSV: {path.resolve()}", flush=True)
            writer = csv.writer(output)
            writer.writerow(FIELDS)
            record(conn, writer, output, args.hz)
    except KeyboardInterrupt:
        print("\nЗапись остановлена. CSV-файл сохранён.")
    except FileExistsError:
        parser.exit(1, f"Файл уже существует: {path}\n")
    finally:
        conn.close()

if __name__ == "__main__":
    main()
