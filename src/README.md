# Программы проекта

| Файл | Что делает |
| --- | --- |
| [autopilot.py](autopilot.py) | Управление миссией и журнал событий |
| [telemetry.py](telemetry.py) | Запись измерений через kRPC |
| [validate_flight.py](validate_flight.py) | Запись + автопилот + метаданные одного запуска |
| [compare_flight.py](compare_flight.py) | Фиксированная модель → CSV игры → графики и ошибки |
| [plot.py](plot.py) | Простые графики одной или нескольких записей |
| [analyze_validation.py](analyze_validation.py) | Диагностика завершённого опыта |

Запускаем из корня через `scripts/run_python.cmd`, например: `.\scripts\run_python.cmd src\telemetry.py --help`. Данные сохраняются в общей папке `runs/`, расчёт — в `model/results/`. Код физики находится отдельно в `model/`.
