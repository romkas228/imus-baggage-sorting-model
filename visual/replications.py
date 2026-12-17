"""Анімація прогонів: як із незалежних прогонів складаються середні й довірчі інтервали.

Відтворює крок 3 demo.py (порівняння N = 3…6), але по одному прогону:
кожна точка — один прогін зміни, ромб — середнє, вертикальна риска — 95 % довірчий
інтервал. Прогін k для всіх N використовує те саме зерно 1000 + k (спільні
випадкові числа), тому після останнього прогону числа збігаються з таблицею demo.py.

Запуск із папки model:
    python visual/replications.py               # λ, REPS, N беруться з demo.py
    python visual/replications.py --lam 700 --reps 30

Керування: Пуск / Пауза (пробіл), Прогін › (→) — один прогін, Скинути, повзунок швидкості.
"""
from __future__ import annotations

import argparse
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import matplotlib.pyplot as plt                 # noqa: E402
import numpy as np                              # noqa: E402
from matplotlib.animation import FuncAnimation  # noqa: E402
from matplotlib.widgets import Button, Slider   # noqa: E402
from scipy import stats                         # noqa: E402

import common                                   # noqa: E402
import demo                                     # noqa: E402
from bhs.model import simulate                  # noqa: E402
from plotstyle import COLORS                    # noqa: E402

INK = "#1a1a1a"
MUTED = "#52514e"
LIMIT = "#e34948"
FRAME_MS = 40

# (ключ результату, підпис, множник, критерій або None)
METRICS = [
    ("W", "Середній час обробки W, хв", 1, None),
    ("W_p95", "95-й процентиль W95, хв", 1, demo.W95_MAX),
    ("line_rho", "Завантаження ліній ρл", 1, demo.RHO_LINE_MAX),
    ("p_manual", "Ручна обробка Pруч, %", 100, 100 * demo.P_MANUAL_MAX),
]


def ci95(xs: list[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    return stats.t.ppf(0.975, n - 1) * statistics.stdev(xs) / math.sqrt(n)


class App:
    def __init__(self, lam: float, reps: int, speed: float,
                 overrides: dict | None = None, big_share: float | None = None) -> None:
        self.lam, self.reps = lam, reps
        self.overrides, self.big_share = overrides or {}, big_share
        self.ns = list(demo.COMPARE_LINES)
        self.jobs = [(k, n) for k in range(reps) for n in self.ns]   # прогін k для всіх N поспіль
        self.fig, axs = plt.subplots(1, 4, figsize=(15, 6.5))
        self.fig.canvas.manager.set_window_title("Модель сортування багажу: накопичення прогонів")
        self.fig.subplots_adjust(left=0.05, right=0.98, top=0.82, bottom=0.36, wspace=0.3)
        self.axs = axs
        self.playing = False
        self.credit = 0.0
        self._controls(speed)
        self.title = self.fig.text(0.05, 0.95, "", fontsize=12, weight="bold", color=INK)
        self.sub = self.fig.text(0.05, 0.905, "", fontsize=9.5, color=MUTED)
        self.fig.text(0.05, 0.87, common.describe(self.overrides, self.big_share)[:200], fontsize=9, color=MUTED)
        self.table = self.fig.text(0.05, 0.10, "", family="monospace", fontsize=9.5, color=INK, va="bottom")
        self.fig.canvas.mpl_connect("key_press_event", self._key)
        self.reset()
        self.anim = FuncAnimation(self.fig, self._frame, interval=FRAME_MS, cache_frame_data=False)

    def _controls(self, speed: float) -> None:
        f = self.fig
        self.b_play = Button(f.add_axes([0.05, 0.015, 0.08, 0.045]), "Пуск")
        self.b_one = Button(f.add_axes([0.14, 0.015, 0.08, 0.045]), "Прогін ›")
        self.b_reset = Button(f.add_axes([0.23, 0.015, 0.08, 0.045]), "Скинути")
        self.b_play.on_clicked(self.toggle)
        self.b_one.on_clicked(lambda *_: self.step())
        self.b_reset.on_clicked(self.reset)
        self.s_speed = Slider(f.add_axes([0.45, 0.03, 0.3, 0.02]), "прогонів за секунду", 1, 20,
                              valinit=speed, valstep=1)

    def reset(self, *_) -> None:
        self.playing = False
        self.b_play.label.set_text("Пуск")
        self.done = 0
        self.res = {n: {k: [] for k, *_ in METRICS} for n in self.ns}
        self.last = None
        for ax, (key, label, mult, limit) in zip(self.axs, METRICS):
            ax.clear()
            ax.set_title(label, fontsize=10)
            ax.set_xlim(self.ns[0] - 0.6, self.ns[-1] + 0.6)
            ax.set_xticks(self.ns)
            ax.set_xlabel("кількість ліній N", fontsize=9)
            ax.tick_params(labelsize=8.5)
            ax.grid(alpha=0.3, axis="y")
            if limit is not None:
                ax.axhline(limit, color=LIMIT, ls="--", lw=1)
                ax.text(self.ns[-1] + 0.55, limit, "критерій", color=LIMIT, fontsize=8,
                        ha="right", va="bottom")
        self.art = {}
        for i, (ax, (key, *_)) in enumerate(zip(self.axs, METRICS)):
            for j, n in enumerate(self.ns):
                c = COLORS[j]
                pts = ax.scatter([], [], s=12, color=c, alpha=0.45, lw=0)
                mean, = ax.plot([], [], marker="D", ms=7, color=c, mec="white", mew=1, ls="none")
                err, = ax.plot([], [], color=c, lw=2)
                self.art[key, n] = (pts, mean, err)
        self._refresh()

    def toggle(self, *_) -> None:
        if self.done < len(self.jobs):
            self.playing = not self.playing
            self.b_play.label.set_text("Пауза" if self.playing else "Пуск")

    def step(self) -> None:
        if self.done >= len(self.jobs):
            return
        k, n = self.jobs[self.done]
        r = simulate(common.make_params(self.lam, n, self.overrides, self.big_share), seed=demo.COMPARE_SEED0 + k)
        for key, *_ in METRICS:
            self.res[n][key].append(r[key])
        self.done += 1
        self.last = (k, n, r)
        if self.done == len(self.jobs):
            self.playing = False
            self.b_play.label.set_text("Пуск")
        self._refresh()

    def _frame(self, _):
        if self.playing:
            self.credit += self.s_speed.val * FRAME_MS / 1000
            while self.credit >= 1 and self.playing:
                self.credit -= 1
                self.step()
        return []

    def _refresh(self) -> None:
        total = len(self.jobs)
        self.title.set_text(f"Порівняння кількості ліній: λ = {self.lam:g} місць/год, "
                            f"прогонів виконано {self.done} з {total}")
        if self.last:
            k, n, r = self.last
            self.sub.set_text(f"Останній прогін: N = {n}, зерно {demo.COMPARE_SEED0 + k} "
                              f"(те саме для всіх N у цьому прогоні);  W = {r['W']:.2f} хв, "
                              f"W95 = {r['W_p95']:.2f} хв, ρл = {r['line_rho']:.3f}")
        else:
            self.sub.set_text("Точка — один прогін, ромб — середнє, риска — 95 % довірчий інтервал.")
        for ax, (key, label, mult, limit) in zip(self.axs, METRICS):
            lo, hi = math.inf, -math.inf
            for j, n in enumerate(self.ns):
                xs = [v * mult for v in self.res[n][key]]
                pts, mean, err = self.art[key, n]
                if not xs:
                    pts.set_offsets(np.empty((0, 2)))
                    mean.set_data([], [])
                    err.set_data([], [])
                    continue
                jitter = [n - 0.25 + 0.5 * ((i * 0.618) % 1) for i in range(len(xs))]
                pts.set_offsets(list(zip(jitter, xs)))
                m, h = statistics.mean(xs), ci95(xs)
                mean.set_data([n], [m])
                err.set_data([n, n], [m - h, m + h])
                lo, hi = min(lo, min(xs)), max(hi, max(xs))
            if limit is not None:
                lo, hi = min(lo, limit), max(hi, limit)
            if hi > -math.inf:
                pad = (hi - lo) * 0.12 or 0.1
                ax.set_ylim(max(0, lo - pad) if lo >= 0 else lo - pad, hi + pad)

        rows = [f"{'N':>3}{'прогонів':>10}{'W, хв':>12}{'':3}{'W95, хв':>9}{'ρл':>9}{'Pруч, %':>9}   критерії"]
        for n in self.ns:
            d = self.res[n]
            c = len(d["W"])
            if not c:
                rows.append(f"{n:>3}{0:>10}")
                continue
            W, W95, rho, pm = (statistics.mean(d[k]) for k in ("W", "W_p95", "line_rho", "p_manual"))
            ok = pm <= demo.P_MANUAL_MAX and rho <= demo.RHO_LINE_MAX and W95 <= demo.W95_MAX
            rows.append(f"{n:>3}{c:>10}{W:>8.2f} ± {ci95(d['W']):<4.2f}{W95:>9.2f}{rho:>9.3f}{100 * pm:>9.2f}"
                        f"   {'виконано' if ok else '—'}")
        self.table.set_text("\n".join(rows))
        self.fig.canvas.draw_idle()

    def _key(self, e) -> None:
        if e.key == " ":
            self.toggle()
        elif e.key == "right":
            self.step()


def main() -> None:
    ap = argparse.ArgumentParser(description="Анімація накопичення прогонів")
    ap.add_argument("--lam", type=float, default=demo.LAM, help="інтенсивність, місць/год")
    ap.add_argument("--reps", type=int, default=demo.REPS, help="прогонів у кожній точці")
    ap.add_argument("--speed", type=float, default=4, help="початкова швидкість, прогонів/с")
    ap.add_argument("--overrides", default="", help="JSON зі змінами параметрів (з settings.py)")
    ap.add_argument("--big-share", type=float, default=None, help="частка багажу великого рейсу на лінії 1")
    a = ap.parse_args()
    app = App(a.lam, a.reps, a.speed, common.parse_overrides(a.overrides), a.big_share)
    plt.show()
    return app


if __name__ == "__main__":
    main()
