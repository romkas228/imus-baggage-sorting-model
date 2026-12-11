"""Верифікація імітаційної моделі.

Результати зберігаються у results/verification.json.
"""
from __future__ import annotations

import json
import math
from dataclasses import replace
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from scipy import stats

from bhs.core import dist_mean, dist_var
from bhs.model import BaggageSortingModel, Params, simulate

OUT = Path(__file__).parent / "results"
OUT.mkdir(exist_ok=True)

# Спрощена конфігурація: усі етапи, крім досліджуваного, «прозорі».
TRANSPARENT = dict(p_alarm=0.0, p_noread=0.0, eds_time=("const", 0.0), induct_time=("const", 0.0),
                   t_to_eds=0.0, t_to_induct=0.0, t_to_chute=0.0, cart_size=0, line_capacity=None,
                   n_eds=1000)


def erlang_c(lam: float, mu: float, c: int) -> dict:
    a = lam / mu
    rho = a / c
    s = sum(a ** k / math.factorial(k) for k in range(c))
    last = a ** c / math.factorial(c) / (1 - rho)
    p0 = 1 / (s + last)
    pw = last * p0
    lq = pw * rho / (1 - rho)
    wq = lq / lam
    return {"rho": rho, "P_wait": pw, "Lq": lq, "Wq": wq, "W": wq + 1 / mu, "L": lq + a}


def mm1k_block(rho: float, k: int) -> float:
    if abs(rho - 1) < 1e-12:
        return 1 / (k + 1)
    return (1 - rho) * rho ** k / (1 - rho ** (k + 1))


def ci(values, conf=0.95):
    v = np.asarray(values, dtype=float)
    m = v.mean()
    s = v.std(ddof=1)
    h = stats.t.ppf((1 + conf) / 2, len(v) - 1) * s / math.sqrt(len(v))
    return m, s, h


def _run(args):
    p, seed = args
    return simulate(p, seed)


def replicate(p: Params, n: int, base_seed: int = 1000) -> list[dict]:
    with Pool() as pool:
        return pool.map(_run, [(p, base_seed + i) for i in range(n)])


def test_deterministic() -> dict:
    p = Params(lam=360, arrival="const", p_alarm=0.0, p_noread=0.0, eds_time=("const", 7.0),
               induct_time=("const", 3.0), handler_time=("const", 8.0), cart_size=0, n_lines=1,
               sim_time=3600, warmup=600)
    r = simulate(p, 1, keep_times=True)
    expected = (p.t_to_eds + 7 + p.t_to_induct + 3 + p.t_to_chute + 8) / 60
    return {"expected_W": expected, "W_mean": r["W"], "W_min": min(r["times"]), "W_max": r["W_max"],
            "throughput": r["throughput"], "expected_throughput": 360.0,
            "line_rho": r["line_rho"], "expected_line_rho": 8 / 10}


def test_mm1(n_rep=10) -> dict:
    lam, s = 150.0, 20.0
    p = Params(lam=lam, n_lines=1, handler_time=("exp", s), sim_time=100 * 3600, warmup=3600, **TRANSPARENT)
    res = replicate(p, n_rep)
    mu = 3600 / s
    th = erlang_c(lam, mu, 1)
    line = [r["lines"][0] for r in res]
    out = {"lam": lam, "mean_service_s": s, "n_rep": n_rep, "rows": []}
    for key, name, theory, scale in [("rho", "Коефіцієнт завантаження ρ", th["rho"], 1),
                                     ("Lq", "Середня довжина черги Lq", th["Lq"], 1),
                                     ("L", "Середня кількість у пристрої L", th["L"], 1),
                                     ("Wq", "Середній час очікування Wq, с", th["Wq"] * 3600, 1),
                                     ("W", "Середній час перебування W, с", th["W"] * 3600, 1)]:
        m, sd, h = ci([l[key] * scale for l in line])
        out["rows"].append({"name": name, "theory": theory, "sim": m, "ci": h,
                            "rel_err": abs(m - theory) / theory * 100})
    return out


def test_mmc_eds(n_rep=10) -> dict:
    lam = 700.0
    rows = []
    for label, spec in [("M/M/2 (експоненційне обслуговування)", ("exp", 7.0)),
                        ("M/G/2 (рівномірне 5–9 с)", ("uni", 5.0, 9.0))]:
        p = Params(lam=lam, p_alarm=0.0, p_noread=0.0, eds_time=spec, n_eds=2, line_capacity=None,
                   n_lines=8, sim_time=50 * 3600, warmup=3600)
        res = replicate(p, n_rep)
        eds = [r["stations"]["EDS (рівень 1)"] for r in res]
        th = erlang_c(lam, 3600 / dist_mean(spec), 2)
        cs2 = dist_var(spec) / dist_mean(spec) ** 2
        wq_th = th["Wq"] * 3600 * (1 + cs2) / 2   # наближення Аллена–Каннена
        lq_th = wq_th * lam / 3600
        for key, name, theory in [("rho", "ρ", th["rho"]), ("Lq", "Lq", lq_th), ("Wq", "Wq, с", wq_th)]:
            m, sd, h = ci([e[key] for e in eds])
            rows.append({"model": label, "name": name, "theory": theory, "sim": m, "ci": h,
                         "rel_err": abs(m - theory) / theory * 100})
    return {"lam": lam, "n_rep": n_rep, "rows": rows}


def test_mm1k(n_rep=10) -> dict:
    lam, s = 150.0, 20.0
    rows = []
    for k in (3, 5, 10):
        p = Params(lam=lam, n_lines=1, handler_time=("exp", s), max_recirc=0, t_manual=0.0,
                   sim_time=100 * 3600, warmup=3600, **{**TRANSPARENT, "line_capacity": k})
        res = replicate(p, n_rep)
        th = mm1k_block(lam * s / 3600, k)
        m, sd, h = ci([r["line_block"] for r in res])
        rows.append({"K": k, "theory": th, "sim": m, "ci": h, "rel_err": abs(m - th) / th * 100})
    return {"lam": lam, "mean_service_s": s, "rows": rows}


def test_routing_little(n_rep=20) -> dict:
    p = Params()
    res = replicate(p, n_rep)
    routing = []
    for key, name, theory in [("p_alarm", "Частка багажу з тривогою EDS", p.p_alarm),
                              ("p_l3", "Частка багажу на ручному огляді", p.p_alarm * p.p_l3),
                              ("p_noread", "Частка незчитаних бірок", p.p_noread)]:
        m, sd, h = ci([r[key] for r in res])
        routing.append({"name": name, "theory": theory, "sim": m, "ci": h})
    lam_rate = [r["throughput"] for r in res]
    m_thr, _, h_thr = ci(lam_rate)
    little = []
    # закон Літтла для системи в цілому: L = λ·W
    L = np.mean([r["L_sys"] for r in res])
    W = np.mean([r["W"] for r in res]) / 60      # год
    little.append({"name": "Система в цілому", "L": L, "lamW": np.mean(lam_rate) * W})
    for st in ["EDS (рівень 1)", "Оператор рівня 2", "Ручний огляд рівня 3", "Завантаження на сортер"]:
        L = np.mean([r["stations"][st]["L"] for r in res])
        lw = np.mean([r["stations"][st]["completed"] / (p.sim_time - p.warmup) * r["stations"][st]["W"]
                      for r in res])
        little.append({"name": st, "L": L, "lamW": lw})
    for row in little:
        row["rel_err"] = abs(row["L"] - row["lamW"]) / row["L"] * 100
    cons = all(r["conservation_ok"] for r in res)
    det = simulate(p, 42)["W"] == simulate(p, 42)["W"]
    return {"routing": routing, "little": little, "throughput": (m_thr, h_thr), "lam": p.lam,
            "conservation": cons, "reproducible": det, "n_rep": n_rep}


def test_sensitivity(n_rep=20) -> dict:
    base = Params(lam=600, n_lines=4)
    cases = [
        ("Базовий варіант", {}),
        ("Ймовірність тривоги EDS 0,20 → 0,40", {"p_alarm": 0.40}),
        ("Кількість інтроскопів EDS 2 → 1", {"n_eds": 1}),
        ("Ймовірність незчитування бірки 0,04 → 0,15", {"p_noread": 0.15}),
        ("Місткість жолоба 15 → 5", {"line_capacity": 5}),
        ("Середній час завантаження 16,7 → 20 с", {"handler_time": ("tri", 12.0, 18.0, 30.0)}),
        ("Розмір візка 40 → 20 місць", {"cart_size": 20}),
        ("Без заміни візків", {"cart_size": 0}),
    ]
    rows = []
    for name, ch in cases:
        res = replicate(replace(base, **ch), n_rep)
        rows.append({
            "name": name,
            "W": float(np.mean([r["W"] for r in res])),
            "Q": float(np.mean([r["throughput"] for r in res])),
            "eds_rho": float(np.mean([r["stations"]["EDS (рівень 1)"]["rho"] for r in res])),
            "line_rho": float(np.mean([r["line_rho"] for r in res])),
            "p_recirc": float(np.mean([r["p_recirc"] for r in res])),
            "p_manual": float(np.mean([r["p_manual"] for r in res])),
        })
    return {"lam": base.lam, "n_lines": base.n_lines, "rows": rows}


def event_trace(n_bags=4, seed=3) -> list:
    """Трасування подій для перших n_bags одиниць багажу (підвищені ймовірності
    тривоги й незчитування, щоб у трасі були всі гілки маршруту)."""
    p = Params(lam=500, n_lines=4, p_alarm=0.5, p_l3=0.5, p_noread=0.3, warmup=0)
    m = BaggageSortingModel(p, seed=seed, trace=True)
    m.sim.schedule(0.0, m._arrival)
    m.sim.run(until=1800)
    tags = tuple(f"#{i}:" for i in range(n_bags)) + tuple(f"#{i} " for i in range(n_bags))
    return [(round(t, 2), s) for t, s in m.sim.trace if s.startswith(tuple("Багаж " + x for x in tags))]


def main():
    result = {
        "deterministic": test_deterministic(),
        "mm1": test_mm1(),
        "mmc": test_mmc_eds(),
        "mm1k": test_mm1k(),
        "routing_little": test_routing_little(),
        "sensitivity": test_sensitivity(),
        "trace": event_trace(),
    }
    (OUT / "verification.json").write_text(json.dumps(result, ensure_ascii=False, indent=1, default=float))
    d = result["deterministic"]
    print("Детермінований тест:", d)
    for k in ("mm1", "mmc", "mm1k"):
        print(k)
        for r in result[k]["rows"]:
            print("  ", r)
    rl = result["routing_little"]
    print("routing", rl["routing"])
    print("little", rl["little"])
    print("conservation", rl["conservation"], "repro", rl["reproducible"])
    for r in result["sensitivity"]["rows"]:
        print("  ", r)
    for t in result["trace"]:
        print("  ", t)


if __name__ == "__main__":
    main()
