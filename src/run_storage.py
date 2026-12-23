"""Отдельные папки полётов и поиск входных файлов с поддержкой старых путей."""
import csv
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"


def create_run_prefix(kind, cutoff, *, runs_dir=RUNS, stamp=None, pending=False):
    """Создать уникальную папку полёта и вернуть префикс имён её файлов."""
    stamp = stamp or datetime.now().strftime("%Y%m%d-%H%M%S")
    label = "unknown" if cutoff is None else f"{float(cutoff):g}s"
    stem = f"{kind}-{stamp}"
    runs_dir.mkdir(parents=True, exist_ok=True)
    for i in range(1000):
        name = stem if i == 0 else f"{stem}-{i:02d}"
        final_folder = runs_dir / f"{name}-cutoff-{label}"
        pending_folder = final_folder.with_name(final_folder.name + "-incomplete")
        if final_folder.exists() or pending_folder.exists(): # Проверка на уникальность имени директории
            continue
        folder = pending_folder if pending else final_folder
        try:
            folder.mkdir()
        except FileExistsError:
            continue
        return folder / name
    raise FileExistsError(f"Не удалось создать уникальную директорию полёта для {stem}")


def flight_completed(events_path):
    """Для подтверждения завершения требуется посадка без аварийного прерывания"""
    try:
        with Path(events_path).open(encoding="utf-8-sig", newline="") as file:
            events = list(csv.DictReader(file))
    except (OSError, csv.Error, UnicodeError):
        return False
    return (any(row.get("event") == "touchdown" and row.get("detail") in {"landed", "splashed"}
                for row in events) and not any(row.get("event") == "abort" for row in events))


def finalize_run_prefix(prefix, events_path, *, successful):
    """Удалить отметку незавершённого полёта только после подтверждения успешного завершения."""
    prefix = Path(prefix)
    folder = prefix.parent
    if not successful or not flight_completed(events_path) or not folder.name.endswith("-incomplete"):
        return prefix
    finished = folder.with_name(folder.name.removesuffix("-incomplete"))
    if finished.exists():
        raise FileExistsError(f"Перезапись директории полёта запрещена: {finished}")
    folder.rename(finished)
    return finished / prefix.name


def resolve_run_file(value, suffix="-telemetry.csv", *, runs_dir=RUNS):
    """Принимать путь к файлу, папку полёта, старый префикс или прежний относительный путь без вложенной папки."""
    path = Path(value)
    if path.is_file():
        return path.resolve()
    for folder in (path, runs_dir / path.name, runs_dir / (path.name + "-incomplete")):
        if folder.is_dir():
            candidates = sorted(folder.glob(f"*{suffix}"))
            if len(candidates) == 1:
                return candidates[0].resolve()
            raise ValueError(f"В директории {folder} ожидался ровно один файл с окончанием {suffix}, найдено: {len(candidates)}")
    name = path.name if path.name.endswith(suffix) else path.name + suffix
    candidates = sorted(runs_dir.rglob(name))
    if len(candidates) == 1:
        return candidates[0].resolve()
    if candidates:
        raise ValueError(f"Найдено несколько полётов для {value}; укажите полный путь")
    raise FileNotFoundError(f"Не найден файл полёта: {value}")
