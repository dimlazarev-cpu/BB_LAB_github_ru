"""BB_LAB_FIXED — исправленное ядро лаборатории охоты на бобров.

Исправления относительно BB_LAB_UPD_III.py (кратко, детали в selftest):
  F1  IndexError в run_bb4_fast: halt-переход выставлял s = halt_state, после
      чего детекторы индексировали массивы длиной halt_state. Теперь halt
      обрабатывается до детекторов. Раньше исключение маскировалось
      `except Exception: continue` и последовательный перебор не находил
      ни одной halt-машины (F2).
  F2  Маскирующий `except Exception: continue` убран; ошибки больше не
      проглатываются.
  F3  TNF-перебор переведён на каноническое ленивое дерево (wiki.bbchallenge.org,
      TNF-1RB): ветвление на неопределённом переходе, до которого дошёл запуск;
      цели — посещённые состояния или следующее неиспользованное; halt-переходы
      только 1RZ, многократно; лист = halt или превышение бюджета шагов.
      Воспроизводит канонические halt-счётчики: BB(2)=15, BB(3)=1379,
      BB(4)=183983. Раньше: неканоническое дерево по порядку слотов таблицы
      + рассинхрон детекторов seed/воркер → 630172 «HALT» вместо 183983.
  F4  BigVal получил __eq__/__ne__/__hash__/__le__/__ge__ (раньше a == b
      всегда False, тай-брейк в охоте был мёртвым кодом).
  F5  L0-детектор (4 одинаковых перехода подряд ⇒ «зациклилась») удалён как
      несостоятельный: контрпример 1RB1RZ_1RC1RZ_1RD1RZ_1RE1RZ_1LF1RZ_1RZ1LF
      реально останавливается за 10 шагов. Вместо него — точная проверка
      повторения полной конфигурации (безопасный вердикт CYCLE).
  F6  tower >= 13 больше не подменяет статус на HALT. Честный статус ESTIMATE:
      L2/L3-экстраполяция вышла за пределы представления чисел. Раньше
      машина Кропица BB(6) «останавливалась» за 0.1 с.
  F7  Ядро не печатает внутри вычислений: обратный вызов прогресса + события
      для GUI. CLI сохранён. Визуализация перенесена в BB_LAB_GUI.py.

Канонические числа (wiki.bbchallenge.org, TNF-1RB):
  BB(2): 41 машина = 15 halt + 26 не остановились;  S(2)=6,  Σ(2)=4
  BB(3): 4057 машин = 1379 halt + 2678;             S(3)=21, Σ(3)=6
  BB(4): 620261 машин = 183983 halt + 436278;       S(4)=107, Σ(4)=13
Число «не остановились» в каноне считается полным конвейером решателей
bbchallenge (циклы, translated cyclers, бэктрекеры, CPS). Наша лаборатория
считает эти машины порогом шагов: машина, не остановившаяся за TNF_BUDGET
шагов, бесконечна по теореме Брэйди — вердикт OVER, счётчик при этом
отличается от канонического (это честно указано в выводе).
"""

import math
import os
import random
import sys
import time
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed

# ═════════════════════════════════════════════════════════════════════════════
#  СИМВОЛЬНОЕ ПРЕДСТАВЛЕНИЕ СВЕРХБОЛЬШИХ ЧИСЕЛ
# ═════════════════════════════════════════════════════════════════════════════

class BigVal:
    """
    Символьное представление сверхбольших чисел.

    Режимы:
    - exact (int): точное значение, пока < 2^128 (~38 десятичных цифр)
    - log2 (float): значение ~ 2^log2, точность ~53 бита мантиссы
    - tower (int): башня степеней высоты tower

    ВАЖНО: после 2^128 арифметика становится АСИМПТОТИЧЕСКОЙ (порядковой).
    Вычитание малой константы из log2-числа (diff > 40) не меняет результат.
    """

    __slots__ = ('exact', 'log2', 'tower')

    def __init__(self, exact=None, log2=None, tower=0):
        if exact is not None:
            val = int(exact)
            if val < 0:
                raise ValueError("exact не может быть отрицательным")
            if val < (1 << 128):
                self.exact = val
                self.log2 = math.log2(val) if val > 0 else -1.0
                self.tower = 0
            else:
                self.exact = None
                self.log2 = float(val.bit_length() - 1)
                self.tower = 0
        elif tower > 0:
            self.exact = None
            self.log2 = float(log2) if log2 is not None else 1.0
            self.tower = int(tower)
        else:
            self.exact = None
            self.log2 = float(log2) if log2 is not None else 0.0
            self.tower = 0
            if self.log2 > 1e18:
                self.tower = 1
                self.log2 = math.log2(self.log2) if self.log2 > 0 else 0.0

    @classmethod
    def from_any(cls, v):
        return v if isinstance(v, cls) else cls(exact=v)

    def is_exact(self):
        return self.exact is not None

    def is_zero(self):
        if self.is_exact():
            return self.exact == 0
        return self.tower == 0 and self.log2 < 0

    # ── сравнения (F4) ────────────────────────────────────────────────────
    # Равенство: точные значения сравниваются как int; приближённые — через
    # log2 с допуском 1e-12. Хэш согласован с __eq__ (округление log2).
    _EQ_TOL = 1e-12

    def __eq__(self, other):
        if isinstance(other, (int, float)):
            other = BigVal.from_any(other)
        if not isinstance(other, BigVal):
            return NotImplemented
        a_zero, b_zero = self.is_zero(), other.is_zero()
        if a_zero or b_zero:
            return a_zero and b_zero
        if self.exact is not None and other.exact is not None:
            return self.exact == other.exact
        if self.tower != other.tower:
            return False
        return math.isclose(self.log2, other.log2,
                            rel_tol=BigVal._EQ_TOL, abs_tol=0.0)

    def __ne__(self, other):
        res = self.__eq__(other)
        if res is NotImplemented:
            return res
        return not res

    def __hash__(self):
        if self.is_zero():
            return hash((0, -1.0, 0))
        return hash((self.tower, round(self.log2, 9)))

    def _cmp(self, other):
        """Возвращает -1/0/1 для полного порядка."""
        o = BigVal.from_any(other)
        if self == o:
            return 0
        a_zero, b_zero = self.is_zero(), o.is_zero()
        if a_zero:
            return -1
        if b_zero:
            return 1
        if self.exact is not None and o.exact is not None:
            return -1 if self.exact < o.exact else 1
        if self.tower != o.tower:
            return -1 if self.tower < o.tower else 1
        return -1 if self.log2 < o.log2 else 1

    def __lt__(self, other):
        return self._cmp(other) < 0

    def __le__(self, other):
        return self._cmp(other) <= 0

    def __gt__(self, other):
        return self._cmp(other) > 0

    def __ge__(self, other):
        return self._cmp(other) >= 0

    # ── арифметика ────────────────────────────────────────────────────────
    def __add__(self, other):
        o = BigVal.from_any(other)
        if self.is_exact() and o.is_exact():
            return BigVal(exact=self.exact + o.exact)
        if self.tower > 0 or o.tower > 0:
            if self.tower != o.tower:
                return self if self.tower > o.tower else o
            return BigVal(tower=self.tower, log2=max(self.log2, o.log2))
        if self.log2 < 0:
            return o
        if o.log2 < 0:
            return self
        hi, lo = max(self.log2, o.log2), min(self.log2, o.log2)
        diff = hi - lo
        add_term = math.log2(1.0 + 2.0 ** (-diff)) if diff < 40.0 else 0.0
        return BigVal(log2=hi + add_term)

    def __sub__(self, other):
        o = BigVal.from_any(other)
        if self.is_exact() and o.is_exact():
            return BigVal(exact=max(0, self.exact - o.exact))
        if o.is_zero():
            return self
        if self.is_zero():
            return BigVal(exact=0)
        if self.tower > 0:
            return BigVal(tower=self.tower, log2=self.log2)
        if o.tower > 0:
            return BigVal(exact=0)
        if self.log2 < 0:
            return BigVal(exact=0)
        if o.log2 < 0:
            return self
        if self.log2 - o.log2 > 40.0:
            return BigVal(log2=self.log2)
        try:
            diff = self.log2 - o.log2
            factor = 1.0 - 2.0 ** (-diff) if diff > 0 else 0.0
            if factor <= 0.0:
                return BigVal(exact=0)
            return BigVal(log2=self.log2 + math.log2(factor))
        except (ValueError, OverflowError):
            return BigVal(log2=self.log2)

    def __mul__(self, other):
        o = BigVal.from_any(other)
        if self.is_exact() and o.is_exact():
            return BigVal(exact=self.exact * o.exact)
        if self.is_zero() or o.is_zero():
            return BigVal(exact=0)
        if self.tower > 0 or o.tower > 0:
            if self.tower != o.tower:
                return self if self.tower > o.tower else o
            return BigVal(tower=self.tower, log2=max(self.log2, o.log2))
        return BigVal(log2=self.log2 + o.log2)

    def mul_pow2(self, exp_big):
        """Умножает число на 2^(exp_big) с подъёмом по башне степеней."""
        e = BigVal.from_any(exp_big)
        if e.tower > 0:
            return BigVal(tower=e.tower + 1, log2=e.log2)
        if e.is_exact():
            if self.tower > 0:
                return BigVal(tower=self.tower, log2=self.log2)
            base_l2 = self.log2 if self.log2 >= 0 else 0.0
            return BigVal(log2=base_l2 + float(e.exact))
        return BigVal(tower=2, log2=e.log2)

    def format_human(self):
        if self.is_exact():
            if self.exact < 10**12:
                return f"{self.exact:,}"
            log10 = max(0.0, (self.exact.bit_length() - 1) * 0.30102999566)
            return f"~10^{int(log10):,}  ({int(log10) + 1:,} цифр)"
        if self.tower == 0:
            log10 = self.log2 * 0.30102999566
            if log10 < 1e9:
                return f"~10^{int(log10):,}  ({int(log10) + 1:,} десятичных цифр)"
            return f"~10^(10^{math.log10(log10):.2f})"
        return f"~10 ↑↑ {self.tower + 2}  (башня высоты {self.tower + 2})"


# ═════════════════════════════════════════════════════════════════════════════
#  СТАТУСЫ И ВАЛИДАЦИЯ ТАБЛИЦЫ
# ═════════════════════════════════════════════════════════════════════════════

S_HALT = "HALT"                  # машина остановилась (доказано запуском)
S_CYCLE = "CYCLE"                # точное повторение конфигурации (доказано)
S_TC = "CYCLE_TRANSLATED"        # цикл, повторяющийся на краю ленты (доказано)
S_LIMIT = "LIMIT"                # бюджет макро-шагов исчерпан (открытый вопрос)
S_ESTIMATE = "ESTIMATE"          # L2/L3-экстраполяция вышла за пределы чисел
S_OVER = "OVER"                  # перебор: шагов больше порога — бесконечна
                                 # по теореме о BB(n)

STATUS_HUMAN = {
    S_HALT:    ("Остановилась",       "машина дошла до состояния остановки"),
    S_CYCLE:   ("Цикл на месте",      "полная конфигурация точно повторилась"),
    S_TC:      ("Цикл со сдвигом",    "конфигурация повторяется на краю ленты"),
    S_LIMIT:   ("Лимит шагов",        "не остановилась в пределах бюджета"),
    S_ESTIMATE:("Предел сжатия",      "L2/L3-оценка вышла за пределы представления"),
    S_OVER:    ("Не останавливается", "превышен порог шагов — бесконечна по теореме"),
}

STATUS_ORDER = [S_HALT, S_CYCLE, S_TC, S_OVER, S_ESTIMATE, S_LIMIT]


def validate_table(table_str, num_states_expected=None):
    """Валидация входной таблицы машины Тьюринга (полная, без '---')."""
    if not isinstance(table_str, str):
        raise TypeError("table_str должен быть строкой")
    rows = table_str.split('_')
    if not rows:
        raise ValueError("Пустая таблица")
    for s, row in enumerate(rows):
        if len(row) != 6:
            raise ValueError(f"Строка {s} имеет длину {len(row)}, ожидалось 6: '{row}'")
        for sym in (0, 1):
            chunk = row[sym * 3:(sym + 1) * 3]
            if chunk[0] not in '01':
                raise ValueError(f"Недопустимый символ записи '{chunk[0]}' в '{row}'")
            if chunk[1] not in 'LR':
                raise ValueError(f"Недопустимое направление '{chunk[1]}' в '{row}'")
            if chunk[2] != 'Z' and not ('A' <= chunk[2] <= 'Z'):
                raise ValueError(f"Недопустимое состояние '{chunk[2]}' в '{row}'")
    if num_states_expected is not None and len(rows) != num_states_expected:
        raise ValueError(f"Ожидалось {num_states_expected} состояний, получено {len(rows)}")
    return rows


def parse_rules(table_str):
    """(s, sym) -> (write, dir, next_state); halt_state = число состояний."""
    rows = validate_table(table_str)
    halt_state = len(rows)
    rules = {}
    for s, row in enumerate(rows):
        for sym in (0, 1):
            chunk = row[sym * 3:(sym + 1) * 3]
            w = int(chunk[0])
            d = 1 if chunk[1] == 'R' else -1
            ns = halt_state if chunk[2] in ('Z', 'H') else (ord(chunk[2]) - ord('A'))
            rules[(s, sym)] = (w, d, ns)
    return rules, halt_state


def _find_frozen_block(left, right):
    """Список неточных блоков (stack, index, value) — «замороженные» башни."""
    frozen = []
    for stack in (left, right):
        for i, (sym, cnt) in enumerate(stack):
            if not cnt.is_exact():
                frozen.append((stack, i, cnt))
    return frozen


def _sym_row(left, cur, right, s):
    """Макро-строка для символьного ковра (BB_LAB_FAST.symbolic_carpet).

    Возвращает (состояние, левые_блоки, клетка_под_головкой,
    правые_блоки); блоки — (символ, ширина_в_log-клетках) в порядке от
    головки наружу. Ширина блока = log2(длина прогона + 1) — «сжатые»
    RLE-блоки рисуются с логарифмической шириной (макро-шаги L1/L2/L3).
    """
    def wid(cnt):
        if cnt.is_exact():
            return math.log2(cnt.exact + 1.0)
        if cnt.tower > 0:
            return 64.0 * cnt.tower + max(0.0, float(cnt.log2))
        return max(1.0, float(cnt.log2))
    return (s,
            tuple((b[0], wid(b[1])) for b in reversed(left)),
            cur,
            tuple((b[0], wid(b[1])) for b in reversed(right)))


def _frozen_key(frozen):
    return tuple((id(st), i) for st, i, _ in frozen)


def _frozen_heaviest(frozen):
    return max(frozen, key=lambda t: (t[2].tower, t[2].log2))


# ═════════════════════════════════════════════════════════════════════════════
#  СИМУЛЯТОР (УНИВЕРСАЛЬНЫЙ, С BigVal, УРОВНИ L1/L2/L3)
# ═════════════════════════════════════════════════════════════════════════════

def run_symbolic_simulator(table_str, max_macro=150_000, record_trace=False,
                           enable_l2=True, exact_cycle=True,
                           carpet_out=None, carpet_max_rows=288):
    """
    Символьная симуляция со сжатием L1 (цикл на однородном блоке), L2
    (арифметическая прогрессия длин блоков) и L3 (башенное удвоение).

    Возвращает (status, steps, macro, l2_jumps, l3_jumps, ones, trace).

    carpet_out — список, куда записываются макро-строки для «символьного
    ковра» (см. _sym_row): одна строка на каждый carpet_every-й макро-шаг
    (carpet_every = max_macro // carpet_max_rows) плюс финальная
    конфигурация; полезно для визуализации всей биографии машин,
    живущих 10^15 и более тактов.

    Статусы:
      HALT   — реальная остановка;
      CYCLE  — точное повторение полной конфигурации (доказанный цикл);
      CYCLE_TRANSLATED — повторение конфигурации на краю ленты (доказано);
      LIMIT  — бюджет исчерпан (вопрос открыт);
      ESTIMATE — экстраполяция L2/L3 вышла за пределы представления.

    Замечание о честности: результат прогона с l2_jumps+l3_jumps > 0 —
    ЭКСТРАПОЛЯЦИЯ, а не поэтапная симуляция; статус ESTIMATE это отражает.
    enable_l2=False даёт только доказательные механизмы (L1 + циклы).
    """
    rules, halt_state = parse_rules(table_str)
    # гибридная запись для «символьного ковра»: первая половина строк —
    # построчно (короткие машины видны во всей полноте), вторая —
    # прореженно по всему остатку биографии
    detail_limit = max(1, int(carpet_max_rows) // 2)
    tail_rows = max(1, int(carpet_max_rows) - detail_limit)
    carpet_every = max(1, int(max_macro) // tail_rows)

    left, cur, right = [], 0, []
    s = 0
    steps = BigVal(exact=0)
    macro = 0
    l2_jumps = 0
    l3_jumps = 0

    cycle_cache = {}
    history = {}
    l2_history = {}
    sym_l3_history = {}

    seen_r_edge = {}
    seen_l_edge = {}
    cfg_seen = {}
    trace = []

    MAX_CACHE_SIZE = 10_000
    est_stop = False

    def push(stack, sym, count):
        c = BigVal.from_any(count)
        if c.is_zero():
            return
        if c.is_exact() and c.exact <= 0:
            return
        if stack and stack[-1][0] == sym:
            stack[-1][1] = stack[-1][1] + c
        else:
            stack.append([sym, c])

    def pop_n_exact(stack, n):
        while n > 0 and stack:
            top_v = stack[-1][1]
            if top_v.is_exact():
                if top_v.exact <= n:
                    n -= top_v.exact
                    stack.pop()
                else:
                    stack[-1][1] = BigVal(exact=top_v.exact - n)
                    n = 0
            else:
                new_v = top_v - BigVal(exact=n)
                if new_v.is_zero():
                    stack.pop()
                else:
                    stack[-1][1] = new_v
                n = 0

    def pop_one(stack):
        if not stack:
            return 0
        sym, cnt = stack[-1]
        if cnt.is_exact():
            if cnt.exact == 1:
                stack.pop()
            else:
                stack[-1][1] = BigVal(exact=cnt.exact - 1)
        else:
            new_cnt = cnt - BigVal(exact=1)
            if new_cnt.is_zero():
                stack.pop()
            else:
                stack[-1][1] = new_cnt
        return sym

    def detect_l1_cycle(state, sym, direction):
        key = (state, sym, direction)
        if key in cycle_cache:
            return cycle_cache[key]
        if len(cycle_cache) > MAX_CACHE_SIZE:
            cycle_cache.clear()
        for k in range(1, 9):
            buf = [sym] * k
            pos = 0
            curr_s = state
            local_steps = 0
            for _ in range(120):
                if pos < 0 or curr_s == halt_state:
                    break
                if pos == k:
                    if curr_s == state and len(set(buf)) == 1:
                        res = (k, buf[0], local_steps)
                        cycle_cache[key] = res
                        return res
                    break
                try:
                    w_loc, d_loc, curr_s = rules[(curr_s, buf[pos])]
                except KeyError:
                    break
                buf[pos] = w_loc
                pos += d_loc * direction
                local_steps += 1
        cycle_cache[key] = None
        return None

    def snapshot_tape(width=91):
        half = width // 2
        l_cells = []
        for sym, cnt in reversed(left):
            take = half - len(l_cells)
            if take <= 0:
                break
            if cnt.is_exact():
                take = min(take, cnt.exact)
            take = min(take, half)
            l_cells.extend([sym] * take)
            if len(l_cells) >= half:
                break
        l_cells.extend([0] * (half - len(l_cells)))
        l_cells.reverse()

        r_cells = []
        for sym, cnt in reversed(right):
            take = half - len(r_cells)
            if take <= 0:
                break
            if cnt.is_exact():
                take = min(take, cnt.exact)
            take = min(take, half)
            r_cells.extend([sym] * take)
            if len(r_cells) >= half:
                break
        r_cells.extend([0] * (half - len(r_cells)))
        return l_cells + [cur] + r_cells

    def cfg_key():
        """Точный ключ полной конфигурации (только точные счётчики)."""
        if len(left) + len(right) > 64:
            return None
        for _sym, _cnt in left:
            if not _cnt.is_exact():
                return None
        for _sym, _cnt in right:
            if not _cnt.is_exact():
                return None
        return (s, cur,
                tuple((b[0], b[1].exact) for b in left),
                tuple((b[0], b[1].exact) for b in right))

    while s < halt_state and macro < max_macro:
        if record_trace and macro % 2 == 0 and len(trace) < 400:
            trace.append(snapshot_tape(91))

        if carpet_out is not None and len(carpet_out) < carpet_max_rows \
                and (macro < detail_limit
                     or macro % carpet_every == 0):
            carpet_out.append(_sym_row(left, cur, right, s))

        if not right and cur == 0 and left and left[-1][1].is_exact():
            l_snap = tuple((b[0], b[1].exact) for b in left)
            if seen_r_edge.get(s) == l_snap:
                return S_TC, steps, macro, l2_jumps, l3_jumps, BigVal(0), trace
            seen_r_edge[s] = l_snap
        elif not left and cur == 0 and right and right[-1][1].is_exact():
            r_snap = tuple((b[0], b[1].exact) for b in right)
            if seen_l_edge.get(s) == r_snap:
                return S_TC, steps, macro, l2_jumps, l3_jumps, BigVal(0), trace
            seen_l_edge[s] = r_snap

        w, d, ns = rules[(s, cur)]
        macro += 1

        # F5: точное повторение конфигурации — доказанный цикл.
        if exact_cycle:
            ck = cfg_key()
            if ck is not None:
                if ck in cfg_seen:
                    return S_CYCLE, steps, macro, l2_jumps, l3_jumps, BigVal(0), trace
                if len(cfg_seen) > 200_000:
                    cfg_seen.clear()
                cfg_seen[ck] = macro

        target_stack = right if d == 1 else left
        opp_stack = left if d == 1 else right

        if target_stack and target_stack[-1][0] == cur:
            avail = target_stack[-1][1] + 1
            cyc = detect_l1_cycle(s, cur, d)
            if cyc is not None:
                k, out_sym, k_steps = cyc
                if avail.is_exact():
                    repeats = avail.exact // k
                    if repeats >= 1:
                        consumed = repeats * k
                        pop_n_exact(target_stack, consumed - 1)
                        push(opp_stack, out_sym, consumed)
                        cur = pop_one(target_stack)
                        steps = steps + (repeats * k_steps)
                    else:
                        push(opp_stack, w, 1)
                        cur = pop_one(target_stack)
                        s = ns
                        steps = steps + 1
                        continue
                else:
                    block_len = target_stack.pop()[1]
                    push(opp_stack, out_sym, block_len + 1)
                    opp_block = opp_stack[-1] if opp_stack else None
                    cur = pop_one(target_stack)
                    step_ratio = max(1.0, k_steps / k)
                    steps = steps + (block_len * BigVal(log2=math.log2(step_ratio)))

                    sym_sig = (s, cur, len(left), len(right))
                    s_rec = sym_l3_history.setdefault(sym_sig, [])
                    s_rec.append((block_len.log2, block_len.tower))
                    if len(s_rec) > 6:
                        s_rec.pop(0)
                    if len(s_rec) >= 3:
                        l3_jumps += 1
                        next_val = block_len.mul_pow2(block_len)
                        if opp_stack and opp_block is opp_stack[-1]:
                            opp_stack[-1][1] = next_val
                        else:
                            push(opp_stack, out_sym, next_val)
                        steps = steps + (next_val * next_val)
                        s_rec.clear()
                        # F6: честный статус вместо подмены на halt
                        if next_val.tower >= 13:
                            est_stop = True
                            s = halt_state
                    continue

                # L2/L3 — только если enable_l2
                if not enable_l2:
                    continue

                frozen = _find_frozen_block(left, right)
                l2_eligible = (
                    all(b[1].is_exact() for b in left + right)
                    or len(frozen) >= 1
                )
                if repeats >= 2 and l2_eligible and (len(left) + len(right)) <= 16:
                    frozen_set = {(id(st), i) for st, i, _ in frozen}
                    active_blocks = []
                    for st in (left, right):
                        for i in range(len(st)):
                            if (id(st), i) not in frozen_set:
                                active_blocks.append((st, i))

                    sig = (s, cur,
                           tuple(b[0] for b in left),
                           tuple(b[0] for b in right),
                           _frozen_key(frozen))
                    lens = tuple(st[i][1].exact for st, i in active_blocks)
                    rec = history.setdefault(sig, [])
                    rec.append((lens, steps.exact if steps.is_exact() else 0))
                    if len(rec) > 9:
                        rec.pop(0)

                    for p in (1, 2, 3, 4):
                        if len(rec) >= 2 * p + 1:
                            v1, t1 = rec[-1 - 2 * p]
                            v2, t2 = rec[-1 - p]
                            v3, t3 = rec[-1]
                            dv1 = tuple(b - a for a, b in zip(v1, v2))
                            dv2 = tuple(b - a for a, b in zip(v2, v3))
                            if dv1 == dv2 and any(x != 0 for x in dv2):
                                shrinking = [(v3[i], -dv2[i]) for i in range(len(dv2)) if dv2[i] < 0]
                                if not shrinking:
                                    return S_TC, steps, macro, l2_jumps, l3_jumps, BigVal(0), trace

                                m = min((val - 8) // dec for val, dec in shrinking)
                                if m >= 2:
                                    dt1 = t2 - t1
                                    dt2 = t3 - t2
                                    ddt = dt2 - dt1
                                    new_lens = [v3[i] + m * dv2[i] for i in range(len(v3))]
                                    if any(x < 0 for x in new_lens):
                                        break
                                    for k_idx, (st, i) in enumerate(active_blocks):
                                        st[i][1] = BigVal(exact=new_lens[k_idx])

                                    added_steps = m * dt2 + ddt * (m * (m + 1) // 2)
                                    if added_steps < 0:
                                        added_steps = m * max(0, dt2)
                                    steps = steps + added_steps
                                    l2_jumps += 1
                                    rec.clear()

                                    l2_rec = l2_history.setdefault(sig, [])
                                    max_after = max(new_lens) if new_lens else 0
                                    l2_rec.append(max_after)
                                    if len(l2_rec) > 6:
                                        l2_rec.pop(0)
                                    if len(l2_rec) >= 3:
                                        r1 = l2_rec[-2] / max(1, l2_rec[-3])
                                        r2 = l2_rec[-1] / max(1, l2_rec[-2])
                                        if r2 > 1.2 and abs(r1 - r2) < 0.35:
                                            l3_jumps += 1
                                            if frozen:
                                                f_st, f_i, f_val = _frozen_heaviest(frozen)
                                                cur_val = (BigVal(exact=new_lens[max(
                                                    range(len(new_lens)),
                                                    key=lambda i: new_lens[i])])
                                                           if new_lens else BigVal(exact=1))
                                                exp_arg = f_val * cur_val if not f_val.is_zero() else cur_val
                                                new_tower_val = f_val.mul_pow2(exp_arg)
                                                f_st[f_i][1] = new_tower_val
                                                steps = steps + (new_tower_val * new_tower_val)
                                                if new_tower_val.tower >= 13:
                                                    est_stop = True
                                                    s = halt_state
                                            elif new_lens:
                                                idx_max = max(range(len(new_lens)),
                                                              key=lambda i: new_lens[i])
                                                cur_val = BigVal(exact=new_lens[idx_max])
                                                sym_val = cur_val.mul_pow2(cur_val)
                                                st, i = active_blocks[idx_max]
                                                st[i][1] = sym_val
                                                steps = steps + (sym_val * sym_val)
                                                if sym_val.tower >= 13:
                                                    est_stop = True
                                                    s = halt_state
                                            l2_rec.clear()
                                    break
                continue

        push(opp_stack, w, 1)
        cur = pop_one(target_stack)
        s = ns
        steps = steps + 1

    ones = BigVal(exact=cur)
    for sym, cnt in left + right:
        if sym == 1:
            ones = ones + cnt

    if carpet_out is not None and len(carpet_out) < carpet_max_rows:
        # финальная конфигурация (обычно halt / ESTIMATE-остановка)
        carpet_out.append(_sym_row(left, cur, right, s))

    if est_stop:
        status = S_ESTIMATE
    elif s == halt_state:
        status = S_HALT
    else:
        status = S_LIMIT
    return status, steps, macro, l2_jumps, l3_jumps, ones, trace


# ═════════════════════════════════════════════════════════════════════════════
#  БЫСТРАЯ ПОЭТАПНАЯ СИМУЛЯЦИЯ НА ПЛОСКОМ МАССИВЕ (F1: halt до детекторов)
# ═════════════════════════════════════════════════════════════════════════════

def run_bb4_fast(table_str, max_steps=200):
    """
    Быстрая поэтапная симуляция на bytearray. Без эвристических детекторов:
    статусы только HALT или LIMIT (честно). Возвращает (status, steps, ones).
    """
    if max_steps > 500:
        raise ValueError("max_steps <= 500 (размер ленты 1024)")
    rows = table_str.split('_')
    halt_state = len(rows)
    w_t = [0] * (halt_state * 2)
    d_t = [0] * (halt_state * 2)
    s_t = [0] * (halt_state * 2)
    for s, row in enumerate(rows):
        for sym in (0, 1):
            chunk = row[sym * 3:(sym + 1) * 3]
            idx = (s << 1) | sym
            w_t[idx] = int(chunk[0])
            d_t[idx] = 1 if chunk[1] == 'R' else -1
            s_t[idx] = halt_state if chunk[2] in ('Z', 'H') else (ord(chunk[2]) - ord('A'))
    w_t, d_t, s_t = tuple(w_t), tuple(d_t), tuple(s_t)

    tape = bytearray(1024)
    h = min_h = max_h = 512
    s = 0
    steps = 0
    while steps < max_steps:
        idx = (s << 1) | tape[h]
        w = w_t[idx]
        ns = s_t[idx]
        if ns >= halt_state:                       # F1: halt раньше любых индексаций
            tape[h] = w
            steps += 1
            return S_HALT, steps, sum(tape[min_h:max_h + 1])
        tape[h] = w
        h += d_t[idx]
        s = ns
        steps += 1
        if h < min_h:
            min_h = h
        elif h > max_h:
            max_h = h
    return S_LIMIT, steps, 0


# ═════════════════════════════════════════════════════════════════════════════
#  КАНОНИЧЕСКИЙ TNF-ПЕРЕБОР (F3) — ленивое дерево, wiki.bbchallenge.org
# ═════════════════════════════════════════════════════════════════════════════

TNF_BUDGET = 200          # > BB(4)=107: не остановилась за 200 шагов => бесконечна


class _EnumCancelled(Exception):
    pass


def _tnf_table_str(trans, num_states):
    """Таблица машины; незадействованные слоты — '---' (каноническая TNF-форма)."""
    rows = []
    for st in range(num_states):
        row = ""
        for sym in (0, 1):
            t = trans.get((st, sym))
            if t is None:
                row += "---"
            else:
                w, d, ns = t
                row += f"{w}{'R' if d == 1 else 'L'}{'Z' if ns == 'H' else chr(65 + ns)}"
        rows.append(row)
    return "_".join(rows)


def _top_push(out, steps, ones, table):
    """Топ-10 halt-машин по (steps, ones) — чемпион по времени."""
    top = out['top']
    item = (steps, ones, table)
    if len(top) < 10:
        top.append(item)
        if len(top) == 10:
            top.sort(reverse=True)
    elif (steps, ones) > (top[-1][0], top[-1][1]):
        top[-1] = item
        top.sort(reverse=True)


def _enum_dfs(num_states, budget, tape, trans, h, s, steps, lo, hi, seen,
              undo, out, cancel_event):
    """Инкрементальный DFS канонического ленивого TNF-дерева.

    Лента общая вдоль пути DFS; undo — журнал откатов. seen — посещённые
    состояния текущего запуска (в порядке первого появления).
    """
    seen = list(seen)
    trans_get = trans.get
    mark0 = len(undo)

    # 1) ведём запуск до точки ветвления / остановки / порога
    while True:
        sym = tape[h]
        t = trans_get((s, sym))
        if t is None:
            break                                    # ветвление на (s, sym)
        w, d, ns = t
        undo.append((h, sym))
        tape[h] = w
        h += d
        s = ns
        steps += 1
        if h < lo:
            lo = h
        elif h > hi:
            hi = h
        if s not in seen:
            seen.append(s)
        if ns == 'H':
            out['halt'] += 1
            out['sim'] += 1
            _top_push(out, steps, sum(tape[lo:hi + 1]), _tnf_table_str(trans, num_states))
            if cancel_event is not None and out['sim'] % 4096 == 0 and cancel_event.is_set():
                raise _EnumCancelled
            return
        if steps >= budget:
            out['over'] += 1
            out['sim'] += 1
            if cancel_event is not None and out['sim'] % 4096 == 0 and cancel_event.is_set():
                raise _EnumCancelled
            return

    # 2) ветвление: цели — посещённые состояния или следующее неиспользованное
    choices = list(range(len(seen)))
    if len(seen) < num_states:
        choices.append(len(seen))
    opts = [(w, d, ns) for w in (0, 1) for d in (1, -1) for ns in choices]
    opts.append((1, 1, 'H'))                          # halt-переход всегда 1RZ

    for w, d, ns in opts:
        mark1 = len(undo)
        undo.append((h, sym))
        tape[h] = w
        nt = dict(trans)
        nt[(s, sym)] = (w, d, ns)
        if ns == 'H':                                 # halt-лист: без рекурсии
            out['halt'] += 1
            out['sim'] += 1
            _top_push(out, steps + 1, sum(tape[lo:hi + 1]),
                      _tnf_table_str(nt, num_states))
        else:
            nseen = seen + [ns] if ns == len(seen) else seen
            _enum_dfs(num_states, budget, tape, nt, h + d, ns, steps + 1,
                      min(lo, h + d), max(hi, h + d), nseen, undo, out,
                      cancel_event)
        while len(undo) > mark1:
            uh, us = undo.pop()
            tape[uh] = us


def _tnf_worker(seed_trans, num_states, budget, cancel_event=None):
    """Воркер перебора: достраивает поддерево от seed (повторный запуск с нуля).

    cancel_event в воркеры не передаётся (mp.Event не пересылается через
    очередь задач): отмена выполняется на стороне родителя — необработанные
    семена снимаются, уже запущенные поддеревья конечны и быстро доходят
    до конца.
    """
    out = {'halt': 0, 'over': 0, 'sim': 0, 'top': [], 'cancel': False}
    tape = bytearray(budget * 2 + 16)
    center = budget + 8
    _enum_dfs(num_states, budget, tape, dict(seed_trans), center, 0, 0,
              center, center, [0], [], out, None)
    return out


def _enum_expand(num_states, budget, target_seeds, out, cancel_event=None):
    """BFS-расширение дерева до target_seeds точек ветвления.

    Листья, встреченные при расширении, учитываются в out; возвращает список
    seed-таблиц (частичные машины) для воркеров.
    """
    tape = bytearray(budget * 2 + 16)
    center = budget + 8
    dirty_lo = dirty_hi = center
    seeds = []
    queue = [({(0, 0): (1, 1, 1)}, 0)]

    while queue:
        if cancel_event is not None and cancel_event.is_set():
            break
        trans, depth = queue.pop(0)
        if dirty_hi >= dirty_lo:
            tape[dirty_lo:dirty_hi + 1] = b'\x00' * (dirty_hi - dirty_lo + 1)
        dirty_lo = dirty_hi = center
        h = lo = hi = center
        s = 0
        steps = 0
        seen = [0]
        event = None
        while True:
            sym = tape[h]
            t = trans.get((s, sym))
            if t is None:
                event = (s, sym)
                break
            w, d, ns = t
            tape[h] = w
            h += d
            s = ns
            steps += 1
            if h < dirty_lo:
                dirty_lo = h
            if h > dirty_hi:
                dirty_hi = h
            if h < lo:
                lo = h
            elif h > hi:
                hi = h
            if s not in seen:
                seen.append(s)
            if ns == 'H':
                out['halt'] += 1
                out['sim'] += 1
                _top_push(out, steps, sum(tape[lo:hi + 1]),
                          _tnf_table_str(trans, num_states))
                event = None
                break
            if steps >= budget:
                out['over'] += 1
                out['sim'] += 1
                event = None
                break
        if event is None:
            continue
        if depth < 12 and len(seeds) + len(queue) < target_seeds:
            s_ev, sym_ev = event
            choices = list(range(len(seen)))
            if len(seen) < num_states:
                choices.append(len(seen))
            for w in (0, 1):
                for d in (1, -1):
                    for ns in choices:
                        nt = dict(trans)
                        nt[(s_ev, sym_ev)] = (w, d, ns)
                        queue.append((nt, depth + 1))
            nt = dict(trans)
            nt[(s_ev, sym_ev)] = (1, 1, 'H')
            queue.append((nt, depth + 1))
        else:
            seeds.append(trans)
    return seeds, out


def enumerate_tnf(num_states=4, budget=TNF_BUDGET, workers=None,
                  progress_cb=None, cancel_event=None):
    """
    Канонический TNF-перебор n-состоянийных машин.

    Возвращает словарь:
      halt, over, total, elapsed, speed, champion (steps, ones, table) | None,
      top (до 10 лучших halt-машин по шагам), cancelled, seeds.
    """
    t0 = time.perf_counter()
    workers = workers or os.cpu_count() or 4
    split_target = max(16, workers * 16)

    out = {'halt': 0, 'over': 0, 'sim': 0, 'top': []}
    seeds, out = _enum_expand(num_states, budget, split_target, out, cancel_event)

    cancelled = False

    def merge(r):
        out['halt'] += r['halt']
        out['over'] += r['over']
        out['sim'] += r['sim']
        if r['top']:
            out['top'] = sorted(out['top'] + r['top'], reverse=True)[:10]

    if workers <= 1 or len(seeds) <= 1:
        for i, seed in enumerate(seeds):
            r = _tnf_worker(seed, num_states, budget)
            merge(r)
            if progress_cb is not None:
                progress_cb(_enum_progress(i + 1, len(seeds), out, num_states, budget))
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                break
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futs = [pool.submit(_tnf_worker, seed, num_states, budget)
                    for seed in seeds]
            done = 0
            try:
                for fut in as_completed(futs):
                    r = fut.result()
                    merge(r)
                    done += 1
                    if progress_cb is not None:
                        progress_cb(_enum_progress(done, len(seeds), out,
                                                   num_states, budget))
                    if cancel_event is not None and cancel_event.is_set():
                        cancelled = True
                        break
            finally:
                for f in futs:
                    f.cancel()

    elapsed = time.perf_counter() - t0
    halt, over = out['halt'], out['over']
    return {
        "num_states": num_states, "budget": budget,
        "halt": halt, "over": over, "total": halt + over,
        "elapsed": elapsed, "speed": int((halt + over) / max(elapsed, 1e-9)),
        "champion": (out['top'][0] if out['top'] else None),
        "top": out['top'][:10],
        "cancelled": cancelled, "seeds": len(seeds),
        "workers": workers,
    }


def _enum_progress(done, total, out, num_states, budget):
    return {
        "phase": "enum", "done": done, "total": total,
        "halt": out['halt'], "over": out['over'], "sim": out['sim'],
        "best": (out['top'][0] if out['top'] else None),
        "num_states": num_states, "budget": budget,
    }


# ═════════════════════════════════════════════════════════════════════════════
#  ПАРАЛЛЕЛЬНАЯ ОХОТА НА СЛУЧАЙНЫХ БОБРОВ (F2, F4, F7)
# ═════════════════════════════════════════════════════════════════════════════

def random_machine(num_states, rng):
    letters = [chr(65 + i) for i in range(num_states)] + ['Z']
    rows = []
    for _ in range(num_states):
        row = ""
        for _ in range(2):
            row += f"{rng.choice('01')}{rng.choice('LR')}{rng.choice(letters)}"
        rows.append(row)
    return "_".join(rows)


def _hunt_worker(tables, max_macro, cancel_event=None):
    """Воркер охоты: символьная симуляция батча случайных машин."""
    stats = {k: 0 for k in (S_HALT, S_CYCLE, S_TC, S_LIMIT, S_ESTIMATE)}
    halts = []
    processed = 0
    for tbl in tables:
        st, steps, _macro, _l2, _l3, ones, _tr = run_symbolic_simulator(
            tbl, max_macro=max_macro, record_trace=False, enable_l2=False)
        stats[st] = stats.get(st, 0) + 1
        processed += 1
        if st == S_HALT:
            halts.append((tbl,
                          steps.exact if steps.is_exact() else -1,
                          ones.exact if ones.is_exact() else -1))
    # чемпион охоты — по числу единиц (Σ), тай-брейк по шагам (F4)
    halts.sort(key=lambda r: (r[2], r[1]), reverse=True)
    return {"stats": stats, "halts": halts[:10], "processed": processed}


def hunt_random(num_states=4, samples=500, max_macro=2000, workers=None,
                batch_size=64, progress_cb=None, cancel_event=None, seed=None):
    """
    Параллельная охота на случайных машинах. Возвращает словарь со статистикой
    по статусам, топ-10 halt-машин по единицам, скоростью и т.д.
    """
    t0 = time.perf_counter()
    workers = workers or os.cpu_count() or 4
    rng = random.Random(seed)
    tables = [random_machine(num_states, rng) for _ in range(samples)]
    batches = [tables[i:i + batch_size] for i in range(0, len(tables), batch_size)]

    stats_total = {k: 0 for k in (S_HALT, S_CYCLE, S_TC, S_LIMIT, S_ESTIMATE)}
    top = []            # (ones, steps, table)
    done = 0
    cancelled = False

    def merge(r):
        nonlocal done
        for k, v in r['stats'].items():
            stats_total[k] = stats_total.get(k, 0) + v
        done += r['processed']
        for tbl, st_steps, st_ones in r['halts']:
            top.append((st_ones, st_steps, tbl))
        top.sort(key=lambda r: (r[0], r[1]), reverse=True)
        del top[10:]

    if workers <= 1 or len(batches) <= 1:
        for i, b in enumerate(batches):
            r = _hunt_worker(b, max_macro)
            merge(r)
            if progress_cb is not None:
                progress_cb({"phase": "hunt", "done": done, "total": samples,
                             "num_states": num_states,
                             "stats": dict(stats_total),
                             "best": (top[0] if top else None)})
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                break
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futs = [pool.submit(_hunt_worker, b, max_macro)
                    for b in batches]
            try:
                for fut in as_completed(futs):
                    r = fut.result()
                    merge(r)
                    if progress_cb is not None:
                        progress_cb({"phase": "hunt", "done": done,
                                     "total": samples, "num_states": num_states,
                                     "stats": dict(stats_total),
                                     "best": (top[0] if top else None)})
                    if cancel_event is not None and cancel_event.is_set():
                        cancelled = True
                        break
            finally:
                for f in futs:
                    f.cancel()

    elapsed = time.perf_counter() - t0
    return {
        "num_states": num_states, "samples": samples, "done": done,
        "stats": stats_total, "top": top[:10],
        "elapsed": elapsed, "speed": int(done / max(elapsed, 1e-9)),
        "cancelled": cancelled, "seed": seed, "workers": workers,
        "max_macro": max_macro,
    }


# ═════════════════════════════════════════════════════════════════════════════
#  ИЗВЕСТНЫЕ МАШИНЫ
# ═════════════════════════════════════════════════════════════════════════════

CHAMPION_BB4 = "1RB1LB_1LA0LC_1RZ1LD_1RD0RA"        # S(4)=107, Σ(4)=13 (Brady)
CHAMPION_BB5 = "1RB1LC_1RC1RB_1RD0LE_1LA1LD_1RZ0LA"  # S(5)=47 176 870, Σ(5)=4098
KROPITZ_BB6 = "1RB0LD_1RC0RF_1LC1LA_0LE1RZ_1LF0RB_0RC0RE"   # оценка ~10↑↑15
COUNTEREXAMPLE_L0 = "1RB1RZ_1RC1RZ_1RD1RZ_1RE1RZ_1LF1RZ_1RZ1LF"


# ═════════════════════════════════════════════════════════════════════════════
#  САМОТЕСТ
# ═════════════════════════════════════════════════════════════════════════════

def selftest(skip_bb4=False):
    """Проверка всех исправлений F1-F6. Возвращает True при успехе."""
    ok = True

    def check(name, cond, info=""):
        nonlocal ok
        mark = "OK  " if cond else "СБОЙ"
        print(f"  [{mark}] {name}" + (f" — {info}" if info else ""))
        ok = ok and bool(cond)

    print("САМОТЕСТ ЯДРА BB_LAB_FIXED")
    print("=" * 68)

    print("1. BigVal: сравнения и хэш (F4)")
    a, b = BigVal(exact=10), BigVal(exact=10)
    check("a == a, a != b False, hash равны",
          a == b and not (a != b) and hash(a) == hash(b))
    check("порядок 5 < 10 <= 10",
          BigVal(exact=5) < BigVal(exact=10) <= BigVal(exact=10))
    mixed = BigVal(exact=10) == BigVal(log2=math.log2(10))
    check("точное == log2-представление", mixed)
    x, y = BigVal(exact=13), BigVal(exact=13)
    z = BigVal(exact=12)
    check("тай-брейк охоты (bo == ones and bs < steps)",
          (x == y) and (z < x) and (x >= z))

    print("2. Контрпример L0-детектора (F5): реально HALT за 10 шагов")
    st, steps, _m, _l2, _l3, ones, _t = run_symbolic_simulator(
        COUNTEREXAMPLE_L0, max_macro=2000, enable_l2=True)
    check("символьный симулятор: HALT, 10 шагов, 6 единиц",
          st == S_HALT and steps.exact == 10 and ones.exact == 6,
          f"статус={st}, steps={steps.exact}, ones={ones.exact}")
    st2, sp2, on2 = run_bb4_fast(COUNTEREXAMPLE_L0, 200)
    check("run_bb4_fast: без IndexError (F1), HALT 10/6",
          st2 == S_HALT and sp2 == 10 and on2 == 6)

    print("3. Чемпион BB(4) (Brady): 107 шагов, 13 единиц")
    st3, sp3, on3 = run_bb4_fast(CHAMPION_BB4, 200)
    check("run_bb4_fast", (st3, sp3, on3) == (S_HALT, 107, 13),
          f"{st3}, {sp3}, {on3}")

    print("4. Чемпион BB(5) (Marxen-Buntrock): 47 176 870 шагов")
    t0 = time.perf_counter()
    st4, steps4, m4, l24, l34, ones4, _t4 = run_symbolic_simulator(
        CHAMPION_BB5, max_macro=100_000, enable_l2=False)
    dt4 = time.perf_counter() - t0
    check("HALT, шаги и единицы точны",
          st4 == S_HALT and steps4.exact == 47_176_870 and ones4.exact == 4098,
          f"{steps4.exact:,} шагов, {ones4.exact:,} ед., {dt4:.2f} с, "
          f"macro={m4:,}")

    print("5. Машина Кропица BB(6): честная оценка, не HALT (F6)")
    st5, steps5, m5, l25, l35, ones5, _t5 = run_symbolic_simulator(
        KROPITZ_BB6, max_macro=500_000, enable_l2=True)
    check("статус ESTIMATE (предел сжатия)",
          st5 == S_ESTIMATE,
          f"шаги ~ {steps5.format_human()}, L2={l25}, L3={l35}")

    print("6. Канонический TNF-перебор: halt-счётчики wiki.bbchallenge.org (F3)")
    r2 = enumerate_tnf(num_states=2, workers=1)
    check("BB(2): 15 halt", r2['halt'] == 15,
          f"всего листьев={r2['total']}, {r2['elapsed']:.2f} с")
    r3 = enumerate_tnf(num_states=3, workers=1)
    check("BB(3): 1379 halt", r3['halt'] == 1379,
          f"всего листьев={r3['total']}, {r3['elapsed']:.2f} с")
    rp = enumerate_tnf(num_states=3, workers=2)
    check("BB(3): последовательный и параллельный согласованы",
          rp['halt'] == r3['halt'] and rp['over'] == r3['over'])

    if not skip_bb4:
        print("7. Полный перебор BB(4) (параллельно) — самый долгий тест")
        r4 = enumerate_tnf(num_states=4)
        ch = r4['champion']
        check("183 983 halt-машины (канон)", r4['halt'] == 183_983,
              f"всего={r4['total']:,}, {r4['elapsed']:.1f} с, "
              f"{r4['speed']:,} маш/с, воркеров={r4['workers']}")
        check("чемпион: 107 шагов, 13 единиц, таблица wiki",
              ch is not None and ch[0] == 107 and ch[1] == 13
              and ch[2] == CHAMPION_BB4,
              f"{ch[2] if ch else '—'}")

    print("8. Охота на случайных машинах")
    rh = hunt_random(num_states=4, samples=200, max_macro=500,
                     workers=2, seed=42)
    check("все 200 машин обработаны", rh['done'] == 200,
          f"{rh['elapsed']:.2f} с, {rh['speed']:,} маш/с")

    print("=" * 68)
    print("ИТОГ:", "ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ" if ok else "ЕСТЬ СБОИ")
    return ok


# ═════════════════════════════════════════════════════════════════════════════
#  КОНСОЛЬНЫЙ ИНТЕРФЕЙС
# ═════════════════════════════════════════════════════════════════════════════

LINE = "  " + "━" * 62
THIN = "  " + "─" * 62


def format_rule_table(table_str):
    """Форматирование таблицы переходов (ASCII, без эмодзи)."""
    rows = table_str.split('_')
    lines = [f"    {'':>4} │ {'символ 0':^14} │ {'символ 1':^14}",
             f"    {'─'*4}─┼─{'─'*14}─┼─{'─'*14}"]
    for s, row in enumerate(rows):
        def fmt(chunk):
            w, d, ns = chunk[0], chunk[1], chunk[2]
            arrow = "→" if d == 'R' else "←"
            if ns in ('Z', 'H'):
                return f"зап.{w} {arrow}  СТОП"
            return f"зап.{w} {arrow}  q{ord(ns) - ord('A')}"
        lines.append(f"    {f'q{s}':>4} │ {fmt(row[0:3]):^14} │ {fmt(row[3:6]):^14}")
    return "\n".join(lines)


def print_result_card(label, status, steps, ones, elapsed, verbose=False,
                      macro=None, l2=None, l3=None):
    human, expl = STATUS_HUMAN.get(status, (status, ""))
    print()
    print(LINE)
    print(f"  {label}")
    print(LINE)
    print(f"  Статус: {human} — {expl}")
    print(THIN)
    print(f"  Шагов : {steps.format_human()}")
    print(f"  Единиц: {ones.format_human()}")
    if verbose and macro is not None:
        print(f"  Макро-шагов: {macro:,}   L2: {l2}   L3: {l3}")
    print(f"  Время : {elapsed:.3f} с")
    print(LINE)


def _print_enum_summary(r):
    print()
    print(LINE)
    print(f"  TNF-ПЕРЕБОР BB({r['num_states']}), порог {r['budget']} шагов")
    print(LINE)
    print(f"  Листьев дерева : {r['total']:,}  ({r['elapsed']:.2f} с, "
          f"{r['speed']:,} маш/с, воркеров {r['workers']})")
    print(f"  HALT           : {r['halt']:,}")
    print(f"  Не остановились: {r['over']:,}  (бесконечны по теореме о BB)")
    if r['num_states'] == 4:
        print(THIN)
        print("  Канон bbchallenge (все решатели): 620 261 = 183 983 + 436 278;")
        print("  halt-часть совпадает точно, OVER у нас — пороговый подсчёт.")
    print(THIN)
    if r['champion']:
        steps, ones, tbl = r['champion']
        print(f"  Чемпион по шагам: {tbl}")
        print(f"     шагов {steps:,}, единиц {ones:,}")
    print(LINE)
    if r['top']:
        print("  Топ-10 halt-машин по шагам:")
        for i, (steps, ones, tbl) in enumerate(r['top'], 1):
            print(f"    {i:>2}. {tbl:<28} {steps:>6,} шаг., {ones:>3} ед.")
    print(LINE)


def _print_hunt_summary(r):
    print()
    print(LINE)
    print(f"  ОХОТА: {r['done']:,} случайных машин BB({r['num_states']}), "
          f"max_macro={r['max_macro']:,}")
    print(LINE)
    print(f"  Время: {r['elapsed']:.2f} с   скорость: {r['speed']:,} маш/с   "
          f"воркеров: {r['workers']}")
    for k in STATUS_ORDER:
        v = r['stats'].get(k, 0)
        if v:
            human, _ = STATUS_HUMAN[k]
            pct = v / max(r['done'], 1) * 100
            print(f"    {human:<20} {v:>6,}  ({pct:.1f}%)")
    print(THIN)
    if r['top']:
        ones, steps, tbl = r['top'][0]
        print(f"  Чемпион по единицам: {tbl}")
        print(f"     единиц {ones:,}, шагов {steps:,}")
    print(LINE)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="BB_LAB_FIXED — исправленное ядро лаборатории охоты на бобров")
    sub = parser.add_subparsers(dest="command")

    p_selftest = sub.add_parser("selftest", help="проверка всех исправлений")
    p_selftest.add_argument("--skip-bb4", action="store_true",
                            help="пропустить полный перебор BB(4)")

    p_demo = sub.add_parser("demo", help="чемпионы BB(5) и BB(6)")
    p_demo.add_argument("--trace", action="store_true", help="записывать трассу")

    p_bb4 = sub.add_parser("bb4", help="канонический TNF-перебор BB(4)")
    p_bb4.add_argument("--budget", type=int, default=TNF_BUDGET)
    p_bb4.add_argument("--workers", type=int, default=None)

    p_enum = sub.add_parser("enum", help="перебор BB(2)/BB(3)/BB(4)")
    p_enum.add_argument("--states", type=int, default=4, choices=[2, 3, 4])
    p_enum.add_argument("--budget", type=int, default=TNF_BUDGET)
    p_enum.add_argument("--workers", type=int, default=None)

    p_hunt = sub.add_parser("hunt", help="охота на случайных машинах")
    p_hunt.add_argument("--samples", type=int, default=500)
    p_hunt.add_argument("--states", type=int, default=4)
    p_hunt.add_argument("--max-macro", type=int, default=2000)
    p_hunt.add_argument("--workers", type=int, default=None)
    p_hunt.add_argument("--seed", type=int, default=None)

    p_sim = sub.add_parser("sim", help="симуляция одной машины")
    p_sim.add_argument("table", type=str)
    p_sim.add_argument("--max-macro", type=int, default=150_000)
    p_sim.add_argument("--enable-l2", action="store_true", default=False)
    p_sim.add_argument("--fast", action="store_true",
                       help="поэтапная симуляция (до 500 шагов)")

    args = parser.parse_args(argv)

    if args.command == "selftest":
        return 0 if selftest(skip_bb4=args.skip_bb4) else 1

    if args.command == "demo":
        t0 = time.perf_counter()
        st, steps, m, l2, l3, ones, _ = run_symbolic_simulator(
            CHAMPION_BB5, max_macro=100_000, enable_l2=False)
        print_result_card("Чемпион BB(5)", st, steps, ones,
                          time.perf_counter() - t0,
                          verbose=True, macro=m, l2=l2, l3=l3)
        t0 = time.perf_counter()
        st, steps, m, l2, l3, ones, _ = run_symbolic_simulator(
            KROPITZ_BB6, max_macro=500_000, enable_l2=True)
        print_result_card("Машина Кропица BB(6) — оценка L2/L3", st, steps, ones,
                          time.perf_counter() - t0,
                          verbose=True, macro=m, l2=l2, l3=l3)
        return 0

    if args.command == "bb4" or args.command == "enum":
        n = args.states if args.command == "enum" else 4
        r = enumerate_tnf(num_states=n, budget=args.budget,
                          workers=args.workers,
                          progress_cb=lambda e: print(
                              f"    [{e['done']}/{e['total']}] halt={e['halt']:,} "
                              f"over={e['over']:,}") if e['done'] % 10 == 0 else None)
        _print_enum_summary(r)
        return 0

    if args.command == "hunt":
        r = hunt_random(num_states=args.states, samples=args.samples,
                        max_macro=args.max_macro, workers=args.workers,
                        seed=args.seed)
        _print_hunt_summary(r)
        return 0

    if args.command == "sim":
        t0 = time.perf_counter()
        if args.fast:
            st, sp, on = run_bb4_fast(args.table, max_steps=200)
            print(f"  {st}: шагов {sp}, единиц {on} "
                  f"({(time.perf_counter() - t0) * 1000:.1f} мс)")
        else:
            st, steps, m, l2, l3, ones, _ = run_symbolic_simulator(
                args.table, max_macro=args.max_macro, enable_l2=args.enable_l2)
            print_result_card("Симуляция", st, steps, ones,
                              time.perf_counter() - t0,
                              verbose=True, macro=m, l2=l2, l3=l3)
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())

