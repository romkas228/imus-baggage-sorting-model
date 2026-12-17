"""Спільне для вікон візуалізації: збирання Params зі змін, заданих у вікні налаштувань."""
from __future__ import annotations

import json
import sys
from dataclasses import asdict, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # папка model
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import demo                                            # noqa: E402
from bhs.model import Params                           # noqa: E402

# поля Params, які задають розподіл: ("uni", 5.0, 9.0) тощо
DIST_FIELDS = {f.name for f in fields(Params)
               if isinstance(f.default, tuple) and f.default and isinstance(f.default[0], str)}


def base_values() -> dict:
    """Базовий варіант: Params із bhs/model.py плюс зміни зі словника MODEL у demo.py."""
    return asdict(Params(lam=demo.LAM, n_lines=demo.N_LINES, **demo.MODEL))


def parse_overrides(text: str | None) -> dict:
    """JSON зі змінами (з командного рядка) -> словник для Params; списки стають кортежами."""
    if not text:
        return {}
    d = json.loads(text)
    return {k: tuple(v) if isinstance(v, list) else v for k, v in d.items()}


def line_weights(n: int, big_share: float | None) -> tuple | None:
    """Лінія 1 отримує частку big_share, решта ліній ділять залишок порівну."""
    if not big_share or n < 2:
        return None
    rest = (1 - big_share) / (n - 1)
    return (big_share,) + (rest,) * (n - 1)


def make_params(lam: float, n_lines: int, overrides: dict | None = None,
                big_share: float | None = None) -> Params:
    kw = {**demo.MODEL, **(overrides or {})}
    if big_share:
        kw["line_weights"] = line_weights(n_lines, big_share)
    return Params(lam=lam, n_lines=n_lines, **kw)


def describe(overrides: dict | None, big_share: float | None) -> str:
    """Короткий рядок про зміни для заголовка вікна."""
    parts = [f"{k}={v}" for k, v in (overrides or {}).items()]
    if big_share:
        parts.append(f"великий рейс на лінії 1: {big_share:.0%}")
    return "Зміни: " + ", ".join(parts) if parts else "Базові параметри"
