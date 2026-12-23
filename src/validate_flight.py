"""Выполнить один проверочный запуск KSP с новой телеметрией и снимком версий скриптов."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from datetime import datetime

import autopilot
from run_storage import create_run_prefix, finalize_run_prefix, flight_completed


# Организует один эксперимент: настройки и хеши версий, регистратор отдельным процессом, ожидание
# готовности, автопилот, код завершения и уборка процессов.
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launch", action="store_true", help="разрешить запуск; без этого флага выполняется только проверка") # Разрешение прогона
    parser.add_argument("--cutoff", type=float, default=125) # Время отсечки основного двигателя
    args = parser.parse_args()
    flight_args = ["--cutoff", str(args.cutoff)]
    autopilot.parse_args(flight_args)
    root = Path(__file__).resolve().parents[1] # Абсолютный путь к корню проекта
    source = root / "src"
    # Без разрешения запуска выполняется только проверка аппарата.
    if not args.launch:
        return subprocess.call([sys.executable, str(source / "autopilot.py"), *flight_args]) # Запуск скрипта автопилота (только проверка)

    # Один ID объединяет CSV телеметрии, журнал событий, лог регистратора и JSON метаданных.
    prefix = create_run_prefix("validation", args.cutoff, pending=True)
    csv_path = Path(str(prefix) + "-telemetry.csv")
    events_path = Path(str(prefix) + "-events.csv")
    log_path = Path(str(prefix) + "-recorder.log")
    metadata_path = Path(str(prefix) + "-run.json")
    # SHA-256 позволяет проверить, изменились ли скрипты.
    metadata = {
        "guidance": "sas", "requested_cutoff_s": args.cutoff,
        "run_directory": prefix.parent.name, "status": "incomplete",
        "telemetry": csv_path.name, "events": events_path.name,
        "script_sha256": {"src/" + name: hashlib.sha256((source / name).read_bytes()).hexdigest()
                          for name in ("autopilot.py", "telemetry.py", "validate_flight.py", "run_storage.py")},
        "started_at": datetime.now().astimezone().isoformat(),
    }
    csv_path.parent.mkdir(exist_ok=True) # Создание директории для файла, если она отсутствует
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8") # Запись настройки прогонов в ...-run.json
    env = os.environ.copy() # Копия служебных настроек окружения
    env["PYTHONIOENCODING"] = "utf-8"
    print(f"Проверочный полёт: {prefix.parent.name}\nДиректория: {prefix.parent}", flush=True) # Вывод имени прогона
    try:
        with log_path.open("x", encoding="utf-8") as recorder_log: # Создание ...-recorder.log
            # Регистратор работает в отдельном процессе. Запись должна начаться до команды запуска.
            recorder = subprocess.Popen(
                [sys.executable, str(source / "telemetry.py"), "--out", str(csv_path)],
                cwd=root, env=env, stdout=recorder_log, stderr=subprocess.STDOUT) # Запускаем запись телеметрии отдельным процессом
            try:
                # Ждём не более 15 реальных секунд и проверяем размер CSV ≥ 500 байт.
                deadline = time.monotonic() + 15
                while not csv_path.exists() or csv_path.stat().st_size < 500:
                    if recorder.poll() is not None:
                        raise RuntimeError(f"Запись телеметрии не началась. См. журнал: {log_path}")
                    if time.monotonic() > deadline:
                        raise RuntimeError("Истекло время ожидания запуска телеметрии; старт отменён.")
                    time.sleep(0.2)
                # Только после готовности регистратора запускаем автопилот с --launch и тем же таймером.
                code = subprocess.call(
                    [sys.executable, str(source / "autopilot.py"), "--launch", *flight_args,
                     "--events", str(events_path), "--status-interval", "3"], cwd=root, env=env)
                # Код 0 означает штатное завершение скрипта. Успешный полёт дополнительно подтверждают
                # touchdown и данные CSV.
                metadata["autopilot_exit_code"] = code
                time.sleep(1)
                return code
            # Сохраняем время окончания и завершаем регистратор, даже если автопилот завершился с
            # ошибкой.
            finally:
                if recorder.poll() is None:
                    recorder.terminate()
                    recorder.wait(timeout=10)
    finally:
        # После закрытия CSV и лога можно переименовать каталог (важно в Windows).
        complete = metadata.get("autopilot_exit_code") == 0 and flight_completed(events_path)
        metadata["status"] = "completed" if complete else "incomplete"
        prefix = finalize_run_prefix(prefix, events_path, successful=complete)
        metadata["run_directory"] = prefix.parent.name
        metadata["finished_at"] = datetime.now().astimezone().isoformat()
        metadata_path = Path(str(prefix) + "-run.json")
        metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Директория полёта: {prefix.parent}", flush=True)
        if complete:
            analysis_code = subprocess.call(
                [sys.executable, str(source / "analyze_validation.py"), str(prefix.parent)],
                cwd=root, env=env)
            if analysis_code:
                print("Полёт сохранён, но автоматический анализ не выполнен. Запустите analyze_validation.py вручную.", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
