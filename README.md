# Freedom 7 — «Поехали!»

Реконструкция полёта Шепарда в KSP: ракета BDB, Python/kRPC, запись телеметрии и самостоятельная модель полного полёта на Кербине.

## Где что лежит

| Нужно | Папка |
| --- | --- |
| Программы полёта и анализа | [src](src/README.md) |
| Команды запуска | [scripts](scripts/README.md) |
| Проверки программы | [tests](tests/README.md) |
| Физическая модель и константы | [model](model/README.md) |
| Основные графики и ошибки | [model/results/fixed-validation-20261213-222303](model/results/fixed-validation-20261213-222303/) |
| Исходные данные полётов | [runs: описание всех файлов](runs/README.md) |
| Ракета KSP | [craft](craft/README.md) |
| Готовый отчёт | [Word](report/Freedom7_Report.docx), [PDF](report/Freedom7_Report.pdf) |
| Инструкции и параметры аппарата | [docs](docs/README.md) |
| Источники и документация инструментов | [Ссылки](docs/README.md#источники) |
| Сборка документов и видео | [tools](tools/README.md) |
| Прежняя калибровка | [model/archive](model/archive/README.md) |

Подробная [карта проекта и переезда файлов](docs/STRUCTURE.md). Старые пути сопоставлены с новыми в [STRUCTURE_MIGRATION.json](docs/STRUCTURE_MIGRATION.json).

## Как запустить

Из корня проекта:

```powershell
# Графики сохранённого полёта без игры
.\scripts\compare_flight.cmd

# Проверки программы без запуска ракеты
.\scripts\test.cmd

# Проверка готовности аппарата в KSP, без старта
.\scripts\run_python.cmd src\validate_flight.py --cutoff 125

# Новый полёт с автоматической записью
.\scripts\run_python.cmd src\validate_flight.py --launch --cutoff 125
```

Для нового компьютера: Python 3.10+, `py -3 -m venv .venv`, затем `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`. Для игры нужны KSP 1.12.3, BDB 1.14.0, kRPC 0.5.4 и дополнения из [инструкции](docs/REPRODUCIBILITY.md).

## Какой результат основной

Полёт `validation-20261213-222303`, заданная отсечка 125 с. Игра дала апогей 161,094 км, фиксированная модель — 152,092 км (−5,59 %). Модель использует параметры отдельного опорного опыта 100 с; текущий CSV не подбирает коэффициенты. События модель вычисляет сама. Приближённые атмосфера, ориентация, парашюты и разная высота грунта ограничивают точность спуска.

Основные результаты — во вложенной папке `model/results/fixed-validation-20261213-222303/`. Предыдущая калибровка по самому опыту 125 с отделена в `model/archive/`.

Готовый проект для сдачи. [Минутное видео с логами](media/Freedom7_60s_AlanShepard.mp4). Презентация пока не опубликована.
