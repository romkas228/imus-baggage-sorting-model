# Імітаційна модель сортування багажу в аеропорті (КР з ІМУС, тема №31)

Дискретно-подієва модель системи обробки вихідного багажу: контроль безпеки (EDS → оператор → ручний огляд),
станція завантаження на сортер, зчитування бірок і ручне кодування (MES), сортер із рециркуляцією,
лінії комплектування з обмеженими жолобами й заміною візків, зона проблемного багажу.

## Структура

| Файл | Призначення |
|---|---|
| `bhs/core.py` | ядро DES: календар подій (heapq), `Station`, `MakeupLine`, `TimeStat` |
| `bhs/model.py` | модель системи сортування, параметри `Params` |
| `verification.py` | трасування, детермінований тест, M/M/1, M/M/2, M/G/2, M/M/1/K, закон Літтла, чутливість |
| `experiments.py` | розгін, кількість прогонів, ПФЕ 4×4 + ANOVA, ПФЕ 2² + регресія, додаткові сценарії, графіки |
| `figures.py` | схеми: концептуальна модель, мережа МО, мережа Петрі, блок-схема, класи |

## Відтворення

```bash
python3 -m venv .venv && .venv/bin/pip install numpy scipy matplotlib
.venv/bin/python verification.py      # → results/verification.json
.venv/bin/python experiments.py       # → results/experiments.json, figures/*.png
.venv/bin/python figures.py           # → схеми в figures/
```
