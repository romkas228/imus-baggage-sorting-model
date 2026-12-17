"""Вікно налаштування параметрів моделі з запуском анімацій.

Запуск із папки model:
    python visual/settings.py

Параметри розкладені за вкладками. Біля кожного: поле, базове значення і пояснення;
змінені поля підсвічуються, а внизу видно список усіх змін. Кнопки запускають
animate.py або replications.py з цими параметрами в окремому вікні; вікно
налаштувань лишається відкритим, тож можна змінити параметр і запустити ще раз.

Базові значення беруться з Params (bhs/model.py) і demo.py, тут вони не дублюються.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import common
from bhs.core import dist_mean

HERE = Path(__file__).resolve().parent

CHANGED = "#c2410c"
MUTED = "#6b7280"

DIST_KINDS = {             # код у моделі -> (назва, підписи параметрів)
    "const": ("сталий", ["значення"]),
    "exp": ("експоненційний", ["середнє"]),
    "uni": ("рівномірний", ["мін", "макс"]),
    "tri": ("трикутний", ["мін", "мода", "макс"]),
    "norm": ("нормальний", ["середнє", "ст. відх."]),
}
DIST_BY_NAME = {v[0]: k for k, v in DIST_KINDS.items()}

# (вкладка, ключ, назва, тип, одиниці, пояснення, додаткові налаштування)
FIELDS = [
    ("Фактори і прогін", "lam", "Інтенсивність надходження λ", "float", "місць/год",
     "Скільки валіз за годину надходить зі стійок реєстрації. Фактор експерименту.", dict(lo=50, hi=1500, step=50)),
    ("Фактори і прогін", "n_lines", "Кількість ліній N", "int", "",
     "Для анімації прогону. Порівняння завжди перебирає N = 3…6.", dict(lo=1, hi=12)),
    ("Фактори і прогін", "seed", "Зерно генератора", "int", "",
     "Для анімації прогону. Те саме зерно дає той самий прогін.", dict(lo=0, hi=10 ** 6)),
    ("Фактори і прогін", "reps", "Прогонів у кожній точці", "int", "",
     "Для порівняння N. Більше прогонів — вужчий довірчий інтервал.", dict(lo=2, hi=200)),
    ("Фактори і прогін", "arrival", "Вхідний потік", "choice", "",
     "Пуассонівський: випадкові інтервали між валізами. Рівномірний: валізи через однакові інтервали.",
     dict(choices={"exp": "пуассонівський", "const": "рівні інтервали"})),
    ("Фактори і прогін", "sim_time", "Тривалість надходження", "hours", "год",
     "Скільки годин надходить багаж; після цього система дообслуговує тих, хто залишився.", dict(lo=1, hi=48, step=1)),
    ("Фактори і прогін", "warmup", "Розгін", "hours", "год",
     "Початок прогону, що не входить у статистику (система стартує порожньою).", dict(lo=0, hi=12, step=0.5)),

    ("Контроль безпеки", "n_eds", "Інтроскопи EDS", "int", "шт.",
     "Автоматичне сканування, рівень 1. Через нього проходить весь багаж.", dict(lo=1, hi=10)),
    ("Контроль безпеки", "eds_time", "Час сканування EDS", "dist", "с", "", {}),
    ("Контроль безпеки", "p_alarm", "Частка тривог EDS", "pct", "%",
     "Ця частка багажу йде до оператора рівня 2.", {}),
    ("Контроль безпеки", "n_l2", "Оператори рівня 2", "int", "осіб",
     "Переглядають знімок на моніторі й знімають хибні тривоги.", dict(lo=1, hi=10)),
    ("Контроль безпеки", "l2_time", "Час перевірки оператором", "dist", "с", "", {}),
    ("Контроль безпеки", "p_l3", "Частка не знятих тривог", "pct", "%",
     "Частка багажу після оператора, що йде на ручний огляд.", {}),
    ("Контроль безпеки", "n_l3", "Пости ручного огляду", "int", "шт.",
     "Рівень 3: валізу відкривають і оглядають вручну.", dict(lo=1, hi=10)),
    ("Контроль безпеки", "l3_time", "Час ручного огляду", "dist", "с", "", {}),

    ("Сортер", "induct_time", "Час завантаження на сортер", "dist", "с",
     "Станція завантаження одна; тут же зчитується бирка.", {}),
    ("Сортер", "p_noread", "Частка незчитаних бирок", "pct", "%",
     "Такі валізи йдуть на ручне кодування, потім завантажуються знову.", {}),
    ("Сортер", "n_mes", "Станції ручного кодування", "int", "шт.",
     "Оператор вводить номер бирки вручну (MES).", dict(lo=1, hi=10)),
    ("Сортер", "mes_time", "Час ручного кодування", "dist", "с", "", {}),
    ("Сортер", "max_recirc", "Макс. кругів рециркуляції", "int", "",
     "Скільки разів валіза об'їжджає сортер, якщо жолоб повний; далі — зона проблемного багажу.", dict(lo=0, hi=20)),

    ("Лінії комплектування", "line_capacity", "Місткість жолоба", "capacity", "місць",
     "Скільки валіз вміщує жолоб разом із тією, яку саме вантажать.", dict(lo=1, hi=200)),
    ("Лінії комплектування", "handler_time", "Час завантаження валізи у візок", "dist", "с",
     "Робота вантажника; на лінії один вантажник.", {}),
    ("Лінії комплектування", "cart_size", "Місткість візка", "int", "місць",
     "Після стількох валіз візок замінюють.", dict(lo=1, hi=200)),
    ("Лінії комплектування", "cart_change", "Час заміни візка", "dist", "с",
     "Весь цей час вантажник не вантажить, а жолоб наповнюється.", {}),
    ("Лінії комплектування", "big_share", "Великий рейс на лінії 1", "pct", "%",
     "0 — багаж розподілено рівномірно. Інакше лінія 1 отримує цю частку, решта ліній ділять залишок порівну.", {}),

    ("Транспортні затримки", "t_to_eds", "Від реєстрації до EDS", "float", "с", "Рух конвеєром.", dict(lo=0, hi=3600, step=5)),
    ("Транспортні затримки", "t_to_induct", "Від контролю до сортера", "float", "с", "", dict(lo=0, hi=3600, step=5)),
    ("Транспортні затримки", "t_to_mes", "Від сортера до MES", "float", "с", "", dict(lo=0, hi=3600, step=5)),
    ("Транспортні затримки", "t_to_chute", "Від завантаження до жолоба", "float", "с", "Рух сортером до своєї лінії.", dict(lo=0, hi=3600, step=5)),
    ("Транспортні затримки", "t_loop", "Один круг рециркуляції", "float", "с", "", dict(lo=1, hi=3600, step=10)),
    ("Транспортні затримки", "t_manual", "Ручна доставка проблемного багажу", "float", "с",
     "Від зони проблемного багажу до візка рейсу.", dict(lo=0, hi=7200, step=60)),
]


def fmt(x: float) -> str:
    return f"{x:g}".replace(".", ",")


def num(s: str) -> float:
    return float(s.strip().replace(",", "."))


class Row:
    """Один параметр: віджет введення, базове значення, підсвітка зміни."""

    def __init__(self, parent, r, key, label, kind, unit, hint, extra, base, on_change):
        self.key, self.label, self.kind, self.unit, self.extra = key, label, kind, unit, extra
        self.base = base
        self.on_change = on_change
        self.lbl = ttk.Label(parent, text=label)
        self.lbl.grid(row=r, column=0, sticky="w", padx=(10, 8), pady=5)
        box = ttk.Frame(parent)
        box.grid(row=r, column=1, sticky="w")
        self._build(box)
        info = ttk.Frame(parent)
        info.grid(row=r, column=2, sticky="w", padx=8)
        ttk.Label(info, text=f"базово: {self.show(base)}", foreground=MUTED).pack(anchor="w")
        if kind == "dist":
            self.mean_lbl = ttk.Label(info, text="", foreground=MUTED)
            self.mean_lbl.pack(anchor="w")
        ttk.Label(parent, text=hint, foreground=MUTED, wraplength=300, justify="left").grid(
            row=r, column=3, sticky="w", padx=(4, 10))
        self.set(base)

    # --- побудова віджетів --------------------------------------------------
    def _var(self):
        v = tk.StringVar()
        v.trace_add("write", lambda *_: self.on_change())
        return v

    def _build(self, box):
        k = self.kind
        if k == "choice":
            self.var = self._var()
            names = list(self.extra["choices"].values())
            ttk.Combobox(box, textvariable=self.var, values=names, state="readonly", width=18).pack(side="left")
        elif k == "dist":
            self.kvar = self._var()
            self.kbox = ttk.Combobox(box, textvariable=self.kvar, state="readonly", width=13,
                                     values=[v[0] for v in DIST_KINDS.values()])
            self.kbox.pack(side="left")
            self.kvar.trace_add("write", lambda *_: self._relabel())
            self.pvars, self.plabels, self.pentries = [], [], []
            for _ in range(3):
                lab = ttk.Label(box, text="")
                lab.pack(side="left", padx=(8, 2))
                v = self._var()
                e = ttk.Entry(box, textvariable=v, width=5)
                e.pack(side="left")
                self.pvars.append(v)
                self.plabels.append(lab)
                self.pentries.append(e)
        else:
            self.var = self._var()
            ex = self.extra
            lo, hi = ex.get("lo", 0), ex.get("hi", 100 if k == "pct" else 10 ** 6)
            step = ex.get("step", 1)
            ttk.Spinbox(box, textvariable=self.var, from_=lo, to=hi, increment=step, width=9).pack(side="left")
            ttk.Label(box, text=self.unit).pack(side="left", padx=(4, 0))
            if k == "capacity":
                self.unlim = tk.BooleanVar(value=False)
                self.unlim.trace_add("write", lambda *_: self.on_change())
                ttk.Checkbutton(box, text="без обмеження", variable=self.unlim).pack(side="left", padx=(10, 0))

    def _relabel(self):
        code = DIST_BY_NAME.get(self.kvar.get(), "uni")
        names = DIST_KINDS[code][1]
        for i in range(3):
            if i < len(names):
                self.plabels[i].configure(text=names[i])
                self.plabels[i].pack(side="left", padx=(8, 2))
                self.pentries[i].pack(side="left")
            else:
                self.plabels[i].pack_forget()
                self.pentries[i].pack_forget()
        self.on_change()

    # --- значення ------------------------------------------------------------
    def show(self, v) -> str:
        k = self.kind
        if k == "choice":
            return self.extra["choices"][v]
        if k == "dist":
            name, labels = DIST_KINDS[v[0]]
            return f"{name} " + ", ".join(fmt(x) for x in v[1:]) + f" {self.unit}"
        if k == "pct":
            return f"{fmt(round(v * 100, 4))} %"
        if k == "hours":
            return f"{fmt(v / 3600)} год"
        if k == "capacity" and v is None:
            return "без обмеження"
        return f"{fmt(v)} {self.unit}".strip()

    def set(self, v) -> None:
        k = self.kind
        if k == "choice":
            self.var.set(self.extra["choices"][v])
        elif k == "dist":
            self.kvar.set(DIST_KINDS[v[0]][0])
            for i, x in enumerate(v[1:]):
                self.pvars[i].set(fmt(x))
        elif k == "pct":
            self.var.set(fmt(round(v * 100, 4)))
        elif k == "hours":
            self.var.set(fmt(v / 3600))
        elif k == "capacity":
            self.unlim.set(v is None)
            self.var.set("15" if v is None else str(v))
        else:
            self.var.set(fmt(v))

    def get(self):
        """Поточне значення у форматі Params; ValueError з поясненням, якщо некоректне."""
        k = self.kind
        try:
            if k == "choice":
                rev = {v: c for c, v in self.extra["choices"].items()}
                return rev[self.var.get()]
            if k == "dist":
                code = DIST_BY_NAME[self.kvar.get()]
                n = len(DIST_KINDS[code][1])
                vals = [num(self.pvars[i].get()) for i in range(n)]
                return (code, *vals)
            if k == "capacity" and self.unlim.get():
                return None
            x = num(self.var.get())
        except (ValueError, KeyError):
            raise ValueError(f"{self.label}: потрібне число")
        if k in ("int", "capacity"):
            if x != int(x):
                raise ValueError(f"{self.label}: потрібне ціле число")
            x = int(x)
        if k == "pct":
            if not 0 <= x <= 100:
                raise ValueError(f"{self.label}: від 0 до 100 %")
            return x / 100
        if k == "hours":
            return x * 3600
        lo = self.extra.get("lo")
        if lo is not None and x < lo:
            raise ValueError(f"{self.label}: не менше {fmt(lo)}")
        return x

    def check_dist(self, v) -> None:
        code, *a = v
        if any(x < 0 for x in a):
            raise ValueError(f"{self.label}: значення не можуть бути від'ємними")
        if code == "exp" and a[0] <= 0:
            raise ValueError(f"{self.label}: середнє має бути більше 0")
        if code == "uni" and not a[0] < a[1]:
            raise ValueError(f"{self.label}: мін має бути менше макс")
        if code == "tri" and not (a[0] <= a[1] <= a[2] and a[0] < a[2]):
            raise ValueError(f"{self.label}: має бути мін ≤ мода ≤ макс")

    def refresh(self) -> tuple[bool, str | None]:
        """Оновлює підсвітку; повертає (змінено, помилка)."""
        try:
            v = self.get()
            if self.kind == "dist":
                self.check_dist(v)
                self.mean_lbl.configure(text=f"сер. {fmt(round(dist_mean(v), 2))} {self.unit}")
            err = None
            changed = v != self.base
        except ValueError as e:
            err, changed = str(e), True
            if self.kind == "dist":
                self.mean_lbl.configure(text="")
        self.lbl.configure(foreground=CHANGED if changed else "")
        return changed, err


class SettingsApp:
    def __init__(self) -> None:
        self.base = common.base_values()
        self.base.update(seed=common.demo.RUN_SEED, reps=common.demo.REPS, big_share=0.0)
        self.root = tk.Tk()
        self.root.title("Модель сортування багажу: параметри")
        self.root.minsize(1100, 640)
        self.rows: list[Row] = []
        self._ready = False

        ttk.Label(self.root, text="Параметри моделі сортування багажу", font=("TkDefaultFont", 15, "bold")).pack(
            anchor="w", padx=14, pady=(12, 0))
        ttk.Label(self.root, foreground=MUTED,
                  text="Змінені параметри підсвічуються. Кнопки внизу відкривають анімацію з цими параметрами "
                       "в окремому вікні; модель і demo.py при цьому не змінюються.").pack(anchor="w", padx=14)

        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True, padx=10, pady=8)
        tabs: dict[str, ttk.Frame] = {}
        for tab, key, label, kind, unit, hint, extra in FIELDS:
            if tab not in tabs:
                tabs[tab] = ttk.Frame(nb, padding=8)
                nb.add(tabs[tab], text=tab)
            fr = tabs[tab]
            self.rows.append(Row(fr, len(fr.grid_slaves(column=0)), key, label, kind, unit, hint, extra,
                                 self.base[key], self._changed))

        bottom = ttk.Frame(self.root)
        bottom.pack(fill="x", padx=12, pady=(0, 10))
        ttk.Label(bottom, text="Зміни відносно базового варіанта:", font=("TkDefaultFont", 12, "bold")).pack(anchor="w")
        self.summary = tk.Text(bottom, height=5, wrap="word", relief="flat", background=self.root.cget("background"))
        self.summary.pack(fill="x", pady=(2, 8))
        btns = ttk.Frame(bottom)
        btns.pack(fill="x")
        self.b_anim = ttk.Button(btns, text="▶  Анімація прогону", command=self.run_animate)
        self.b_rep = ttk.Button(btns, text="▶  Порівняння N = 3…6", command=self.run_replications)
        self.b_anim.pack(side="left")
        self.b_rep.pack(side="left", padx=8)
        ttk.Button(btns, text="Повернути базові", command=self.reset).pack(side="left", padx=8)
        ttk.Button(btns, text="Закрити", command=self.root.destroy).pack(side="right")
        self._ready = True
        self._changed()

    # ------------------------------------------------------------------------
    def _changed(self) -> None:
        if not self._ready:
            return
        lines, errors = [], []
        for row in self.rows:
            changed, err = row.refresh()
            if err:
                errors.append(err)
            elif changed:
                lines.append(f"• {row.label}: {row.show(row.base)} → {row.show(row.get())}")
        text = "\n".join(["⚠ " + e for e in errors] + lines) or "Немає змін: базовий варіант, як у записці."
        self.summary.configure(state="normal")
        self.summary.delete("1.0", "end")
        self.summary.insert("1.0", text)
        self.summary.configure(state="disabled")
        state = "disabled" if errors else "normal"
        self.b_anim.configure(state=state)
        self.b_rep.configure(state=state)

    def reset(self) -> None:
        self._ready = False
        for row in self.rows:
            row.set(row.base)
        self._ready = True
        self._changed()

    def collect(self) -> dict:
        vals = {}
        for row in self.rows:
            v = row.get()
            if row.kind == "dist":
                row.check_dist(v)
            vals[row.key] = v
        if vals["warmup"] >= vals["sim_time"]:
            raise ValueError("Розгін має бути коротшим за тривалість надходження")
        overrides = {k: v for k, v in vals.items()
                     if k not in ("lam", "n_lines", "seed", "reps", "big_share") and v != self.base[k]}
        return dict(lam=vals["lam"], n_lines=vals["n_lines"], seed=vals["seed"], reps=vals["reps"],
                    overrides=overrides, big_share=vals["big_share"] or None)

    def _launch(self, script: str, extra: list[str]) -> None:
        try:
            c = self.collect()
        except ValueError as e:
            messagebox.showerror("Некоректне значення", str(e))
            return
        args = [sys.executable, str(HERE / script), "--lam", str(c["lam"]),
                "--overrides", json.dumps(c["overrides"], ensure_ascii=False)]
        if c["big_share"]:
            args += ["--big-share", str(c["big_share"])]
        args += extra(c) if callable(extra) else extra
        subprocess.Popen(args, cwd=str(HERE.parent))

    def run_animate(self) -> None:
        self._launch("animate.py", lambda c: ["--lines", str(c["n_lines"]), "--seed", str(c["seed"])])

    def run_replications(self) -> None:
        self._launch("replications.py", lambda c: ["--reps", str(c["reps"])])


def main() -> None:
    SettingsApp().root.mainloop()


if __name__ == "__main__":
    main()
