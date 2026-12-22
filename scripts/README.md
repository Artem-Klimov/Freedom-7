# Команды запуска

Из корня проекта:

- `compare_flight.cmd` — ` .\scripts\compare_flight.cmd`: расчёт и сравнение последнего завершённого полёта.
- `test.cmd` — ` .\scripts\test.cmd`: все автоматические проверки.
- `record.cmd` — ` .\scripts\record.cmd`: только запись CSV.
- `launch.cmd` — ` .\scripts\launch.cmd --cutoff 125`: только автопилот, с запуском двигателя.
- `run_python.cmd` — ` .\scripts\run_python.cmd src\validate_flight.py --launch --cutoff 125`: общий запуск с записью.

`run_python.cmd` выбирает Python и задаёт пути к `src/` и `model/`. Приоритет: активное виртуальное окружение (`VIRTUAL_ENV`), затем `.venv/`, `venv/`, системный Python и только в последнюю очередь комплектный Python Codex. Зависимости устанавливай в выбранный интерпретатор командой `.\scripts\run_python.cmd -m pip install -r requirements.txt`. Для нового компьютера создай `.venv` и установи `requirements.txt` по основной инструкции. Пакеты `.deps` от комплектного Python не подмешиваются к другому окружению. Код ошибки Python возвращается вызывающей команде.

Полный запуск сохраняет CSV, журнал, метаданные, сводку и график в `runs/validation-YYYYMMDD-HHMMSS-cutoff-125s/` (пример для отсечки 125 с). Отдельная запись через `record.cmd --cutoff 125` помечает папку этим значением, но не управляет двигателем. Без известной отсечки папка помечается `cutoff-unknown`.

До подтверждённой посадки каталог имеет суффикс `-incomplete`; при успешном завершении он автоматически убирается.
