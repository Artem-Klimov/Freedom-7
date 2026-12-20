# Команды запуска

Из корня проекта:

- `compare_flight.cmd` — ` .\scripts\compare_flight.cmd`: расчёт и сравнение последнего завершённого полёта.
- `test.cmd` — ` .\scripts\test.cmd`: все автоматические проверки.
- `record.cmd` — ` .\scripts\record.cmd`: только запись CSV.
- `launch.cmd` — ` .\scripts\launch.cmd --cutoff 125`: только автопилот, с запуском двигателя.
- `run_python.cmd` — ` .\scripts\run_python.cmd src\validate_flight.py --launch --cutoff 125`: общий запуск с записью.

`run_python.cmd` выбирает Python и задаёт пути к `src/` и `model/`. Для нового компьютера создай `.venv` и установи `requirements.txt` по основной инструкции. Пакеты `.deps` от комплектного Python не подмешиваются к другому окружению. Код ошибки Python возвращается вызывающей команде.
