"""Анімація одного прогону зміни: що відбувається в системі в кожен момент часу.

Запуск із папки model:
    python visual/animate.py                 # λ, N і seed беруться з demo.py
    python visual/animate.py --lam 700 --lines 3 --speed 10

Керування у вікні:
    Пуск / Пауза (або пробіл)   — безперервний прогін
    Подія ›      (або →)        — виконати рівно одну наступну подію з календаря
    +1 хв                       — просунути модельний час на 1 хвилину
    Скинути                     — почати прогін спочатку
    повзунок                    — швидкість, модельних хвилин за секунду

Модель та сама, що в demo.py (bhs/model.py без змін), тому після завершення
прогону W збігається з кроком 2 демонстрації за того самого seed.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # папка model
sys.path.insert(0, str(ROOT))

import matplotlib.pyplot as plt                           # noqa: E402
from matplotlib.animation import FuncAnimation            # noqa: E402
from matplotlib.patches import FancyBboxPatch, Rectangle  # noqa: E402
from matplotlib.widgets import Button, Slider             # noqa: E402

import common                                             # noqa: E402
import demo                                               # noqa: E402
from bhs.model import BaggageSortingModel                 # noqa: E402

BUSY = "#2a78d6"      # зайнятий канал
FREE = "#dfe4ea"      # вільний канал
QUEUE = "#eb6834"     # черга
FULL = "#e34948"      # переповнення
OK = "#1baf7a"
CART = "#6250d6"
EDGE = "#8a94a3"
INK = "#1a1a1a"
MUTED = "#52514e"

FRAME_MS = 40         # інтервал кадру анімації, мс


def fmt_clock(t: float) -> str:
    h, rem = divmod(int(t), 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}"


class NodeView:
    """Прямокутник пристрою: канали (квадрати) і смуга черги."""

    def __init__(self, ax, x, y, w, h, title, channels, qscale=10):
        self.x, self.y, self.w, self.h, self.qscale = x, y, w, h, qscale
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.4", fc="#f7f9fc", ec=EDGE, lw=1))
        ax.text(x + w / 2, y + h - 0.8, title, ha="center", va="top", fontsize=9, weight="bold", color=INK)
        s = min(2.6, (w - 1.5) / channels - 0.5)
        x0 = x + (w - channels * (s + 0.5) + 0.5) / 2
        self.channels = []
        for i in range(channels):
            sq = Rectangle((x0 + i * (s + 0.5), y + h / 2 - s / 2 + 0.3), s, s, fc=FREE, ec=EDGE, lw=0.6)
            ax.add_patch(sq)
            self.channels.append(sq)
        ax.add_patch(Rectangle((x + 0.8, y + 0.8), w - 1.6, 1.3, fc="white", ec=EDGE, lw=0.6))
        self.qbar = Rectangle((x + 0.8, y + 0.8), 0, 1.3, fc=QUEUE, ec="none")
        ax.add_patch(self.qbar)
        self.qtext = ax.text(x + 0.8, y + 2.5, "", fontsize=8, color=MUTED, va="bottom")

    def update(self, st) -> None:
        for i, sq in enumerate(self.channels):
            sq.set_facecolor(BUSY if i < st.busy else FREE)
        q = len(st.queue)
        self.qbar.set_width((self.w - 1.6) * min(q, self.qscale) / self.qscale)
        self.qbar.set_facecolor(FULL if q >= self.qscale else QUEUE)
        self.qtext.set_text(f"черга {q}   ρ = {st.utilization():.2f}")


class LineView:
    """Рядок лінії комплектування: жолоб, візок, стан вантажника."""

    def __init__(self, ax, x, y, h, name, capacity, cart_size):
        self.x, self.cap, self.cart = x, capacity or 15, cart_size or 40
        self.bw = 11.0
        ax.text(x, y + h / 2, name, fontsize=8.5, va="center", ha="left", weight="bold", color=INK)
        bx = x + 5.2
        hb = min(1.6, h * 0.3)
        self.y_chute = y + h / 2 + 0.15
        self.y_cart = y + h / 2 - hb - 0.15
        ax.add_patch(Rectangle((bx, self.y_chute), self.bw, hb, fc="white", ec=EDGE, lw=0.6))
        ax.add_patch(Rectangle((bx, self.y_cart), self.bw, hb, fc="white", ec=EDGE, lw=0.6))
        self.chute = Rectangle((bx, self.y_chute), 0, hb, fc=OK, ec="none")
        self.cartbar = Rectangle((bx, self.y_cart), 0, hb, fc=CART, ec="none", alpha=0.75)
        ax.add_patch(self.chute)
        ax.add_patch(self.cartbar)
        tx = bx + self.bw + 0.6
        self.t_chute = ax.text(tx, self.y_chute + hb / 2, "", fontsize=7.5, va="center", color=MUTED)
        self.t_cart = ax.text(tx, self.y_cart + hb / 2, "", fontsize=7.5, va="center", color=MUTED)

    def update(self, ln) -> None:
        occ = ln.occupancy()
        frac = min(occ, self.cap) / self.cap
        self.chute.set_width(self.bw * frac)
        self.chute.set_facecolor(FULL if frac >= 1 else (QUEUE if frac >= 0.6 else OK))
        if ln.busy and not ln.in_service:
            state = "заміна візка"
        elif ln.in_service:
            state = "вантажить"
        else:
            state = "вільний"
        self.cartbar.set_width(self.bw * ln.in_cart / self.cart)
        self.t_chute.set_text(f"жолоб {occ}/{self.cap}")
        self.t_cart.set_text(f"візок {ln.in_cart}/{self.cart}, {state}")


class App:
    def __init__(self, lam: float, n_lines: int, seed: int, speed: float,
                 overrides: dict | None = None, big_share: float | None = None) -> None:
        self.lam, self.n_lines, self.seed = lam, n_lines, seed
        self.overrides, self.big_share = overrides or {}, big_share
        self.playing = False
        self.fig = plt.figure(figsize=(15, 9))
        self.fig.canvas.manager.set_window_title("Модель сортування багажу: анімація прогону")
        self._build_controls(speed)
        self.reset()
        self.fig.canvas.mpl_connect("key_press_event", self._on_key)
        self.anim = FuncAnimation(self.fig, self._frame, interval=FRAME_MS, cache_frame_data=False)

    # ------------------------------------------------------------ модель
    def reset(self, *_):
        self.playing = False
        self.p = common.make_params(self.lam, self.n_lines, self.overrides, self.big_share)
        self.m = BaggageSortingModel(self.p, seed=self.seed, trace=True)
        self.m.sim.schedule(0.0, self.m._arrival)
        self.finished = False
        self.rho_frozen = None
        self.ts_t, self.ts_wip, self.ts_chute, self.ts_rec = [], [], [], []
        self._build_axes()
        self._refresh()

    def _cross(self, boundary: float) -> None:
        if boundary == self.p.warmup:
            self.m._start_measuring()
        else:                                       # кінець надходжень
            self.rho_frozen = self._rho()           # як у моделі: показники ρ на момент sim_time
            self.m.measuring = False
            self.m.arrivals_open = False

    def advance(self, dt: float) -> None:
        sim = self.m.sim
        target = sim.t + dt
        for b in sorted({self.p.warmup, self.p.sim_time}):
            if sim.t < b <= target:
                sim.run(until=b)
                self._cross(b)
        sim.run(until=target)
        if not self.m.arrivals_open and not sim.pending:
            self.finished = True
            self.playing = False

    def step_event(self, *_):
        cal = self.m.sim._calendar
        if cal:
            self.advance(cal[0][0] - self.m.sim.t)
            self._refresh()

    def step_minute(self, *_):
        if not self.finished:
            self.advance(60.0)
            self._refresh()

    def toggle(self, *_):
        if not self.finished:
            self.playing = not self.playing
            self.b_play.label.set_text("Пауза" if self.playing else "Пуск")

    # ------------------------------------------------------------ розмітка
    def _build_controls(self, speed: float) -> None:
        f = self.fig
        self.b_play = Button(f.add_axes([0.05, 0.015, 0.08, 0.04]), "Пуск")
        self.b_event = Button(f.add_axes([0.14, 0.015, 0.08, 0.04]), "Подія ›")
        self.b_min = Button(f.add_axes([0.23, 0.015, 0.08, 0.04]), "+1 хв")
        self.b_reset = Button(f.add_axes([0.32, 0.015, 0.08, 0.04]), "Скинути")
        self.b_play.on_clicked(self.toggle)
        self.b_event.on_clicked(self.step_event)
        self.b_min.on_clicked(self.step_minute)
        self.b_reset.on_clicked(self.reset)
        self.s_speed = Slider(f.add_axes([0.53, 0.025, 0.3, 0.02]), "швидкість, хв/с",
                              -1.0, 2.0, valinit=math.log10(speed))
        self.s_speed.on_changed(self._speed_label)
        self._speed_label(self.s_speed.val)

    def _speed_label(self, v) -> None:
        s = 10 ** v
        self.s_speed.valtext.set_text(f"{s:.1f}" if s < 10 else f"{s:.0f}")

    def _build_axes(self) -> None:
        for ax in getattr(self, "_axes", []):
            ax.remove()
        f, p, m = self.fig, self.p, self.m
        ax = f.add_axes([0.01, 0.40, 0.72, 0.55])
        ax.set_xlim(0, 100)
        ax.set_ylim(0, 60)
        ax.axis("off")
        self.ax_s = ax
        self.title = ax.text(0, 59.5, "", fontsize=12, weight="bold", va="top", color=INK)
        ax.text(0, 56.3, common.describe(self.overrides, self.big_share)[:150], fontsize=8.5, va="top", color=MUTED)

        def arrow(x1, y1, x2, y2, label=""):
            ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                        arrowprops=dict(arrowstyle="-|>", color=EDGE, lw=1, shrinkA=0, shrinkB=0))
            if label:
                ax.text((x1 + x2) / 2 + 0.4, (y1 + y2) / 2 + 0.4, label, fontsize=7.5, color=MUTED)

        # реєстрація
        ax.add_patch(FancyBboxPatch((1, 39), 9, 9, boxstyle="round,pad=0.4", fc="#f7f9fc", ec=EDGE))
        ax.text(5.5, 47.2, "Реєстрація", ha="center", va="top", fontsize=9, weight="bold")
        self.t_reg = ax.text(5.5, 42.5, "", ha="center", va="center", fontsize=8, color=MUTED)
        self.v_eds = NodeView(ax, 15, 38, 12, 11, f"EDS, рівень 1", m.eds.channels)
        self.v_l2 = NodeView(ax, 15, 21, 12, 11, "Оператор, рівень 2", m.l2.channels)
        self.v_l3 = NodeView(ax, 15, 4, 12, 11, "Ручний огляд, рівень 3", m.l3.channels)
        self.v_ind = NodeView(ax, 33, 38, 11, 11, "Завантаження", 1)
        self.v_mes = NodeView(ax, 33, 21, 11, 11, "Ручне кодування", m.mes.channels)
        # сортер і зона проблемного багажу
        ax.add_patch(FancyBboxPatch((50, 32), 13, 17, boxstyle="round,pad=0.4", fc="#f7f9fc", ec=EDGE))
        ax.text(56.5, 48.2, "Сортер", ha="center", va="top", fontsize=9, weight="bold")
        self.t_sort = ax.text(50.8, 40.5, "", fontsize=8, color=MUTED, va="center", linespacing=1.6)
        ax.add_patch(FancyBboxPatch((50, 4), 13, 11, boxstyle="round,pad=0.4", fc="#f7f9fc", ec=EDGE))
        ax.text(56.5, 14.2, "Проблемний багаж", ha="center", va="top", fontsize=9, weight="bold")
        self.t_man = ax.text(56.5, 8.5, "", fontsize=8, color=MUTED, ha="center", va="center", linespacing=1.6)
        # стрілки маршруту
        arrow(10.4, 43.5, 15, 43.5)
        arrow(27.4, 45.5, 33, 45.5, f"{1 - p.p_alarm:.0%}")
        arrow(21, 38, 21, 32.4, f"{p.p_alarm:.0%}")
        arrow(27.4, 27, 33, 41, f"{1 - p.p_l3:.0%}")
        arrow(21, 21, 21, 15.4, f"{p.p_l3:.0%}")
        arrow(27.4, 9, 34, 38)
        arrow(44.4, 45.5, 50, 45.5, f"{1 - p.p_noread:.0%}")
        arrow(38.5, 38, 38.5, 32.4, f"{p.p_noread:.0%}")
        arrow(41.5, 32.4, 41.5, 38)
        arrow(56.5, 32, 56.5, 15.4, f"> {p.max_recirc} кругів")
        arrow(63.4, 40, 68, 40)
        # лінії комплектування
        ax.text(68.5, 52, "Лінії комплектування", fontsize=9, weight="bold", va="center")
        n = len(m.lines)
        rh = min(9.0, 48.0 / n)
        top = 50 - (48 - rh * n) / 2
        self.v_lines = [LineView(ax, 68.5, top - (i + 1) * rh, rh, f"Л{i + 1}", p.line_capacity, p.cart_size)
                        for i in range(n)]

        # інформаційна панель
        ai = f.add_axes([0.745, 0.40, 0.25, 0.55])
        ai.axis("off")
        self.t_info = ai.text(0, 1, "", va="top", ha="left", family="monospace", fontsize=9, color=INK,
                              transform=ai.transAxes, linespacing=1.45)
        # графік
        at = f.add_axes([0.05, 0.12, 0.42, 0.23])
        at.set_xlim(0, p.sim_time / 3600 + 0.5)
        at.set_ylim(0, 80)
        at.set_xlabel("модельний час, год", fontsize=9)
        at.set_ylabel("місць багажу", fontsize=9)
        at.tick_params(labelsize=8)
        at.grid(alpha=0.3)
        at.axvspan(0, p.warmup / 3600, color="#000000", alpha=0.05)
        at.text(p.warmup / 7200, 0.96, "розгін", ha="center", va="top", fontsize=8, color=MUTED,
                transform=at.get_xaxis_transform())
        at.axvline(p.sim_time / 3600, color=EDGE, ls="--", lw=0.8)
        self.l_wip, = at.plot([], [], color=BUSY, lw=1.3, label="у системі")
        self.l_chute, = at.plot([], [], color=QUEUE, lw=1.1, label="у жолобах (сума)")
        self.l_rec, = at.plot([], [], color=OK, lw=1.1, label="рециркулює")
        at.legend(fontsize=8, loc="lower right", bbox_to_anchor=(1, 1), ncol=3, frameon=False)
        self.ax_t = at
        # журнал подій
        al = f.add_axes([0.52, 0.12, 0.47, 0.23])
        al.axis("off")
        al.text(0, 1, "Журнал подій (останні)", transform=al.transAxes, fontsize=9, weight="bold", va="top")
        self.t_log = al.text(0, 0.88, "", transform=al.transAxes, family="monospace", fontsize=8,
                             va="top", color=INK, linespacing=1.35)
        self._axes = [ax, ai, at, al]

    # ------------------------------------------------------------ кадр
    def _frame(self, _):
        if self.playing and not self.finished:
            self.advance(10 ** self.s_speed.val * 60 * FRAME_MS / 1000)
            self._refresh()
        return []

    def _rho(self) -> tuple:
        m = self.m
        return (m.eds.utilization(), m.l2.utilization(), m.l3.utilization(),
                sum(l.utilization() for l in m.lines) / len(m.lines))

    def _phase(self) -> str:
        t = self.m.sim.t
        if self.finished:
            return "ЗАВЕРШЕНО"
        if t < self.p.warmup:
            return "РОЗГІН: статистика ще не збирається"
        if self.m.arrivals_open:
            return "ВИМІРЮВАННЯ"
        return "ДООБСЛУГОВУВАННЯ: надходження зупинено"

    def _refresh(self) -> None:
        m, p, sim = self.m, self.p, self.m.sim
        self.title.set_text(f"λ = {p.lam:g} місць/год,  N = {len(m.lines)},  seed = {self.seed}"
                            f"      t = {fmt_clock(sim.t)}      {self._phase()}")
        self.t_reg.set_text(f"надійшло\n{m.total_arrived}")
        self.v_eds.update(m.eds)
        self.v_l2.update(m.l2)
        self.v_l3.update(m.l3)
        self.v_ind.update(m.induct)
        self.v_mes.update(m.mes)
        for v, ln in zip(self.v_lines, m.lines):
            v.update(ln)
        manual_now = sum(1 for e in sim._calendar if e[2] == m._delivered)
        in_nodes = sum(s.occupancy() for s in m.stations + m.lines)
        recirc = int(m.recirc_stat.value)
        transit = int(m.wip.value) - in_nodes - manual_now - recirc
        self.t_sort.set_text(f"на конвеєрах: {transit}\nрециркулює: {recirc}")
        self.t_man.set_text(f"у ручній доставці: {manual_now}")

        # статистика
        rec = m.records
        n = len(rec)
        lines = [
            f"Модельний час   {fmt_clock(sim.t)}",
            f"Подій оброблено {sim.events_processed:,}".replace(",", " "),
            f"У календарі     {sim.pending}",
            "",
            f"Надійшло        {m.total_arrived}",
            f"Доставлено      {m.total_delivered}",
            f"У системі       {int(m.wip.value)}",
            f"Баланс          {'так' if m.total_arrived == m.total_delivered + m.wip.value else 'НІ'}",
            "",
            "Інтервал вимірювання:",
        ]
        if n:
            times = sorted((r[1] - r[0]) / 60 for r in rec)
            lines += [
                f"  валіз           {n}",
                f"  W, хв           {sum(times) / n:.2f}",
                f"  W95, хв         {times[min(n - 1, int(0.95 * n))]:.2f}",
                f"  Pрец, %         {100 * sum(1 for r in rec if r[2]) / n:.2f}",
                f"  Pруч, %         {100 * sum(1 for r in rec if r[3]) / n:.2f}",
            ]
        else:
            lines.append("  ще немає валіз")
        r_eds, r_l2, r_l3, r_ln = self.rho_frozen or self._rho()
        lines += [
            "",
            "Завантаження ρ" + (" (на кінець надходжень):" if self.rho_frozen else ":"),
            f"  EDS {r_eds:.2f}   рів.2 {r_l2:.2f}   рів.3 {r_l3:.2f}",
            f"  лінії (сер.) {r_ln:.2f}",
        ]
        if self.finished and n:
            if not self.overrides and not self.big_share:
                lines += ["", "Прогін завершено; W збігається", "з кроком 2 demo.py за цього seed."]
        self.t_info.set_text("\n".join(lines))

        # часовий ряд
        th = sim.t / 3600
        if not self.ts_t or th > self.ts_t[-1]:
            self.ts_t.append(th)
            self.ts_wip.append(m.wip.value)
            self.ts_chute.append(sum(l.occupancy() for l in m.lines))
            self.ts_rec.append(m.recirc_stat.value)
            self.l_wip.set_data(self.ts_t, self.ts_wip)
            self.l_chute.set_data(self.ts_t, self.ts_chute)
            self.l_rec.set_data(self.ts_t, self.ts_rec)
            top = max(self.ts_wip)
            if top > self.ax_t.get_ylim()[1] * 0.9:
                self.ax_t.set_ylim(0, top * 1.3)

        # журнал
        tr = sim.trace
        if len(tr) > 200:
            del tr[:-200]
        self.t_log.set_text("\n".join(f"{fmt_clock(t):>8}  {txt[:78]}" for t, txt in tr[-10:]))
        if self.finished:
            self.b_play.label.set_text("Пуск")
        self.fig.canvas.draw_idle()

    def _on_key(self, e) -> None:
        if e.key == " ":
            self.toggle()
        elif e.key == "right":
            self.step_event()


def main() -> None:
    ap = argparse.ArgumentParser(description="Анімація прогону моделі сортування багажу")
    ap.add_argument("--lam", type=float, default=demo.LAM, help="інтенсивність, місць/год")
    ap.add_argument("--lines", type=int, default=demo.N_LINES, help="кількість ліній комплектування")
    ap.add_argument("--seed", type=int, default=demo.RUN_SEED, help="зерно генератора")
    ap.add_argument("--speed", type=float, default=5.0, help="початкова швидкість, модельних хв/с")
    ap.add_argument("--overrides", default="", help="JSON зі змінами параметрів (з settings.py)")
    ap.add_argument("--big-share", type=float, default=None, help="частка багажу великого рейсу на лінії 1")
    a = ap.parse_args()
    app = App(a.lam, a.lines, a.seed, a.speed, common.parse_overrides(a.overrides), a.big_share)
    plt.show()
    return app


if __name__ == "__main__":
    main()
