"""BB_LAB_FAST — ускоритель и надстройки лаборатории охоты на бобров.

Модуль подключается опционально: GUI и CLI полностью работают и без него
(грациозное падение до numpy/чистого Python). Зависимости необязательны:
  numba  — JIT-компиляция рендера ковра и TNF-перебора;
  pillow — сборка/экспорт PNG-изображений ковра.

Возможности (рекомендации по развитию лаборатории):

  R1  Рендер ковра высокого разрешения. Двухпроходная схема: сначала
      «разведка» границvisited-области машины (без записи ковра), затем
      повторный прогон с окном, отцентрованным на посещённой области.
      Головка рисуется бирюзовым следом поверх клеток — при зуме видны
      отдельные зигзаги. Экспорт PNG в родном разрешении ковра (с
      метаданными машины в tEXt-блоках PNG).

  R2  Метрики «интересности» машин: L1/L2/L3-прыжки символьного
      симулятора, энтропия 2-грамм ковра, число реверсов головки,
      размах ленты. Интегральная оценка позволяет при массовом переборе
      отбирать машины не только по шагам/единицам, но и по «сложности
      геометрии».

  R3  Экспорт/импорт машин в TNF-формате bbchallenge (1RB0LC_…, Z = halt,
      '---' = неопределённый переход): текстовый формат с метаданными,
      валидация, канонизация состояний по первому использованию.

  R4  Numba-версия канонического TNF-перебора: итеративный DFS на
      плоских массивах без словарей и копий таблиц переходов. Алгоритм
      идентичен BB_LAB_FIXED._enum_dfs (каноническое ленивое дерево,
      halt = 1RZ), результаты совпадают с точностью до tie-брейков
      топ-10. Это же ядро является готовым планом порта на Cython/Rust —
      см. «План порта» в конце файла.

  R5  Быстрый фильтр случайной охоты (hunt_fast): батч-ядро с prange
      прогоняет каждую машину до filter_steps шагов (по умолчанию 2000)
      со встроенным доказательным детектором точных циклов (снапшоты
      конфигураций). Статусы: HALT / CYCLE / LIMIT-кандидат. Случайные
      таблицы генерируются векторно (numpy RNG) — миллионы машин за
      секунды; выжившие кандидаты отдаются символьному симулятору ядра.

  R6  Анимация эволюции ковра (экспорт GIF/MP4): кадры роста ковра по
      времени + фаза плавного «видеозума» от общего ковра до зигзагов
      головки. GIF — через Pillow, MP4 — через imageio (опционально).

  R7  Холдауты bbchallenge: разбор частичных TNF-таблиц (переходы '---'
      = неопределённые; честная остановка с флагом, если машина до них
      добралась), функция holdout_metrics — вердикт, шаги/единицы и
      метрики интересности для списков машин с wiki.bbchallenge.org.
"""

import math
import os
import re
import time

try:
    import numpy as np
    HAVE_NUMPY = True
except Exception:                                      # pragma: no cover
    np = None
    HAVE_NUMPY = False                                 # NumPy сломан/не установлен

try:
    import BB_LAB_FIXED as lab
except Exception:                                      # pragma: no cover
    lab = None

NUMBA_ERR = ""        # причина, по которой numba недоступна (для журнала)
try:
    import numba as _numba
    from numba import njit as _njit
    HAVE_NUMBA = True
    NUMBA_VERSION = str(getattr(_numba, "__version__", "?"))
except Exception as _e:                                # pragma: no cover
    HAVE_NUMBA = False
    _njit = None
    NUMBA_VERSION = ""
    NUMBA_ERR = f"{type(_e).__name__}: {_e}"


def numba_status():
    """Диагностика numba для журнала GUI: (доступна, версия, причина)."""
    return HAVE_NUMBA, NUMBA_VERSION, NUMBA_ERR

try:
    from PIL import Image, PngImagePlugin
    HAVE_PIL = True
except Exception:                                      # pragma: no cover
    HAVE_PIL = False


def _jit(**kw):
    """@_jit(...) — njit при наличии numba, иначе декоратор-заглушка."""
    if HAVE_NUMBA:
        kw.setdefault("cache", True)
        kw.setdefault("nogil", True)
        return _njit(**kw)

    def deco(f):
        return f
    return deco


# ═════════════════════════════════════════════════════════════════════════════
#  R1. РЕНДЕР КОВРА (позиция × время) — JIT-ядро + двухпроходная обвязка
# ═════════════════════════════════════════════════════════════════════════════

# палитра ковра (RGB)
CARPET_COLORS = {
    "cell0": (13, 20, 32),      # #0D1420 — пустая клетка
    "cell1": (255, 180, 84),    # #FFB454 — единица
    "head": (79, 195, 247),     # #4FC3F7 — след головки
}

# Палитра состояний для режима «цвет по состояниям»:
# индексы 0..5 — состояния A..F; снимки в состоянии halt (код = halt_state
# = числу состояний машины) рисуются цветом HALT_COLOR (белый).
STATE_COLORS = (
    (255, 85, 85),      # A — красный    #FF5555
    (255, 184, 108),    # B — оранжевый  #FFB86C
    (241, 250, 140),    # C — жёлтый     #F1FA8C
    (80, 250, 123),     # D — зелёный    #50FA7B
    (139, 233, 253),    # E — голубой    #8BE9FD
    (189, 147, 249),    # F — фиолетовый #BD93F9
)
HALT_COLOR = (255, 255, 255)   # снимок в состоянии halt — белый

# Палитра «Научный минимализм» (светлая тема «Бумага»): кремово-бумажный
# фон, графитовые и терракотовые линии — готово к экспорту в статьи.
PAPER_COLORS = {
    "cell0": (247, 245, 240),   # #F7F5F0 — бумага
    "cell1": (186, 74, 44),     # #BA4A2C — терракотовая единица
    "head": (60, 64, 74),       # #3C404A — графитовый след головки
}
PAPER_HALT_COLOR = (155, 28, 52)
PAPER_STATE_COLORS = (
    (178, 34, 52),      # A — тёмно-красный
    (158, 90, 20),      # B — охра
    (94, 84, 16),       # C — тёмно-жёлтый
    (34, 102, 58),      # D — тёмно-зелёный
    (22, 96, 126),      # E — морской
    (92, 62, 142),      # F — слива
)

# stops тепловой карты «посещаемость»: холодный индиго → раскалённый белый
HEAT_STOPS = ((16, 10, 52), (72, 28, 148), (198, 58, 72), (255, 140, 64),
              (255, 244, 214))


def _heat_lut():
    """LUT 256×3 тепловой карты (индего → белый) по узлам HEAT_STOPS."""
    lut = np.zeros((256, 3), np.float64)
    stops = np.array(HEAT_STOPS, np.float64)
    n = len(stops) - 1
    for i in range(256):
        t = i / 255.0
        seg = min(n - 1, int(t * n))
        f = t * n - seg
        lut[i] = stops[seg] * (1.0 - f) + stops[seg + 1] * f
    return lut.astype(np.uint8)


_HEAT_LUT_CACHE = None


def _heat_rgb(visits):
    """Массив посещений → RGB-картинка тепла (логарифмическая шкала).

    Нормировка — с «полом» HEAT_FLOOR=32 посещений: у коротких машин на
    клетку приходится 0–1 посещение (строки-шаги без прореживания), и без
    пола весь ковёр вспыхивал бы раскалённым белым.
    """
    global _HEAT_LUT_CACHE
    if _HEAT_LUT_CACHE is None:
        _HEAT_LUT_CACHE = _heat_lut()
    rows, cols = visits.shape
    img = np.zeros((rows, cols, 3), np.uint8)
    img[:] = HEAT_STOPS[0]
    vmax = float(visits.max())
    if vmax <= 0:
        return img
    denom = math.log1p(max(vmax, HEAT_FLOOR))
    lv = np.log1p(visits.astype(np.float64)) / denom
    idx = np.clip((lv * 255.0).astype(np.int32), 0, 255)
    img[:] = _HEAT_LUT_CACHE[idx]
    return img


HEAT_FLOOR = 32          # нормировочный «пол» посещений (см. _heat_rgb)


@_jit()
def _sim_kernel(w_t, d_t, s_t, halt_state, max_steps, off, span, carpet,
                head_row, head_state, visits):
    """Прогон машины с записью ковра.

    Окно ковра: индекс j соответствует абсолютной позиции ленты j + off.
    Головка стартует в позиции 0 (индекс -off). Если головка выходит за
    окно — честная остановка с флагом overflow (что за окном — неизвестно).
    carpet.shape[0] == 0 — режим «разведки границ» (ковёр не пишется).
    head_state[ri] — состояние машины в момент снимка строки (для режима
    «цвет по состояниям»; head_state.shape[0] == 0 — не записывать).
    Неопределённый переход (s_t[idx] < 0, слот '---') — честная остановка
    с флагом undef.
    visits — int32[rows × span] счётчик посещений головкой каждой клетки
    (тепловая карта); visits.shape[0] == 0 — не считать.

    Возвращает (steps, halted, overflow, lo, hi, rows_written, undef).
    """
    tape = np.zeros(span, np.int8)
    h = -off
    s = 0
    steps = 0
    lo = h
    hi = h
    overflow = 0
    halted = 0
    undef = 0
    rows = carpet.shape[0]
    ri = 0
    last_snap = -1
    if rows > 0:
        spr = (max_steps + rows - 1) // rows          # шагов на строку
        if spr < 1:
            spr = 1
        next_snap = spr
    else:
        spr = 1
        next_snap = 0

    while steps < max_steps:
        if h < 0 or h >= span:
            overflow = 1
            break
        idx = (s << 1) | tape[h]
        ns = s_t[idx]
        if ns < 0:                    # '---': неопределённый переход
            undef = 1
            break
        tape[h] = w_t[idx]
        if visits.shape[0] != 0:
            visits[ri, h] += 1         # тепловая карта: головка была здесь
        if d_t[idx] > 0:
            h += 1
        else:
            h -= 1
        s = ns
        steps += 1
        if h < lo:
            lo = h
        elif h > hi:
            hi = h
        if ns >= halt_state:
            halted = 1
            break
        if steps >= max_steps:
            break
        if rows > 0 and steps == next_snap:
            for j in range(span):
                carpet[ri, j] = tape[j]
            if 0 <= h < span:
                head_row[ri] = h
            else:
                head_row[ri] = -1
            head_state[ri] = s
            ri += 1
            last_snap = steps
            next_snap += spr

    if rows > 0 and ri < rows and steps != last_snap:
        # финальное состояние (halt / overflow / лимит) — в последнюю строку
        for j in range(span):
            carpet[ri, j] = tape[j]
        if 0 <= h < span:
            head_row[ri] = h
        else:
            head_row[ri] = -1
        head_state[ri] = s
        ri += 1
    return steps, halted, overflow, lo, hi, ri, undef


def _rules_to_arrays(table_str):
    """TNF (включая частичные таблицы с '---') → массивы переходов.

    Слот '---' кодируется s_t = -1; ядро _sim_kernel честно останавливается
    с флагом undef, если машина добирается до такого перехода. Для полных
    таблиц семантика совпадает с lab.parse_rules.
    """
    rows = validate_tnf(table_str, allow_partial=True)
    halt_state = len(rows)
    n2 = halt_state * 2
    w_t = np.zeros(n2, np.int16)
    d_t = np.zeros(n2, np.int16)          # 1 = вправо, 0 = влево
    s_t = np.zeros(n2, np.int16)
    for s, row in enumerate(rows):
        for sym in (0, 1):
            i = s * 2 + sym
            ch = row[sym * 3:(sym + 1) * 3]
            if ch == "---":
                s_t[i] = -1
                continue
            w_t[i] = int(ch[0])
            d_t[i] = 1 if ch[1] == "R" else 0
            s_t[i] = halt_state if ch[2] == "Z" else ord(ch[2]) - ord("A")
    return w_t, d_t, s_t, halt_state


def _numpy_err():
    """Сообщение для случаев, когда NumPy недоступен/сломан."""
    return ("NumPy не установлен или сломан (нет скомпилированных модулей "
            "под ваш интерпретатор). Лечение:\n"
            '  py -m pip install --force-reinstall --no-cache-dir "numpy<2.6"')


def render_carpet(table_str, max_steps=200_000, span=None, rows=None,
                  span_cap=3201, heatmap=False):
    """Двухпроходный рендер ковра машины.

    Возвращает словарь:
      carpet — uint8[rows × span] (0/1 — клетки ленты);
      head   — int32[rows] — индекс колонки головки в строке (-1 вне окна);
      steps, halted, overflow — честный итог прогона;
      span, rows_used, lo, hi — геометрия;
      visits — int32[rows × span] счётчик посещений головкой (или None):
               заполняется при heatmap=True, для тепловой карты окраски.
    """
    if lab is None:
        raise RuntimeError("BB_LAB_FIXED не найден")
    if not HAVE_NUMPY:
        raise RuntimeError(_numpy_err())
    max_steps = max(1, int(max_steps))
    w_t, d_t, s_t, halt_state = _rules_to_arrays(table_str)

    # проход 1 — разведка посещённой области (ковёр не пишется)
    big = 2 * max_steps + 32
    empty_c = np.zeros((0, 1), np.uint8)
    empty_h = np.zeros(0, np.int32)
    empty_hs = np.zeros(0, np.int8)
    empty_v = np.zeros((0, 1), np.int32)
    st1 = _sim_kernel(w_t, d_t, s_t, halt_state, max_steps, -(big // 2),
                      big, empty_c, empty_h, empty_hs, empty_v)
    s1, halted1, _o1, lo1, hi1, _r1, _u1 = (int(v) for v in st1)
    lo_abs, hi_abs = lo1 - big // 2, hi1 - big // 2
    vis = hi_abs - lo_abs + 1

    # окно прохода 2 — отцентровано на посещённой области
    if span is None:
        span2 = int(min(span_cap, max(64, vis + 32)))
    else:
        span2 = int(max(16, min(int(span), span_cap)))
    center_abs = (lo_abs + hi_abs) // 2
    off2 = int(center_abs - span2 // 2)

    # машина остановилась раньше лимита? тогда снимки планируем от
    # фактической длины прогона — по строке на шаг, без пустых рядов
    steps_eff = s1 if halted1 else max_steps
    if rows is None:
        if halted1:
            rows2 = max(16, min(3072, s1))
        else:
            rows2 = max_steps if max_steps <= 1200 else min(3072, max(64,
                    max_steps // 40))
    else:
        rows2 = int(max(16, int(rows)))

    carpet = np.zeros((rows2, span2), np.uint8)
    head_row = np.full(rows2, -1, np.int32)
    head_state = np.zeros(rows2, np.int8)
    if heatmap:
        visits2 = np.zeros((rows2, span2), np.int32)
    else:
        visits2 = np.zeros((0, 1), np.int32)
    st2 = _sim_kernel(w_t, d_t, s_t, halt_state, steps_eff, off2, span2,
                      carpet, head_row, head_state, visits2)
    steps2, halted2, overflow, _lo2, _hi2, rows_used, undef2 = \
        (int(v) for v in st2)
    # обрезаем пустые строки (машина могла остановиться раньше лимита)
    if 0 < rows_used < rows2:
        carpet = carpet[:rows_used]
        head_row = head_row[:rows_used]
        head_state = head_state[:rows_used]
        if heatmap:
            visits2 = visits2[:rows_used]
    return {
        "carpet": carpet, "head": head_row, "head_state": head_state,
        "steps": steps2, "halted": bool(halted2), "overflow": bool(overflow),
        "undef": bool(undef2),
        "visits": visits2 if heatmap else None,
        "span": span2, "rows_used": rows_used,
        "lo": lo_abs, "hi": hi_abs, "visited": vis,
        "halt_state": int(halt_state),
        "table": table_str, "max_steps": max_steps,
        "engine": "numba" if HAVE_NUMBA else "numpy",
    }


def _carpet_rgb(carpet, head, head_state, color_states=False,
                halt_code=-1, palette=None, visits=None):
    """Ковёр → numpy RGB-массив (общий код для PNG и анимации R6).

    palette — dict с ключами cell0/cell1/head (светлая тема «Бумага») или
    None (тёмная тема по умолчанию); visits — счётчик посещений: если
    передан, клетки окрашиваются тепловой картой (частота посещений).
    """
    carpet = np.asarray(carpet)
    rows, cols = carpet.shape
    pal0 = CARPET_COLORS["cell0"] if palette is None \
        else palette.get("cell0", CARPET_COLORS["cell0"])
    pal1 = CARPET_COLORS["cell1"] if palette is None \
        else palette.get("cell1", CARPET_COLORS["cell1"])
    palh = CARPET_COLORS["head"] if palette is None \
        else palette.get("head", CARPET_COLORS["head"])
    haltc = HALT_COLOR if palette is None else palette.get(
        "halt", PAPER_HALT_COLOR if palette else HALT_COLOR)
    state_pal = STATE_COLORS if palette is None else palette.get(
        "states", PAPER_STATE_COLORS)
    if visits is not None:
        img = _heat_rgb(np.asarray(visits))
    else:
        img = np.zeros((rows, cols, 3), np.uint8)
        img[carpet == 0] = pal0
        img[carpet == 1] = pal1
    valid = (head >= 0) & (head < cols)
    vr = np.nonzero(valid)[0]
    vc = np.asarray(head)[vr]
    hs = head_state
    if color_states and hs is not None and len(hs) == rows:
        pal = np.array(state_pal, np.uint8)
        st = np.asarray(hs)[vr].astype(np.intp)
        col = pal[np.clip(st, 0, pal.shape[0] - 1)]
        if halt_code >= 0:
            col = np.where((st == halt_code)[:, None],
                           np.array(haltc, np.uint8), col)
        img[vr, vc] = col
    else:
        img[vr, vc] = palh
    return img


def carpet_to_image(res, upscale=1, color_states=False, palette=None,
                    heat=False):
    """Ковёр → PIL RGB-изображение.

    color_states=False — след головки одним цветом; True — по состояниям
    A..F. palette — светлая палитра «Бумага» (dict) или None (тёмная).
    heat=True — тепловая карта по частоте посещений (нужен res["visits"],
    т.е. рендер с heatmap=True).
    """
    if not HAVE_NUMPY:
        raise RuntimeError(_numpy_err())
    if not HAVE_PIL:
        raise RuntimeError("Pillow не установлен: pip install pillow")
    visits = res.get("visits") if heat else None
    img = _carpet_rgb(res["carpet"], res["head"], res.get("head_state"),
                      color_states=color_states,
                      halt_code=int(res.get("halt_state", -1)),
                      palette=palette, visits=visits)
    pil = Image.fromarray(img)
    up = max(1, int(upscale))
    if up > 1:
        pil = pil.resize((pil.width * up, pil.height * up), Image.NEAREST)
    return pil


MAX_PNG_PIXELS = 64_000_000   # предохранитель: выходной PNG не выше ~64 Мп


def crop_res(res, margin=2):
    """Обрезать пустые поля ковра до посещённой области (+margin клеток).

    Посещённые колонки — те, где есть единица ленты ИЛИ где бывала
    головка (след головки тоже изображение). Возвращает неглубокую копию
    res с урезанными carpet/head и пересчитанным span; строки не трогаются.
    Полезно для узких машин вроде чемпиона BB(4): из окна 64 колонки
    реально используется ~14, остальное — тёмный фон.
    """
    carpet = np.asarray(res["carpet"])
    head = np.asarray(res["head"])
    rows, cols = carpet.shape
    used = (carpet == 1).any(axis=0)
    if head.size == rows:
        valid = (head >= 0) & (head < cols)
        if valid.any():
            used[head[valid]] = True
    idx = np.nonzero(used)[0]
    out = dict(res)
    if idx.size == 0:                 # совсем пустой ковёр — нечего кропить
        return out
    m = max(0, int(margin))
    c0 = max(0, int(idx.min()) - m)
    c1 = min(cols, int(idx.max()) + m + 1)
    out["carpet"] = carpet[:, c0:c1].copy()
    out["head"] = (head - c0).astype(np.int32)
    out["span"] = c1 - c0
    out["cropped"] = True
    out["cropped_cols"] = (int(c0), int(c1))
    return out


def export_carpet_png(res, path, upscale=1, note="", color_states=False,
                      crop=False, palette=None, heat=False):
    """Экспорт ковра в PNG с целочисленным масштабом и метаданными в tEXt.

    upscale — во сколько раз увеличить пиксели (NEAREST, без размытия);
    при очень большом ковре множитель автоматически урезается до бюджета
    ~64 Мп выходной картинки (MAX_PNG_PIXELS).
    crop=True — обрезать пустые поля до посещённой области (+2 клетки
    запаса) через crop_res: PNG получается плотным, без тёмных краёв.

    Возвращает (ширина, высота, использованный масштаб).
    """
    if not HAVE_NUMPY:
        raise RuntimeError(_numpy_err())
    if not HAVE_PIL:
        raise RuntimeError("Pillow не установлен: pip install pillow")
    src = crop_res(res, margin=2) if crop else res
    base_w = int(src["carpet"].shape[1])
    base_h = int(src["carpet"].shape[0])
    up = max(1, int(upscale))
    budget = max(1, MAX_PNG_PIXELS // max(1, base_w * base_h))
    up_used = max(1, min(up, int(math.isqrt(budget))))
    pil = carpet_to_image(src, upscale=up_used, color_states=color_states,
                          palette=palette, heat=heat)
    info = PngImagePlugin.PngInfo()
    info.add_text("Software", "BB_LAB (BB_LAB_FAST.render_carpet)")
    info.add_text("machine", res.get("table", ""))
    info.add_text("steps", str(res.get("steps", "")))
    info.add_text("max_steps", str(res.get("max_steps", "")))
    info.add_text("span", str(res.get("span", "")))
    info.add_text("halted", str(res.get("halted", False)))
    info.add_text("overflow", str(res.get("overflow", False)))
    info.add_text("color_mode",
                  "heat visits" if heat else
                  ("states A..F" if color_states else "binary"))
    info.add_text("upscale", f"x{up_used}"
                  if up_used > 1 else "1 (native)")
    if crop:
        cc = src.get("cropped_cols")
        info.add_text("crop", f"cols {cc[0]}..{cc[1] - 1} of {res['span']}"
                      if cc else "requested (empty carpet)")
    if note:
        info.add_text("Comment", note)
    pil.save(path, "PNG", pnginfo=info)
    return pil.size[0], pil.size[1], up_used


# ═════════════════════════════════════════════════════════════════════════════
#  R2. МЕТРИКИ «ИНТЕРЕСНОСТИ» МАШИН (геометрия ковра)
# ═════════════════════════════════════════════════════════════════════════════

def probe_head(table_str, max_steps=20000):
    """Пошаговая разведка головки (чистый Python, ≤ десятки тысяч шагов).

    Возвращает (head: int32-массив позиций, halted_at, ones, tape).
    """
    rules, halt_state = lab.parse_rules(table_str)
    tape = {0: 0}
    h = 0
    s = 0
    ones = 0
    halted_at = -1
    head = np.empty(max_steps + 1, np.int32)
    t = 0
    while t < max_steps:
        head[t] = h
        sym = tape.get(h, 0)
        r = rules.get((s, sym))
        if r is None:
            break
        w, d, ns = r
        tape[h] = w
        ones += w - sym
        h += d
        s = ns
        t += 1
        if ns >= halt_state:
            halted_at = t
            break
    head[t] = h
    return head[:t + 1], halted_at, ones, tape


def carpet_entropy(carpet):
    """Энтропия 2-грамм ковра (0..1): 0 — пусто, ~1 — структурно насыщен."""
    a = carpet.astype(np.int64)
    if a.shape[1] < 2 or a.size == 0:
        return 0.0
    pairs = a[:, :-1] * 2 + a[:, 1:]
    counts = np.bincount(pairs.ravel(), minlength=4)[:4].astype(np.float64)
    total = counts.sum()
    if total <= 0:
        return 0.0
    p = counts / total
    nz = p[p > 0]
    h = float(-(nz * np.log2(nz)).sum())
    return h / 2.0                       # максимум 2 бита на пару клеток


def interest_score(m):
    """Интегральная оценка «сложности геометрии» машины.

    Вес:  L3-прыжки ×12, L2-прыжки ×4, энтропия ковра ×8,
          нормированные реверсы головки ×3, шаги (до 100 000) /20 000,
          размах ленты (до 4000) ×2.
    """
    l2 = float(m.get("l2") or 0)
    l3 = float(m.get("l3") or 0)
    ent = float(m.get("entropy") or 0.0)
    rev = min(float(m.get("rev_rate") or 0.0), 900.0) / 900.0
    steps = float(m.get("steps") or 0)
    span = min(float(m.get("span_probe") or 0), 4000.0) / 4000.0
    return round(4.0 * l2 + 12.0 * l3 + 8.0 * ent + 3.0 * rev
                 + min(steps, 100_000.0) / 20_000.0 + 2.0 * span, 1)


def interest_metrics(table_str, max_macro=4000, probe_steps=20000):
    """Полный набор метрик «интересности» одной машины.

    status/steps/ones/l1_macro/l2/l3 — из символьного симулятора ядра;
    reversals/rev_rate — реверсы головки на пошаговой разведке;
    entropy/density — по мини-ковру разведки; span_probe — размах ленты.
    """
    out = {"table": table_str}
    st, steps, macro, l2, l3, ones, _tr = lab.run_symbolic_simulator(
        table_str, max_macro=max_macro, enable_l2=True)
    out["status"] = st
    out["steps"] = steps.exact if steps.is_exact() else None
    out["ones"] = ones.exact if ones.is_exact() else None
    out["l1_macro"] = macro
    out["l2"] = int(l2)
    out["l3"] = int(l3)

    head, halted_at, _p_ones, _tape = probe_head(table_str, probe_steps)
    rev = 0
    if len(head) > 2:
        dh = np.diff(head.astype(np.int64))
        dh = dh[dh != 0]
        if len(dh) > 1:
            rev = int(np.count_nonzero(dh[1:] * dh[:-1] < 0))
    res = render_carpet(table_str, max_steps=min(int(probe_steps), 20000),
                        span_cap=521)
    out["reversals"] = rev
    out["rev_rate"] = rev / max(1.0, (len(head) - 1) / 1000.0)
    out["span_probe"] = int(head.max() - head.min() + 1)
    out["entropy"] = carpet_entropy(res["carpet"])
    out["density"] = float((res["carpet"] == 1).mean())
    out["probe_steps"] = int(len(head) - 1)
    out["probe_halted"] = halted_at >= 0
    out["score"] = interest_score(out)
    return out


def rank_interest(tables, max_macro=4000, probe_steps=20000):
    """Метрики списка машин, отсортированные по «интересности»."""
    rows = [interest_metrics(t, max_macro=max_macro, probe_steps=probe_steps)
            for t in tables]
    rows.sort(key=lambda m: (m.get("score") if m.get("score") is not None
                             else -1), reverse=True)
    return rows


# ═════════════════════════════════════════════════════════════════════════════
#  R3. TNF-ЭКСПОРТ / ИМПОРТ (формат bbchallenge: 1RB0LC_…, Z = halt)
# ═════════════════════════════════════════════════════════════════════════════

def normalize_tnf(table_str):
    """Нормализация записи: пробелы, регистр, 'H' → 'Z'."""
    s = " ".join(str(table_str).split()).strip().strip("'\"")
    return s.upper().replace("H", "Z")


def _valid_chunk(ch):
    if len(ch) != 3:
        return False
    if ch == "---":
        return True
    return ch[0] in "01" and ch[1] in "LR" and "A" <= ch[2] <= "Z"


def validate_tnf(table_str, allow_partial=True):
    """Валидация таблицы (в отличие от ядра допускает '---').

    Возвращает список строк таблицы; бросает ValueError с понятным текстом.
    """
    rows = normalize_tnf(table_str).split("_")
    if not rows or not all(rows):
        raise ValueError("пустая таблица")
    n = len(rows)
    for i, row in enumerate(rows):
        if len(row) != 6:
            raise ValueError(f"строка {i}: длина {len(row)} ≠ 6")
        for c in (row[:3], row[3:]):
            if not _valid_chunk(c):
                raise ValueError(f"строка {i}: неверный переход '{c}'")
            if c != "---":
                if c[2] != "Z" and (ord(c[2]) - ord("A")) >= n:
                    raise ValueError(f"строка {i}: состояние '{c[2]}' вне "
                                     f"диапазона {n} состояний")
        if not allow_partial and "---" in row:
            raise ValueError(f"строка {i}: частичная таблица не допускается")
    return rows


def table_is_partial(table_str):
    return "---" in normalize_tnf(table_str)


def canonicalize_tnf(table_str):
    """Канонизация: перенумерация состояний по первому использованию.

    Возвращает (таблица, mapping {старое→новое}, список примечаний).
    Поведение машины не меняется (переименованы только буквы состояний).
    """
    rows = validate_tnf(table_str, allow_partial=True)
    n = len(rows)
    trans = {}
    for s, row in enumerate(rows):
        for sym in (0, 1):
            ch = row[sym * 3:(sym + 1) * 3]
            if ch == "---":
                continue
            w = int(ch[0])
            d = 1 if ch[1] == "R" else -1
            ns = n if ch[2] == "Z" else ord(ch[2]) - ord("A")
            trans[(s, sym)] = (w, d, ns)

    mapping = {0: 0}
    order = [0]
    i = 0
    while i < len(order):
        s_old = order[i]
        i += 1
        for sym in (0, 1):
            t = trans.get((s_old, sym))
            if t is None or t[2] >= n:
                continue
            if t[2] not in mapping:
                mapping[t[2]] = len(mapping)
                order.append(t[2])
    unreachable = [s for s in range(n) if s not in mapping]
    for s in unreachable:
        mapping[s] = len(mapping)

    notes = []
    if any(mapping[s] != s for s in range(n)):
        notes.append("состояния перенумерованы по первому использованию "
                     "(канонический порядок TNF)")
    if unreachable:
        notes.append("недостижимые состояния: "
                     + ", ".join(chr(65 + s) for s in unreachable))
    ch00 = rows[0][:3]
    if ch00 != "---" and not (ch00[0] == "1" and ch00[1] == "R"):
        notes.append("переход (A, 0) не 1R? — строгая TNF-конвенция "
                     "bbchallenge требует, чтобы первая запись была 1RB")
    if table_is_partial(table_str):
        notes.append("частичная таблица: '---' — неопределённые переходы "
                     "(канонический префикс TNF-дерева)")

    inv = {v: k for k, v in mapping.items()}
    new_rows = []
    for new_s in range(n):
        old_s = inv[new_s]
        row = ""
        for sym in (0, 1):
            t = trans.get((old_s, sym))
            if t is None:
                row += "---"
            else:
                w, d, ns = t
                nsl = "Z" if ns >= n else chr(65 + mapping[ns])
                row += f"{w}{'R' if d == 1 else 'L'}{nsl}"
        new_rows.append(row)
    return "_".join(new_rows), mapping, notes


def tnf_export_text(table_str, name="", steps=None, ones=None, verdict="",
                    origin=""):
    """Машина + метаданные → текстовый блок для обмена/архива."""
    tbl = normalize_tnf(table_str)
    validate_tnf(tbl, allow_partial=True)
    lines = [
        "# BB_LAB TNF export v1 — машина Тьюринга в TNF-нотации",
        "# нотация: wiki.bbchallenge.org (1RB0LC_…; Z = halt; '---' = нет перехода)",
        f"# name: {name or 'без имени'}",
        f"# date: {time.strftime('%Y-%m-%d %H:%M')}",
    ]
    if steps is not None:
        lines.append(f"# steps: {steps}")
    if ones is not None:
        lines.append(f"# ones: {ones}")
    if verdict:
        lines.append(f"# verdict: {verdict}")
    if origin:
        lines.append(f"# origin: {origin}")
    lines.append(tbl)
    return "\n".join(lines) + "\n"


def tnf_import_text(text):
    """Извлечение всех корректных таблиц из произвольного текста.

    Понимает комментарии (# …), префиксы «machine: …», «таблица: …» и
    «голые» строки таблиц. Возвращает список (таблица, номер строки).
    """
    found = []
    for ln, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        cand = line.split(":", 1)[1].strip() if ":" in line else line
        cand = normalize_tnf(cand)
        if not re.fullmatch(r"[01A-Z\-_]+", cand):
            continue
        try:
            rows = validate_tnf(cand, allow_partial=True)
        except ValueError:
            continue
        found.append((cand, ln))
    if not found:
        raise ValueError("в тексте не найдено ни одной корректной таблицы "
                         "(ожидается вид 1RB0LC_…)")
    return found


# ═════════════════════════════════════════════════════════════════════════════
#  R4. NUMBA-ВЕРСИЯ КАНОНИЧЕСКОГО TNF-ПЕРЕБОРА (итеративный DFS на массивах)
# ═════════════════════════════════════════════════════════════════════════════
#
# Кодировка перехода (int16):  бит 0 — записываемый символ,
#                              бит 1 — направление (1 = R, 0 = L),
#                              биты 2+ — следующее состояние (num_states = halt).
# -1 — неопределённый переход (точка ветвления).
#
# Алгоритм 1:1 повторяет BB_LAB_FIXED._enum_dfs: каноническое ленивое дерево,
# ветвление на неопределённом переходе, цели — посещённые состояния или
# следующее неиспользованное, halt-переходы только 1RZ; лист = halt или
# превышение бюджета шагов. Лента общая вдоль пути DFS с журналом откатов;
# вместо копий словарей переходов — журнал определений слотов (каждый слот
# по пути определяется один раз и всегда из -1, поэтому откат = сброс в -1).
#
# ── ПЛАН ПОРТА НА CYTHON/RUST (рекомендация «защита от узких мест») ──────────
# Ядро написано так, чтобы переноситься дословно:
#   int16 T[2n]           — таблица переходов (кодировка выше);
#   int8  tape[2B+16]     — лента (центр B+8);
#   стеки кадров: s, sym, h, steps, lo, hi, k, mark_u, mark_t, opt, n_opts;
#   журналы: pos[], sym[] (лента), slot[] (переходы; откат всегда в -1);
#   топ-10: (steps, ones, desc[2n]).
# На Cython — pure-mode cdef-классы или @cython.boundscheck(False)/wraparound
# (False) на том же цикле; на Rust — struct Machine + Vec<Frame>; ожидаемый
# прирост к этой numba-версии — 1.5–3× (numba уже снимает основную накладку),
# к исходному словарному Python — 20–40×.

UNDEF = -1


@_jit()
def _top_try(tsteps, tones, tdesc, steps, ones, T):
    """Вставка (steps, ones, T) в топ-10 (строго больше — вставляем)."""
    n = tsteps.shape[0]
    slots = tdesc.shape[1]
    i = 0
    while i < n and tsteps[i] >= 0 and (tsteps[i] > steps
                                        or (tsteps[i] == steps
                                            and tones[i] >= ones)):
        i += 1
    if i >= n:
        return
    j = n - 1
    while j > i:
        tsteps[j] = tsteps[j - 1]
        tones[j] = tones[j - 1]
        for c in range(slots):
            tdesc[j, c] = tdesc[j - 1, c]
        j -= 1
    tsteps[i] = steps
    tones[i] = ones
    for c in range(slots):
        tdesc[i, c] = T[c]


@_jit()
def _undo_tape(tape, u_pos, u_sym, utp, mark):
    """Откат записей ленты к отметке (в обратном порядке — значениями)."""
    while utp > mark:
        utp -= 1
        tape[u_pos[utp]] = u_sym[utp]
    return utp


@_jit()
def _undo_trans(T, t_slot, utt, mark):
    """Откат определений переходов к отметке (каждый слот определялся из -1)."""
    while utt > mark:
        utt -= 1
        T[t_slot[utt]] = UNDEF
    return utt


@_jit()
def _enum_kernel(T, num_states, budget, out_cnt, tsteps, tones, tdesc,
                 cancel_flag):
    """Итеративный DFS канонического ленивого TNF-дерева одного семени.

    T — int16[2n] с кодами переходов семени (мутируется; копия снаружи);
    out_cnt — int64[4]: halt, over, sim, cancelled.
    tsteps/tones — int64[10] (init -1); tdesc — int16[10 × 2n] (init -1).
    """
    slots = num_states * 2
    tape = np.zeros(budget * 2 + 16, np.int8)
    center = budget + 8

    max_depth = slots + 4
    f_s = np.zeros(max_depth, np.int64)
    f_sym = np.zeros(max_depth, np.int64)
    f_h = np.zeros(max_depth, np.int64)
    f_steps = np.zeros(max_depth, np.int64)
    f_lo = np.zeros(max_depth, np.int64)
    f_hi = np.zeros(max_depth, np.int64)
    f_k = np.zeros(max_depth, np.int64)
    f_mark_u = np.zeros(max_depth, np.int64)
    f_mark_t = np.zeros(max_depth, np.int64)
    f_nc = np.zeros(max_depth, np.int64)
    f_nopts = np.zeros(max_depth, np.int64)
    f_opt = np.zeros(max_depth, np.int64)

    u_pos = np.zeros(2 * budget + 64, np.int64)  # журнал ленты: позиции
    u_sym = np.zeros(2 * budget + 64, np.int8)   #             старые символы
    t_slot = np.zeros(slots * 4 + 8, np.int64)   # журнал переходов: слоты

    utp = 0
    utt = 0
    fp = 0
    halt = 0
    over = 0
    sim = 0
    done = 0

    h = center
    s = 0
    steps = 0
    lo = center
    hi = center
    k = 1                                        # посещены состояния 0..k-1

    while not done:
        # ── фаза запуска: ведём машину до точки ветвления или листа ──
        branch = 0
        while True:
            sym = tape[h]
            code = T[s * 2 + sym]
            if code < 0:
                branch = 1
                break
            w = code & 1
            ns = code >> 2
            u_pos[utp] = h
            u_sym[utp] = sym
            utp += 1
            tape[h] = w
            if (code >> 1) & 1 == 1:
                h += 1
            else:
                h -= 1
            s = ns
            steps += 1
            if h < lo:
                lo = h
            elif h > hi:
                hi = h
            if ns >= num_states:
                halt += 1
                sim += 1
                ones = 0
                for j in range(lo, hi + 1):
                    if tape[j]:
                        ones += 1
                _top_try(tsteps, tones, tdesc, steps, ones, T)
                if cancel_flag[0] != 0:
                    out_cnt[3] = 1
                    return
                break
            if steps >= budget:
                over += 1
                sim += 1
                if cancel_flag[0] != 0:
                    out_cnt[3] = 1
                    return
                break
            if ns == k:
                k += 1

        if branch == 0:
            # лист: вернуться в цикл вариантов верхнего кадра
            if fp == 0:
                done = 1
                break
        else:
            # точка ветвления: сохранить кадр
            f_s[fp] = s
            f_sym[fp] = sym
            f_h[fp] = h
            f_steps[fp] = steps
            f_lo[fp] = lo
            f_hi[fp] = hi
            f_k[fp] = k
            f_mark_u[fp] = utp
            f_mark_t[fp] = utt
            n_c = k + (1 if k < num_states else 0)
            f_nc[fp] = n_c
            f_nopts[fp] = 4 * n_c + 1            # +1 — вариант halt (1RZ)
            f_opt[fp] = 0
            fp += 1
            if fp >= max_depth:
                out_cnt[3] = 1
                return

        # ── цикл вариантов верхнего кадра ──
        while fp > 0:
            fi = fp - 1
            opt = f_opt[fi]
            if opt >= f_nopts[fi]:
                # варианты исчерпаны: откат поддерева и снятие кадра
                utp = _undo_tape(tape, u_pos, u_sym, utp, f_mark_u[fi])
                utt = _undo_trans(T, t_slot, utt, f_mark_t[fi])
                fp -= 1
                continue
            f_opt[fi] = opt + 1
            # откат журналов к отметке кадра — стирает предыдущий вариант;
            # записи самого запуска до точки ветвления (ниже отметки) остаются
            utp = _undo_tape(tape, u_pos, u_sym, utp, f_mark_u[fi])
            utt = _undo_trans(T, t_slot, utt, f_mark_t[fi])
            s_b = f_s[fi]
            sym_b = f_sym[fi]
            h_b = f_h[fi]
            steps_b = f_steps[fi]
            lo_b = f_lo[fi]
            hi_b = f_hi[fi]
            k_b = f_k[fi]
            n_c = f_nc[fi]
            slot = s_b * 2 + sym_b
            t_slot[utt] = slot
            utt += 1
            if opt < 4 * n_c:
                ns_i = opt % n_c
                rem = opt // n_c
                d_bit = 1 if (rem % 2) == 0 else 0    # 1 = R
                w = rem // 2
                ns = ns_i if ns_i < k_b else k_b
                T[slot] = w | (d_bit << 1) | (ns << 2)
                if ns >= num_states:
                    # halt-лист без рекурсии: записать 1R и посчитать
                    u_pos[utp] = h_b
                    u_sym[utp] = sym_b
                    utp += 1
                    tape[h_b] = w
                    halt += 1
                    sim += 1
                    ones = 0
                    for j in range(lo_b, hi_b + 1):
                        if tape[j]:
                            ones += 1
                    _top_try(tsteps, tones, tdesc, steps_b + 1, ones, T)
                    utp = _undo_tape(tape, u_pos, u_sym, utp, f_mark_u[fi])
                    if cancel_flag[0] != 0:
                        out_cnt[3] = 1
                        return
                else:
                    # непомеченный вариант: запись на ленте + запуск потомка
                    u_pos[utp] = h_b
                    u_sym[utp] = sym_b
                    utp += 1
                    tape[h_b] = w
                    if d_bit == 1:
                        h = h_b + 1
                    else:
                        h = h_b - 1
                    s = ns
                    steps = steps_b + 1
                    if h < lo_b:
                        lo = h
                    else:
                        lo = lo_b
                    if h > hi_b:
                        hi = h
                    else:
                        hi = hi_b
                    k = k_b + (1 if ns == k_b else 0)
                    break                              # → фаза запуска
            else:
                # вариант halt (1, R, halt)
                T[slot] = 1 | (1 << 1) | (num_states << 2)
                u_pos[utp] = h_b
                u_sym[utp] = sym_b
                utp += 1
                tape[h_b] = 1
                halt += 1
                sim += 1
                ones = 0
                for j in range(lo_b, hi_b + 1):
                    if tape[j]:
                        ones += 1
                _top_try(tsteps, tones, tdesc, steps_b + 1, ones, T)
                utp = _undo_tape(tape, u_pos, u_sym, utp, f_mark_u[fi])
                if cancel_flag[0] != 0:
                    out_cnt[3] = 1
                    return

        if fp == 0:
            # все кадры исчерпаны — дерево семени обойдено полностью
            done = 1

    out_cnt[0] = halt
    out_cnt[1] = over
    out_cnt[2] = sim


def _table_from_desc(desc, num_states):
    """Восстановление таблицы из дескриптора слотов (−1 = '---')."""
    trans = {}
    for slot in range(num_states * 2):
        c = int(desc[slot])
        if c < 0:
            continue
        w = c & 1
        d = 1 if ((c >> 1) & 1) == 1 else -1
        ns = c >> 2
        trans[(slot // 2, slot % 2)] = (w, d,
                                        "H" if ns >= num_states else ns)
    return lab._tnf_table_str(trans, num_states)


def enum_tnf_fast(num_states=4, budget=None, workers=None, progress_cb=None,
                  cancel_event=None):
    """Канонический TNF-перебор на Numba-ядре (потоки + nogil).

    Возвращает тот же словарь, что lab.enumerate_tnf. При отсутствии numba
    прозрачно делегирует в lab.enumerate_tnf (чистый Python).
    """
    if budget is None:
        budget = lab.TNF_BUDGET
    if not HAVE_NUMBA:
        return lab.enumerate_tnf(num_states=num_states, budget=budget,
                                 workers=workers, progress_cb=progress_cb,
                                 cancel_event=cancel_event)

    from concurrent.futures import ThreadPoolExecutor, as_completed

    t0 = time.perf_counter()
    workers = workers or os.cpu_count() or 4
    split_target = max(16, workers * 16)

    out = {"halt": 0, "over": 0, "sim": 0, "top": []}
    seeds, out = lab._enum_expand(num_states, budget, split_target, out,
                                  cancel_event)

    flag = np.zeros(1, np.int32)

    def run_seed(seed_trans):
        T = np.full(num_states * 2, UNDEF, np.int16)
        for (s, sym), (w, d, ns) in seed_trans.items():
            ns_i = num_states if ns == "H" else ns
            T[s * 2 + sym] = w | ((1 if d == 1 else 0) << 1) | (ns_i << 2)
        cnt = np.zeros(4, np.int64)
        ts = np.full(10, -1, np.int64)
        to = np.full(10, -1, np.int64)
        td = np.full((10, num_states * 2), UNDEF, np.int16)
        _enum_kernel(T, num_states, budget, cnt, ts, to, td, flag)
        tops = []
        for i in range(10):
            if ts[i] >= 0:
                tops.append((int(ts[i]), int(to[i]),
                             _table_from_desc(td[i], num_states)))
        return cnt, tops

    cancelled = False
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(run_seed, seed) for seed in seeds]
        done = 0
        try:
            for fut in as_completed(futs):
                cnt, tops = fut.result()
                out["halt"] += int(cnt[0])
                out["over"] += int(cnt[1])
                out["sim"] += int(cnt[2])
                if tops:
                    out["top"] = sorted(out["top"] + tops,
                                        reverse=True)[:10]
                done += 1
                if progress_cb is not None:
                    d = lab._enum_progress(done, len(seeds), out,
                                           num_states, budget)
                    # метка времени воркера: UI-график скорости строится
                    # по ней и не зависит от подвисаний интерфейса
                    d["elapsed"] = time.perf_counter() - t0
                    progress_cb(d)
                if cancel_event is not None and cancel_event.is_set():
                    flag[0] = 1
                    cancelled = True
                    break
        finally:
            for f in futs:
                f.cancel()

    elapsed = time.perf_counter() - t0
    halt, over = out["halt"], out["over"]
    return {
        "num_states": num_states, "budget": budget,
        "halt": halt, "over": over, "total": halt + over,
        "elapsed": elapsed, "speed": int((halt + over) / max(elapsed, 1e-9)),
        "champion": (out["top"][0] if out["top"] else None),
        "top": out["top"][:10],
        "cancelled": cancelled, "seeds": len(seeds),
        "workers": workers, "engine": "numba",
    }


def warmup_jit():
    """Фоновый прогрев JIT-ядер при старте GUI.

    Компилирует рендер-ядро (мини-рендер чемпиона BB(4)), ядро перебора
    (холостой прогон num_states=2, budget=10) и батч-ядро фильтра охоты
    (R5, 32 машины по 60 шагов) — чтобы первый пользовательский рендер,
    перебор и охота стартовали мгновенно.

    Возвращает (res|None, строка-статус) — GUI показывает ковёр чемпиона
    и пишет статус в журнал.
    """
    if not HAVE_NUMBA:
        return None, "numba off"
    try:
        res = None
        if lab is not None:
            res = render_carpet(lab.CHAMPION_BB4, max_steps=200)
        enum_tnf_fast(num_states=2, budget=10, workers=1)
        # прогрев батч-ядра охоты (R5): крошечный холостой прогон
        _w = np.zeros((32, 4), np.int16)
        _d = np.ones((32, 4), np.int16)
        _s = np.zeros((32, 4), np.int16)
        _o = np.zeros((32, 3), np.int64)
        _hunt_batch_kernel(_w, _d, _s, 2, 60, 8, 4, _o)
        return res, "render+enum+hunt JIT ready"
    except Exception as exc:                       # pragma: no cover
        return None, f"warmup failed: {type(exc).__name__}: {exc}"


# ═════════════════════════════════════════════════════════════════════════════
#  R5. БЫСТРЫЙ ФИЛЬТР СЛУЧАЙНОЙ ОХОТЫ (numba prange, батч машин)
# ═════════════════════════════════════════════════════════════════════════════
#
# Случайные таблицы генерируются векторно (numpy RNG) и прогоняются
# батч-ядром: каждая машина — до filter_steps шагов (по умолчанию 2000)
# со встроенными доказательными детекторами циклов. Раз в snap_every
# шагов снимается снапшот конфигурации (состояние, головка, посещённое
# окно ленты); сравнение со свежими снапшотами доказывает:
#   точный цикл      — конфигурация повторилась в точности;
#   сдвиговый цикл   — конфигурация повторилась со сдвигом головки на
#                      постоянный delta (машина «дрейфует» по ленте) —
#                      это доказательство бесконечности (translated
#                      cycler, как в симуляторе ядра).
# Статусы: 0 = HALT, 1 = CYCLE (точный), 3 = CYCLE_TRANSLATED (сдвиговый),
#   2 = LIMIT (не остановилась, циклов не доказано — «кандидат»).
# Кандидаты редки (для случайных машин — доли процента) и могут быть
# переданы символьному симулятору ядра для доказательного разбора.

try:
    from numba import prange as _prange
except Exception:                                  # pragma: no cover
    _prange = None


def _jit_par(**kw):
    """@_jit_par(...) — njit(parallel=True) при наличии numba, иначе заглушка."""
    if HAVE_NUMBA and _prange is not None:
        kw.setdefault("cache", True)
        kw.setdefault("nogil", True)
        kw.setdefault("parallel", True)
        return _njit(**kw)

    def deco(f):
        return f
    return deco


@_jit_par()
def _hunt_batch_kernel(W, D, S, num_states, max_steps, snap_every,
                       snap_depth, out):
    """Батч-симуляция случайных машин с детектором точных циклов.

    W/D/S — int16[batch × 2n] переходов (write / направление / след-
    состояние; ns == num_states — halt); out — int64[batch × 3]:
    статус, шагов, единиц. Лента машины: окно 2*max_steps+16, головка
    стартует в центре — выход за окно невозможен (|h| ≤ max_steps).
    """
    batch = W.shape[0]
    span = 2 * max_steps + 16
    center = max_steps + 8
    for i in _prange(batch):
        tape = np.zeros(span, np.int8)
        snap_tape = np.zeros((snap_depth, span), np.int8)
        snap_h = np.full(snap_depth, -1, np.int64)
        snap_s = np.full(snap_depth, -1, np.int64)
        snap_lo = np.zeros(snap_depth, np.int64)
        snap_hi = np.zeros(snap_depth, np.int64)
        h = center
        lo = center
        hi = center
        s = 0
        steps = 0
        ones = 0
        status = 2                                 # LIMIT — по умолчанию
        nsnaps = 0
        wi = 0                                     # кольцевой указатель
        while steps < max_steps:
            sym = tape[h]
            idx = (s << 1) | sym
            ns = S[i, idx]
            w = W[i, idx]
            tape[h] = w
            ones += w - sym
            if D[i, idx] > 0:
                h += 1
            else:
                h -= 1
            s = ns
            steps += 1
            if h < lo:
                lo = h
            elif h > hi:
                hi = h
            if s >= num_states:
                status = 0                         # HALT
                break
            if steps % snap_every == 0 and steps < max_steps:
                # доказательные детекторы циклов: сравнение со снапшотами
                # (достаточно посещённого окна текущего момента — вне него
                # лента обеих конфигураций нулевая, посещённая область
                # только растёт); delta = сдвиг головки между снапшотами:
                #   delta == 0 — точный цикл, delta != 0 — сдвиговый
                cyc = 0
                tc = 0
                nk = nsnaps
                if nk > snap_depth:
                    nk = snap_depth          # кольцо уже переполнено
                # сдвиговое сравнение — только против ДВУХ ключевых
                # кандидатов кольца: самого свежего (короткий интервал)
                # и самого старого (длинный интервал) — этого достаточно,
                # чтобы ловить равномерный дрейф, и в 8 раз дешевле
                prev_k = (wi - 1) % snap_depth if nsnaps > 0 else 0
                old_k = wi if nsnaps >= snap_depth else 0
                for k in range(nk):
                    if snap_s[k] != s:
                        continue
                    delta = h - snap_h[k]
                    if delta != 0 and k != prev_k and k != old_k:
                        continue
                    jmin = lo
                    if snap_lo[k] + delta < jmin:
                        jmin = snap_lo[k] + delta
                    jmax = hi
                    if snap_hi[k] + delta > jmax:
                        jmax = snap_hi[k] + delta
                    same = 1
                    # сравнение справа налево: у дрейфующих не-циклов
                    # расхождение почти всегда на правом фронте —
                    # ранний выход без прохода всего окна
                    for j in range(jmax, jmin - 1, -1):
                        pv = 0
                        pj = j - delta
                        if pj >= snap_lo[k] and pj <= snap_hi[k]:
                            pv = snap_tape[k, pj]
                        cv = 0
                        if j >= lo and j <= hi:
                            cv = tape[j]
                        if pv != cv:
                            same = 0
                            break
                    if same == 1:
                        if delta == 0:
                            cyc = 1       # точное повторение конфигурации
                        else:
                            tc = 1        # конфигурация повторилась со сдвигом
                        break
                if cyc == 1:
                    status = 1                     # CYCLE — доказано
                    break
                if tc == 1:
                    status = 3                     # CYCLE_TRANSLATED — доказано
                    break
                for j in range(lo, hi + 1):
                    snap_tape[wi, j] = tape[j]
                snap_h[wi] = h
                snap_s[wi] = s
                snap_lo[wi] = lo
                snap_hi[wi] = hi
                wi += 1
                if wi >= snap_depth:
                    wi = 0
                nsnaps += 1
        out[i, 0] = status
        out[i, 1] = steps
        out[i, 2] = ones


def _table_from_arrays(w_row, d_row, s_row, num_states):
    """Восстановление строки таблицы из массивов переходов одной машины."""
    parts = []
    row = ""
    for slot in range(2 * num_states):
        ns = int(s_row[slot])
        row += (f"{int(w_row[slot])}"
                f"{'R' if d_row[slot] > 0 else 'L'}"
                + (chr(65 + ns) if ns < num_states else "Z"))
        if slot % 2 == 1:
            parts.append(row)
            row = ""
    return "_".join(parts)


def _gen_tnf_batch(rng, bn, n, p_intro=0.45):
    """«Умная генерация» (TNF-шаблон): случайные машины без изоморфного

    мусора. Правила:
      1) первый переход зафиксирован 1RB (канон TNF-1RB);
      2) Z запрещён в первых двух слотах — мгновенные остановки отсечены;
      3) состояния вводятся по мере достижимости: цель перехода — только
         уже введённое состояние или очередное неиспользованное (B, C, …)
         — недостижимых состояний не бывает, порядок первых появлений
         состояний удовлетворяет TNF;
      4) по мере конца таблицы ввод оставшихся состояний форсируется.
    Доля «осмысленных» машин среди выборки вырастает на порядок против
    полностью случайной генерации (где >95% мгновенно упираются в 1RZ
    или имеют недостижимые состояния).
    Полностью векторно (numpy), без питоновского цикла по машинам.
    """
    W = rng.integers(0, 2, (bn, 2 * n)).astype(np.int16)
    D = rng.integers(0, 2, (bn, 2 * n)).astype(np.int16)
    S = np.zeros((bn, 2 * n), np.int16)
    k = np.full(bn, 1, np.int64)       # сколько состояний введено (только A)
    for s in range(n):
        for sym in (0, 1):
            j = 2 * s + sym
            if s == 0 and sym == 0:
                # канонический первый переход 1RB: вводит B
                W[:, j] = 1
                D[:, j] = 1
                S[:, j] = 1
                k = np.full(bn, 2, np.int64)
                continue
            s_row = j // 2             # слот принадлежит состоянию s_row
            # дедлайн состояния k: последний слот ЧУЖОЙ строки 2*k-1
            # (ввод в собственном слоте делает состояние недостижимым)
            force = (2 * k - 1) <= j
            r = rng.random(bn)
            intro = force | ((k < n) & (s_row < k) & (r < p_intro))
            a = rng.random(bn)
            if j >= 2:                 # Z разрешён: равномерно по [0..k] + Z
                u = (a * (k + 1)).astype(np.int64)   # 0..k у каждой машины
                tgt = np.where(u == k, n, u)
            else:                      # Z запрещён в первых двух слотах
                u = (a * k).astype(np.int64)         # 0..k-1
                tgt = u
            tgt = np.where(intro, k, tgt).astype(np.int16)
            W[:, j] = rng.integers(0, 2, bn)
            D[:, j] = rng.integers(0, 2, bn)
            S[:, j] = tgt
            inc = (tgt.astype(np.int64) == k) & (k < n)
            k = k + inc
    return W, D, S


def hunt_fast(num_states=4, samples=1_000_000, filter_steps=2000,
              workers=None, batch_size=32768, seed=None,
              progress_cb=None, cancel_event=None, smart=False):
    """Случайная охота на Numba-ядре (R5): миллионы машин за секунды.

    Распределение машин — как у lab.random_machine (каждый переход
    равновероятен); smart=True включает «умную генерацию» TNF-шаблона
    (_gen_tnf_batch): первый переход 1RB, без мгновенных Z и без
    недостижимых состояний. Постобработка батча полностью векторная:
    статусы через np.bincount, топ-кандидаты через np.lexsort, текстовые
    таблицы собираются только для топ-10 машин батча (раньше питоновский
    цикл собирал таблицы ВСЕХ остановившихся — на 3–4 состояниях это
    ~25–30% батча, и строковые операции съедали львиную долю времени).
    Возвращает словарь, совместимый с lab.hunt_random, плюс:
      survivors — топ-10 «кандидатов» (steps, ones, table): не остановились
                  за filter_steps, точный и сдвиговый циклы не доказаны;
      cycles    — сколько машин уличено в точном цикле;
      engine    — "numba-filter".
    При отсутствии numba/NumPy прозрачно делегирует в lab.hunt_random
    (smart при этом игнорируется — там остаётся обычная генерация).
    """
    if not HAVE_NUMBA or not HAVE_NUMPY or _prange is None:
        if lab is None:
            raise RuntimeError("hunt_fast требует numba+NumPy или BB_LAB_FIXED")
        return lab.hunt_random(num_states=num_states,
                               samples=min(int(samples), 100_000),
                               max_macro=max(2000, int(filter_steps)),
                               workers=workers, seed=seed,
                               progress_cb=progress_cb,
                               cancel_event=cancel_event)

    from concurrent.futures import ThreadPoolExecutor  # noqa: F401 (стиль)

    t0 = time.perf_counter()
    if workers:
        try:
            import numba as _nb
            _nb.set_num_threads(max(1, min(int(workers),
                                           _nb.config.NUMBA_NUM_THREADS)))
        except Exception:                          # pragma: no cover
            pass
    rng = np.random.default_rng(seed)
    n = int(num_states)
    ms = max(10, int(filter_steps))
    snap_every = max(12, ms // 120)
    snap_depth = 16
    batch_size = max(256, int(batch_size))
    stats = {"HALT": 0, "CYCLE": 0, "CYCLE_TRANSLATED": 0, "LIMIT": 0}
    top = []            # (ones, steps, table) — чемпионы по единицам
    survivors = []      # (steps, ones, table) — кандидаты по шагам
    done = 0
    cancelled = False
    left = int(samples)

    while left > 0:
        bn = min(batch_size, left)
        if smart:
            W, D, S = _gen_tnf_batch(rng, bn, n)
        else:
            W = rng.integers(0, 2, (bn, 2 * n)).astype(np.int16)
            D = rng.integers(0, 2, (bn, 2 * n)).astype(np.int16)
            S = rng.integers(0, n + 1, (bn, 2 * n)).astype(np.int16)
        out = np.zeros((bn, 3), np.int64)
        _hunt_batch_kernel(W, D, S, n, ms, snap_every, snap_depth, out)
        # векторная постобработка батча: статусы — bincount, топ-10 —
        # lexsort по массивам, строки таблиц — только для отобранных
        statuses = out[:, 0]
        cnt = np.bincount(statuses, minlength=4)
        stats["HALT"] += int(cnt[0])
        stats["CYCLE"] += int(cnt[1])
        stats["LIMIT"] += int(cnt[2])
        stats["CYCLE_TRANSLATED"] += int(cnt[3])
        halt_idx = np.nonzero(statuses == 0)[0]
        if halt_idx.size:
            kk = min(10, halt_idx.size)
            sub = halt_idx[np.lexsort((-out[halt_idx, 1],
                                       -out[halt_idx, 2]))[:kk]]
            top.extend((int(out[i, 2]), int(out[i, 1]),
                        _table_from_arrays(W[i], D[i], S[i], n))
                       for i in sub)
            top.sort(reverse=True)
            del top[10:]
        lim_idx = np.nonzero(statuses == 2)[0]
        if lim_idx.size:
            kk = min(10, lim_idx.size)
            sub = lim_idx[np.lexsort((-out[lim_idx, 2],
                                      -out[lim_idx, 1]))[:kk]]
            survivors.extend((int(out[i, 1]), int(out[i, 2]),
                              _table_from_arrays(W[i], D[i], S[i], n))
                             for i in sub)
            survivors.sort(reverse=True)
            del survivors[10:]
        done += bn
        left -= bn
        if progress_cb is not None:
            progress_cb({"phase": "hunt", "done": done,
                         "total": int(samples), "num_states": n,
                         "stats": dict(stats),
                         "elapsed": time.perf_counter() - t0,
                         "best": (top[0] if top else None)})
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            break

    elapsed = time.perf_counter() - t0
    return {
        "num_states": n, "samples": int(samples), "done": done,
        "stats": stats, "top": top, "survivors": survivors,
        "cycles": stats["CYCLE"], "elapsed": elapsed,
        "speed": int(done / max(elapsed, 1e-9)),
        "cancelled": cancelled, "seed": seed, "workers": workers,
        "filter_steps": ms, "engine": "numba-filter",
    }


# ═════════════════════════════════════════════════════════════════════════════
#  R6. АНИМАЦИЯ ЭВОЛЮЦИИ КОВРА (экспорт GIF / MP4)
# ═════════════════════════════════════════════════════════════════════════════

def mp4_available():
    """MP4-экспорт требует imageio и imageio-ffmpeg (бинарный ffmpeg)."""
    try:
        import imageio                    # noqa: F401
        import imageio_ffmpeg             # noqa: F401
        return True
    except Exception:
        return False


def export_carpet_animation(res, path, n_frames=150, zoom_frames=45,
                            max_side=768, fmt="gif", fps=25,
                            color_states=False, progress_cb=None,
                            palette=None, heat=False, end_view=None):
    """Анимация эволюции ковра: рост во времени + плавный «видеозум».

    Фаза 1 — ковёр растёт сверху вниз (лента-время), до текущего момента.
    Фаза 2 — камера плавно приближается: по умолчанию к самой активной
    области следа головки (по медиане позиций), а при переданном
    end_view = (x0, y0, w, h) — к зафиксированному пользователем кадру
    («режиссёр зума»: рамка на мини-карте, пролёт smoothstep).
    GIF пишется через Pillow, MP4 — через imageio (нужен imageio-ffmpeg).
    Возвращает (ширина, высота, кадров).
    """
    if not HAVE_NUMPY:
        raise RuntimeError(_numpy_err())
    if not HAVE_PIL:
        raise RuntimeError("Pillow не установлен: pip install pillow")
    from PIL import Image as _Image

    carpet = res["carpet"]
    head = res["head"]
    hs = res.get("head_state")
    halt_code = int(res.get("halt_state", -1))
    rows, cols = carpet.shape
    if rows < 2 or cols < 2:
        raise ValueError("ковёр слишком мал для анимации")

    fmt = str(fmt).lower()
    if fmt not in ("gif", "mp4"):
        raise ValueError(f"неизвестный формат {fmt!r} (gif|mp4)")

    # итоговый кадр: сохраняем пропорции ковра, вписываем в max_side
    scale = min(1.0, float(max_side) / float(max(rows, cols)))
    cw = max(2, int(round(cols * scale)))
    ch = max(2, int(round(rows * scale)))
    if fmt == "mp4":                               # кодек требует чётность
        cw -= cw % 2
        ch -= ch % 2
        cw, ch = max(2, cw), max(2, ch)

    bg = tuple(CARPET_COLORS["cell0"] if palette is None
               else palette.get("cell0", CARPET_COLORS["cell0"]))
    final_rgb = _carpet_rgb(carpet, head, hs, color_states=color_states,
                            halt_code=halt_code, palette=palette,
                            visits=res.get("visits") if heat else None)
    final_native = _Image.fromarray(final_rgb)

    frames = []
    n_frames = max(4, int(n_frames))
    zoom_frames = max(0, int(zoom_frames))

    # ── фаза 1: эволюция (ковёр растёт, «будущее» ленты ещё пусто) ──
    pos = np.linspace(0.0, 1.0, n_frames) ** 0.6   # больше кадров в начале
    idxs = np.unique(np.round(pos * (rows - 1)).astype(int))
    if idxs.size == 0:
        idxs = np.array([rows - 1])
    for fi, k in enumerate(idxs):
        k = int(k) + 1                             # строки 0..k
        sub = _Image.fromarray(final_rgb[:k])
        dh = max(1, int(round(k / rows * ch)))
        fr = sub.resize((cw, dh), _Image.LANCZOS if dh < k else _Image.NEAREST)
        canvas = _Image.new("RGB", (cw, ch), bg)
        canvas.paste(fr, (0, 0))
        frames.append(canvas)
        if progress_cb is not None and fi % 8 == 0:
            progress_cb(0.02 + 0.75 * fi / max(1, len(idxs)),
                        f"кадры эволюции {fi + 1}/{len(idxs)}…")

    # ── фаза 2: видеозум — к зафиксированному кадру (режиссёр зума) или
    # к самой активной области головки ──
    if zoom_frames > 0:
        if end_view is not None:
            # пользовательский кадр: (x0, y0, w, h) в клетках ковра
            ex, ey, ew, eh = (int(round(v)) for v in end_view)
            ew = max(4, min(ew, cols))
            eh = max(4, min(eh, rows))
            ex = min(max(0, ex), max(0, cols - ew))
            ey = min(max(0, ey), max(0, rows - eh))
            tx, ty, tw, th = ex, ey, ew, eh
        else:
            hv = np.asarray(head)
            hv = hv[(hv >= 0) & (hv < cols)]
            cx = int(np.median(hv)) if hv.size else cols // 2
            tw = max(16, cols // 10)
            th = max(16, int(tw * rows / cols))    # пропорции ковра
            tx = min(max(cx - tw // 2, 0), max(0, cols - tw))
            ty = min(max((rows - th) // 2, 0), max(0, rows - th))
        for zi in range(zoom_frames):
            t = (zi + 1) / zoom_frames
            eased = t * t * (3.0 - 2.0 * t)        # smoothstep: мягкий
            # разгон и мягкое торможение камеры
            x0 = eased * tx
            y0 = eased * ty
            w0 = cols + eased * (tw - cols)
            h0 = rows + eased * (th - rows)
            box = (int(x0), int(y0),
                   min(cols, int(x0 + w0) + 1), min(rows, int(y0 + h0) + 1))
            box = (max(0, box[0]), max(0, box[1]),
                   min(cols, max(box[2], box[0] + 2)),
                   min(rows, max(box[3], box[1] + 2)))
            crop = final_native.crop(box)
            mag = min(cw / max(1, box[2] - box[0]),
                      ch / max(1, box[3] - box[1]))
            interp = _Image.NEAREST if mag >= 1.5 else _Image.LANCZOS
            frames.append(crop.resize((cw, ch), interp))
            if progress_cb is not None and zi % 8 == 0:
                progress_cb(0.77 + 0.2 * zi / zoom_frames,
                            f"видеозум {zi + 1}/{zoom_frames}…")

    # ── сохранение ──
    if progress_cb is not None:
        progress_cb(0.97, "запись файла…")
    if fmt == "gif":
        pal = [f.convert("P", palette=_Image.ADAPTIVE, colors=64)
               for f in frames]
        durations = [55] * len(idxs) + [85] * zoom_frames
        durations = durations[:len(pal)] or [55]
        pal[0].save(path, save_all=True, append_images=pal[1:],
                    duration=durations, loop=0, optimize=True, disposal=2)
    else:
        if not mp4_available():
            raise RuntimeError("MP4 требует пакеты imageio и imageio-ffmpeg: "
                               "pip install imageio imageio-ffmpeg "
                               "(или сохраните GIF)")
        import imageio
        arrs = [np.asarray(f.convert("RGB")) for f in frames]
        imageio.mimsave(path, arrs, fps=max(5, int(fps)), quality=8,
                        macro_block_size=1)
    if progress_cb is not None:
        progress_cb(1.0, "готово")
    return cw, ch, len(frames)


# ═════════════════════════════════════════════════════════════════════════════
#  R8. СИМВОЛЬНЫЙ КОВЁР (макро-шаги L1/L2/L3) — вся биография на одном экране
# ═════════════════════════════════════════════════════════════════════════════
#
# Пошаговый render_carpet показывает только первые сотни тысяч шагов из
# астрономической биографии машин вроде Кропица BB(6) (~10↑↑15 тактов).
# Символьный ковёр берёт ленту из run_symbolic_simulator: каждая строка —
# один сжатый макро-шаг, RLE-блоки рисуются с логарифмической шириной
# (log2 длины прогона). Это честная ЭКСТРАПОЛЯЦИЯ (статус ESTIMATE при
# сработавших L2/L3), но геометрия эволюции видна целиком.

def _sym_matrix(rows_rec, width_cap):
    """Макро-строки → uint8-матрица (строки × W), головка в центре.

    Ширина блока в «клетках» = round(w), но не больше width_cap на одну
    сторону строки; итоговая ширина ковра — по самой широкой строке.
    Возвращает (матрица, head_state, head_col).
    """
    ext = []
    for _s, lblocks, _cur, rblocks in rows_rec:
        e = 0
        for _sym, w in lblocks:
            e += max(1, int(round(min(w, width_cap))))
            if e >= width_cap:
                e = width_cap
                break
        e2 = 0
        for _sym, w in rblocks:
            e2 += max(1, int(round(min(w, width_cap))))
            if e2 >= width_cap:
                e2 = width_cap
                break
        ext.append(max(e, e2, 1))
    half = max(2, min(int(width_cap), max(ext)))
    W = 2 * half + 1
    mat = np.zeros((len(rows_rec), W), np.uint8)
    hs = np.zeros(len(rows_rec), np.int8)
    head_col = half
    for ri, (s, lblocks, cur, rblocks) in enumerate(rows_rec):
        mat[ri, head_col] = cur            # клетка под головкой
        c = head_col
        for sym, w in lblocks:             # влево от головки
            wi = max(1, int(round(min(w, width_cap))))
            c2 = max(0, c - wi)
            if c2 < c:
                mat[ri, c2:c] = sym
            c = c2
            if c == 0:
                break
        c = head_col + 1
        for sym, w in rblocks:             # вправо от головки
            wi = max(1, int(round(min(w, width_cap))))
            c2 = min(W, c + wi)
            if c2 > c:
                mat[ri, c:c2] = sym
            c = c2
            if c == W:
                break
        hs[ri] = s
    return mat, hs, head_col


def symbolic_carpet(table_str, max_macro=100_000, max_rows=288,
                    width_cap=800, enable_l2=True):
    """Символьный ковёр: вся эволюция машины в макро-шагах L1/L2/L3.

    Каждая строка — один сжатый макро-шаг символьного симулятора ядра;
    RLE-блоки нарисованы с логарифмической шириной. Для машин-долгожителей
    (Кропиц BB(6), Антигидра) это единственный способ увидеть эволюцию
    целиком: пошаговый ковёр ограничен первыми сотнями тысяч тактов.

    Требуется ПОЛНАЯ таблица (без '---' — символьный симулятор не умеет
    в частичные). Возвращает словарь, совместимый с render_carpet, плюс:
      steps_note / ones_note — человекочитаемые сверхбольшие числа;
      status, macro, l2, l3 — итог символьной симуляции;
      mode — "symbolic".
    """
    if lab is None:
        raise RuntimeError("BB_LAB_FIXED не найден")
    if not HAVE_NUMPY:
        raise RuntimeError(_numpy_err())
    rows_rec = []
    try:
        st, steps, macro, l2, l3, ones, _tr = lab.run_symbolic_simulator(
            table_str, max_macro=max(1000, int(max_macro)),
            enable_l2=enable_l2, carpet_out=rows_rec,
            carpet_max_rows=max(32, int(max_rows)))
    except ValueError as e:
        raise ValueError("символьный ковёр требует полной таблицы без "
                         f"'---' ({e})") from e
    mat, hs, head_col = _sym_matrix(rows_rec, width_cap)
    steps_exact = steps.exact if steps.is_exact() else 0
    ones_exact = ones.exact if ones.is_exact() else 0
    return {
        "carpet": mat,
        "head": np.full(len(rows_rec), head_col, np.int32),
        "head_state": hs,
        "steps": int(steps_exact), "halted": st == lab.S_HALT,
        "overflow": False, "undef": False, "visits": None,
        "span": int(mat.shape[1]), "rows_used": int(mat.shape[0]),
        "lo": 0, "hi": int(mat.shape[1] - 1), "visited": int(mat.shape[1]),
        "halt_state": len(table_str.split("_")),
        "table": table_str, "max_steps": int(max_macro),
        "engine": "symbolic", "mode": "symbolic",
        "status": st, "macro": int(macro), "l2": int(l2), "l3": int(l3),
        "steps_note": steps.format_human(),
        "ones_note": ones.format_human(),
        "verdict_text": lab.STATUS_HUMAN.get(st, (st,))[0],
    }


# ═════════════════════════════════════════════════════════════════════════════
#  R7. ХОЛДАУТЫ BBCHALLENGE: частичные таблицы и метрики машин
# ═════════════════════════════════════════════════════════════════════════════

def probe_head_tnf(table_str, max_steps=8000):
    """Пошаговая разведка головки для таблиц с '---' (частичные).

    Неопределённый переход = остановка разведки с undef_at ≥ 0.
    Возвращает (head-массив позиций, halted_at, ones, undef_at).
    """
    rows = validate_tnf(table_str, allow_partial=True)
    n = len(rows)
    trans = {}
    for s, row in enumerate(rows):
        for sym in (0, 1):
            ch = row[sym * 3:(sym + 1) * 3]
            if ch == "---":
                continue
            w = int(ch[0])
            d = 1 if ch[1] == "R" else -1
            ns = n if ch[2] == "Z" else ord(ch[2]) - ord("A")
            trans[(s, sym)] = (w, d, ns)
    tape = {0: 0}
    h = 0
    s = 0
    ones = 0
    halted_at = -1
    undef_at = -1
    head = np.empty(max_steps + 1, np.int32)
    t = 0
    while t < max_steps:
        head[t] = h
        sym = tape.get(h, 0)
        r = trans.get((s, sym))
        if r is None:
            undef_at = t
            break
        w, d, ns = r
        tape[h] = w
        ones += w - sym
        h += d
        s = ns
        t += 1
        if ns >= n:
            halted_at = t
            break
    head[t] = h
    return head[:t + 1], halted_at, ones, undef_at


def holdout_metrics(table_str, budget_steps=200_000, probe_steps=8000,
                    symbolic=True):
    """Полный разбор одной машины (в т.ч. частичной, с '---').

    Возвращает словарь: вердикт status (HALT / UNDEF / LIMIT / CYCLE /
    CYCLE_TRANSLATED), точные steps/ones (для HALT), метрики интересности
    (score, entropy, rev_rate, span_probe), l2/l3 (только для полных
    таблиц — символьный симулятор ядра), флаг partial и примечания.
    """
    tbl = normalize_tnf(table_str)
    validate_tnf(tbl, allow_partial=True)
    canon, _mapping, notes = canonicalize_tnf(tbl)
    out = {"table": tbl, "canon": canon,
           "partial": table_is_partial(canon), "notes": notes}
    budget_steps = max(1000, int(budget_steps))
    probe_steps = max(200, int(probe_steps))

    # 1) честный пошаговый прогон через JIT-ядро (лента без ограничения окна)
    w_t, d_t, s_t, halt_state = _rules_to_arrays(canon)
    big = 2 * budget_steps + 32
    c1 = np.zeros((1, big), np.uint8)
    h1 = np.zeros(1, np.int32)
    hs1 = np.zeros(1, np.int8)
    v1 = np.zeros((0, 1), np.int32)
    st = _sim_kernel(w_t, d_t, s_t, halt_state, budget_steps, -(big // 2),
                     big, c1, h1, hs1, v1)
    steps, halted, overflow, _lo, _hi, _r, undef = (int(v) for v in st)
    ones = int(c1[0].sum())
    if halted:
        out["status"], out["steps"], out["ones"] = "HALT", steps, ones
    elif undef:
        out["status"], out["steps"], out["ones"] = "UNDEF", steps, ones
        out["notes"] = list(notes) + ["машина добралась до '---' "
                                      f"за {steps} шагов"]
    else:
        out["status"], out["steps"], out["ones"] = "LIMIT", steps, ones
    if overflow:
        out["notes"] = list(out.get("notes", [])) + \
            ["головка вышла за окно пошагового прогона (бюджет велик для "
             "разведки)"]

    # 2) символьный симулятор ядра — только для полных таблиц:
    #    доказательные CYCLE / CYCLE_TRANSLATED и точные halt за пределами
    #    пошагового бюджета (сжатие L1/L2/L3)
    if not out["partial"] and symbolic and lab is not None:
        try:
            st_sy, steps_sy, _macro, l2, l3, ones_sy, _tr = \
                lab.run_symbolic_simulator(canon, max_macro=4000,
                                           enable_l2=True)
            out["l2"], out["l3"] = int(l2), int(l3)
            out["status_symbolic"] = st_sy
            if st_sy == "HALT" and steps_sy.is_exact():
                out["status"] = "HALT"
                out["steps"] = steps_sy.exact
                out["ones"] = ones_sy.exact if ones_sy.is_exact() else None
            elif st_sy in ("CYCLE", "CYCLE_TRANSLATED", "OVER"):
                out["status"] = st_sy
        except Exception as exc:                   # pragma: no cover
            out["notes"] = list(out.get("notes", [])) + \
                [f"символьный симулятор: {type(exc).__name__}: {exc}"]
    else:
        out["l2"], out["l3"] = 0, 0

    # 3) геометрия следа головки и ковёр разведки
    head, _halt_at, _p_ones, _undef_at = probe_head_tnf(canon, probe_steps)
    rev = 0
    if len(head) > 2:
        dh = np.diff(head.astype(np.int64))
        dh = dh[dh != 0]
        if len(dh) > 1:
            rev = int(np.count_nonzero(dh[1:] * dh[:-1] < 0))
    out["reversals"] = rev
    out["rev_rate"] = rev / max(1.0, (len(head) - 1) / 1000.0)
    out["span_probe"] = int(head.max() - head.min() + 1)
    try:
        mini = render_carpet(canon, max_steps=min(probe_steps, 20000),
                             span_cap=521)
        out["entropy"] = carpet_entropy(mini["carpet"])
        out["density"] = float((mini["carpet"] == 1).mean())
    except Exception:                              # pragma: no cover
        out["entropy"], out["density"] = 0.0, 0.0
    out["score"] = interest_score(out)
    return out


# Пресеты вкладки ХОЛДАУТЫ: машины с wiki.bbchallenge.org/wiki/BB(6)
# и /wiki/Antihydra (страницы прочитаны 2026-12-06). Частичные таблицы
# с '---' — криптиды (переходы недостижимы на наблюдаемом поведении).
HOLDOUTS_SOURCE = "wiki.bbchallenge.org/wiki/BB(6), /wiki/Antihydra"

HOLDOUTS_PRESET_CRYPTIDS = [
    ("Антигидра (Antihydra)",
     "1RB1RA_0LC1LE_1LD1LC_1LA0LB_1LF1RE_---0RA",
     "криптид: остановка сводится к Коллатц-подобной задаче (счётчик b: "
     "4, 8, 14, 23, 36, 56, 86, …); вероятностный аргумент — не останавливается"),
    ("вариант Гидры",
     "1RB1RC_1LC1LE_1RA1RD_0RF0RE_1LA0LB_---1RA",
     "криптид, похож на Антигидру; вероятно не останавливается"),
    ("криптид «как Антигидра»",
     "1RB1LD_1RC1RE_0LA1LB_0LD1LC_1RF0RA_---0RC",
     "криптид, похож на Антигидру; вероятно не останавливается"),
    ("криптид «как Антигидра 2»",
     "1RB0LD_1RC1RF_1LA0RA_0LA0LE_1LD1LA_0RB---",
     "криптид, похож на Антигидру; вероятно не останавливается"),
    ("криптид «как Антигидра 3»",
     "1RB0LB_1LC0RE_1LA1LD_0LC---_0RB0RF_1RE1RB",
     "криптид, похож на Антигидру; вероятно не останавливается"),
    ("Space Needle (Космическая игла)",
     "1RB1LA_1LC0RE_1LF1LD_0RB0LA_1RC1RE_---0LD",
     "криптид; вероятно не останавливается"),
    ("похож на Space Needle",
     "1RB0RB_1LC1RE_1LF0LD_1RA1LD_1RC1RB_---1LC",
     "криптид; вероятно не останавливается"),
    ("Lucy's Moonlight",
     "1RB0RD_0RC1RE_1RD0LA_1LE1LC_1RF0LD_---0RA",
     "криптид; вероятно останавливается (вероятностный аргумент)"),
    ("криптид «семейство из 16»",
     "1RB1RA_0RC1RC_1LD0LF_0LE1LE_1RA0LB_---0LC",
     "криптид; вероятно останавливается"),
]

HOLDOUTS_PRESET_TOP6 = [
    ("Чемпион BB(6), mxdys 2025",
     "1RB1RA_1RC1RZ_1LD0RF_1RA0LE_0LD1RC_1RA0RE",
     "рекорд: шагов > 10↑↑10↑↑10↑↑8 (открытая проблема)"),
    ("mxdys #2 (2025)",
     "1RB1LC_1LA1RE_0RD0LA_1RZ1LB_1LD0RF_0RD1RB",
     "шагов > 10↑↑11 010 000 (открытая проблема)"),
    ("Кропиц BB(6)",
     "1RB0LD_1RC0RF_1LC1LA_0LE1RZ_1LF0RB_0RC0RE",
     "шагов > 10↑↑15.6 (Ligocki/Kropitz; открытая проблема)"),
    ("Doucette",
     "1RB0LF_1RC1RB_1LD0RA_1LB0LE_1RZ0LC_1LA1LF",
     "шагов > 10↑↑7.52 (открытая проблема)"),
    ("racheline",
     "1RB1RC_1LC1RE_1LD0LB_1RE1LC_1LE0RF_1RZ1RA",
     "шагов > 10↑↑7.24 (открытая проблема)"),
    ("Ligocki",
     "1RB0LA_1LC1LF_0LD0LC_0LE0LB_1RE0RA_1RZ1LD",
     "шагов > 10↑↑5.64 (открытая проблема)"),
]


# ═════════════════════════════════════════════════════════════════════════════
#  САМОТЕСТ
# ═════════════════════════════════════════════════════════════════════════════

def selftest(skip_enum4=False):
    """Проверка R1–R7: канонические счётчики, рендер, метрики, TNF-I/O,
    фильтр охоты, анимация, холдауты."""
    ok = True

    def check(name, cond, info=""):
        nonlocal ok
        mark = "OK  " if cond else "СБОЙ"
        print(f"  [{mark}] {name}" + (f" — {info}" if info else ""))
        ok = ok and bool(cond)

    print("САМОТЕСТ BB_LAB_FAST")
    print("=" * 68)
    print(f"  numba: {HAVE_NUMBA}, pillow: {HAVE_PIL}, numpy: {HAVE_NUMPY}")

    print("1. R4: Numba-перебор == Python-путь и канонические halt-счётчики")
    r2 = enum_tnf_fast(num_states=2, budget=200, workers=2)
    r2p = lab.enumerate_tnf(num_states=2, budget=200, workers=1)
    check("BB(2): halt 15, счётчики и топ-10 совпадают с Python-путём",
          r2["halt"] == 15 and r2["halt"] == r2p["halt"]
          and r2["over"] == r2p["over"] and r2["top"] == r2p["top"],
          f"halt {r2['halt']}, over {r2['over']} (python: "
          f"{r2p['halt']}/{r2p['over']})")
    r3 = enum_tnf_fast(num_states=3, budget=200, workers=2)
    r3p = lab.enumerate_tnf(num_states=3, budget=200, workers=1)
    check("BB(3): halt 1379, счётчики и топ-10 совпадают с Python-путём",
          r3["halt"] == 1379 and r3["halt"] == r3p["halt"]
          and r3["over"] == r3p["over"] and r3["top"] == r3p["top"],
          f"halt {r3['halt']}, over {r3['over']} (python: "
          f"{r3p['halt']}/{r3p['over']})")
    if not skip_enum4:
        t0 = time.perf_counter()
        r4 = enum_tnf_fast(num_states=4, budget=200, workers=2)
        el = time.perf_counter() - t0
        check("BB(4): 183983 halt", r4["halt"] == 183983,
              f"halt {r4['halt']:,} за {el:.1f} с "
              f"({r4['speed']:,} маш/с, движок {r4.get('engine')})")
        check("BB(4): чемпион 107 шагов / 13 единиц",
              bool(r4["champion"]) and r4["champion"][0] == 107
              and r4["champion"][1] == 13,
              str(r4["champion"][:2]) if r4["champion"] else "")

    print("2. R1: рендер ковра")
    res = render_carpet(lab.CHAMPION_BB4, max_steps=200)
    check("чемпион BB(4): остановился на 107 шагах",
          res["halted"] and res["steps"] == 107,
          f"шагов {res['steps']}, ковёр {res['carpet'].shape}")
    ones_final = int(res["carpet"][-1].sum())
    check("финальная строка ковра: 13 единиц", ones_final == 13,
          f"единиц {ones_final}")
    check("след головки присутствует",
          int((res["head"] >= 0).sum()) > 50)
    if HAVE_PIL:
        img = carpet_to_image(res)
        check("PIL-изображение собирается", img.size[0] > 0, str(img.size))
        n = os.path.join(os.path.dirname(os.path.abspath(__file__))
                         or ".", "_fast_test_carpet.png")
        sz = export_carpet_png(res, n, upscale=4, crop=True)
        ok_png = False
        try:
            from PIL import Image as _Image
            with _Image.open(n) as _im:
                ok_png = _im.size == sz[:2]
        except Exception:
            ok_png = False
        check("PNG экспортируется и открывается", ok_png,
              f"{sz[:2][0]}x{sz[:2][1]}, масштаб x{sz[2]}")
        if os.path.exists(n):
            os.remove(n)

    print("3. R2: метрики интересности")
    m = interest_metrics(lab.CHAMPION_BB5, max_macro=2000, probe_steps=3000)
    check("BB(5): статус LIMIT, энтропия в (0, 1]",
          m["status"] == "LIMIT" and 0.0 < m["entropy"] <= 1.0,
          f"H={m['entropy']:.3f}, score={m['score']}")
    m2 = interest_metrics(lab.COUNTEREXAMPLE_L0, max_macro=500,
                          probe_steps=100)
    check("контрпример L0: HALT, шаги 10",
          m2["status"] == "HALT" and m2["steps"] == 10,
          f"score={m2['score']}")

    print("4. R3: TNF-экспорт/импорт и канонизация")
    txt = tnf_export_text(lab.CHAMPION_BB4, name="BB(4) champion",
                          steps=107, ones=13, verdict="HALT")
    back = tnf_import_text(txt)
    check("экспорт → импорт: таблица совпадает",
          back[0][0] == lab.CHAMPION_BB4, back[0][0])
    messy = "1rb0rd_1lc1rz_1rz1rz_1rz0la"  # состояния использованы не по порядку
    canon, mapping, notes = canonicalize_tnf(messy)
    check("канонизация: перенумерация по первому использованию",
          canon == "1RB0RC_1LD1RZ_1RZ0LA_1RZ1RZ",
          f"{canon}; примечаний: {len(notes)}")
    messy_n = normalize_tnf(messy)
    st_a, s_a, *_ = lab.run_symbolic_simulator(messy_n, max_macro=1000)
    st_b, s_b, *_ = lab.run_symbolic_simulator(canon, max_macro=1000)
    check("поведение после канонизации не меняется",
          st_a == st_b and s_a.exact == s_b.exact,
          f"{st_a}/{s_a.exact} == {st_b}/{s_b.exact}")
    part, _m2, notes2 = canonicalize_tnf("1RB1RZ_1RZ---")
    check("частичная таблица проходит с примечанием",
          part == "1RB1RZ_1RZ---"
          and any("частичная" in n for n in notes2), str(notes2))
    dead, _m3, notes3 = canonicalize_tnf("1RZ1RZ_1RZ1RZ")
    check("недостижимое состояние даёт примечание",
          dead == "1RZ1RZ_1RZ1RZ"
          and any("недостижимые" in n for n in notes3), str(notes3))
    try:
        tnf_import_text("это точно не таблица, привет")
        check("импорт мусора отбрасывается", False)
    except ValueError:
        check("импорт мусора отбрасывается", True)

    print("5. R5: быстрый фильтр случайной охоты")
    if HAVE_NUMBA and _prange is not None:
        t0 = time.perf_counter()
        r5 = hunt_fast(num_states=4, samples=30_000, filter_steps=1500,
                       workers=2, seed=7)
        el5 = time.perf_counter() - t0
        total5 = (r5["stats"]["HALT"] + r5["stats"]["CYCLE"]
                  + r5["stats"]["CYCLE_TRANSLATED"] + r5["stats"]["LIMIT"])
        check("охота: статистика сходится с числом машин",
              r5["done"] == 30_000 and total5 == 30_000,
              f"{r5['stats']} за {el5:.2f} с ({r5['speed']:,} маш/с)")
        r5b = hunt_fast(num_states=4, samples=30_000, filter_steps=1500,
                        workers=2, seed=7)
        check("охота: воспроизводимость по seed",
              r5b["stats"] == r5["stats"] and r5b["top"] == r5["top"])
        check("охота: топ-10 halt-машин по единицам",
              0 < len(r5["top"]) <= 10
              and all(len(t) == 3 for t in r5["top"]),
              f"лучший: {r5['top'][0][0]} ед. / {r5['top'][0][1]} шагов")
    else:
        check("охота: numba+prange доступны", False)

    print("6. R6: анимация эволюции ковра")
    if HAVE_PIL:
        res6 = render_carpet(lab.CHAMPION_BB4, max_steps=400)
        gif_path = os.path.join(os.path.dirname(os.path.abspath(__file__))
                                or ".", "_fast_test_anim.gif")
        cw6, ch6, fr6 = export_carpet_animation(
            res6, gif_path, n_frames=14, zoom_frames=8, max_side=160)
        ok_gif = False
        n_fr = 0
        try:
            from PIL import Image as _Im6
            with _Im6.open(gif_path) as im6:
                ok_gif = (im6.size == (cw6, ch6))
                n_fr = getattr(im6, "n_frames", 1)
                ok_gif = ok_gif and n_fr >= 14
        except Exception:
            ok_gif = False
        check("GIF анимации пишется и открывается",
              ok_gif, f"{cw6}x{ch6}, кадров {fr6} (в файле {n_fr})")
        if os.path.exists(gif_path):
            os.remove(gif_path)
        if mp4_available():
            mp4_path = os.path.join(os.path.dirname(os.path.abspath(__file__))
                                    or ".", "_fast_test_anim.mp4")
            try:
                export_carpet_animation(res6, mp4_path, n_frames=12,
                                        zoom_frames=6, max_side=160,
                                        fmt="mp4")
                ok_mp4 = os.path.exists(mp4_path) \
                    and os.path.getsize(mp4_path) > 1000
            except Exception:
                ok_mp4 = False
            check("MP4 анимации пишется", ok_mp4)
            if os.path.exists(mp4_path):
                os.remove(mp4_path)
        else:
            print("  [—   ] MP4 пропущен: нет imageio/imageio-ffmpeg")

    print("7. R7: холдауты (частичные таблицы '---')")
    m7 = holdout_metrics(HOLDOUTS_PRESET_CRYPTIDS[0][1],
                         budget_steps=100_000, probe_steps=3000)
    check("Антигидра: частичная таблица, LIMIT за бюджет, score > 0",
          m7["partial"] and m7["status"] == "LIMIT" and m7["score"] > 0
          and m7["steps"] == 100_000,
          f"status={m7['status']}, score={m7['score']}, "
          f"H={m7['entropy']:.2f}")
    m7b = holdout_metrics(lab.CHAMPION_BB4, budget_steps=5000,
                          probe_steps=2000)
    check("Чемпион BB(4): HALT 107 шагов (эталон)",
          m7b["status"] == "HALT" and m7b["steps"] == 107,
          f"status={m7b['status']}, steps={m7b['steps']}")
    _hd, _ha, _o7, _ua = probe_head_tnf(HOLDOUTS_PRESET_CRYPTIDS[0][1], 500)
    check("probe_head_tnf принимает '---'", len(_hd) == 501)

    print("=" * 68)
    print("ИТОГ:", "ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ" if ok else "ЕСТЬ СБОИ")
    return ok


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="самотест BB_LAB_FAST")
    ap.add_argument("--skip-enum4", action="store_true",
                    help="не гонять полный перебор BB(4)")
    args = ap.parse_args()
    raise SystemExit(0 if selftest(skip_enum4=args.skip_enum4) else 1)
