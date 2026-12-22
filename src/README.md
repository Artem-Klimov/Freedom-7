# Программы проекта

| Файл | Что делает |
| --- | --- |
| [autopilot.py](autopilot.py) | Управление миссией и журнал событий |
| [telemetry.py](telemetry.py) | Запись измерений через kRPC |
| [validate_flight.py](validate_flight.py) | Запись + автопилот + метаданные одного запуска |
| [compare_flight.py](compare_flight.py) | Фиксированная модель → CSV игры → графики и ошибки |
| [plot.py](plot.py) | Простые графики одной или нескольких записей |
| [analyze_validation.py](analyze_validation.py) | Диагностика завершённого опыта |

Запускаем из корня с активированным виртуальным окружением, например: `python src\telemetry.py --help`. Каждый запуск сохраняется во вложенной папке `runs/<ID>-cutoff-<секунды>s/`, расчёт — в `model/physics/results/`. Код физической модели находится в `model/programming/`, а формулы и константы — в `model/physics/`.
