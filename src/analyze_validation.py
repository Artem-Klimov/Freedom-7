"""Сформировать сводку одного завершённого проверочного полёта и сохранить диагностический график."""
import argparse
import csv
import json
from pathlib import Path
import statistics
from run_storage import resolve_run_file
from autopilot import EVENT_LABELS


# Диагностическая сводка завершённого опыта: апогей, времена событий, перегрузки, устойчивость
# подъёма, расход LiquidFuel, скорость перед посадкой.
def summarize(telemetry_path, events_path):
    with telemetry_path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    with events_path.open(encoding="utf-8-sig", newline="") as file:
        events = list(csv.DictReader(file))
    by_name = {row["event"]: row for row in events}
    # Отбрасываем запись без touchdown или с abort.
    if "touchdown" not in by_name or "abort" in by_name:
        raise ValueError("Полёт не был успешно завершён.")
    # Первый отсчёт ступени 7 — приближённый ноль телеметрии; фактические времена событий берём из
    # отдельного журнала.
    first = next(i for i, row in enumerate(rows) if row["stage"] == "7")
    initial_fuel = float(rows[0]["liquid_fuel_units"])
    rows = rows[first:]
    zero = float(rows[0]["ut_s"])
    ascent = [row for row in rows if row["stage"] == "7"]
    coast = [row for row in rows if row["stage"] == "6"]
    final_booster_sample = coast[-1] if coast else ascent[-1]
    # Это оценка начала отсчёта телеметрии; точные времена команд берём из журнала событий.
    times = [float(row["ut_s"]) - zero for row in rows]
    if any(b <= a for a, b in zip(times, times[1:])):
        raise ValueError("В телеметрии сброшено время или повторяются временные метки.")
    landing = float(by_name["touchdown"]["t_s"])
    # Берём несколько отсчётов до контакта и медиану модуля вертикальной скорости, а не последнюю
    # строку уже после посадки.
    before_landing = [abs(float(row["vertical_speed_m_s"])) for row, t in zip(rows, times)
                      if landing - 6 <= t <= landing - 1]
    # Сохраняем сводку и качество дискретизации; максимум всей миссии может относиться к другому
    # этапу, чем максимум подъёма.
    result = {
        "cutoff_s": float(by_name["booster_cutoff"]["t_s"]),
        "apogee_m": max(float(row["altitude_m"]) for row in rows),
        "apogee_event_s": float(by_name["apogee"]["t_s"]),
        "touchdown_s": landing,
        "touchdown_state": by_name["touchdown"]["detail"],
        "pitch_ascent_min_deg": min(float(row["pitch_deg"]) for row in ascent),
        "pitch_ascent_max_deg": max(float(row["pitch_deg"]) for row in ascent),
        "max_roll_command_ascent": max(abs(float(row["roll_input"])) for row in ascent),
        "max_g_ascent": max(float(row["g_force_g"]) for row in ascent),
        "max_g_full_flight": max(float(row["g_force_g"]) for row in rows),
        "landing_vertical_speed_median_m_s": statistics.median(before_landing) if before_landing else None,
        "liquid_fuel_used_before_separation_units": initial_fuel - float(final_booster_sample["liquid_fuel_units"]),
        "sample_count": len(rows),
        "max_sampling_gap_s": max(b - a for a, b in zip(times, times[1:])),
        "telemetry_zero": "first stage-7 sample; may differ from launch command by sampling delay",
        "events": {name: float(row["t_s"]) for name, row in by_name.items()},
    }
    return result, rows, times, by_name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", type=Path, help="идентификатор полёта, папка, префикс или CSV-файл телеметрии")
    args = parser.parse_args()
    telemetry = resolve_run_file(args.prefix)
    prefix = telemetry.with_name(telemetry.name.removesuffix("-telemetry.csv"))
    result, rows, times, events = summarize(
        telemetry, Path(str(prefix) + "-events.csv"))
    summary = Path(str(prefix) + "-summary.json")
    summary.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2, 2, figsize=(12, 8), layout="constrained")
    specs = [
        ("altitude_m", 1000, "Высота над уровнем моря, км"),
        ("vertical_speed_m_s", 1, "Вертикальная скорость, м/с"),
        ("pitch_deg", 1, "Наклон носа к горизонту, °"),
        ("g_force_g", 1, "Перегрузка, g"),
    ]
    for ax, (key, divisor, label) in zip(axes.flat, specs):
        ax.plot(times, [float(row[key]) / divisor for row in rows], linewidth=1.3)
        ax.set(xlabel="Время после запуска, с", ylabel=label)
        ax.grid(alpha=0.25)
        for event, color, caption in [("booster_cutoff", "tab:red", "Выключение"),
                                      ("capsule_separation", "tab:orange", "Отделение"),
                                      ("main_parachute_command", "tab:green", "Основной парашют")]:
            ax.axvline(float(events[event]["t_s"]), color=color, linestyle="--", alpha=0.6, label=caption)
    axes[0, 0].legend(fontsize=8)
    fig.suptitle(f"Freedom 7 · проверка в KSP · {prefix.name}")
    out = prefix.parent / (prefix.name + ".png")
    fig.savefig(out, dpi=160)
    # Этапы полета
    labels = {
        "cutoff_s": "Отсечка двигателя, с",
        "apogee_m": "Апогей, м",
        "apogee_event_s": "Время апогея, с",
        "touchdown_s": "Время посадки, с",
        "touchdown_state": "Тип посадки",
        "pitch_ascent_min_deg": "Минимальный наклон на подъёме, градусы",
        "pitch_ascent_max_deg": "Максимальный наклон на подъёме, градусы",
        "max_roll_command_ascent": "Максимальная команда крена на подъёме",
        "max_g_ascent": "Максимальная перегрузка на подъёме, g",
        "max_g_full_flight": "Максимальная перегрузка за полёт, g",
        "landing_vertical_speed_median_m_s": "Медианная вертикальная скорость перед посадкой, м/с",
        "liquid_fuel_used_before_separation_units": "Расход жидкого топлива до отделения, ед.",
        "sample_count": "Количество отсчётов",
        "max_sampling_gap_s": "Наибольший интервал между отсчётами, с",
        "telemetry_zero": "Начало отсчёта времени",
        "events": "Времена событий, с",
    }
    console_result = {labels.get(key, key): value for key, value in result.items()}
    console_result["Тип посадки"] = {
        "landed": "посадка на сушу", "splashed": "приводнение"
    }.get(result["touchdown_state"], result["touchdown_state"])
    console_result["Начало отсчёта времени"] = (
        "Первый отсчёт ступени 7; может отличаться от команды запуска из-за задержки опроса."
    )
    console_result["Времена событий, с"] = {
        EVENT_LABELS.get(name, name): value for name, value in result["events"].items()
    }
    print(json.dumps(console_result, ensure_ascii=False, indent=2))
    print(f"График сохранён: {out.resolve()}")


if __name__ == "__main__":
    main()
