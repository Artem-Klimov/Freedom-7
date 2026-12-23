"""Построить графики по одному или нескольким CSV-файлам телеметрии Freedom 7."""
import argparse
import csv
from pathlib import Path
from run_storage import resolve_run_file

import matplotlib
import numpy as np
matplotlib.use("Agg")
import matplotlib.pyplot as plt


# Визуализирует только игровые измерения одного или нескольких CSV; офлайн-модель самостоятельно не
# рассчитывает.
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_files", type=Path, nargs="+")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    series = [
        ("altitude_m", "Высота над уровнем моря, км", 1000),
        ("vertical_speed_m_s", "Вертикальная скорость, м/с", 1),
        ("g_force_g", "Перегрузка, g", 1),
        ("liquid_fuel_units", "Жидкое топливо на борту, ед. KSP", 1),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(12, 7), layout="constrained")
    paths = [resolve_run_file(value) for value in args.csv_files]
    if args.out is None:
        args.out = paths[0].with_name(paths[0].stem.removesuffix("-telemetry") + "-overview.png") if len(paths) == 1 else Path(__file__).resolve().parents[1] / "figures" / "freedom7-plots.png"
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as file:
            rows = list(csv.DictReader(file))
        # Ноль графика — первый отсчёт не pre_launch; это приближение, не точное время команды
        # запуска.
        first = next((i for i, row in enumerate(rows) if row["situation"] != "pre_launch"), len(rows))
        rows = rows[first:]
        if len(rows) < 2:
            parser.error(f"Недостаточно отсчётов полёта в файле {path}")
        time_zero = float(rows[0]["t_s"])
        times = [float(row["t_s"]) - time_zero for row in rows]
        if np.any(np.diff(times) <= 0):
            parser.error(f"Временные метки полёта в файле {path} должны возрастать.")
        heights = np.array([float(row["altitude_m"]) for row in rows])
        vertical_speed = np.array([float(row["vertical_speed_m_s"]) for row in rows])
        speed_estimated = np.all(vertical_speed == 0) and np.ptp(heights) > 1
        # Если все записанные вертикальные скорости равны нулю при меняющейся высоте, оцениваем
        # dh/dt и отмечаем это в легенде.
        if speed_estimated:
            vertical_speed = np.gradient(heights, times)
        for ax, (key, label, scale) in zip(axes.flat, series):
            values = [float(row[key]) / scale for row in rows]
            legend = path.stem
            if key == "vertical_speed_m_s":
                values = vertical_speed
                if speed_estimated:
                    legend += " (dh/dt)"
            ax.plot(times, values, label=legend)
            ax.set(ylabel=label, xlabel="Время от старта, с")
            ax.grid(alpha=0.25)

        # Крупнейший скачок массы используется как эвристическая метка отделения, не как точный
        # журнал события.
        masses = [float(row["mass_kg"]) for row in rows]
        candidate = max(range(1, len(rows)), key=lambda i: masses[i - 1] - masses[i])
        drop = masses[candidate - 1] - masses[candidate]
        if len(args.csv_files) == 1 and drop > 0.25 * masses[candidate - 1]:
            for ax in axes.flat:
                ax.axvline(times[candidate], color="grey", linestyle="--", label="Отделение (по массе)")

    for ax in axes.flat:
        ax.legend()
    fig.suptitle("Freedom 7 · телеметрия KSP")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.out, dpi=160)
    print(f"График сохранён: {args.out.resolve()}")


if __name__ == "__main__":
    main()

