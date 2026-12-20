# Предыдущая калибровочная версия

Здесь собраны параметры, глава и результаты реконструкции по самому полёту 125 с. Это отдельный режим: его малые ошибки нельзя выдавать за независимую проверку.

- [FULL_FLIGHT_MODEL.md](FULL_FLIGHT_MODEL.md) — описание прежней постановки.
- [full_flight_parameters.json](full_flight_parameters.json) — параметры и записанные времена событий.
- [compare_full_flight.py](compare_full_flight.py) — повтор старого сравнения.
- [results](results/) — только результаты старой версии.

Основная модель: [фиксированные параметры](../physics_constants.json), [самостоятельный расчёт](../fixed_flight.py), [основные результаты](../results/fixed-validation-20261213-222303/).

Чтобы явно повторить архивный расчёт: `.\scripts\run_python.cmd model\archive\compare_full_flight.py`. Он пишет в `model/archive/results/`.
