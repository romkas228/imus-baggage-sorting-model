"""Схеми для пояснювальної записки (концептуальна модель, мережа МО, мережа Петрі,
блок-схема алгоритму, структура класів)."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch, Polygon, Rectangle

from plotstyle import apply_style

import re
from matplotlib.axes import Axes

_SUB = str.maketrans("₀₁₂₃₄₅₆₇₈₉ₐₙₖᵣ", "0123456789ankr")
_GREEK = {"τ": r"\tau", "λ": r"\lambda", "ρ": r"\rho"}


def _math(text: str) -> str:
    """'τ₁' → '$\\tau_{1}$' (у Times New Roman немає гліфів нижніх індексів)."""
    def rep(m):
        base = _GREEK.get(m.group(1), m.group(1))
        return f"${base}_{{{m.group(2).translate(_SUB)}}}$"
    return re.sub(r"([A-Za-zτλρ])([₀₁₂₃₄₅₆₇₈₉ₐₙₖᵣ](?:[₀₁₂₃₄₅₆₇₈₉ₐₙₖᵣ]|,(?=[₀₁₂₃₄₅₆₇₈₉N]))*)", rep, text)


_orig_text = Axes.text


def _text(self, x, y, s, *args, **kw):
    return _orig_text(self, x, y, _math(s) if isinstance(s, str) else s, *args, **kw)


Axes.text = _text

FIG = Path(__file__).parent / "figures"
FIG.mkdir(exist_ok=True)
INK = "#1a1a1a"
FILL = "#eaf2fc"
FILL2 = "#fdf0e9"
FILL3 = "#e8f6f0"
EDGE = "#2a78d6"


def box(ax, x, y, w, h, text, fill=FILL, fs=9, edge=EDGE, bold=False, style="round,pad=0.02,rounding_size=0.08"):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle=style, fc=fill, ec=edge, lw=1.1))
    ax.text(x, y, text, ha="center", va="center", fontsize=fs, color=INK, weight="bold" if bold else "normal",
            linespacing=1.15)


def arrow(ax, p1, p2, text=None, off=(0, 0.12), rad=0.0, fs=8, color=INK, ls="-", tpos=0.5):
    ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle="-|>", mutation_scale=11, lw=1.0, color=color,
                                 connectionstyle=f"arc3,rad={rad}", linestyle=ls, shrinkA=0, shrinkB=0))
    if text:
        x = p1[0] + (p2[0] - p1[0]) * tpos + off[0]
        y = p1[1] + (p2[1] - p1[1]) * tpos + off[1]
        ax.text(x, y, text, ha="center", va="center", fontsize=fs, color=INK,
                bbox=dict(fc="white", ec="none", pad=0.5))


def poly(ax, pts, text=None, tpos=None, fs=8, color=INK, ls="-"):
    """Ламана зі стрілкою на кінці."""
    for a, b in zip(pts[:-2], pts[1:-1]):
        ax.plot([a[0], b[0]], [a[1], b[1]], color=color, lw=1.0, ls=ls)
    arrow(ax, pts[-2], pts[-1], color=color, ls=ls)
    if text and tpos:
        ax.text(*tpos, text, ha="center", va="center", fontsize=fs, color=INK, bbox=dict(fc="white", ec="none", pad=0.5))


def canvas(w, h, xlim, ylim):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.axis("off")
    ax.set_aspect("equal")
    return fig, ax


def save(fig, name):
    fig.savefig(FIG / f"{name}.png", dpi=220, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)


# --------------------------------------------------------------------------------
def conceptual():
    fig, ax = canvas(7.2, 5.6, (0, 13), (0, 10))
    W, H = 2.3, 1.05
    # верхній ряд — реєстрація і контроль безпеки
    box(ax, 1.4, 8.8, W, H, "Стійки\nреєстрації\n(потік λ)", FILL2)
    box(ax, 4.4, 8.8, W, H, "Інтроскопи EDS\n(рівень 1)\nc₁ = 2")
    box(ax, 7.6, 8.8, W, H, "Оператори\nрівня 2\nc₂ = 2")
    box(ax, 10.9, 8.8, W, H, "Ручний огляд\n(рівень 3)\nc₃ = 2")
    arrow(ax, (2.55, 8.8), (3.25, 8.8), "τ₁", off=(0, 0.25))
    arrow(ax, (5.55, 8.8), (6.45, 8.8), "pₐ", off=(0, 0.25))
    arrow(ax, (8.75, 8.8), (9.75, 8.8), "p₃", off=(0, 0.25))
    # середній ряд — сортер
    box(ax, 4.4, 6.0, W, H, "Станція\nзавантаження\nна сортер")
    box(ax, 7.6, 6.0, W, H, "Сканер\nбагажних бірок")
    box(ax, 10.9, 6.0, W, H, "Станція ручного\nкодування\n(MES)")
    poly(ax, [(4.4, 8.27), (4.4, 6.53)], "1 − pₐ", (4.0, 7.4))
    poly(ax, [(7.6, 8.27), (7.6, 7.4), (4.9, 7.4), (4.9, 6.53)], "1 − p₃", (6.6, 7.4))
    poly(ax, [(10.9, 8.27), (10.9, 7.75), (5.3, 7.75), (5.3, 6.53)])
    arrow(ax, (5.55, 6.0), (6.45, 6.0))
    arrow(ax, (8.75, 6.0), (9.75, 6.0), "pₙ", off=(0, 0.25))
    poly(ax, [(10.9, 5.47), (10.9, 5.05), (4.4, 5.05), (4.4, 5.47)], "повторне завантаження", (9.4, 5.05))
    # нижній ряд — сортер, жолоби, вантажники
    ax.add_patch(FancyBboxPatch((1.0, 1.0), 11.0, 3.15, boxstyle="round,pad=0.02,rounding_size=0.5",
                                fc="none", ec="#888", lw=1.0, ls="--"))
    ax.text(2.45, 3.85, "Кільцевий сортер (tilt-tray), час обігу контуру τₖ", fontsize=8.5, color="#52514e", ha="left")
    poly(ax, [(7.6, 5.47), (7.6, 4.55), (2.2, 4.55), (2.2, 3.35)], "1 − pₙ", (5.2, 4.55))
    for i, x in enumerate([2.6, 5.0, 7.4]):
        label = f"Жолоб лінії {i + 1}\n(місткість K)" if i < 2 else "Жолоб лінії N\n(місткість K)"
        box(ax, x, 2.8, 2.0, 0.85, label, FILL3, fs=8)
        box(ax, x, 1.55, 2.0, 0.7, "Вантажник,\nвізок рейсу", FILL3, fs=8)
        arrow(ax, (x, 2.37), (x, 1.9))
    ax.text(6.2, 2.8, "...", fontsize=12, ha="center", va="center")
    box(ax, 10.4, 2.8, 2.3, 0.95, "Зона проблемного\nбагажу (ручна\nдоставка τᵣ)", FILL2, fs=8)
    poly(ax, [(2.2, 3.35), (2.2, 3.25)])
    arrow(ax, (8.4, 2.8), (9.25, 2.8), "> R", off=(0, 0.25), fs=8)
    ax.text(10.3, 3.6, "жолоб повний → рециркуляція\nпо контуру сортера", fontsize=7, color="#e34948",
            ha="center", va="center")
    box(ax, 5.0, 0.35, 4.6, 0.55, "Перон: завантаження багажу на рейси", FILL2, fs=8.5)
    for x in (2.6, 5.0, 7.4):
        arrow(ax, (x, 1.2), (x if x == 5.0 else (4.0 if x < 5 else 6.0), 0.63))
    arrow(ax, (10.4, 2.32), (7.3, 0.5), rad=-0.15)
    save(fig, "fig_concept")


# --------------------------------------------------------------------------------
def station_symbol(ax, x, y, label, c_label, queue=True, r=0.42):
    if queue:
        for k in range(3):
            ax.add_patch(Rectangle((x - r - 1.0 + k * 0.28, y - 0.25), 0.28, 0.5, fc="white", ec=INK, lw=0.8))
        ax.plot([x - r - 1.0, x - r - 0.16], [y + 0.25, y + 0.25], color=INK, lw=0.8)
        ax.plot([x - r - 1.0, x - r - 0.16], [y - 0.25, y - 0.25], color=INK, lw=0.8)
    ax.add_patch(Circle((x, y), r, fc=FILL, ec=EDGE, lw=1.2))
    ax.text(x, y, c_label, ha="center", va="center", fontsize=8.5)
    ax.text(x - 0.5 if queue else x, y + 0.65, label, ha="center", va="bottom", fontsize=8.5)


def qnetwork():
    fig, ax = canvas(7.4, 5.0, (0, 16), (-1.1, 9.6))
    ax.add_patch(Circle((0.7, 7.5), 0.35, fc=FILL2, ec=INK, lw=1))
    ax.text(0.7, 7.5, "S₀", ha="center", va="center", fontsize=9)
    ax.text(0.7, 8.1, "Пуассон λ", ha="center", fontsize=8)
    box(ax, 2.3, 7.5, 1.2, 0.6, "τ₁", "white", fs=9, edge=INK, style="square,pad=0")
    station_symbol(ax, 5.0, 7.5, "S₁ EDS", "c=2")
    station_symbol(ax, 8.6, 7.5, "S₂ рівень 2", "c=2")
    station_symbol(ax, 12.2, 7.5, "S₃ рівень 3", "c=2")
    arrow(ax, (1.05, 7.5), (1.7, 7.5))
    arrow(ax, (2.9, 7.5), (3.55, 7.5))
    arrow(ax, (5.42, 7.5), (7.15, 7.5), "pₐ", off=(-0.3, 0.25))
    arrow(ax, (9.02, 7.5), (10.75, 7.5), "p₃", off=(-0.3, 0.25))
    # induction
    station_symbol(ax, 5.0, 4.6, "S₄ завантаження", "c=1")
    box(ax, 2.3, 4.6, 1.2, 0.6, "τ₂", "white", fs=9, edge=INK, style="square,pad=0")
    arrow(ax, (2.9, 4.6), (3.55, 4.6))
    poly(ax, [(5.0, 7.08), (5.0, 6.3), (1.4, 6.3), (1.4, 4.6), (1.7, 4.6)], "1 − pₐ", (3.6, 6.3))
    poly(ax, [(8.6, 7.08), (8.6, 6.3), (5.08, 6.3)], "1 − p₃", (7.1, 6.3))
    poly(ax, [(12.2, 7.08), (12.2, 6.3), (8.68, 6.3)])
    # MES
    station_symbol(ax, 12.2, 4.6, "S₅ MES", "c=1")
    arrow(ax, (5.42, 4.6), (10.75, 4.6), "pₙ (затримка τ₃)", off=(1.2, 0.25))
    poly(ax, [(12.2, 4.18), (12.2, 3.75), (1.4, 3.75), (1.4, 4.6)], "закодовано, τ₂", (8.0, 3.75))
    # sorter → lines
    box(ax, 5.0, 2.2, 1.2, 0.6, "τ₄", "white", fs=9, edge=INK, style="square,pad=0")
    poly(ax, [(5.0, 4.18), (5.0, 2.5)], "1 − pₙ", (4.4, 3.2))
    for y, lab in [(2.7, "S₆,₁"), (1.0, "S₆,N")]:
        station_symbol(ax, 9.6, y, "", "c=1")
        ax.text(9.1, y + 0.45, f"{lab}  (K)", ha="center", fontsize=8.5)
        arrow(ax, (5.6, 2.2), (8.15, y), "1/N", off=(0.0, 0.22), tpos=0.55)
        arrow(ax, (10.02, y), (12.2, 2.0 if y > 2 else 1.7))
    ax.text(9.6, 1.85, "...", fontsize=11, ha="center", va="center", rotation=90)
    ax.add_patch(Circle((12.55, 1.85), 0.35, fc=FILL2, ec=INK))
    ax.text(12.55, 1.85, "S∞", ha="center", va="center", fontsize=8.5)
    ax.text(13.35, 1.85, "вихід", fontsize=8, ha="left", va="center")
    # рециркуляція: відмова жолоба → обіг контуру → повторна спроба
    box(ax, 7.2, -0.3, 1.2, 0.6, "τₖ", "white", fs=9, edge=INK, style="square,pad=0")
    poly(ax, [(8.2, 0.75), (8.2, -0.3), (7.8, -0.3)], color="#e34948")
    ax.text(8.85, 0.25, "відмова\n(жолоб повний)", fontsize=7.5, color="#e34948", ha="left", va="center")
    poly(ax, [(6.6, -0.3), (5.0, -0.3), (5.0, 1.9)], color="#e34948")
    ax.text(5.8, -0.65, "≤ R разів", fontsize=8, color="#e34948", ha="center")
    box(ax, 12.55, -0.3, 2.3, 0.7, "ручна доставка\nτᵣ (після R)", FILL2, fs=8)
    arrow(ax, (7.2, -0.6), (11.4, -0.45), color="#e34948", ls="--", rad=0.15)
    arrow(ax, (12.55, 0.05), (12.55, 1.5))
    save(fig, "fig_qnet")


# --------------------------------------------------------------------------------
def place(ax, x, y, name, tokens=None, r=0.38):
    ax.add_patch(Circle((x, y), r, fc="white", ec=INK, lw=1.2))
    if tokens:
        ax.text(x, y, tokens, ha="center", va="center", fontsize=9, weight="bold")
    ax.text(x, y - r - 0.28, name, ha="center", va="top", fontsize=8)


def trans(ax, x, y, name, timed=True, w=0.22, h=0.9):
    ax.add_patch(Rectangle((x - w / 2, y - h / 2), w, h, fc=INK if not timed else "white", ec=INK, lw=1.2))
    ax.text(x, y + h / 2 + 0.12, name, ha="center", va="bottom", fontsize=8)


def petri():
    fig, ax = canvas(7.4, 5.0, (-0.6, 15.6), (-0.6, 10.2))
    R = 0.38
    P = {"P1": (1.0, 6.0), "P2": (5.0, 9.0), "P3": (7.0, 6.0), "P4": (11.0, 9.0), "P5": (13.0, 6.0),
         "P6": (14.6, 1.6), "P7": (3.0, 1.6), "P8": (9.0, 1.6)}
    T = {"T1": (4.0, 6.0), "T2": (10.0, 6.0), "T3": (14.6, 3.8), "T4": (1.0, 3.8), "T5": (0.0, 1.6),
         "T6": (6.0, 1.6), "T7": (12.0, 1.6)}
    names = {"P1": "P1 багаж біля\nжолоба", "P2": "P2 вільні місця\nжолоба", "P3": "P3 багаж\nу жолобі",
             "P4": "P4 вантажник\nвільний", "P5": "P5 місця\nу візку", "P6": "P6 візки\nвідправлено",
             "P7": "P7 рециркуляція", "P8": "P8 проблемний\nбагаж"}
    tokens = {"P2": "K", "P4": "1"}
    for k, (x, y) in P.items():
        ax.add_patch(Circle((x, y), R, fc="white", ec=INK, lw=1.2))
        if k in tokens:
            ax.text(x, y, tokens[k], ha="center", va="center", fontsize=10, weight="bold")
        if k in ("P2", "P4"):
            ax.text(x + (-R - 0.15 if k == "P2" else R + 0.15), y, names[k], ha="right" if k == "P2" else "left",
                    va="center", fontsize=7.5)
        else:
            ax.text(x, y - R - 0.12, names[k], ha="center", va="top", fontsize=7.5)
    tl = {"T1": ("T1 скидання", False), "T2": ("T2 завантаження, τвант", True), "T3": ("T3 заміна візка, τвіз", True),
          "T4": ("T4 жолоб повний", False), "T5": ("T5 обіг, τₖ", True), "T6": ("T6 спроб > R", False),
          "T7": ("T7 ручна доставка, τᵣ", True)}
    for k, (x, y) in T.items():
        name, timed = tl[k]
        ax.add_patch(Rectangle((x - 0.11, y - 0.45), 0.22, 0.9, fc="white" if timed else INK, ec=INK, lw=1.2))
        if k in ("T4",):
            ax.text(x + 0.3, y, name, ha="left", va="center", fontsize=7.5)
        elif k == "T3":
            ax.text(x - 0.3, y, name, ha="right", va="center", fontsize=7.5)
        elif k in ("T1", "T2"):
            ax.text(x, y - 0.55, name, ha="center", va="top", fontsize=7.5)
        else:
            ax.text(x, y + 0.55, name, ha="center", va="bottom", fontsize=7.5)
    st = dict(arrowstyle="-|>", mutation_scale=10, lw=1.0, color=INK)

    def A(p, q, rad=0.0, label=None, lp=None, color=INK):
        ax.add_patch(FancyArrowPatch(p, q, connectionstyle=f"arc3,rad={rad}", shrinkA=0, shrinkB=0,
                                     **{**st, "color": color}))
        if label:
            ax.text(*lp, label, fontsize=8, ha="center", va="center", bbox=dict(fc="white", ec="none", pad=0.3))

    A((1.38, 6.0), (3.89, 6.0))                       # P1 → T1
    A((4.72, 8.73), (4.05, 6.45))                     # P2 → T1
    A((4.11, 6.0), (6.62, 6.0))                       # T1 → P3
    A((7.38, 6.0), (9.89, 6.0))                       # P3 → T2
    A((9.95, 6.45), (5.3, 8.75), rad=0.12)            # T2 → P2 (місце звільнено)
    A((10.72, 8.72), (10.0, 6.45), rad=0.15)          # P4 → T2
    A((10.1, 6.45), (11.0, 8.62), rad=0.15)           # T2 → P4
    A((10.11, 6.0), (12.62, 6.0))                     # T2 → P5
    A((13.3, 5.75), (14.55, 4.25), label="40", lp=(14.15, 5.2))   # P5 → T3 (кратність 40)
    A((11.3, 8.75), (14.55, 4.25), rad=-0.2)          # P4 → T3
    A((14.7, 4.25), (11.3, 9.25), rad=0.35)           # T3 → P4
    A((14.6, 3.35), (14.6, 1.98))                     # T3 → P6
    A((1.0, 5.62), (1.0, 4.25))                       # P1 → T4
    # інгібіторна дуга P2 —o T4: T4 дозволений лише за відсутності вільних місць
    ax.plot([4.62, 1.2], [8.9, 4.2], color="#e34948", lw=1.0, ls="--")
    ax.add_patch(Circle((1.17, 4.15), 0.1, fc="white", ec="#e34948", lw=1.1))
    ax.text(2.1, 7.35, "інгібіторна дуга", fontsize=7.5, color="#e34948", rotation=54, ha="center", va="center")
    A((1.0, 3.35), (2.68, 1.85))                      # T4 → P7
    A((2.62, 1.6), (0.11, 1.6))                       # P7 → T5
    A((0.0, 2.05), (0.7, 5.7), rad=-0.25)             # T5 → P1
    A((3.38, 1.6), (5.89, 1.6))                       # P7 → T6
    A((6.11, 1.6), (8.62, 1.6))                       # T6 → P8
    A((9.38, 1.6), (11.89, 1.6))                      # P8 → T7
    A((12.11, 1.6), (14.22, 1.6))                     # T7 → P6
    ax.text(7.5, -0.35, "умова T6: атрибут фішки «кількість рециркуляцій» > R", fontsize=7.5, ha="center")
    save(fig, "fig_petri")


# --------------------------------------------------------------------------------
def flowchart():
    fig, ax = canvas(6.0, 8.6, (0, 8.2), (0, 15))
    cx = 4.0

    def term(y, t):
        box(ax, cx, y, 4.2, 0.75, t, FILL2, fs=9, style="round,pad=0.02,rounding_size=0.37")

    def proc(y, t, h=0.85):
        box(ax, cx, y, 6.2, h, t, FILL, fs=8.5, style="square,pad=0")

    def dec(y, t):
        ax.add_patch(Polygon([(cx, y + 0.65), (cx + 2.4, y), (cx, y - 0.65), (cx - 2.4, y)], fc="white", ec=EDGE, lw=1.1))
        ax.text(cx, y, t, ha="center", va="center", fontsize=8.5)

    term(14.4, "Початок")
    proc(13.2, "Введення параметрів Params, ініціалізація\nгенератора, пристроїв, ліній, статистик")
    proc(11.9, "t := 0; запланувати першу подію «надходження»\nта подію «кінець розгону» (t = Tр)")
    dec(10.5, "Календар порожній\nабо t_next > T ?")
    proc(9.0, "Вибрати подію з мінімальним часом\n(бінарна купа); t := t_події")
    proc(7.7, "Виконати обробник події: надходження,\nкінець обслуговування, переміщення, спроба\nскидання в жолоб, заміна візка", h=1.15)
    proc(6.3, "Змінити стан: черги, канали, лічильники;\nзапланувати нові події")
    proc(5.1, "Оновити інтегральні статистики\n(площі під L(t), B(t))")
    proc(3.4, "Зупинити надходження, дообслужити\nбагаж (t > T), обчислити W, Q, ρ, Lq, P")
    proc(2.1, "Виведення результатів прогону")
    term(0.9, "Кінець")
    for y1, y2 in [(14.02, 13.63), (12.77, 12.33), (11.47, 11.15), (9.85, 9.43), (8.57, 8.28), (7.12, 6.73),
                   (5.87, 5.53), (2.97, 2.53), (1.67, 1.28)]:
        arrow(ax, (cx, y1), (cx, y2))
    ax.text(cx + 0.25, 9.65, "ні", fontsize=8.5)
    poly(ax, [(cx - 3.1, 5.1), (cx - 3.6, 5.1), (cx - 3.6, 10.5), (cx - 2.4, 10.5)])
    poly(ax, [(cx + 2.4, 10.5), (cx + 3.6, 10.5), (cx + 3.6, 4.3), (cx, 4.3), (cx, 3.83)])
    ax.text(cx + 2.65, 10.75, "так", fontsize=8.5)
    save(fig, "fig_flow")


# --------------------------------------------------------------------------------
def classes():
    fig, ax = canvas(7.2, 4.6, (0, 15), (0, 9.5))

    def cls(x, y, name, attrs, meths, w=4.3):
        lines_a = len(attrs)
        lines_m = len(meths)
        h = 0.55 + 0.36 * (lines_a + lines_m) + 0.25
        top = y + h / 2
        ax.add_patch(Rectangle((x - w / 2, y - h / 2), w, h, fc="white", ec=EDGE, lw=1.1))
        ax.add_patch(Rectangle((x - w / 2, top - 0.55), w, 0.55, fc=FILL, ec=EDGE, lw=1.1))
        ax.text(x, top - 0.28, name, ha="center", va="center", fontsize=9, weight="bold")
        yy = top - 0.55 - 0.25
        for t in attrs:
            ax.text(x - w / 2 + 0.12, yy, t, fontsize=7.5, va="center", family="monospace")
            yy -= 0.36
        ax.plot([x - w / 2, x + w / 2], [yy + 0.16, yy + 0.16], color=EDGE, lw=0.8)
        yy -= 0.06
        for t in meths:
            ax.text(x - w / 2 + 0.12, yy, t, fontsize=7.5, va="center", family="monospace")
            yy -= 0.36
        return (x, y, w, h)

    cls(2.4, 7.6, "Simulator", ["t, calendar"], ["schedule()", "run(until)"], w=3.6)
    cls(2.4, 4.2, "TimeStat", ["value, area"], ["set(), add()", "mean()"], w=3.6)
    cls(7.5, 7.0, "Station", ["channels, queue", "capacity, busy"], ["arrive(bag)", "_start(), _finish()", "summary()"],
        w=3.8)
    cls(7.5, 2.6, "MakeupLine", ["cart_size", "in_cart"], ["_after_service()"], w=3.8)
    cls(12.6, 7.2, "BaggageSortingModel", ["eds, l2, l3", "induct, mes, lines", "records"],
        ["_arrival(), _after_*()", "_try_line()", "run() → dict"], w=4.3)
    cls(12.6, 2.6, "Params / Bag", ["lam, n_lines, …", "t_arrival, recirc"], ["(dataclass)"], w=4.3)
    a = dict(arrowstyle="-|>", mutation_scale=12, lw=1.0, color=INK)
    ax.add_patch(FancyArrowPatch((7.5, 3.55), (7.5, 5.75), arrowstyle="-|>", mutation_scale=14, lw=1.0, color=INK,
                                 fc="white"))
    ax.text(7.75, 4.65, "успадкування", fontsize=7.5, rotation=90, va="center")
    for p, q in [((10.45, 7.2), (9.4, 7.2)), ((10.45, 8.45), (4.2, 8.45)), ((12.6, 5.95), (12.6, 3.55)),
                 ((5.6, 6.6), (4.2, 4.6)), ((10.45, 6.3), (9.4, 3.0))]:
        ax.add_patch(FancyArrowPatch(p, q, **a))
    ax.text(7.3, 8.62, "використовує", fontsize=7.5, ha="center")
    save(fig, "fig_classes")


if __name__ == "__main__":
    apply_style()
    matplotlib.rcParams["axes.grid"] = False
    matplotlib.rcParams["mathtext.fontset"] = "stix"
    conceptual()
    qnetwork()
    petri()
    flowchart()
    classes()
    print("ok")
