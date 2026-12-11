"""Єдиний стиль рисунків пояснювальної записки (друк, світле тло)."""
import locale

import matplotlib as mpl

# категоріальні кольори у фіксованому порядку (перевірена палітра)
COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
INK = "#1a1a1a"
MUTED = "#52514e"
GRID = "#e4e3df"


def apply_style() -> None:
    try:   # десяткова кома на осях
        locale.setlocale(locale.LC_NUMERIC, "uk_UA.UTF-8")
        mpl.rcParams["axes.formatter.use_locale"] = True
    except locale.Error:
        pass
    mpl.rcParams.update({
        "font.family": "Times New Roman",
        "font.size": 11,
        "axes.edgecolor": MUTED,
        "axes.labelcolor": INK,
        "axes.linewidth": 0.8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "lines.linewidth": 2.0,
        "legend.fontsize": 10,
        "figure.facecolor": "white",
        "savefig.facecolor": "white",
    })
