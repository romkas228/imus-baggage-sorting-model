"""Імітаційна модель системи сортування багажу аеропорту (BHS).

Маршрут одиниці багажу:
  стійка реєстрації --(конвеєр)--> інтроскопи EDS (рівень 1)
     -> [тривога, p_alarm] оператор рівня 2 -> [не знято, p_l3] ручний огляд рівня 3
  --> станція завантаження на сортер (induction)
  --> зчитування бірки: [не зчитано, p_noread] -> станція ручного кодування (MES)
      -> повторне завантаження на сортер
  --> транспортування до жолоба лінії комплектування свого рейсу
      жолоб заповнений -> рециркуляція по контуру сортера (до max_recirc разів)
      -> після вичерпання спроб -> зона проблемного багажу (ручна доставка)
  --> вантажник формує візок (заміна візка кожні cart_size місць) --> вихід.

Одиниця часу — секунда; інтенсивність задається в місцях багажу за годину.
"""
from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass, field

from .core import MakeupLine, Simulator, Station, TimeStat, make_sampler


@dataclass
class Params:  # усі вхідні параметри моделі з базовими значеннями (табл. 1.1 записки)
    # --- фактори експерименту ---
    lam: float = 500.0            # інтенсивність надходження багажу, місць/год (у demo.py — 600)
    n_lines: int = 4              # кількість ліній комплектування (жолобів), кожна обслуговує свої рейси
    # --- вхідний потік ---
    arrival: str = "exp"          # "exp" — пуассонівський потік, "const" — детермінований
    # --- контроль безпеки ---
    n_eds: int = 2                              # кількість інтроскопів EDS (рівень 1)
    eds_time: tuple = ("uni", 5.0, 9.0)         # час сканування на EDS, рівномірний 5–9 с
    p_alarm: float = 0.20                       # частка багажу з тривогою EDS → оператор рівня 2
    n_l2: int = 2                               # кількість операторів рівня 2 (аналіз знімка)
    l2_time: tuple = ("exp", 30.0)              # час перевірки оператором, експоненційний, середнє 30 с
    p_l3: float = 0.15                          # частка тривог, не знятих оператором → ручний огляд
    n_l3: int = 2                               # кількість постів ручного огляду (рівень 3)
    l3_time: tuple = ("exp", 180.0)             # час ручного огляду, експоненційний, середнє 180 с
    # --- сортер ---
    induct_time: tuple = ("const", 3.0)         # час завантаження валізи на сортер, сталий 3 с
    p_noread: float = 0.04                      # частка бирок, не зчитаних сканером → ручне кодування
    n_mes: int = 1                              # кількість станцій ручного кодування (MES)
    mes_time: tuple = ("uni", 10.0, 20.0)       # час ручного кодування, рівномірний 10–20 с
    max_recirc: int = 3                         # макс. кругів рециркуляції, далі — зона проблемного багажу
    # --- лінії комплектування ---
    line_capacity: int | None = 15              # місткість жолоба разом із валізою у вантажника (None — без обмеження)
    handler_time: tuple = ("tri", 10.0, 15.0, 25.0)  # час завантаження у візок, трикутний: мін 10, мода 15, макс 25 с
    cart_size: int = 40                         # місткість візка; після 40 валіз візок замінюють
    cart_change: tuple = ("uni", 90.0, 150.0)   # час заміни візка, рівномірний 90–150 с
    line_weights: tuple | None = None   # частки багажу за лініями, по одній на лінію: (0.4, 0.2, 0.2, 0.2) при n_lines=4 — на лінію 1 іде 40 %; None — рівномірно
    # --- транспортні затримки, с ---
    t_to_eds: float = 60.0                      # конвеєр від стійки реєстрації до EDS
    t_to_induct: float = 30.0                   # від контролю безпеки до завантаження на сортер
    t_to_mes: float = 45.0                      # від сортера до станції ручного кодування
    t_to_chute: float = 90.0                    # рух сортером від завантаження до жолоба лінії
    t_loop: float = 120.0                       # один круг рециркуляції по контуру сортера
    t_manual: float = 900.0                     # ручна доставка із зони проблемного багажу (15 хв)
    # --- керування прогоном ---
    sim_time: float = 8 * 3600.0                # тривалість надходження багажу, 8 год
    warmup: float = 3600.0                      # період розгону (метод Велча), 1 год не входить у статистику
    drain: bool = True            # після зупинки надходжень дообслуговувати багаж

    def to_dict(self) -> dict:  # параметри як словник, щоб зберегти їх у JSON разом із результатами
        return asdict(self)


@dataclass
class Bag:  # одна валіза (заявка): лінія рейсу, через що пройшла, скільки кругів зробила
    id: int
    t_arrival: float
    line: int
    alarm: bool = False
    l3: bool = False
    noread: bool = False
    encoded: bool = False
    recirc: int = 0
    manual: bool = False
    t_station: float = 0.0


class BaggageSortingModel:  # модель BHS: пристрої, маршрут валізи (обробники подій) і збирання статистики
    def __init__(self, p: Params, seed: int = 1, trace: bool = False) -> None:  # створює генератор випадкових чисел, усі пристрої й лінії та лічильники статистики
        self.p = p
        self.rng = random.Random(seed)
        self.sim = Simulator()
        if trace:
            self.sim.trace = []
        r = self.rng
        self.eds = Station(self.sim, "EDS (рівень 1)", p.n_eds, make_sampler(p.eds_time, r), self._after_eds)
        self.l2 = Station(self.sim, "Оператор рівня 2", p.n_l2, make_sampler(p.l2_time, r), self._after_l2)
        self.l3 = Station(self.sim, "Ручний огляд рівня 3", p.n_l3, make_sampler(p.l3_time, r), self._after_l3)
        self.induct = Station(self.sim, "Завантаження на сортер", 1, make_sampler(p.induct_time, r), self._after_induct)
        self.mes = Station(self.sim, "Ручне кодування (MES)", p.n_mes, make_sampler(p.mes_time, r), self._after_mes)
        handler = make_sampler(p.handler_time, r)
        cart = make_sampler(p.cart_change, r)
        self.lines = [MakeupLine(self.sim, f"Лінія {i + 1}", handler, self._delivered, p.line_capacity,
                                 p.cart_size, cart) for i in range(p.n_lines)]
        self.stations = [self.eds, self.l2, self.l3, self.induct, self.mes]
        if p.line_weights:
            w = list(p.line_weights)
            s = sum(w)
            self._cum = []
            acc = 0.0
            for x in w:
                acc += x / s
                self._cum.append(acc)
        else:
            self._cum = None
        self._arrival_gap = (lambda: r.expovariate(p.lam / 3600.0)) if p.arrival == "exp" \
            else (lambda: 3600.0 / p.lam)
        self.wip = TimeStat(self.sim)          # багаж у системі
        self.recirc_stat = TimeStat(self.sim)  # багаж, що рециркулює на сортері
        self.arrivals_open = True
        self.next_id = 0
        self.measuring = False
        # статистика по багажу
        self.records: list[tuple] = []   # (t_arrival, t_exit, recirc, manual, alarm, l3, noread)
        self.delivered_in_window = 0
        self.manual_in_window = 0
        self.total_arrived = 0
        self.total_delivered = 0
        self.timeline: list[tuple] | None = None

    # ------------------------------------------------------------------ потік
    def _choose_line(self) -> int:  # вибирає лінію (рейс) для нової валізи: рівномірно або за line_weights
        if self._cum is None:
            return self.rng.randrange(self.p.n_lines)
        u = self.rng.random()
        for i, c in enumerate(self._cum):
            if u <= c:
                return i
        return len(self._cum) - 1

    def _arrival(self) -> None:  # подія «валіза надійшла зі стійки»: веде на конвеєр до EDS і планує наступне надходження
        if not self.arrivals_open:
            return
        bag = Bag(self.next_id, self.sim.t, self._choose_line())
        self.next_id += 1
        self.total_arrived += 1
        self.wip.add(1)
        self.sim.log(f"Багаж #{bag.id} надійшов зі стійки реєстрації (рейс → лінія {bag.line + 1})")
        self.sim.schedule(self.p.t_to_eds, self.eds.arrive, bag)
        self.sim.schedule(self._arrival_gap(), self._arrival)

    def _after_eds(self, bag: Bag) -> None:  # після сканування EDS: з імовірністю p_alarm до оператора рівня 2, інакше на сортер
        if self.rng.random() < self.p.p_alarm:
            bag.alarm = True
            self.sim.log(f"Багаж #{bag.id}: тривога EDS → оператор рівня 2")
            self.l2.arrive(bag)
        else:
            self.sim.log(f"Багаж #{bag.id}: EDS пройдено")
            self._to_induct(bag)

    def _after_l2(self, bag: Bag) -> None:  # після оператора: з імовірністю p_l3 на ручний огляд, інакше тривогу знято і на сортер
        if self.rng.random() < self.p.p_l3:
            bag.l3 = True
            self.sim.log(f"Багаж #{bag.id}: тривогу не знято → ручний огляд рівня 3")
            self.l3.arrive(bag)
        else:
            self.sim.log(f"Багаж #{bag.id}: тривогу знято оператором")
            self._to_induct(bag)

    def _after_l3(self, bag: Bag) -> None:  # після ручного огляду: валіза йде на сортер
        self.sim.log(f"Багаж #{bag.id}: ручний огляд завершено")
        self._to_induct(bag)

    def _to_induct(self, bag: Bag) -> None:  # планує прибуття валізи на станцію завантаження через t_to_induct
        self.sim.schedule(self.p.t_to_induct, self.induct.arrive, bag)

    def _after_induct(self, bag: Bag) -> None:  # після завантаження на сортер: перевірка бирки; не зчитано (p_noread) → MES, інакше рух до жолоба
        if not bag.encoded and self.rng.random() < self.p.p_noread:
            bag.noread = True
            self.sim.log(f"Багаж #{bag.id}: бірку не зчитано → MES")
            self.sim.schedule(self.p.t_to_mes, self.mes.arrive, bag)
        else:
            self.sim.log(f"Багаж #{bag.id}: на сортері, прямує до лінії {bag.line + 1}")
            self.sim.schedule(self.p.t_to_chute, self._try_line, bag)

    def _after_mes(self, bag: Bag) -> None:  # після ручного кодування: бирка відома, валіза повертається на завантаження
        bag.encoded = True
        self.sim.log(f"Багаж #{bag.id}: закодовано вручну, повторне завантаження")
        self._to_induct(bag)

    def _try_line(self, bag: Bag) -> None:  # спроба скинути валізу в жолоб: є місце → лінія; повний → рециркуляція; > max_recirc → ручна доставка
        if bag.recirc:
            self.recirc_stat.add(-1)
        if self.lines[bag.line].arrive(bag):
            self.sim.log(f"Багаж #{bag.id}: скинуто в жолоб лінії {bag.line + 1}")
            return
        bag.recirc += 1
        if bag.recirc > self.p.max_recirc:
            bag.manual = True
            self.sim.log(f"Багаж #{bag.id}: вичерпано рециркуляції → зона проблемного багажу")
            self.sim.schedule(self.p.t_manual, self._delivered, bag)
        else:
            self.recirc_stat.add(1)
            self.sim.log(f"Багаж #{bag.id}: жолоб лінії {bag.line + 1} заповнений → рециркуляція №{bag.recirc}")
            self.sim.schedule(self.p.t_loop, self._try_line, bag)

    def _delivered(self, bag: Bag) -> None:  # валізу завантажено у візок: вихід із системи, облік для W, W95 і ручної обробки
        t = self.sim.t
        self.wip.add(-1)
        self.total_delivered += 1
        self.sim.log(f"Багаж #{bag.id}: завантажено у візок рейсу" + (" (вручну)" if bag.manual else ""))
        if self.measuring:
            self.delivered_in_window += 1
            if bag.manual:
                self.manual_in_window += 1
        if self.p.warmup <= bag.t_arrival < self.p.sim_time:
            self.records.append((bag.t_arrival, t, bag.recirc, bag.manual, bag.alarm, bag.l3, bag.noread))

    # ------------------------------------------------------------ керування
    def _start_measuring(self) -> None:  # кінець розгону: обнуляє статистику всіх пристроїв, далі йде вимірювання
        self.measuring = True
        for s in self.stations + self.lines:
            s.reset_counters()
        self.wip.reset()
        self.recirc_stat.reset()

    def _sample_timeline(self, step: float) -> None:  # знімок кількості багажу й черг кожні step с (для графіка --plot)
        self.timeline.append((
            self.sim.t, self.wip.value, len(self.eds.queue), len(self.l2.queue), len(self.l3.queue),
            len(self.induct.queue), sum(len(l.queue) for l in self.lines), self.recirc_stat.value,
        ))
        if self.sim.t + step <= self.p.sim_time:
            self.sim.schedule(step, self._sample_timeline, step)

    def run(self, timeline_step: float | None = None) -> dict:  # прогін зміни: розгін → вимірювання → зупинка надходжень → дообслуговування → результати
        p = self.p
        self.sim.schedule(0.0, self._arrival)
        if timeline_step:
            self.timeline = []
            self.sim.schedule(0.0, self._sample_timeline, timeline_step)
        if p.warmup > 0:
            self.sim.run(until=p.warmup)
        self._start_measuring()
        self.sim.run(until=p.sim_time)
        # знімок показників за інтервал вимірювання [warmup, sim_time]
        snapshot = self._snapshot()
        self.measuring = False
        self.arrivals_open = False
        if p.drain:
            self.sim.run()   # дообслуговування багажу, що залишився в системі
        snapshot.update(self._bag_stats())
        snapshot["in_system_end"] = self.wip.value
        snapshot["conservation_ok"] = self.total_arrived == self.total_delivered + self.wip.value
        snapshot["events"] = self.sim.events_processed
        return snapshot

    def _snapshot(self) -> dict:  # показники пристроїв за інтервал вимірювання: пропускна здатність, ρ, черги
        hours = (self.p.sim_time - self.p.warmup) / 3600.0
        lines = [l.summary() for l in self.lines]
        line_arr = sum(l["arrivals"] for l in lines)
        line_rej = sum(l["rejected"] for l in lines)
        return {
            "throughput": self.delivered_in_window / hours,
            "manual_per_h": self.manual_in_window / hours,
            "Q_auto": (self.delivered_in_window - self.manual_in_window) / hours,
            "L_sys": self.wip.mean(),
            "L_sys_max": self.wip.max,
            "recirculating": self.recirc_stat.mean(),
            "stations": {s.name: s.summary() for s in self.stations},
            "lines": lines,
            "line_rho": sum(l["rho"] for l in lines) / len(lines),
            "line_rho_max": max(l["rho"] for l in lines),
            "line_Lq": sum(l["Lq"] for l in lines) / len(lines),
            "line_Lq_max": max(l["Lq_max"] for l in lines),
            "line_block": line_rej / line_arr if line_arr else 0.0,
            "cart_changes": sum(l.cart_changes for l in self.lines),
        }

    def _bag_stats(self) -> dict:  # показники за часом обробки валіз: W, W95, частки тривог, рециркуляції, ручної обробки
        rec = self.records
        n = len(rec)
        if n == 0:
            return {"n_bags": 0}
        times = sorted((r[1] - r[0]) / 60.0 for r in rec)   # хвилини
        mean = sum(times) / n
        var = sum((x - mean) ** 2 for x in times) / (n - 1) if n > 1 else 0.0
        normal = [(r[1] - r[0]) / 60.0 for r in rec if not r[3]]
        return {
            "n_bags": n,
            "W": mean,
            "W_sd": math.sqrt(var),
            "W_p95": times[min(n - 1, int(0.95 * n))],
            "W_max": times[-1],
            "W_normal": sum(normal) / len(normal) if normal else float("nan"),
            "p_alarm": sum(r[4] for r in rec) / n,
            "p_l3": sum(r[5] for r in rec) / n,
            "p_noread": sum(r[6] for r in rec) / n,
            "p_recirc": sum(1 for r in rec if r[2] > 0) / n,
            "mean_recirc": sum(r[2] for r in rec) / n,
            "p_manual": sum(r[3] for r in rec) / n,
            "times": times,
        }


def simulate(params: Params, seed: int = 1, keep_times: bool = False, timeline_step: float | None = None) -> dict:  # головна функція: створює модель, проганяє одну зміну і повертає словник результатів
    m = BaggageSortingModel(params, seed)
    res = m.run(timeline_step=timeline_step)
    if not keep_times:
        res.pop("times", None)
    if timeline_step:
        res["timeline"] = m.timeline
    return res
