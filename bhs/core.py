"""Ядро дискретно-подієвого симулятора (DES).

Модельний час просувається за принципом "до найближчої події" (next-event
time advance): календар подій зберігається у бінарній купі, на кожному кроці
вибирається подія з найменшим часом настання, модельний час стрибком
переводиться у цей момент і виконується обробник події.
"""
from __future__ import annotations

import heapq
import math
import random
from collections import deque
from typing import Any, Callable


class Simulator:  # «годинник» моделі: модельний час і календар майбутніх подій
    """Календар подій і модельний час."""

    def __init__(self) -> None:  # порожній календар, час 0, лічильник подій; trace вмикає журнал для трасування
        self.t: float = 0.0
        self._calendar: list = []
        self._seq = 0
        self.events_processed = 0
        self.trace: list | None = None  # список (час, опис) для верифікації

    def schedule(self, delay: float, handler: Callable, *args: Any) -> None:  # запланувати подію: через delay с викликати handler(*args); кладе запис у купу
        if delay < 0:
            raise ValueError("Подію не можна планувати в минуле")
        self._seq += 1  # порядковий номер розв'язує конфлікт одночасних подій (FIFO)
        heapq.heappush(self._calendar, (self.t + delay, self._seq, handler, args))

    def log(self, text: str) -> None:  # записати рядок у журнал подій (лише якщо трасування увімкнене)
        if self.trace is not None:
            self.trace.append((self.t, text))

    def run(self, until: float = math.inf) -> None:  # головний цикл: брати найближчу подію, переводити час до неї і виконувати обробник
        cal = self._calendar
        while cal and cal[0][0] <= until:
            t, _, handler, args = heapq.heappop(cal)
            self.t = t
            self.events_processed += 1
            handler(*args)
        if until != math.inf:
            self.t = until

    @property
    def pending(self) -> int:  # скільки подій ще чекає в календарі
        return len(self._calendar)


class TimeStat:  # середнє за часом (черга, зайняті канали): площа під графіком / тривалість
    """Середнє за часом значення кусково-сталої величини (довжина черги тощо)."""

    def __init__(self, sim: Simulator, value: float = 0.0) -> None:  # запам'ятовує модель і початкове значення величини
        self.sim = sim
        self.value = value
        self.reset()

    def reset(self) -> None:  # починає накопичення заново (кінець розгону): площа 0, відлік від поточного часу
        self.area = 0.0
        self.start = self.last = self.sim.t
        self.max = self.value

    def set(self, value: float) -> None:  # нове значення: додає площу «старе значення × скільки воно трималось»
        t = self.sim.t
        self.area += self.value * (t - self.last)
        self.last = t
        self.value = value
        if value > self.max:
            self.max = value

    def add(self, delta: float) -> None:  # змінити значення на delta (+1 надійшла заявка, −1 пішла)
        self.set(self.value + delta)

    def mean(self) -> float:  # середнє за часом від reset до поточного моменту
        t = self.sim.t
        span = t - self.start
        if span <= 0:
            return 0.0
        return (self.area + self.value * (t - self.last)) / span


def make_sampler(spec: tuple, rng: random.Random) -> Callable[[], float]:  # з опису розподілу ("uni", 5, 9) робить функцію, яка щоразу повертає випадковий час
    """Повертає генератор випадкових величин за описом розподілу.

    ("const", v) | ("exp", mean) | ("uni", a, b) | ("tri", a, mode, b)
    | ("norm", mean, sd)  — нормальний, усічений знизу нулем.
    """
    kind = spec[0]
    if kind == "const":
        v = float(spec[1])
        return lambda: v
    if kind == "exp":
        rate = 1.0 / spec[1]
        return lambda: rng.expovariate(rate)
    if kind == "uni":
        a, b = spec[1], spec[2]
        return lambda: rng.uniform(a, b)
    if kind == "tri":
        a, m, b = spec[1], spec[2], spec[3]
        return lambda: rng.triangular(a, b, m)
    if kind == "norm":
        mu, sd = spec[1], spec[2]
        return lambda: max(0.0, rng.gauss(mu, sd))
    raise ValueError(f"Невідомий розподіл: {spec}")


def dist_mean(spec: tuple) -> float:  # теоретичне середнє розподілу (для верифікації і вікна параметрів)
    kind = spec[0]
    if kind in ("const", "exp"):
        return float(spec[1])
    if kind == "uni":
        return (spec[1] + spec[2]) / 2
    if kind == "tri":
        return (spec[1] + spec[2] + spec[3]) / 3
    if kind == "norm":
        return float(spec[1])
    raise ValueError(spec)


def dist_var(spec: tuple) -> float:  # теоретична дисперсія розподілу (для формул ТМО у верифікації)
    kind = spec[0]
    if kind == "const":
        return 0.0
    if kind == "exp":
        return float(spec[1]) ** 2
    if kind == "uni":
        return (spec[2] - spec[1]) ** 2 / 12
    if kind == "tri":
        a, m, b = spec[1], spec[2], spec[3]
        return (a * a + m * m + b * b - a * m - a * b - m * b) / 18
    if kind == "norm":
        return float(spec[2]) ** 2
    raise ValueError(spec)


class Station:  # пристрій обслуговування: кілька однакових каналів і спільна черга FIFO
    """Багатоканальний пристрій обслуговування з чергою FIFO.

    capacity — максимальна кількість заявок у пристрої (черга + обслуговування),
    None означає необмежений накопичувач.
    """

    def __init__(self, sim: Simulator, name: str, channels: int, service: Callable[[], float],  # канали, генератор часу обслуговування, обробник «що далі», місткість
                 on_done: Callable | None = None, capacity: int | None = None) -> None:
        self.sim = sim
        self.name = name
        self.channels = channels
        self.service = service
        self.on_done = on_done
        self.capacity = capacity
        self.queue: deque = deque()
        self.busy = 0          # зайняті канали (у т.ч. технологічні простої)
        self.in_service = 0    # заявки, що саме обслуговуються
        self.q_stat = TimeStat(sim)
        self.busy_stat = TimeStat(sim)
        self.n_stat = TimeStat(sim)  # кількість заявок у пристрої
        self.reset_counters()

    def reset_counters(self) -> None:  # обнуляє лічильники і статистику (викликається в кінці розгону)
        self.arrivals = 0
        self.rejected = 0
        self.started = 0
        self.completed = 0
        self.wait_sum = 0.0
        self.sojourn_sum = 0.0
        self.q_stat.reset()
        self.busy_stat.reset()
        self.n_stat.reset()

    def occupancy(self) -> int:  # скільки заявок у пристрої: у черзі + на обслуговуванні
        return len(self.queue) + self.in_service

    def arrive(self, bag) -> bool:  # прихід заявки: відмова, якщо повно; вільний канал → обслуговування; інакше в чергу
        self.arrivals += 1
        if self.capacity is not None and self.occupancy() >= self.capacity:
            self.rejected += 1
            return False
        bag.t_station = self.sim.t
        self.n_stat.add(1)
        if self.busy < self.channels:
            self._start(bag)
        else:
            self.queue.append(bag)
            self.q_stat.set(len(self.queue))
        return True

    def _start(self, bag) -> None:  # зайняти канал і запланувати кінець обслуговування через випадковий час
        self.busy += 1
        self.in_service += 1
        self.busy_stat.set(self.busy)
        self.started += 1
        self.wait_sum += self.sim.t - bag.t_station
        self.sim.schedule(self.service(), self._finish, bag)

    def _finish(self, bag) -> None:  # кінець обслуговування: облік часу, звільнення каналу, передача заявки далі (on_done)
        self.in_service -= 1
        self.completed += 1
        self.n_stat.add(-1)
        self.sojourn_sum += self.sim.t - bag.t_station
        self._after_service()
        if self.on_done is not None:
            self.on_done(bag)

    def _after_service(self) -> None:  # що робити з каналом після обслуговування; у звичайному пристрої — одразу звільнити
        self._release()

    def _release(self) -> None:  # звільнити канал і, якщо є черга, почати обслуговувати наступну заявку
        self.busy -= 1
        self.busy_stat.set(self.busy)
        if self.queue and self.busy < self.channels:
            nxt = self.queue.popleft()
            self.q_stat.set(len(self.queue))
            self._start(nxt)

    # --- результати -------------------------------------------------------
    def utilization(self) -> float:  # коефіцієнт завантаження ρ: середня кількість зайнятих каналів / кількість каналів
        return self.busy_stat.mean() / self.channels

    def summary(self) -> dict:  # підсумкові показники пристрою: ρ, черга Lq, очікування Wq, відмови
        return {
            "name": self.name,
            "channels": self.channels,
            "arrivals": self.arrivals,
            "rejected": self.rejected,
            "completed": self.completed,
            "rho": self.utilization(),
            "Lq": self.q_stat.mean(),
            "Lq_max": self.q_stat.max,
            "L": self.n_stat.mean(),
            "Wq": self.wait_sum / self.started if self.started else 0.0,
            "W": self.sojourn_sum / self.completed if self.completed else 0.0,
        }


class MakeupLine(Station):  # лінія комплектування: жолоб (обмежена черга) + вантажник (1 канал) + заміна візка
    """Лінія комплектування рейсу: жолоб обмеженої місткості + вантажник.

    Після завантаження кожних cart_size місць вантажник замінює візок
    (канал зайнятий протягом cart_change, але багаж не обслуговується).
    """

    def __init__(self, sim, name, service, on_done, capacity, cart_size: int,  # як Station з 1 каналом, плюс місткість візка і час його заміни
                 cart_change: Callable[[], float]) -> None:
        super().__init__(sim, name, 1, service, on_done, capacity)
        self.cart_size = cart_size
        self.cart_change = cart_change
        self.in_cart = 0
        self.cart_changes = 0

    def _after_service(self) -> None:  # після валізи: якщо візок повний, канал зайнятий ще на час заміни візка, інакше звільняється
        self.in_cart += 1
        if self.cart_size and self.in_cart >= self.cart_size:
            self.in_cart = 0
            self.cart_changes += 1
            self.sim.log(f"{self.name}: заміна візка")
            self.sim.schedule(self.cart_change(), self._release)
        else:
            self._release()
