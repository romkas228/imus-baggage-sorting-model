"""Дослідження моделі: період розгону, кількість прогонів, факторні експерименти.

Результати: results/experiments.json, рисунки: figures/*.png
"""
from __future__ import annotations

import itertools
import json
import math
from dataclasses import replace
from multiprocessing import Pool
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy import stats

from bhs.model import Params, simulate
from plotstyle import apply_style, COLORS

ROOT = Path(__file__).parent
OUT = ROOT / "results"
FIG = ROOT / "figures"
OUT.mkdir(exist_ok=True)
FIG.mkdir(exist_ok=True)

LAMBDAS = [400, 500, 600, 700]
LINES = [3, 4, 5, 6]
N_REP = 20
STATIONS = ["EDS (рівень 1)", "Оператор рівня 2", "Ручний огляд рівня 3", "Завантаження на сортер",
            "Ручне кодування (MES)"]


def _run(args):
    p, seed, kw = args
    return simulate(p, seed, **kw)


def run_many(jobs):
    with Pool() as pool:
        return pool.map(_run, jobs)


def flatten(r: dict) -> dict:
    """Скалярні відгуки одного прогону."""
    d = {k: r[k] for k in ("W", "W_p95", "W_normal", "throughput", "Q_auto", "p_manual", "p_recirc", "mean_recirc",
                           "line_rho", "line_rho_max", "line_Lq", "line_Lq_max", "line_block", "L_sys",
                           "recirculating", "manual_per_h")}
    for s in STATIONS:
        d[f"rho:{s}"] = r["stations"][s]["rho"]
        d[f"Lq:{s}"] = r["stations"][s]["Lq"]
        d[f"Wq:{s}"] = r["stations"][s]["Wq"]
        d[f"Lqmax:{s}"] = r["stations"][s]["Lq_max"]
    return d


def mean_ci(v, conf=0.95):
    v = np.asarray(v, float)
    h = stats.t.ppf((1 + conf) / 2, len(v) - 1) * v.std(ddof=1) / math.sqrt(len(v))
    return float(v.mean()), float(v.std(ddof=1)), float(h)


# --------------------------------------------------------------------------- розгін
def warmup_study():
    step = 60.0
    out = {}
    for lam, n in [(600, 4), (700, 4)]:
        p = Params(lam=lam, n_lines=n, warmup=0, sim_time=4 * 3600)
        res = run_many([(p, s, {"timeline_step": step}) for s in range(1, N_REP + 1)])
        tl = np.array([[row[1] for row in r["timeline"]] for r in res])   # WIP
        t = np.array([row[0] for row in res[0]["timeline"]]) / 60
        mean = tl.mean(axis=0)
        w = 10
        ma = np.array([mean[max(0, i - w):i + w + 1].mean() for i in range(len(mean))])
        out[f"{lam}_{n}"] = {"t": t.tolist(), "mean": mean.tolist(), "ma": ma.tolist()}
    return out


# ----------------------------------------------------------------- кількість прогонів
def replications_study(n_pilot=30, rel_eps=0.02):
    p = Params(lam=600, n_lines=4)
    res = run_many([(p, s, {}) for s in range(1, n_pilot + 1)])
    rows = []
    for key, name in [("W", "Середній час обробки W, хв"), ("Q_auto", "Автоматична пропускна здатність Qа, місць/год"),
                      ("line_rho", "Завантаження ліній ρл")]:
        m, s, h = mean_ci([r[key] for r in res])
        eps = rel_eps * m
        t = stats.t.ppf(0.975, n_pilot - 1)
        n_req = math.ceil((t * s / eps) ** 2)
        rows.append({"name": name, "mean": m, "sd": s, "eps": eps, "n_req": n_req})
    return {"n_pilot": n_pilot, "rel_eps": rel_eps, "rows": rows}


# ------------------------------------------------------------ повний факторний план
def full_factorial():
    jobs, keys = [], []
    for lam, n in itertools.product(LAMBDAS, LINES):
        for s in range(1, N_REP + 1):            # спільні випадкові числа (CRN)
            jobs.append((Params(lam=lam, n_lines=n), s, {}))
            keys.append((lam, n))
    res = run_many(jobs)
    grid: dict = {}
    for k, r in zip(keys, res):
        grid.setdefault(f"{k[0]}_{k[1]}", []).append(flatten(r))
    return grid


def anova2(grid, resp):
    """Двофакторний дисперсійний аналіз з взаємодією (рівні λ — A, N — B)."""
    a, b = len(LAMBDAS), len(LINES)
    y = np.array([[[g[resp] for g in grid[f"{l}_{n}"]] for n in LINES] for l in LAMBDAS])  # a×b×r
    r = y.shape[2]
    gm = y.mean()
    ma = y.mean(axis=(1, 2))
    mb = y.mean(axis=(0, 2))
    mab = y.mean(axis=2)
    ss_a = b * r * ((ma - gm) ** 2).sum()
    ss_b = a * r * ((mb - gm) ** 2).sum()
    ss_ab = r * ((mab - ma[:, None] - mb[None, :] + gm) ** 2).sum()
    ss_e = ((y - mab[:, :, None]) ** 2).sum()
    ss_t = ((y - gm) ** 2).sum()
    df = {"A": a - 1, "B": b - 1, "AB": (a - 1) * (b - 1), "E": a * b * (r - 1)}
    ms_e = ss_e / df["E"]
    rows = []
    for name, ss, d in [("Інтенсивність надходження λ (A)", ss_a, df["A"]),
                        ("Кількість ліній N (B)", ss_b, df["B"]),
                        ("Взаємодія A×B", ss_ab, df["AB"])]:
        ms = ss / d
        f = ms / ms_e
        rows.append({"source": name, "SS": ss, "df": d, "MS": ms, "F": f,
                     "Fcrit": stats.f.ppf(0.95, d, df["E"]), "p": float(stats.f.sf(f, d, df["E"])),
                     "eta2": ss / ss_t})
    rows.append({"source": "Залишкова (похибка)", "SS": ss_e, "df": df["E"], "MS": ms_e, "F": None,
                 "Fcrit": None, "p": None, "eta2": ss_e / ss_t})
    rows.append({"source": "Загальна", "SS": ss_t, "df": a * b * r - 1, "MS": None, "F": None,
                 "Fcrit": None, "p": None, "eta2": 1.0})
    return rows


# --------------------------------------------------------- ПФЕ 2^2 з центральною точкою
FFE_LAM = (550.0, 150.0)   # центр, інтервал варіювання
FFE_N = (5, 1)


def ffe_2x2():
    plan = [(-1, -1), (1, -1), (-1, 1), (1, 1)]
    points = [(FFE_LAM[0] + x1 * FFE_LAM[1], FFE_N[0] + x2 * FFE_N[1]) for x1, x2 in plan]
    jobs = []
    for lam, n in points + [(FFE_LAM[0], FFE_N[0])]:
        jobs += [(Params(lam=lam, n_lines=int(n)), s, {}) for s in range(1, N_REP + 1)]
    res = [flatten(r) for r in run_many(jobs)]
    out = {"plan": plan, "points": points, "center": [FFE_LAM[0], FFE_N[0]], "n_rep": N_REP, "responses": {}}
    for resp in ("W", "Q_auto", "line_rho"):
        y = np.array([[res[i * N_REP + j][resp] for j in range(N_REP)] for i in range(5)])
        yc = y[4]
        y = y[:4]
        ym = y.mean(axis=1)
        s2 = y.var(axis=1, ddof=1)
        m = N_REP
        f1, f2 = m - 1, 4
        # критерій Кохрена однорідності дисперсій
        g = s2.max() / s2.sum()
        g_crit = 1 / (1 + (f2 - 1) / stats.f.ppf(1 - 0.05 / f2, f1, (f2 - 1) * f1))
        x = np.array([[1, x1, x2, x1 * x2] for x1, x2 in plan], float)
        b = x.T @ ym / 4
        s2_rep = s2.mean()                          # дисперсія відтворюваності
        s_b = math.sqrt(s2_rep / (4 * m))
        t = np.abs(b) / s_b
        t_crit = stats.t.ppf(0.975, 4 * f1)
        signif = (t > t_crit).tolist()
        # перевірка адекватності: центр плану (кривизна поверхні відгуку)
        yc_m = yc.mean()
        b0 = b[0]
        s2_c = yc.var(ddof=1)
        t_curv = abs(yc_m - b0) / math.sqrt(s2_rep / (4 * m) + s2_c / m)
        # адекватність за Фішером для моделі з лише значущими коефіцієнтами
        d = int(sum(signif))
        y_hat = x[:, signif] @ b[signif] if d else np.zeros(4)
        if d < 4:
            s2_ad = m * ((ym - y_hat) ** 2).sum() / (4 - d)
            f_ad = s2_ad / s2_rep
            f_crit = stats.f.ppf(0.95, 4 - d, 4 * f1)
        else:
            s2_ad = f_ad = f_crit = None
        out["responses"][resp] = {
            "ym": ym.tolist(), "s2": s2.tolist(), "G": g, "Gcrit": g_crit, "b": b.tolist(), "s_b": s_b,
            "t": t.tolist(), "t_crit": t_crit, "signif": signif, "y_center": yc_m, "t_curv": t_curv,
            "y_hat": y_hat.tolist(), "F_ad": f_ad, "F_crit": f_crit, "s2_rep": s2_rep, "s2_ad": s2_ad,
            # натуральні коефіцієнти y = a0 + a1·λ + a2·N + a12·λ·N
            "natural": natural_coeffs(b),
        }
    return out


def natural_coeffs(b):
    l0, dl = FFE_LAM
    n0, dn = FFE_N
    b0, b1, b2, b12 = b
    # x1 = (λ-l0)/dl, x2 = (N-n0)/dn
    a12 = b12 / (dl * dn)
    a1 = b1 / dl - b12 * n0 / (dl * dn)
    a2 = b2 / dn - b12 * l0 / (dl * dn)
    a0 = b0 - b1 * l0 / dl - b2 * n0 / dn + b12 * l0 * n0 / (dl * dn)
    return [a0, a1, a2, a12]


# ---------------------------------------------- регресія 2-го порядку на повній сітці
def quad_regression(grid, resp, n_min=3):
    xs, ys = [], []
    for lam, n in itertools.product(LAMBDAS, LINES):
        if n < n_min:
            continue
        for g in grid[f"{lam}_{n}"]:
            xs.append((lam, n))
            ys.append(g[resp])
    xs = np.array(xs, float)
    y = np.array(ys)
    l, n = xs[:, 0] / 100, xs[:, 1]
    X = np.column_stack([np.ones_like(l), l, n, l * n, l ** 2, n ** 2])
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    yhat = X @ coef
    ss_res = ((y - yhat) ** 2).sum()
    ss_tot = ((y - y.mean()) ** 2).sum()
    # розклад залишку на неадекватність і чисту похибку
    groups = {}
    for (a, b), v in zip(map(tuple, xs), y):
        groups.setdefault((a, b), []).append(v)
    ss_pe = sum(((np.array(v) - np.mean(v)) ** 2).sum() for v in groups.values())
    df_pe = len(y) - len(groups)
    ss_lof = ss_res - ss_pe
    df_lof = len(groups) - X.shape[1]
    f_lof = (ss_lof / df_lof) / (ss_pe / df_pe)
    return {"coef": coef.tolist(), "R2": 1 - ss_res / ss_tot, "F_lof": f_lof,
            "F_crit": stats.f.ppf(0.95, df_lof, df_pe), "df_lof": df_lof, "df_pe": df_pe, "n_min": n_min,
            "terms": ["1", "λ/100", "N", "(λ/100)·N", "(λ/100)²", "N²"]}


# ------------------------------------ регресія на похідний фактор теорії СМО ρ/(1-ρ)
S_EFF = (10 + 15 + 25) / 3 + 120 / 40   # ефективний час обробки місця на лінії, с


def qmo_regression(grid, rho_max=0.93):
    rows, ys, groups = [], [], {}
    for lam, n in itertools.product(LAMBDAS, LINES):
        rho = lam * S_EFF / 3600 / n
        if rho >= rho_max:
            continue
        for g in grid[f"{lam}_{n}"]:
            rows.append((1.0, lam / 100, rho / (1 - rho)))
            ys.append(g["W"])
            groups.setdefault((lam, n), []).append(g["W"])
    X, y = np.array(rows), np.array(ys)
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    ss_res = ((y - X @ coef) ** 2).sum()
    ss_tot = ((y - y.mean()) ** 2).sum()
    ss_pe = sum(((np.array(v) - np.mean(v)) ** 2).sum() for v in groups.values())
    df_pe, df_lof = len(y) - len(groups), len(groups) - 3
    points = []
    for (lam, n), v in sorted(groups.items()):
        rho = lam * S_EFF / 3600 / n
        pred = coef @ [1, lam / 100, rho / (1 - rho)]
        points.append({"lam": lam, "N": n, "rho": rho, "W": float(np.mean(v)), "W_hat": float(pred),
                       "rel_err": float(abs(pred - np.mean(v)) / np.mean(v) * 100)})
    return {"coef": coef.tolist(), "R2": 1 - ss_res / ss_tot, "rho_max": rho_max,
            "F_lof": ((ss_res - ss_pe) / df_lof) / (ss_pe / df_pe), "F_crit": stats.f.ppf(0.95, df_lof, df_pe),
            "df_lof": df_lof, "df_pe": df_pe, "points": points}


def required_lines(grid, lam_values=(400, 500, 600, 700, 800, 900, 1000)):
    """Мінімальна кількість ліній за критеріями якості для ширшого діапазону λ."""
    rows = []
    for lam in lam_values:
        found = False
        for n_eds in (2, 3):
            for n in range(2, 10):
                res = run_many([(Params(lam=lam, n_lines=n, n_eds=n_eds), s, {}) for s in range(1, 11)])
                m = {k: float(np.mean([r[k] for r in res])) for k in ("W", "W_p95", "p_manual", "line_rho")}
                eds = float(np.mean([r["stations"]["EDS (рівень 1)"]["rho"] for r in res]))
                if m["p_manual"] <= 0.001 and m["line_rho"] <= 0.85 and m["W_p95"] <= 8.0:
                    rows.append({"lam": lam, "N": n, "n_eds": n_eds, **m, "eds_rho": eds})
                    found = True
                    break
            if found:
                break
    return rows


# -------------------------------------------------------------- додаткові сценарії
def chute_capacity_study():
    rows = []
    for k in (5, 10, 15, 20, 30):
        res = run_many([(Params(lam=600, n_lines=4, line_capacity=k), s, {}) for s in range(1, N_REP + 1)])
        rows.append({"K": k, **{key: mean_ci([r[key] for r in res])[0]
                                for key in ("W", "W_p95", "Q_auto", "p_recirc", "p_manual", "line_rho")}})
    return rows


def imbalance_study():
    cases = [
        ("4 лінії, рівномірне навантаження", dict(n_lines=4)),
        ("4 лінії, 40 % багажу на один рейс", dict(n_lines=4, line_weights=(0.4, 0.2, 0.2, 0.2))),
        ("5 ліній, завантажений рейс на 2 лініях", dict(n_lines=5, line_weights=(0.2, 0.2, 0.2, 0.2, 0.2))),
    ]
    rows = []
    for name, kw in cases:
        res = run_many([(Params(lam=600, **kw), s, {}) for s in range(1, N_REP + 1)])
        rows.append({"name": name, **{key: mean_ci([r[key] for r in res])[0]
                                      for key in ("W", "W_p95", "Q_auto", "p_recirc", "p_manual",
                                                  "line_rho", "line_rho_max")}})
    return rows


def base_point_detail():
    res = run_many([(Params(lam=600, n_lines=4), s, {"keep_times": True}) for s in range(1, N_REP + 1)])
    rows = []
    for st in STATIONS:
        rows.append({"name": st, "channels": res[0]["stations"][st]["channels"],
                     "rho": mean_ci([r["stations"][st]["rho"] for r in res]),
                     "Lq": mean_ci([r["stations"][st]["Lq"] for r in res]),
                     "Lq_max": float(np.max([r["stations"][st]["Lq_max"] for r in res])),
                     "Wq": mean_ci([r["stations"][st]["Wq"] for r in res])})
    rows.append({"name": "Лінії комплектування (середнє)", "channels": 4,
                 "rho": mean_ci([r["line_rho"] for r in res]),
                 "Lq": mean_ci([r["line_Lq"] for r in res]),
                 "Lq_max": float(np.max([r["line_Lq_max"] for r in res])),
                 "Wq": mean_ci([np.mean([l["Wq"] for l in r["lines"]]) for r in res])})
    times = np.concatenate([r["times"] for r in res])
    summary = {k: mean_ci([r[k] for r in res]) for k in
               ("W", "W_p95", "W_normal", "throughput", "Q_auto", "p_recirc", "p_manual", "L_sys",
                "recirculating")}
    return {"rows": rows, "summary": summary, "times": times.tolist()}


def timelines():
    out = {}
    for lam, n in [(600, 4), (700, 3)]:
        r = simulate(Params(lam=lam, n_lines=n, warmup=0), 5, timeline_step=60)
        out[f"{lam}_{n}"] = r["timeline"]
    return out


# ------------------------------------------------------------------------- рисунки
def plot_all(res):
    apply_style()
    grid = res["grid"]
    # W, Q, ρ ліній від λ для різних N
    for resp, ylabel, fname in [("W", "Середній час обробки W, хв", "fig_W"),
                                ("Q_auto", "Автоматична пропускна здатність Qа, місць/год", "fig_Q"),
                                ("line_rho", "Завантаження ліній комплектування ρл", "fig_rho"),
                                ("p_manual", "Частка багажу на ручній обробці", "fig_pman"),
                                ("line_Lq", "Середня черга в жолобі, місць", "fig_Lq")]:
        fig, ax = plt.subplots(figsize=(6.4, 4.0))
        for i, n in enumerate(LINES):
            m = [mean_ci([g[resp] for g in grid[f"{l}_{n}"]]) for l in LAMBDAS]
            ax.errorbar(LAMBDAS, [x[0] for x in m], yerr=[x[2] for x in m], marker="o", ms=4, capsize=3,
                        color=COLORS[i], label=f"N = {n}")
        if resp == "Q_auto":
            ax.plot(LAMBDAS, LAMBDAS, ls="--", color="#888", lw=1, label="Qа = λ")
        ax.set_xlabel("Інтенсивність надходження λ, місць/год")
        ax.set_ylabel(ylabel)
        ax.set_xticks(LAMBDAS)
        ax.legend(frameon=False)
        fig.tight_layout()
        fig.savefig(FIG / f"{fname}.png", dpi=200)
        plt.close(fig)

    # зведена панель 2×2 для тексту записки
    fig, axes = plt.subplots(2, 2, figsize=(7.2, 6.0))
    panels = [("W", "а) середній час обробки W, хв"), ("Q_auto", "б) автоматична пропускна здатність Qа, місць/год"),
              ("line_rho", "в) завантаження ліній ρл"), ("p_manual", "г) частка багажу на ручній обробці, %")]
    for ax, (resp, title) in zip(axes.flat, panels):
        scale = 100 if resp == "p_manual" else 1
        for i, n in enumerate(LINES):
            m = [mean_ci([g[resp] * scale for g in grid[f"{l}_{n}"]]) for l in LAMBDAS]
            ax.errorbar(LAMBDAS, [x[0] for x in m], yerr=[x[2] for x in m], marker="o", ms=3.5, capsize=2,
                        color=COLORS[i], lw=1.6, label=f"N = {n}")
        if resp == "Q_auto":
            ax.plot(LAMBDAS, LAMBDAS, ls="--", color="#888", lw=1)
        ax.set_title(title, fontsize=10)
        ax.set_xticks(LAMBDAS)
        ax.tick_params(labelsize=9)
    for ax in axes[1]:
        ax.set_xlabel("λ, місць/год", fontsize=10)
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=4, frameon=False, fontsize=10)
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    fig.savefig(FIG / "fig_factors.png", dpi=200)
    plt.close(fig)

    # розгін
    fig, ax = plt.subplots(figsize=(6.4, 3.8))
    for i, (k, lab) in enumerate([("600_4", "λ = 600, N = 4"), ("700_4", "λ = 700, N = 4")]):
        d = res["warmup"][k]
        ax.plot(d["t"], d["mean"], color=COLORS[i], alpha=0.35, lw=0.8)
        ax.plot(d["t"], d["ma"], color=COLORS[i], lw=1.8, label=lab)
    ax.axvline(60, color="#444", ls="--", lw=1)
    ax.text(62, ax.get_ylim()[1] * 0.92, "кінець розгону, 60 хв", fontsize=9)
    ax.set_xlabel("Модельний час, хв")
    ax.set_ylabel("Багаж у системі, місць")
    ax.legend(frameon=False, loc="lower right")
    fig.tight_layout()
    fig.savefig(FIG / "fig_warmup.png", dpi=200)
    plt.close(fig)

    # гістограма часу обробки
    times = np.array(res["base"]["times"])
    fig, ax = plt.subplots(figsize=(6.4, 3.8))
    ax.hist(times, bins=60, range=(2.5, 14), color=COLORS[0], edgecolor="white", lw=0.3)
    ax.axvline(times.mean(), color=COLORS[3], lw=1.5, label=f"середнє {times.mean():.2f} хв".replace(".", ","))
    ax.axvline(np.percentile(times, 95), color=COLORS[1], lw=1.5, ls="--",
               label=f"95-й процентиль {np.percentile(times, 95):.2f} хв".replace(".", ","))
    ax.set_xlabel("Час обробки одиниці багажу, хв")
    ax.set_ylabel("Кількість одиниць багажу")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(FIG / "fig_hist.png", dpi=200)
    plt.close(fig)

    # динаміка черг
    fig, axes = plt.subplots(2, 1, figsize=(6.4, 5.6), sharex=True)
    for ax, (k, title) in zip(axes, [("600_4", "λ = 600 місць/год, N = 4"), ("700_3", "λ = 700 місць/год, N = 3")]):
        tl = np.array(res["timelines"][k])
        t = tl[:, 0] / 60
        ax.plot(t, tl[:, 2], color=COLORS[0], lw=1, label="черга EDS")
        ax.plot(t, tl[:, 4], color=COLORS[1], lw=1, label="черга ручного огляду")
        ax.plot(t, tl[:, 6], color=COLORS[2], lw=1, label="черги в жолобах (сума)")
        ax.plot(t, tl[:, 7], color=COLORS[3], lw=1, label="рециркуляція")
        ax.set_title(title, fontsize=10)
        ax.set_ylabel("Місць")
    axes[1].set_xlabel("Модельний час, год")
    axes[1].set_xticks(np.arange(0, 481, 60))
    axes[1].set_xticklabels([str(i) for i in range(9)])
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=4, frameon=False, fontsize=9)
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    fig.savefig(FIG / "fig_timeline.png", dpi=200)
    plt.close(fig)

    # завантаження обладнання в базовій точці
    rows = res["base"]["rows"]
    names = ["EDS", "Оператори\nрівня 2", "Ручний\nогляд", "Завантаження\nна сортер", "MES", "Лінії\nкомплект."]
    vals = [r["rho"][0] for r in rows]
    errs = [r["rho"][2] for r in rows]
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    ax.bar(names, vals, yerr=errs, color=COLORS[0], capsize=3, width=0.6)
    for i, v in enumerate(vals):
        ax.text(i, v + 0.03, f"{v:.2f}".replace(".", ","), ha="center", fontsize=9)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("Коефіцієнт завантаження ρ")
    fig.tight_layout()
    fig.savefig(FIG / "fig_util.png", dpi=200)
    plt.close(fig)

    # поверхня відгуку (теплова карта W)
    for resp, label, fname, fmt in [("W", "W, хв", "fig_heat_W", "{:.1f}"),
                                    ("p_manual", "Pруч, %", "fig_heat_pman", "{:.1f}")]:
        z = np.array([[np.mean([g[resp] for g in grid[f"{l}_{n}"]]) for l in LAMBDAS] for n in LINES])
        if resp == "p_manual":
            z = z * 100
        fig, ax = plt.subplots(figsize=(5.2, 3.8))
        im = ax.imshow(z, origin="lower", cmap="Blues", aspect="auto")
        for i in range(len(LINES)):
            for j in range(len(LAMBDAS)):
                ax.text(j, i, fmt.format(z[i, j]).replace(".", ","), ha="center", va="center",
                        color="white" if z[i, j] > z.max() * 0.55 else "#1a1a1a", fontsize=10)
        ax.set_xticks(range(len(LAMBDAS)), LAMBDAS)
        ax.set_yticks(range(len(LINES)), LINES)
        ax.set_xlabel("λ, місць/год")
        ax.set_ylabel("Кількість ліній N")
        ax.grid(False)
        fig.colorbar(im, ax=ax, label=label)
        fig.tight_layout()
        fig.savefig(FIG / f"{fname}.png", dpi=200)
        plt.close(fig)


def main():
    res = {}
    print("розгін…")
    res["warmup"] = warmup_study()
    print("кількість прогонів…")
    res["replications"] = replications_study()
    print("повний факторний план 4×4…")
    res["grid"] = full_factorial()
    res["anova"] = {r: anova2(res["grid"], r) for r in ("W", "Q_auto", "line_rho", "p_manual", "throughput")}
    print("ПФЕ 2^2…")
    res["ffe"] = ffe_2x2()
    res["quad"] = {r: quad_regression(res["grid"], r, n_min=4) for r in ("W", "Q_auto", "line_rho")}
    res["quad_all"] = {r: quad_regression(res["grid"], r, n_min=3) for r in ("W", "Q_auto")}
    res["qmo"] = qmo_regression(res["grid"])
    print("додаткові сценарії…")
    res["required"] = required_lines(res["grid"])
    res["chute"] = chute_capacity_study()
    res["imbalance"] = imbalance_study()
    res["base"] = base_point_detail()
    res["timelines"] = timelines()
    plot_all(res)
    (OUT / "experiments.json").write_text(json.dumps(res, ensure_ascii=False, default=float))
    print("готово")


if __name__ == "__main__":
    main()
