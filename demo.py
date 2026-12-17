"""Демонстрація роботи імітаційної моделі на захисті.

Запуск із папки model:
    python demo.py                  # λ = 600 місць/год, N = 4
    python demo.py --lam 700 --lines 3
    python demo.py --plot           # додатково вікно з динамікою черг
    python demo.py --no-pause       # без зупинок між кроками

Кроки демонстрації:
  1) трасування подій для перших трьох валіз (видно маршрут і модельний час);
  2) один прогін восьмигодинної зміни із заданими λ та N;
  3) порівняння кількості ліній N = 3…6 за 20 прогонами в кожній точці.

Налаштування демонстрації зібрані в блоці НАЛАШТУВАННЯ нижче. Базові параметри
моделі задані в bhs/model.py (клас Params); у словнику MODEL вказуються лише зміни.
Ключі командного рядка (--lam, --lines, --reps) мають пріоритет над LAM, N_LINES, REPS.
"""
from __future__ import annotations

import argparse
import re
import statistics
import sys
import time
from multiprocessing import Pool

from bhs.model import BaggageSortingModel, Params, simulate

# ============================================================================
# НАЛАШТУВАННЯ
# ============================================================================

# --- фактори експерименту (кроки 2 і 3) ---
LAM = 600            # інтенсивність надходження багажу, місць/год
N_LINES = 4          # кількість ліній комплектування для кроку 2
REPS = 20            # кількість прогонів у кожній точці для кроку 3

# --- зміни параметрів моделі (кроки 2 і 3) ---
# Базові значення всіх параметрів задані в bhs/model.py, клас Params (рядки 25–63),
# там же пояснення до кожного. Тут вказуються лише ті, які треба змінити:
# розкоментувати рядок, поставити своє значення.
MODEL = dict(
    # n_eds=1,                        # кількість інтроскопів EDS (базово 2)
    # p_alarm=0.30,                   # частка багажу з тривогою EDS (базово 0.20)
    # n_l3=1,                         # кількість постів ручного огляду (базово 2)
    # p_noread=0.10,                  # частка незчитаних бирок (базово 0.04)
    # max_recirc=1,                   # макс. кругів рециркуляції (базово 3)
    # line_capacity=5,                # місткість жолоба (базово 15)
    # cart_size=20,                   # місткість візка (базово 40)
    # arrival="const",                # потік з рівними інтервалами (базово "exp", пуассонівський)
)

# --- крок 1: трасування ---
TRACE_MODEL = dict(                   # завищені ймовірності, щоб у трасі було видно всі гілки маршруту
    lam=500, n_lines=4,
    p_alarm=0.5,                      # тривога EDS у половини валіз
    p_l3=0.5,                         # половина тривог іде на ручний огляд
    p_noread=0.3,                     # 30 % бирок не зчитується
    warmup=0,                         # без розгону: траса з порожньої системи
)
TRACE_SEED = 3                        # зерно генератора для траси (з ним видно всі гілки)
TRACE_BAGS = 3                        # скільки перших валіз показувати
TRACE_UNTIL = 1800.0                  # модельний час траси, с (30 хв)

# --- крок 2: один прогін ---
RUN_SEED = 1                          # зерно генератора; з ним W = 4.84 хв при λ = 600, N = 4
PLOT_STEP = 60.0                      # крок запису точок для графіка --plot, с

# --- крок 3: порівняння кількості ліній ---
COMPARE_LINES = (3, 4, 5, 6)          # які значення N порівнювати
COMPARE_SEED0 = 1000                  # прогін k використовує зерно 1000 + k (спільні випадкові числа)

# --- критерії рекомендацій ---
P_MANUAL_MAX = 0.001                  # частка ручної обробки не більше 0,1 %
RHO_LINE_MAX = 0.85                   # завантаження ліній не вище 0,85
W95_MAX = 8.0                         # 95-й процентиль часу обробки не більше 8 хв

# ============================================================================


def make_params(lam: float, n_lines: int) -> Params:  # Params із заданими λ і N: базові значення з model.py + зміни зі словника MODEL
    return Params(lam=lam, n_lines=n_lines, **MODEL)


def pause(enabled: bool) -> None:  # пауза між кроками до натискання Enter (лише в терміналі, щоб не зависати при перенаправленні)
    if enabled and sys.stdin.isatty():
        input("\n[Enter — далі] ")


def fmt_time(t: float) -> str:  # секунди модельного часу у вигляді «хв с» для журналу трасування
    m, s = divmod(t, 60)
    return f"{int(m):3d} хв {s:05.2f} с"


def step_trace() -> None:  # крок 1: трасування перших валіз з підвищеними ймовірностями, щоб показати всі гілки маршруту
    tp = TRACE_MODEL
    print("=" * 78)
    print(f"1. ТРАСУВАННЯ ПОДІЙ (тривога {tp['p_alarm']:.0%}, ручний огляд {tp['p_l3']:.0%}, "
          f"незчитування {tp['p_noread']:.0%})".replace("%", " %"))
    print("=" * 78)
    m = BaggageSortingModel(Params(**tp), seed=TRACE_SEED, trace=True)
    m.sim.schedule(0.0, m._arrival)
    m.sim.run(until=TRACE_UNTIL)
    for t, text in m.sim.trace:
        bag = re.match(r"Багаж #(\d+)\b", text)
        if bag and int(bag.group(1)) < TRACE_BAGS:
            print(f"  t = {fmt_time(t)}   {text}")


def step_run(lam: float, lines: int, plot: bool) -> None:  # крок 2: один прогін зміни, друк W, W95, пропускної здатності, балансу і таблиці пристроїв; з --plot графік черг
    p = make_params(lam, lines)
    print("=" * 78)
    print(f"2. ОДИН ПРОГІН ЗМІНИ: λ = {lam:g} місць/год, N = {lines} ліній, "
          f"{p.sim_time / 3600:g} год, розгін {p.warmup / 3600:g} год")
    print("=" * 78)
    t0 = time.perf_counter()
    r = simulate(p, seed=RUN_SEED, timeline_step=PLOT_STEP if plot else None)
    dt = time.perf_counter() - t0
    print(f"  оброблено подій: {r['events']:,}".replace(",", " ") + f",  час прогону: {dt:.3f} с")
    print(f"  валіз в інтервалі вимірювання: {r['n_bags']}")
    print(f"  середній час обробки W        = {r['W']:.2f} хв")
    print(f"  95-й процентиль W95           = {r['W_p95']:.2f} хв")
    print(f"  автоматична пропускна здатн.  = {r['Q_auto']:.0f} місць/год")
    print(f"  частка рециркуляції Pрец      = {100 * r['p_recirc']:.2f} %")
    print(f"  частка ручної обробки Pруч    = {100 * r['p_manual']:.2f} %")
    print(f"  баланс (надійшло = оброблено + у системі): {'так' if r['conservation_ok'] else 'НІ'}")
    print()
    print(f"  {'Пристрій':<28}{'ρ':>8}{'Lq':>8}{'Lq max':>8}{'Wq, с':>8}")
    for s in r["stations"].values():
        print(f"  {s['name']:<28}{s['rho']:8.3f}{s['Lq']:8.2f}{s['Lq_max']:8.0f}{s['Wq']:8.1f}")
    for ln in r["lines"]:
        print(f"  {ln['name']:<28}{ln['rho']:8.3f}{ln['Lq']:8.2f}{ln['Lq_max']:8.0f}{ln['Wq']:8.1f}")
    if plot:
        import matplotlib.pyplot as plt
        tl = r["timeline"]
        t = [x[0] / 3600 for x in tl]
        plt.figure(figsize=(9, 4.5))
        plt.plot(t, [x[1] for x in tl], label="багаж у системі")
        plt.plot(t, [x[6] for x in tl], label="у жолобах ліній (сума)")
        plt.plot(t, [x[7] for x in tl], label="рециркулює на сортері")
        plt.axvline(p.warmup / 3600, color="gray", ls="--", lw=1)
        plt.xlabel("модельний час, год")
        plt.ylabel("місць багажу")
        plt.title(f"Динаміка черг: λ = {lam:g} місць/год, N = {lines}")
        plt.legend()
        plt.grid(alpha=0.3)
        plt.tight_layout()
        plt.show()


def _one(args):  # один прогін для паралельного пулу процесів; повертає N і відгуки для таблиці порівняння
    lam, n, seed = args
    r = simulate(make_params(lam, n), seed=seed)
    return n, r["W"], r["W_p95"], r["Q_auto"], r["line_rho"], r["p_manual"]


def step_compare(lam: float, reps: int) -> None:  # крок 3: порівняння N = 3…6 по reps прогонів (спільні випадкові числа) і перевірка трьох критеріїв
    print("=" * 78)
    print(f"3. ПОРІВНЯННЯ КІЛЬКОСТІ ЛІНІЙ: λ = {lam:g} місць/год, {reps} прогонів у точці")
    print("=" * 78)
    jobs = [(lam, n, COMPARE_SEED0 + k) for n in COMPARE_LINES for k in range(reps)]
    t0 = time.perf_counter()
    with Pool() as pool:
        res = pool.map(_one, jobs)
    dt = time.perf_counter() - t0
    print(f"  {'N':>3}{'W, хв':>9}{'W95, хв':>10}{'Qа, місць/год':>16}{'ρл':>8}{'Pруч, %':>10}   критерії")
    for n in COMPARE_LINES:
        rows = [x for x in res if x[0] == n]
        W, W95, Q, rho, pm = (statistics.mean(x[i] for x in rows) for i in range(1, 6))
        ok = pm <= P_MANUAL_MAX and rho <= RHO_LINE_MAX and W95 <= W95_MAX
        print(f"  {n:>3}{W:9.2f}{W95:10.2f}{Q:16.0f}{rho:8.3f}{100 * pm:10.2f}   {'виконано' if ok else '—'}")
    print(f"\n  {len(jobs)} прогонів за {dt:.1f} с")


def main() -> None:  # точка входу: розбирає ключі командного рядка і виконує три кроки демонстрації
    ap = argparse.ArgumentParser(description="Демонстрація моделі сортування багажу")
    ap.add_argument("--lam", type=float, default=LAM, help="інтенсивність, місць/год")
    ap.add_argument("--lines", type=int, default=N_LINES, help="кількість ліній комплектування")
    ap.add_argument("--reps", type=int, default=REPS, help="прогонів у точці для порівняння")
    ap.add_argument("--plot", action="store_true", help="показати графік динаміки черг")
    ap.add_argument("--no-pause", action="store_true", help="не зупинятися між кроками")
    a = ap.parse_args()
    wait = not a.no_pause
    step_trace()
    pause(wait)
    step_run(a.lam, a.lines, a.plot)
    pause(wait)
    step_compare(a.lam, a.reps)


if __name__ == "__main__":
    main()
