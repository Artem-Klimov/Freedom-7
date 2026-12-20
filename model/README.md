# Актуальная модель полного полёта

Основная схема: фиксированные параметры → самостоятельный расчёт → CSV игры → графики и ошибки. Часть эффективных коэффициентов определена по отдельному опорному полёту 100 с; при сравнении с полётом 125 с она не меняется.

| Файл | Назначение |
| --- | --- |
| [physics_constants.json](physics_constants.json) | Фиксированный набор fixed-ksp-bdb-v1 с происхождением чисел |
| [fixed_flight.py](fixed_flight.py) | Самостоятельная траектория и собственные события |
| [full_flight.py](full_flight.py) | Геометрия, силы, форма Коши, RK4, наблюдаемые величины |
| [FIXED_PARAMETERS_MODEL.md](FIXED_PARAMETERS_MODEL.md) | Формулы, допущения и объяснение результата |
| [Word](Freedom7_KSP_Fixed_Parameters_Model.docx), [PDF](Freedom7_KSP_Fixed_Parameters_Model.pdf) | Готовая глава модели |
| [rocket_parameters.json](rocket_parameters.json) | Справочные измерения и источники параметров аппарата |
| [freeze_reference_constants.py](freeze_reference_constants.py) | Явная подготовка набора по опорному опыту |
| [prepare_full_flight.py](prepare_full_flight.py) | Отдельный инструмент калибровки выбранной записи |
| [EXAMPLES.md](EXAMPLES.md) | Принципы, взятые из готовых проектов |

## Повторить расчёт

Из корня: `.\scripts\compare_flight.cmd --run runs\validation-20261213-222303-telemetry.csv --cutoff 125`.

Только модель, без измерений и игры: `.\scripts\run_python.cmd model\fixed_flight.py --cutoff 125 --out local\model-check`.

[Основные результаты](results/fixed-validation-20261213-222303/): model.csv, события, comparison.csv, summary.json, снимок констант и графики. Апогей модели 152,092 км против 161,094 км KSP; время контакта 817,81 с против 758,56 с. Уровень поверхности в модели взят из опорного опыта и отличается от места посадки.

## Предыдущая версия

[archive](archive/README.md) содержит реконструкцию с калибровкой по самому опыту 125 с, её параметры и результаты. Режимы не смешиваем. Общие физические функции продолжают находиться в full_flight.py.

Проверки: `.\scripts\test.cmd`. Численные коэффициенты и исходные CSV не меняем ради оформления или расположения файлов.
