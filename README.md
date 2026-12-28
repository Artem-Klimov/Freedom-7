# Freedom 7 — «Поехали!»

Реконструкция полёта Шепарда в KSP: ракета BDB, Python/kRPC, запись телеметрии и самостоятельная модель полного полёта на Кербине.

## Где что лежит

| Нужно | Папка |
| --- | --- |
| Программы полёта и анализа | [src](src/README.md) |
| Проверки программы | [tests](tests/README.md) |
| Физическая модель, константы и результаты | [model/physics](model/physics/README.md) |
| Python-реализация модели | [model/programming](model/programming/) |
| Основные графики и ошибки | [model/physics/results/fixed-parameters-125s](model/physics/results/fixed-parameters-125s/) |
| Исходные данные полётов | [runs: описание всех файлов](runs/README.md) |
| Ракета KSP | [craft](craft/) |
| Готовый отчёт | [Word](report/Freedom7_Report_итог.docx), [PDF](report/Freedom7_Report.pdf), [презентация](report/Freedom7_Mercury%20%282%29.pptx) |
| Инструкции и параметры аппарата | [Параметры аппарата](craft/ROCKET_PARAMETERS.md) |

## Как запустить

Из корня проекта с активированным виртуальным окружением:

```powershell
# Графики сохранённого полёта без игры
python src/compare_flight.py --latest

# Проверки программы без запуска ракеты
python -m unittest discover -s tests -v

# Проверка готовности аппарата в KSP, без старта
python src\validate_flight.py --cutoff 125

# Новый полёт с автоматической записью
python src\validate_flight.py --launch --cutoff 125
```

Для нового компьютера: Python 3.10+, `py -3 -m venv .venv`, затем `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`. Для игры нужны KSP 1.12.3, BDB 1.14.0, kRPC 0.5.4 и необходимые зависимости модов BDB.

## Какой результат основной

Полёт `validation-20261213-222303`, заданная отсечка 125 с. Игра дала апогей 161,094 км, математическая модель — 152,762 км (−5,17 %). Модель использует параметры отдельного опорного опыта 100 с; текущий CSV не подбирает коэффициенты. События модель вычисляет сама. В модели угол тяги принят равным 0°, шаг RK4 — 0,01 с; атмосфера оставлена без изменений. Приближённые аэродинамика, парашюты и разная высота грунта ограничивают точность спуска.

Основные результаты — во вложенной папке `model/physics/results/fixed-parameters-125s/`. Прежняя калибровка не входит в актуальный набор; при необходимости она воспроизводится отдельно инструментом `model/programming/prepare_full_flight.py`.

Готовый проект для сдачи. [Минутное видео с логами](media/Freedom7_60s_AlanShepard.mp4). Презентация находится в папке `report/`.
