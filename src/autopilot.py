"""Контроллер полёта аппарата Freedom 7 из BDB, работающий только в KSP."""
import argparse
from run_storage import create_run_prefix, finalize_run_prefix
import csv
import math
from datetime import datetime
from pathlib import Path
import sys
import time

# Проверяем конкретную сборку Freedom 7. EXPECTED задаёт номера ступеней деталей BDB после
# переключения; номера ступеней KSP уменьшаются.
VESSEL = "Freedom 7 - Mercury-Redstone 3"
EXPECTED = {
    "bluedog_redstone_a7_tailunit": 7,
    "bluedog_mercury_les": 6,
    "bluedog_mercury_decoupler": 5,
    "bluedog_mercury_retrorocket": 4,
    "bluedog_mercury_retropack": 3,
    "bluedog_mercury_antennanose": 2,
    "bluedog_mercury_parachute": 1,
    "bluedog_mercury_heatshield": 0,
}
TOUCHDOWN = {"landed", "splashed"}
# NASA SP-4012, том II, таблица 2-30: отключение основного двигателя MR-3 на отметке 00:02:22.
# https://www.nasa.gov/wp-content/uploads/2023/04/sp-4012v2.pdf#page=148
HISTORICAL_CUTOFF_NOTE = (
    "(В реальном полёте Freedom 7 двигатель выключили на T+142 с — 2 мин 22 с после старта.)"
)


# Приводим внутренние имена деталей к одинаковому виду для сверки с EXPECTED.
def part_name(part):
    return part.name.replace(".", "_").lower()


# Предстартовая проверка: аппарат, Кербин, pre_launch, ступень 8, экипаж, разблокировка ступеней,
# число деталей и топливо.
def validate(space):
    vessel = space.active_vessel # Аппарат, выбранный в KSP
    if vessel.name != VESSEL or vessel.orbit.body.name != "Kerbin": # Проверка ракеты и планеты
        raise RuntimeError(f"Загрузите аппарат {VESSEL} на стартовую площадку Кербина.")
    if vessel.situation.name != "pre_launch" or vessel.control.current_stage != 8: # Проверка текущего этапа
        raise RuntimeError("Верните аппарат на стартовую площадку до активации ступеней (ступень 8).")
    if not vessel.crew or vessel.control.stage_lock: # Проверка блокировки и экипажа
        raise RuntimeError("Добавьте члена экипажа и разблокируйте переключение ступеней.")
    found = {} # Перепись всех деталей ракеты
    for part in vessel.parts.all:
        name = part_name(part)
        if name in EXPECTED:
            found.setdefault(name, []).append(part.stage)
    # Три тормозные ракеты должны стоять на одной ступени; остальные ожидаемые детали — по одной.
    for name, stage in EXPECTED.items():
        count = 3 if name.endswith("retrorocket") else 1
        if found.get(name) != [stage] * count: # Сверяем детали с группами
            raise RuntimeError(f"Неверная ступень или количество деталей: {name}: {found.get(name)}")
    if vessel.resources.amount("LiquidFuel") < 1: # Проверка наличия топлива
        raise RuntimeError("В ракете-носителе нет жидкого топлива.")
    return vessel


# Проверяем только время, прошедшее после команды запуска двигателя.
def cutoff_reason(args, elapsed):
    """Возвращает timer, если наступило заданное время отсечки, иначе None."""
    return "timer" if elapsed >= args.cutoff else None


EVENT_LABELS = {
    "liftoff_command": "Команда на запуск двигателя",
    "liftoff_detected": "Отрыв от стартовой площадки",
    "booster_cutoff": "Выключение двигателя",
    "escape_tower_jettison": "Команда на сброс башни спасения",
    "capsule_separation": "Команда на отделение капсулы",
    "apogee": "Достижение апогея",
    "retrofire": "Команда на включение тормозных двигателей",
    "retropack_jettison": "Команда на сброс тормозного блока",
    "drogue_command": "Команда на выпуск стабилизирующего парашюта",
    "main_parachute_command": "Команда на выпуск основного парашюта",
    "landing_bag_command": "Команда на выпуск посадочной подушки",
    "touchdown": "Касание поверхности",
    "abort": "Автопилот остановлен",
}


WAIT_LABELS = {
    "liftoff": "отрыв от площадки",
    "booster cutoff": "выключение двигателя",
    "capsule separation": "отделение капсулы",
    "apogee": "апогей",
    "retrofire": "включение тормозных двигателей",
    "retropack jettison": "сброс тормозного блока",
    "drogue window": "условия выпуска стабилизирующего парашюта",
    "main parachute window": "условия выпуска основного парашюта",
    "landing bag": "выпуск посадочной подушки",
    "touchdown": "касание поверхности",
}


def mission_time(seconds):
    return "T+" + f"{seconds:.1f}".replace(".", ",") + " с"


# Для вывода переводим метры в км, Н в кН, газ 0…1 в проценты. Команды тангажа, рыскания и крена — управляющие значения от −1 до
# +1, а не измеренные углы.
def format_status(data):
    """Одна строка консольного вывода: скорости относительно планеты, углы относительно местного горизонта."""
    return (
        f"{mission_time(data['elapsed'])} | ст. {data['stage']} | "
        f"h={data['altitude'] / 1000:.2f} км | "
        f"Vверт={data['vertical_speed']:+.1f}, V={data['speed']:.1f} м/с | "
        f"наклон={data['pitch']:.1f}°, крен={data['roll']:.1f}°, "
        f"ωкр={data['roll_rate']:+.1f}°/с | "
        f"α={data['aoa']:.1f}° | {data['g_force']:.2f} g | "
        f"газ={data['throttle'] * 100:.0f}%, тяга={data['thrust'] / 1000:.1f} кН | "
        f"топливо/окислитель={data['fuel']:.1f}/{data['oxidizer']:.1f} ед. | "
        f"ошибка автопилота={data['ap_error']}"
        f" | команды тангаж/рыскание/крен={data['pitch_input']:+.2f}/{data['yaw_input']:+.2f}/{data['roll_input']:+.2f}"
    )


# Пояснение следующего ожидаемого этапа для оператора; эти строки не управляют полётом.
def describe_event(name, elapsed, detail, args):
    if name == "abort":
        return f"{mission_time(elapsed)}  Автопилот остановлен: {detail}"
    cutoff_time = mission_time(args.cutoff)
    cutoff_hint = cutoff_time
    next_events = {
        "liftoff_command": ("отрыв от площадки", "при вертикальной скорости выше 3 м/с"),
        "liftoff_detected": ("выключение двигателя", cutoff_hint),
        "booster_cutoff": ("сброс башни спасения", f"сразу, около {mission_time(elapsed)}"),
        "escape_tower_jettison": ("отделение капсулы",
                                  f"около {mission_time(elapsed + 10.5)}, через 10,5 с после выключения двигателя"),
        "capsule_separation": ("апогей", "при переходе вертикальной скорости через ноль"),
        "apogee": ("включение тормозных двигателей",
                   f"около {mission_time(elapsed + 3)}, через 3 с после апогея"),
        "retrofire": ("сброс тормозного блока",
                      f"около {mission_time(elapsed + 60)}, через 60 с после включения тормозных двигателей"),
        "retropack_jettison": ("стабилизирующий парашют",
                              "на снижении, не выше 6,4 км над поверхностью и не быстрее 230 м/с"),
        "drogue_command": ("основной парашют",
                           "на снижении, не выше 3,05 км над поверхностью и не быстрее 95 м/с"),
        "main_parachute_command": ("выпуск посадочной подушки",
                                    "на снижении, не выше 1 км над поверхностью и не быстрее 25 м/с"),
        "landing_bag_command": ("касание поверхности", "при контакте с сушей или водой"),
    }
    label = EVENT_LABELS[name]
    if name == "booster_cutoff":
        label += " — по таймеру"
    if name == "touchdown":
        label = {"landed": "Посадка на сушу", "splashed": "Приводнение"}.get(detail, label)
        return f"{mission_time(elapsed)}  {label}. Полёт завершён."
    next_label, timing = next_events[name]
    return f"{mission_time(elapsed)}  {label}. Далее: {next_label} ({timing})."


# Конечный автомат: этапы проходят последовательно, на каждом переходе повторно проверяются условия.
# Низкоуровневое управление ориентацией выполняет KSP
class Mission:
    def __init__(self, space, vessel, writer, output, args):
        self.space = space
        self.vessel = vessel
        self.writer = writer
        self.args = args
        self.output = output
        # UT — игровое универсальное время; разность с zero даёт секунды от команды запуска
        self.zero = space.ut
        self.expected_stage = 8
        self.next_status_wall = 0
        self.bind(vessel)

    # Создаём интерфейсы kRPC к текущему аппарату. body_frame вращается с Кербином (поверхностные
    # скорости), local_frame связан с местным горизонтом (углы). При неизменном аппарате сохраняем
    # контроллер.
    def bind(self, vessel):
        # Переключение ступени не обязательно меняет аппарат. Сохраняем включённый контроллер и его цель.
        if vessel == self.vessel and hasattr(self, "pilot"):
            return
        self.vessel = vessel
        self.body_frame = vessel.orbit.body.reference_frame
        self.local_frame = vessel.surface_reference_frame
        self.flight = vessel.flight(self.body_frame)
        self.attitude = vessel.flight(self.local_frame)
        self.pilot = vessel.auto_pilot

    # Отдельный CSV событий фиксирует момент команды, высоту, скорости и ступень до действия. Это не
    # непрерывная телеметрия. Для abort не читаем потенциально недоступные параметры аппарата.
    def event(self, name, detail=""):
        elapsed = self.space.ut - self.zero
        if name == "abort":
            self.writer.writerow([round(elapsed, 2), name, "", "", "", "", self.expected_stage, detail])
        else:
            self.writer.writerow([round(elapsed, 2), name, self.flight.mean_altitude,
                                  self.flight.speed, self.flight.vertical_speed,
                                  self.vessel.orbit.apoapsis_altitude, self.expected_stage, detail])
        self.output.flush()
        print(describe_event(name, elapsed, detail, self.args), flush=True)

    # Проверяем, что предыдущая ступень именно number + 1 и совпадает с ожидаемой; записываем
    # команду до переключения. Новый номер подтверждает переключение, но не физическое окончание
    # отделения или раскрытия.
    def stage(self, number, name, detail=""):
        vessel = self.space.active_vessel
        current = vessel.control.current_stage
        if vessel != self.vessel or current != number + 1 or current != self.expected_stage:
            raise RuntimeError(f"Неожиданный аппарат или ступень перед событием «{EVENT_LABELS.get(name, name)}» (текущая ступень: {current}).")
        self.event(name, detail)
        vessel.control.activate_next_stage()
        self.expected_stage = number
        self.bind(self.space.active_vessel)
        if self.vessel.control.current_stage != number:
            raise RuntimeError(f"KSP не переключился на ступень {number}.")

    # ready(now) — условие перехода, update(now) — необязательная коррекция ориентации. Проверяем
    # состояние повторно, а не ждём единственным sleep. Тайм-аут использует реальные монотонные
    # часы, даже если игра на паузе.
    def wait(self, name, ready, wall_timeout, update=None):
        deadline = time.monotonic() + wall_timeout
        while time.monotonic() < deadline:
            if self.space.active_vessel != self.vessel:
                raise RuntimeError("Активный аппарат изменился.")
            if self.vessel.situation.name in TOUCHDOWN and name != "touchdown":
                raise RuntimeError(f"Капсула достигла поверхности до этапа «{WAIT_LABELS.get(name, name)}».")
            now = self.space.ut
            if ready(now):
                return now
            if update:
                update(now)
            self.print_status(now)
            # Пауза 0,15 реальной секунды плюс RPC.
            time.sleep(0.15)
        raise RuntimeError(f"Истекло время ожидания этапа «{WAIT_LABELS.get(name, name)}». Перейдите к ручному управлению в KSP.")

    # Вывод ограничен по реальному времени, отдельно от частоты телеметрии. Угол и угловая скорость
    # — измерения, команды тангажа, рыскания и крена — управляющие воздействия.
    def print_status(self, now):
        wall_now = time.monotonic()
        if wall_now < self.next_status_wall:
            return
        self.next_status_wall = wall_now + self.args.status_interval
        try:
            ap_error = f"{self.pilot.error:.1f}°"
        except RuntimeError:
            ap_error = "—"
        control = self.vessel.control
        resources = self.vessel.resources
        # Угловая скорость аппарата в собственной вращающейся системе отсчёта равна нулю. Измеряем
        # её относительно планеты, затем преобразуем вектор в оси аппарата.
        angular_velocity = self.vessel.angular_velocity(self.body_frame)
        local_angular_velocity = self.space.transform_direction(
            angular_velocity, self.body_frame, self.vessel.reference_frame)
        roll_rate = math.degrees(local_angular_velocity[1])
        print(format_status({
            "elapsed": now - self.zero, "stage": self.expected_stage,
            "altitude": self.flight.mean_altitude,
            "vertical_speed": self.flight.vertical_speed, "speed": self.flight.speed,
            "pitch": self.attitude.pitch, "roll": self.attitude.roll,
            "aoa": self.attitude.angle_of_attack, "g_force": self.flight.g_force,
            "throttle": control.throttle, "thrust": self.vessel.thrust,
            "fuel": resources.amount("LiquidFuel"), "oxidizer": resources.amount("Oxidizer"),
            "ap_error": ap_error,
            "roll_rate": roll_rate, "pitch_input": control.pitch,
            "yaw_input": control.yaw, "roll_input": control.roll,
        }), flush=True)

    # Только после отделения капсулы передаём управление ориентацией встроенному AutoPilot kRPC.
    # SAS и AutoPilot не работают одновременно, поэтому SAS отключается на этом этапе.
    def engage_capsule_autopilot(self):
        self.vessel.control.sas = False
        self.pilot.reference_frame = self.local_frame
        self.pilot.engage()

    # Преобразуем вектор скорости из вращающейся системы Кербина в местные оси, нормируем до
    # единичной длины и меняем знак. Цель противоположна скорости; ориентация экрана зависит от
    # управляющей оси конкретной капсулы.
    def heatshield_forward(self, _now):
        velocity = self.flight.velocity
        if self.flight.speed > 10:
            local = self.space.transform_direction(velocity, self.body_frame, self.local_frame)
            magnitude = sum(x*x for x in local) ** 0.5
            if magnitude > 1:
                self.pilot.target_direction = tuple(-x / magnitude for x in local)

    # Три условия одновременно: аппарат снижается, находится выше поверхности и не выше заданной
    # высоты AGL, а полная скорость не превышает порога. ASL в CSV — другая высота
    def chute_ready(self, altitude, speed):
        flight = self.flight
        return (
            flight.vertical_speed < 0 and 0 < flight.surface_altitude <= altitude
            and flight.speed <= speed
        )

    # До зажигания сбрасываем старые команды, отключаем kRPC AutoPilot и RCS, включаем штатный SAS
    # удержания ориентации.
    def prepare_ascent(self):
        """Настроить управление до зажигания, не сохраняя прежние управляющие команды."""
        control = self.vessel.control
        control.throttle = 0
        self.pilot.disengage()
        control.pitch = 0
        control.yaw = 0
        control.roll = 0
        control.rcs = False
        control.sas = True
        control.sas_mode = self.space.SASMode.stability_assist

    # Весь сценарий полёта: проверенные переходы от зажигания до landed/splashed. Все задержки
    # физических событий отсчитываются по игровому UT.
    def fly(self, args):
        self.prepare_ascent()
        control = self.vessel.control
        control.throttle = 1
        self.zero = self.space.ut
        # Ступень 7 — команда запуска двигателя. Отрыв фиксируется отдельно, когда вертикальная
        # скорость превысит 3 м/с.
        self.stage(7, "liftoff_command",
                   f"ascent_guidance=sas; cutoff_s={args.cutoff:g}")
        self.wait("liftoff", lambda _: self.flight.vertical_speed > 3, 25)
        self.event("liftoff_detected")

        # На подъёме штатный SAS удерживает стартовую ориентацию. При потере подъёма прекращаем полёт.
        def ascent(_now):
            if self.flight.vertical_speed < -5:
                raise RuntimeError(
                    "Ракета начала снижаться до выключения двигателя. "
                    "Тяга будет отключена; верните аппарат на старт."
                )

        # По истечении заданного игрового времени выключаем тягу. Фактическая команда может
        # немного запаздывать из-за дискретного опроса. Сам двигатель в KSP способен остановиться
        # раньше, если физически исчерпает запас топлива.
        self.wait("booster cutoff",
                  lambda now: cutoff_reason(args, now - self.zero) is not None,
                  300, ascent)
        self.vessel.control.throttle = 0
        cutoff_ut = self.space.ut
        self.event("booster_cutoff", f"timer; requested_time_s={args.cutoff:g}")
        # Ступень 6 — сброс башни спасения сразу после отсечки; ступень 5 — отделение капсулы через
        # 10,5 игровых секунд. После отделения включаем RCS и встроенный AutoPilot.
        self.stage(6, "escape_tower_jettison")
        self.wait("capsule separation", lambda now: now >= cutoff_ut + 10.5, 60)
        self.pilot.disengage()
        self.stage(5, "capsule_separation")
        self.vessel.control.rcs = True
        self.engage_capsule_autopilot()
        self.heatshield_forward(self.space.ut)

        # Апогей обнаруживаем по переходу вертикальной скорости через ноль. Полная скорость может
        # быть ненулевой из-за горизонтальной составляющей.
        apogee_ut = self.wait("apogee", lambda _: self.flight.vertical_speed <= 0,
                              600, self.heatshield_forward)
        self.event("apogee")
        # Команда тормозных двигателей через 3 с после обнаружения апогея; тормозной блок сбрасываем
        # через 60 с после этой команды.
        self.wait("retrofire", lambda now: now >= apogee_ut + 3, 45, self.heatshield_forward)
        self.stage(4, "retrofire")
        retro_ut = self.space.ut
        self.wait("retropack jettison", lambda now: now >= retro_ut + 60, 160, self.heatshield_forward)
        self.stage(3, "retropack_jettison")

        # Стабилизирующий купол: снижение, AGL ≤ 6400 м и скорость ≤ 230 м/с. Ориентацию до команды
        # поддерживаем экраном вперёд.
        self.wait("drogue window", lambda _: self.chute_ready(6400, 230),
                  900, self.heatshield_forward)
        self.pilot.disengage()
        self.vessel.control.rcs = False
        self.stage(2, "drogue_command")
        # Основной купол: AGL ≤ 3050 м и скорость ≤ 95 м/с. Если скорость слишком велика, ждём даже
        # после прохождения порога высоты.
        self.wait("main parachute window", lambda _: self.chute_ready(3050, 95), 850)
        self.stage(1, "main_parachute_command")
        # Посадочная подушка: снижение, AGL ≤ 1000 м, скорость ≤ 25 м/с.
        self.wait("landing bag", lambda _: self.chute_ready(1000, 25), 900)
        self.stage(0, "landing_bag_command")

        # Окончание миссии по состоянию landed или splashed, не по нулевой скорости отдельного
        # отсчёта.
        self.wait("touchdown", lambda _: self.vessel.situation.name in TOUCHDOWN, 900)
        self.event("touchdown", self.vessel.situation.name)

    # При отказе стараемся выключить газ, освободить управление, обнулить команды вращения и
    # включить SAS. Потеря связи может помешать доставке команд; это не автоматический запуск LES.
    def release(self):
        try:
            self.vessel.control.throttle = 0
            self.pilot.disengage()
            self.vessel.control.pitch = 0
            self.vessel.control.yaw = 0
            self.vessel.control.roll = 0
            self.vessel.control.sas = True
            self.vessel.control.sas_mode = self.space.SASMode.stability_assist
        except Exception as error:
            print(f"Перейдите к ручному управлению в KSP: {error}", file=sys.stderr)


# Интерактивный ввод до подключения к игре; явный --cutoff не требует вопроса. Проверяем диапазон
# 30–160 с и принимаем десятичную запятую.
def choose_cutoff(args):
    """Запросить время отсечки до подключения к KSP; если оно задано в командной строке, ввод не требуется."""
    if not args.prompt_cutoff:
        return
    while True:
        try:
            value = input(
                f"На какой секунде после старта выключить тягу? "
                f"От 30 до 160 с, Enter — {args.cutoff:g} с: "
            ).strip()
        except EOFError as error:
            raise RuntimeError(
                "Не удалось прочитать время. Укажите его в команде: --launch --cutoff 115."
            ) from error
        try:
            seconds = float(value.replace(",", ".")) if value else args.cutoff
        except ValueError:
            seconds = None
        if seconds is not None and 30 <= seconds <= 160:
            args.cutoff = seconds
            return
        print("Введите число от 30 до 160, например 115 или 115,5.", flush=True)


# Без --launch доступна только проверка; запуск требует явного разрешения. Отсечка по таймеру.
def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launch", action="store_true",
                        help="разрешить команды полёта; по умолчанию только предстартовая проверка без управления")
    parser.add_argument("--cutoff", type=float,
                        help="Время отсечки в секундах после запуска; если не задано, запрашивается при --launch (Enter: 105)")
    parser.add_argument("--events", type=Path)
    parser.add_argument("--status-interval", type=float, default=1,
                        help="интервал вывода телеметрии в реальных секундах (0,2–60, по умолчанию 1)")
    args = parser.parse_args(argv)
    args.prompt_cutoff = args.launch and args.cutoff is None
    if args.cutoff is None:
        args.cutoff = 105
    if not 30 <= args.cutoff <= 160:
        parser.error("Допустимое время отсечки: 30–160 с.")
    if not 0.2 <= args.status_interval <= 60:
        parser.error("Интервал --status-interval должен быть от 0,2 до 60 секунд.")
    return args


def main():
    args = parse_args()
    print(HISTORICAL_CUTOFF_NOTE, flush=True)
    try:
        choose_cutoff(args)
        import krpc
        # kRPC: клиент Python подключается к серверу мода KSP на этом же компьютере (127.0.0.1). RPC
        # читает свойства или отправляет команды; физику игрового полёта рассчитывает KSP.
        conn = krpc.connect(name="Freedom 7 autopilot", address="127.0.0.1")
        try:
            vessel = validate(conn.space_center) # Предстартовая проверка
            print("Предстартовая проверка пройдена: Freedom 7, Кербин, корректные ступени BDB.", flush=True)
            print("Подъём: SAS — удержание стартовой ориентации, без раннего наклона.", flush=True)
            cutoff_time = mission_time(args.cutoff)
            print(f"Режим запуска: выключение двигателя по таймеру на {cutoff_time}.", flush=True)
            if not args.launch:
                return 0
            prefix = None if args.events else create_run_prefix("flight", args.cutoff, pending=True)
            path = args.events or Path(str(prefix) + "-events.csv")
            path.parent.mkdir(parents=True, exist_ok=True)
            # Режим x запрещает перезапись существующего журнала; UTF-8 для кириллицы, newline=''
            # для CSV.
            with path.open("x", encoding="utf-8", newline="") as output: # Создание журнала -events.csv
                writer = csv.writer(output)
                writer.writerow(["t_s", "event", "altitude_m", "speed_m_s", "vertical_speed_m_s",
                                 "predicted_apogee_m", "stage_before", "detail"]) # Запись строки названий столбцов
                print(f"Журнал событий: {path.resolve()}", flush=True)
                mission = Mission(conn.space_center, vessel, writer, output, args)
                try:
                    mission.fly(args) # Запуск полета
                except (Exception, KeyboardInterrupt) as error:
                    try:
                        mission.event("abort", str(error) or "Остановлено через Ctrl+C")
                    except Exception as log_error:
                        print(f"Не удалось записать причину остановки: {log_error}", file=sys.stderr)
                    mission.release()
                    raise
            if prefix is not None:
                prefix = finalize_run_prefix(prefix, path, successful=True)
                print(f"Директория полёта: {prefix.parent}", flush=True)
        finally:
            conn.close()
    except (Exception, KeyboardInterrupt) as error:
        print(f"Остановлено: {str(error) or 'прервано оператором'}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

