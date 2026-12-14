# Расчёт с фиксированными параметрами

[Описание и форма Коши](FIXED_PARAMETERS_MODEL.md) · [Word](Freedom7_KSP_Fixed_Parameters_Model.docx) · [PDF](Freedom7_KSP_Fixed_Parameters_Model.pdf) · [Готовые проекты-ориентиры](EXAMPLES.md).

Из корня проекта:

```powershell
.\compare_flight.cmd
```

Выбирается последний завершённый полёт. Явный выбор: ` .\compare_flight.cmd --run runs/validation-20261213-222303-telemetry.csv --cutoff 125`.

[physics_constants.json](physics_constants.json) содержит фиксированные параметры. [fixed_flight.py](fixed_flight.py) считает без CSV. [compare_flight.py](../compare_flight.py) отдельно читает игровые данные и строит сравнение. Апогей и команды спуска вычисляются моделью. Текущий CSV не меняет физику. Сопротивление определено по отдельному опорному полёту 100 с.

[Графики](results/fixed-validation-20261213-222303/trajectory.png), [метрики](results/fixed-validation-20261213-222303/summary.json), [события](results/fixed-validation-20261213-222303/events-comparison.csv), [снимок констант](results/fixed-validation-20261213-222303/constants-snapshot.json). Для других запусков создаются отдельные папки.

`freeze_reference_constants.py` — отдельная осознанная подготовка коэффициентов по опорному запуску. Сравнение её не вызывает. `test_fixed_model.py` проверяет, что изменение измерений не меняет расчётный CSV.

[Предыдущая калибровочная версия](FULL_FLIGHT_MODEL.md), `full_flight_parameters.json` и результаты непосредственно в `results/` сохранены отдельно. Они использовали измеренные команды и настройку по самому запуску 125 с. Не подменять ими результаты основной схемы.
