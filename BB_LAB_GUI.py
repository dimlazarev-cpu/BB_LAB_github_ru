"""BB_LAB_GUI — графический интерфейс лаборатории охоты на бобров (v6).

Композиция «результат и визуал — сначала, детали — по запросу»:
  • пространственно-временной ковёр занимает центр экрана (~72% площади);
  • сверху — тулбар с двумя режимами: «1. Инспектор машины» и
    «2. Поиск и рекорды», селектор пресетов и кнопка «?» (экскурсия);
  • справа — компактный док с секциями (МАШИНА / ГРАФ СОСТОЯНИЙ /
    ★ ИЗБРАННОЕ / ПОИСК / РЕНДЕР), секции сворачиваются;
  • над ковром — стиль-бар: тема («Неон»/«Бумага»), тепловая карта,
    «режиссёр зума» (фиксация кадра финала для видео);
  • поверх нижней части ковра — плавающий плеер повтора (|< < || > >|,
    скорость ×N, звук шагов ♪); горячие клавиши: Пробел — пауза,
    ←/→ — шаг, 1–5 — скорость, R — сброс вида, F — режим «Дзен»;
  • внизу — единая строка состояния: прогресс, скорость, «Стоп» и
    выдвижной ящик (Журнал / Результаты с карточками-рекордами /
    Холдауты / Скорость), который не занимает места, пока не нужен;
  • HUD прямо на ковре: наведение — «Шаг · Клетка · Состояние», зум >2×
    — мини-карта с рамкой зафиксированного кадра финала;
  • правила редактируются кликами по матрице «Состояние × Символ»;
    живая схема автомата (граф состояний) вспыхивает на активной дуге;
  • избранные машины — favorites.tnf рядом с программой (кнопка ★),
    доступны в доке и в меню пресетов.

Запуск:  python BB_LAB_GUI.py
Обязательно: стандартная библиотека (tkinter) и ядро BB_LAB_FIXED.py в той
же папке. Python 3.10+. Опционально (подключаются автоматически):
  BB_LAB_FAST.py — рендер ковра высокого разрешения (PNG/GIF/MP4),
                   символьный ковёр (макро-шаги L1/L2), тепловая карта,
                   оценка «сложности узора», TNF-импорт/экспорт,
                   Numba-перебор, быстрая охота (в т.ч. TNF-шаблон),
                   анализ холдаутов bbchallenge;
  numba          — JIT для рендера/перебора/охоты (pip install numba);
  pillow         — сборка/экспорт PNG и GIF-анимаций (pip install pillow);
  imageio + imageio-ffmpeg — экспорт MP4 (pip install imageio imageio-ffmpeg).

Все вычисления выполняются ядром в отдельных потоках (переменные Tk
читаются только в главном потоке); интерфейс остаётся отзывчивым,
остановка — по кнопке «Стоп» в строке состояния.
"""

import bisect
import csv
import math
import os
import queue
import struct
import sys
import threading
import time
import traceback
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, filedialog

import multiprocessing as mp

_GUI_DIR = os.path.dirname(os.path.abspath(__file__))
if _GUI_DIR not in sys.path:
    sys.path.insert(0, _GUI_DIR)

try:
    import BB_LAB_FIXED as lab
except Exception as _err:
    lab = None
    _LAB_ERR = f"{type(_err).__name__}: {_err}"
else:
    _LAB_ERR = ""

try:
    import BB_LAB_FAST as fast
except Exception as _err:
    fast = None
    _FAST_ERR = f"{type(_err).__name__}: {_err}"
else:
    _FAST_ERR = ""

try:
    from PIL import Image
    HAVE_PIL_GUI = True
except ImportError:
    Image = None
    HAVE_PIL_GUI = False

try:
    from PIL import ImageTk
    HAVE_IMAGETK_GUI = True
except Exception:
    ImageTk = None
    HAVE_IMAGETK_GUI = False

# ═════════════════════════════════════════════════════════════════════════════
#  ДИЗАЙН-СИСТЕМА
# ═════════════════════════════════════════════════════════════════════════════

BG0 = "#070A0F"        # окно (глубокий обсидиан, тема «Неон»)
BG1 = "#10161E"        # панели, док
BG2 = "#151C26"        # карточки, поля ввода
BG3 = "#1B2432"        # заголовки, чипы
BG4 = "#222D3D"        # hover, троггеры
BORDER = "#263242"
BORDER_HI = "#3A4C63"
TEXT = "#E6EEF7"
MUT = "#93A5BA"
FAINT = "#5F7186"
ACC = "#4FC3F7"        # основной акцент (циан)
ACC_DIM = "#16344B"
ACC2 = "#2DD4BF"       # бирюзовый (охота, след головки)
AMBER = "#FFB454"      # единицы на ленте
GREEN = "#7EE787"
RED = "#FF6B7A"
PURPLE = "#B48EFF"

STATE_COLORS = [ACC, AMBER, GREEN, PURPLE, RED, ACC2, "#FF9ECF"]
HALT_COLOR = "#FF3B5C"
CELL0 = "#0D1420"
CELL1 = "#FFB454"
CELL1_DIM = "#8A5A26"

# ── палитры тем: «Неон» (по умолчанию) и «Научный минимализм» («Бумага»).
# BB_LAB_THEME=paper — старт в светлой теме; переключение на ходу — селектор
# над ковром (apply_theme подменяет глобалы, интерфейс пересобирается).
THEMES = {
    "neon": {
        "label": "Неон",
        "BG0": "#070A0F", "BG1": "#10161E", "BG2": "#151C26",
        "BG3": "#1B2432", "BG4": "#222D3D", "BORDER": "#263242",
        "BORDER_HI": "#3A4C63", "TEXT": "#E6EEF7", "MUT": "#93A5BA",
        "FAINT": "#5F7186", "ACC": "#4FC3F7", "ACC_DIM": "#16344B",
        "ACC2": "#2DD4BF", "AMBER": "#FFB454", "GREEN": "#7EE787",
        "RED": "#FF6B7A", "PURPLE": "#B48EFF",
        "STATE_COLORS": ["#4FC3F7", "#FFB454", "#7EE787", "#B48EFF",
                         "#FF6B7A", "#2DD4BF", "#FF9ECF"],
        "HALT_COLOR": "#FF3B5C", "CELL0": "#0D1420", "CELL1": "#FFB454",
        "CELL1_DIM": "#8A5A26",
        "carpet": "dark",
    },
    "paper": {
        # кремово-бумажный фон, графит и терракота — ковёр готов к прямому
        # экспорту иллюстраций в статьи без инверсии цветов
        "label": "Бумага",
        "BG0": "#F7F5F0", "BG1": "#EFECE3", "BG2": "#FBFAF7",
        "BG3": "#E9E5DA", "BG4": "#DED8C9", "BORDER": "#D9D3C5",
        "BORDER_HI": "#B5AC9A", "TEXT": "#2B2A26", "MUT": "#6E6C62",
        "FAINT": "#9C988C", "ACC": "#C65D3B", "ACC_DIM": "#F3DFD3",
        "ACC2": "#1F7A6B", "AMBER": "#A86818", "GREEN": "#3F7D46",
        "RED": "#B33A4A", "PURPLE": "#6C55A0",
        "STATE_COLORS": ["#B22234", "#9E5A14", "#5E5410", "#22663A",
                         "#16607E", "#5C3E8E", "#A04878"],
        "HALT_COLOR": "#9B1C34", "CELL0": "#EFE9DC", "CELL1": "#BA4A2C",
        "CELL1_DIM": "#D8A585",
        "carpet": "paper",
    },
}

CURRENT_THEME = "neon"


def apply_theme(name):
    """Подменить палитру-глобалы модуля. Сами виджеты пересобирает
    BeaverLabApp._apply_theme — уже созданные остаются в старых цветах."""
    global CURRENT_THEME, BG0, BG1, BG2, BG3, BG4, BORDER, BORDER_HI
    global TEXT, MUT, FAINT, ACC, ACC_DIM, ACC2, AMBER, GREEN, RED, PURPLE
    global STATE_COLORS, HALT_COLOR, CELL0, CELL1, CELL1_DIM
    pal = THEMES.get(name) or THEMES["neon"]
    CURRENT_THEME = "paper" if pal is THEMES["paper"] else "neon"
    for key in ("BG0", "BG1", "BG2", "BG3", "BG4", "BORDER", "BORDER_HI",
                "TEXT", "MUT", "FAINT", "ACC", "ACC_DIM", "ACC2", "AMBER",
                "GREEN", "RED", "PURPLE", "HALT_COLOR", "CELL0", "CELL1",
                "CELL1_DIM"):
        globals()[key] = pal[key]
    STATE_COLORS = list(pal["STATE_COLORS"])
    return CURRENT_THEME


def carpet_palette():
    """Палитра ковра для текущей темы (для BB_LAB_FAST.carpet_to_image)."""
    if CURRENT_THEME == "paper" and fast is not None:
        return getattr(fast, "PAPER_COLORS", None)
    return None


apply_theme(os.environ.get("BB_LAB_THEME", "neon").strip().lower()
            or "neon")

UI_FONTS = ["Segoe UI", "SF Pro Text", "Ubuntu", "DejaVu Sans", "Arial"]
MONO_FONTS = ["Cascadia Code", "Consolas", "JetBrains Mono", "Menlo",
              "DejaVu Sans Mono", "Courier New"]

MODE_INSPECT = "inspect"
MODE_SEARCH = "search"

SEARCH_ENUM = "enum"
SEARCH_HUNT = "hunt"
SEARCH_HOLD = "hold"

# Язык интерфейса: русский по умолчанию; BB_LAB_LANG=en — английский.
LANG_EN = os.environ.get("BB_LAB_LANG", "").lower().startswith("en")


def T(ru, en):
    """Двуязычные статические надписи интерфейса."""
    return en if LANG_EN else ru


def fmt_int(v):
    """Числа с разделителями: в русской локали — пробелы."""
    s = f"{int(v):,}"
    return s.replace(",", " ") if not LANG_EN else s


def stars_for(rank, total):
    """Звёзды «сложности узора»: место строки в текущем списке (1..5)."""
    if total <= 1:
        return "●●●●●"
    frac = (total - rank) / max(1, total - 1)   # 1.0 у лидера, 0 у последнего
    k = 1 + int(round(frac * 4))
    return "●" * k + "○" * (5 - k)


def pick_family(candidates, fallback):
    """Первое доступное семейство из списка; иначе — реальное семейство
    системного шрифта по умолчанию.

    Важно: нельзя отдавать «TkDefaultFont» как имя семьи — внутри
    кортежа шрифта ("TkDefaultFont", 8, "bold") Tk считает это
    несуществующим семейством, метрика ломается и текст на кнопках
    пропадает (воспроизведено в минималистичном окружении без Xft).
    """
    try:
        avail = set(tkfont.families())
    except Exception:
        avail = set()
    for c in candidates:
        if c in avail:
            return c
    try:
        real = tkfont.nametofont(fallback).actual("family")
        if real and real not in ("", fallback):
            return real
    except Exception:
        pass
    if avail:
        return sorted(avail)[0]
    return fallback


class Tooltip:
    """Подсказка при наведении: человеческий язык вместо аббревиатур."""

    def __init__(self, widget, ru, en=None, wrap=280):
        self.widget = widget
        self.ru = ru
        self.en = en if en is not None else ru
        self.wrap = wrap
        self._tw = None
        self._after = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _e):
        self._cancel()
        self._after = self.widget.after(450, self._show)

    def _cancel(self):
        if self._after is not None:
            try:
                self.widget.after_cancel(self._after)
            except tk.TclError:
                pass
            self._after = None

    def _show(self):
        self._after = None
        text = T(self.ru, self.en)
        if not text:
            return
        self._hide()
        try:
            x = self.widget.winfo_rootx() + 12
            y = self.widget.winfo_rooty() + max(8, self.widget.winfo_height() // 2 + 12)
            self._tw = tw = tk.Toplevel(self.widget)
            tw.wm_overrideredirect(True)
            try:
                tw.attributes("-topmost", True)
            except tk.TclError:
                pass
            outer = tk.Frame(tw, bg=BORDER_HI)
            outer.pack(fill="both", expand=True)
            inner = tk.Frame(outer, bg=BG3)
            inner.pack(fill="both", expand=True, padx=1, pady=1)
            tk.Label(inner, text=text, bg=BG3, fg=TEXT, justify="left",
                     wraplength=self.wrap, padx=10, pady=7,
                     font=(APP_FONT[0], 9)).pack()
            tw.wm_geometry(f"+{x}+{y}")
        except tk.TclError:
            self._tw = None

    def _hide(self, _e=None):
        self._cancel()
        if self._tw is not None:
            try:
                self._tw.destroy()
            except tk.TclError:
                pass
            self._tw = None


APP_FONT = ["TkDefaultFont"]          # заполняется в BeaverLabApp


def tip(widget, ru, en=None, wrap=280):
    """Прицепить тултип к виджету (текст — пара ru/en)."""
    Tooltip(widget, ru, en, wrap=wrap)
    return widget


# ═════════════════════════════════════════════════════════════════════════
#  ЗВУК ШАГОВ (sonification, опционально) — тихие тональные клики A..F
# ═════════════════════════════════════════════════════════════════════════

class StepSound:
    """Короткие мягкие клики разной тональности по состояниям A..F.

    Бэкенды по убыванию приоритета: winsound (Windows, SND_ASYNC —
    без блокировки интерфейса) → simpleaudio → sounddevice. WAV-буферы
    собираются один раз (синус 45 мс с мягкой огибающей); рядом хранятся
    raw int16-фреймы для альтернативных бэкендов. Если ничего не
    установлено — класс честно неактивен, интерфейс не страдает.
    """

    RATE = 8000
    MS = 45

    def __init__(self):
        self.ok = False
        self.enabled = False
        self.backend = None
        self._last = 0.0
        self._bufs = {}        # WAV-буферы (winsound)
        self._raw = {}         # int16-фреймы (simpleaudio / sounddevice)
        self._ws = None
        self._sa = None
        self._sd = None
        self._np = None
        try:
            import winsound
            self._ws = winsound
            self.backend = "winsound"
            self.ok = True
        except Exception:
            try:
                import simpleaudio                                    # noqa
                self._sa = simpleaudio
                self.backend = "simpleaudio"
                self.ok = True
            except Exception:
                try:
                    import sounddevice                                 # noqa
                    import numpy
                    self._sd = sounddevice
                    self._np = numpy
                    self.backend = "sounddevice"
                    self.ok = True
                except Exception:
                    return
        for i in range(6):
            freq = 392.0 * (2.0 ** (i / 12.0))     # G4 + i полутонов
            raw = self._tone_frames(freq)
            self._raw[i] = raw
            self._bufs[i] = self._wav(raw)
        self._raw["halt"] = self._tone_frames(784.0, double=True)
        self._bufs["halt"] = self._wav(self._raw["halt"])

    def _tone_frames(self, freq, double=False):
        n = int(self.RATE * self.MS / 1000.0)
        frames = bytearray()
        for i in range(n):
            t = i / float(self.RATE)
            env = math.sin(math.pi * i / max(1, n - 1)) ** 2   # огибающая
            f = freq if not double or i < n // 2 else freq * 0.75
            v = int(16000 * env * math.sin(2 * math.pi * f * t))
            frames += struct.pack("<h", max(-32767, min(32767, v)))
        return bytes(frames)

    def _wav(self, frames):
        hdr = (b"RIFF" + struct.pack("<I", 36 + len(frames)) + b"WAVE"
               + b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, self.RATE,
                                        self.RATE * 2, 2, 16)
               + b"data" + struct.pack("<I", len(frames)))
        return hdr + frames

    def play(self, state, halted=False):
        if not (self.ok and self.enabled):
            return
        now = time.perf_counter()
        if now - self._last < 0.045:          # троттлинг: не спамим
            return
        self._last = now
        try:
            idx = -1
            if isinstance(state, str) and state.isalpha() \
                    and state not in ("Z", "H"):
                idx = ord(state) - 65
            key = "halt" if halted else (idx if 0 <= idx < 6 else None)
            if key not in self._raw:
                return
            if self.backend == "winsound":
                self._ws.PlaySound(self._bufs[key],
                                   self._ws.SND_MEMORY
                                   | self._ws.SND_ASYNC
                                   | self._ws.SND_NODEFER)
            elif self.backend == "simpleaudio":
                self._sa.play_buffer(self._raw[key], 1, 2, self.RATE)
            elif self.backend == "sounddevice":
                self._sd.play(self._np.frombuffer(self._raw[key],
                                                  dtype=self._np.int16),
                              self.RATE)
        except Exception:
            self.enabled = False


# ═════════════════════════════════════════════════════════════════════════
#  ГРАФ СОСТОЯНИЙ — живая схема автомата в доке
# ═════════════════════════════════════════════════════════════════════════

class StateGraph(tk.Canvas):
    """Состояния по кругу, дуги-переходы: 0 — пунктир, 1 — сплошная;
    цвет дуги — цвет ЦЕЛЕВОГО состояния. Во время повтора активная дуга
    вспыхивает; наведение на узел подсвечивает его исходящие пути."""

    NODE_R = 15

    def __init__(self, master, app, height=190):
        super().__init__(master, height=height, bg=BG2,
                         highlightthickness=1, highlightbackground=BORDER)
        self.app = app
        self.rules = {}
        self.n = 0
        self.nodes = {}            # s -> (x, y)
        self._arcs = {}            # (s, sym) -> (item, base_color)
        self._cur = None           # (s, sym) — активный переход
        self._hover = -1
        self._drag_s = None        # узел под мышью при перетаскивании
        self._dragged = set()      # узлы с ручной раскладкой
        self._layout_n = -1        # под какое n построена раскладка
        self._halt_pos = (0.0, 0.0)
        self.bind("<Configure>", lambda e: self.rebuild())
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", lambda e: self._set_hover(-1))
        # перетаскивание узлов мышью: на 5–6-состояночных машинах с
        # плотными перекрёстными дугами граф можно «распутать» руками
        # для красивого скриншота
        self.bind("<Button-1>", self._on_press_node)
        self.bind("<B1-Motion>", self._on_drag_node)
        self.bind("<ButtonRelease-1>", self._on_release_node)

    # ── данные ──────────────────────────────────────────────────────────
    def set_rules(self, rules, n):
        self.rules = dict(rules or {})
        if int(n or 0) != self.n:
            # другое число состояний — ручная раскладка сбрасывается;
            # при том же n раскладка сохраняется (правка матрицы правил
            # не разворачивает распутанный граф)
            self._dragged = set()
        self.n = int(n or 0)
        self._cur = None
        self.rebuild()

    def flash(self, state, sym):
        """Вспышка активного перехода (state — буква A..F, sym — 0/1)."""
        try:
            s = ord(state) - 65
        except (TypeError, ValueError):
            s = -1
        self._cur = (s, sym) if 0 <= s < self.n else None
        self._flash_refresh()

    def clear_flash(self):
        self._cur = None
        self._flash_refresh()

    # ── отрисовка ───────────────────────────────────────────────────────
    def rebuild(self):
        self.delete("all")
        self._arcs = {}
        w = max(self.winfo_width(), 200)
        h = max(self.winfo_height(), 120)
        cx, cy = w / 2.0, h / 2.0 - 6
        radius = max(40.0, min(w, h) / 2.0 - 34.0)
        n = max(self.n, 1)
        if getattr(self, "_layout_n", -1) == n and self.nodes \
                and getattr(self, "_dragged", None):
            # ручная раскладка: перетащенные узлы сохраняются, координаты
            # подрезаются в границы холста
            self.nodes = {s: (min(max(x, 24.0), max(24.0, w - 24.0)),
                              min(max(y, 24.0), max(24.0, h - 24.0)))
                          for s, (x, y) in self.nodes.items()}
        else:
            self.nodes = {}
            for s in range(n):
                ang = -math.pi / 2.0 + 2.0 * math.pi * s / n
                self.nodes[s] = (cx + radius * math.cos(ang),
                                 cy + radius * math.sin(ang))
        self._layout_n = n
        # узел остановки — внизу по центру
        hx, hy = cx, h - 18
        self._halt_pos = (hx, hy)
        if n:
            for s, (x, y) in self.nodes.items():
                col = STATE_COLORS[s % len(STATE_COLORS)]
                r = self.NODE_R
                self.create_oval(x - r, y - r, x + r, y + r, fill=BG3,
                                 outline=col, width=2,
                                 tags=("node", str(s)))
                self.create_text(x, y, text=chr(65 + s), fill=col,
                                 font=(self.app.mono_font, 10, "bold"),
                                 tags=("node", str(s)))
            self.create_oval(hx - 14, hy - 12, hx + 14, hy + 12,
                             fill=BG3, outline=HALT_COLOR, width=2,
                             tags="node")
            self.create_text(hx, hy, text=T("СТОП", "STOP"),
                             fill=HALT_COLOR,
                             font=(self.app.ui_font, 7, "bold"),
                             tags="node")
        self._draw_all_arcs()

    def _draw_all_arcs(self):
        """Все дуги-переходы по текущей раскладке (после drag — заново)."""
        hx, hy = getattr(self, "_halt_pos", (0.0, 0.0))
        for (s, sym), rule in sorted(self.rules.items()):
            if s not in self.nodes:
                continue
            _w, _d, ns = rule
            if ns >= self.n:
                tgt = (hx, hy)
                col = HALT_COLOR
            else:
                tgt = self.nodes.get(ns, (hx, hy))
                col = STATE_COLORS[ns % len(STATE_COLORS)]
            self._draw_arc(s, sym, tgt, col)
        self._flash_refresh()

    # ── перетаскивание узлов мышью ──────────────────────────────────────
    def _node_at(self, x, y):
        best, bd = None, 1e9
        for s, (nx, ny) in self.nodes.items():
            d = math.hypot(nx - x, ny - y)
            if d < bd:
                best, bd = s, d
        return best if bd <= self.NODE_R + 6 else None

    def _on_press_node(self, e):
        self._drag_s = self._node_at(e.x, e.y)
        if self._drag_s is not None:
            return "break"

    def _on_drag_node(self, e):
        s = self._drag_s
        if s is None or s not in self.nodes:
            return
        w = max(self.winfo_width(), 200)
        h = max(self.winfo_height(), 120)
        x = min(max(e.x, 24.0), max(24.0, w - 24.0))
        y = min(max(e.y, 24.0), max(24.0, h - 24.0))
        self.nodes[s] = (x, y)
        self._dragged.add(s)
        r = self.NODE_R
        for it in self.find_withtag(str(s)):
            if self.type(it) == "oval":
                self.coords(it, x - r, y - r, x + r, y + r)
            elif self.type(it) == "text":
                self.coords(it, x, y)
        self._draw_all_arcs()
        return "break"

    def _on_release_node(self, _e):
        self._drag_s = None

    def _draw_arc(self, s, sym, tgt, col):
        x0, y0 = self.nodes[s]
        x1, y1 = tgt
        dx, dy = x1 - x0, y1 - y0
        dist = math.hypot(dx, dy) or 1.0
        if s == tgt or (abs(dx) < 1 and abs(dy) < 1):
            # петля: бублик над/под узлом
            r = self.NODE_R
            bow = 26 if sym == 0 else -26
            item = self.create_line(x0, y0 - r, x0 + bow, y0 - r
                                    - 14 * (1 if bow > 0 else -1),
                                    x0, y0 - r,
                                    smooth=True, splinesteps=16,
                                    dash=(4, 3) if sym == 0 else None,
                                    fill=col, width=2, arrow="last",
                                    activefill=TEXT, tags="arc")
            # ОБЯЗАТЕЛЬНО (item, col): раньше здесь писался пустой список,
            # и петля «в себя» никогда не вспыхивала в повторе и не
            # тускнела при наведении на другой узел
            self._arcs[(s, sym)] = (item, col)
            return
        # кривая с боковым смещением: 0 и 1 рисуются по разные стороны
        off = 22.0 if sym == 0 else -22.0
        mx, my = (x0 + x1) / 2.0 + (-dy / dist) * off, \
            (y0 + y1) / 2.0 + (dx / dist) * off
        pad = self.NODE_R + 3.0
        sx = x0 + dx / dist * pad
        sy = y0 + dy / dist * pad
        ex = x1 - dx / dist * (pad - 4)
        ey = y1 - dy / dist * (pad - 4)
        item = self.create_line(sx, sy, mx, my, ex, ey, smooth=True,
                                splinesteps=24,
                                dash=(4, 3) if sym == 0 else None,
                                fill=col, width=2, arrow="last",
                                tags="arc")
        self._arcs[(s, sym)] = (item, col)

    def _flash_refresh(self):
        for (s, sym), val in self._arcs.items():
            if not isinstance(val, tuple):
                continue
            item, col = val
            active = self._cur == (s, sym)
            try:
                self.itemconfig(item, width=4 if active else 2,
                                fill=TEXT if active else col)
            except tk.TclError:
                pass
        # активный узел — светлое кольцо
        try:
            for s in self.nodes:
                items = self.find_withtag(f"node && {s}")
                col = TEXT if (self._cur and self._cur[0] == s) \
                    else STATE_COLORS[s % len(STATE_COLORS)]
                for it in items:
                    if self.type(it) == "oval":
                        self.itemconfig(it, outline=col,
                                        width=3 if self._cur
                                        and self._cur[0] == s else 2)
        except (tk.TclError, KeyError):
            pass

    def _set_hover(self, s):
        if s == self._hover:
            return
        self._hover = s
        for (src, _sym), val in self._arcs.items():
            if not isinstance(val, tuple):
                continue
            item, col = val
            dim = (self._hover >= 0 and src != self._hover)
            active = self._cur == (src, _sym)
            try:
                self.itemconfig(item, stipple="gray50" if dim else "",
                                width=4 if active else 2,
                                fill=TEXT if active else col)
            except tk.TclError:
                pass

    def _on_motion(self, e):
        best, bd = -1, 1e9
        for s, (x, y) in self.nodes.items():
            d = math.hypot(e.x - x, e.y - y)
            if d < bd:
                bd, best = d, s
        self._set_hover(best if bd <= self.NODE_R + 8 else -1)


# ═════════════════════════════════════════════════════════════════════════════
#  МЕЛКИЕ ВИДЖЕТЫ
# ═════════════════════════════════════════════════════════════════════════════

class GlowDot(tk.Canvas):
    """Пульсирующий индикатор состояния."""

    def __init__(self, master, size=12, color=GREEN, **kw):
        super().__init__(master, width=size, height=size, bg=master["bg"],
                         highlightthickness=0, **kw)
        self.size = size
        self.color = color
        self.on = True
        self._phase = 0
        self._job = None
        self._draw()
        self._tick()

    def _draw(self):
        self.delete("all")
        s = self.size
        c = self.color if self.on else FAINT
        self.create_oval(2, 2, s - 2, s - 2, fill=c, outline=c)
        if self.on and self._phase >= 4:
            self.create_oval(0, 0, s, s, outline=c, width=1)

    def _tick(self):
        # пульс только при активности: в простое цепочку after гасим,
        # чтобы не гонять цикл событий Tkinter вхолостую
        self._job = None
        self._phase = (self._phase + 1) % 8
        self._draw()
        if self.on:
            self._job = self.after(220, self._tick)

    def set_on(self, on):
        on = bool(on)
        if on == self.on:
            return
        self.on = on
        self._phase = 0
        self._draw()
        if self.on and self._job is None and self.winfo_exists():
            self._job = self.after(220, self._tick)


class StatChip(tk.Frame):
    """Плашка «значение + подпись»."""

    def __init__(self, master, label, value="—", color=TEXT, app=None, **kw):
        super().__init__(master, bg=BG2, highlightthickness=1,
                         highlightbackground=BORDER, **kw)
        self.app = app
        self.vlbl = tk.Label(self, text=value, bg=BG2, fg=color,
                             font=(app.mono_font, 13, "bold"))
        self.vlbl.pack(anchor="w", padx=10, pady=(6, 0))
        self.llbl = tk.Label(self, text=label.upper(), bg=BG2, fg=FAINT,
                             font=(app.ui_font, 7, "bold"))
        self.llbl.pack(anchor="w", padx=10, pady=(0, 6))

    def set(self, value, color=None):
        self.vlbl.config(text=str(value))
        if color:
            self.vlbl.config(fg=color)


class TapeCanvas(tk.Canvas):
    """Лента машины Тьюринга: окно клеток вокруг головки."""

    CELL = 26

    def __init__(self, master, app, height=148):
        super().__init__(master, height=height, bg=BG2,
                         highlightthickness=1, highlightbackground=BORDER)
        self.app = app
        self.head = 0
        self.cells = {}
        self.state = "A"
        self.n_states = 4
        self.halted = False
        self.origin = 0          # абсолютная позиция левой клетки
        self.bind("<Configure>", lambda e: self.redraw())

    def show(self, cells, head, state, n_states, halted=False):
        self.cells = cells
        self.head = head
        self.state = state
        self.n_states = n_states
        self.halted = halted
        self.redraw()

    def redraw(self):
        self.delete("all")
        w = max(self.winfo_width(), 100)
        h = int(self["height"])
        cell = self.CELL
        n = w // cell + 2
        left = self.head - (n - 1) // 2
        y = 44
        ch = 40
        for i in range(n):
            pos = left + i
            sym = self.cells.get(pos, 0)
            x0 = i * cell
            x1 = x0 + cell
            fill = CELL1 if sym else CELL0
            if sym and self.halted:
                fill = "#FFD08A"
            self.create_rectangle(x0 + 1, y, x1, y + ch, fill=fill,
                                  outline=BORDER, width=1)
            if pos % 5 == 0:
                self.create_text(x0 + cell // 2, y + ch + 10,
                                 text=str(pos), fill=FAINT,
                                 font=(self.app.mono_font, 8))
        hx = (self.head - left) * cell + cell // 2
        self.create_polygon(hx - 8, y - 14, hx + 8, y - 14, hx, y - 2,
                            fill=ACC, outline="")
        self.create_line(hx, y - 12, hx, y + ch + 2, fill=ACC, width=1)
        st = self.state
        st_idx = (ord(st) - 65) if isinstance(st, str) and st.isalpha() \
            else -1
        # Z/H — остановка; любая буква вне диапазона состояний машины
        # тоже трактуется как остановка (защита от нестандартных имён)
        if self.halted or st in ("Z", "H"):
            scolor = HALT_COLOR
        elif 0 <= st_idx < max(1, self.n_states):
            scolor = STATE_COLORS[min(len(STATE_COLORS) - 1, st_idx)]
        else:
            scolor = ACC
        self.create_rectangle(hx - 22, y - 40, hx + 22, y - 18,
                              fill=BG3, outline=BORDER_HI)
        self.create_text(hx, y - 29, text=self.state,
                         fill=scolor, font=(self.app.mono_font, 10, "bold"))
        self.create_text(12, 14, anchor="w", fill=FAINT,
                         text=T("ЛЕНТА", "TAPE"),
                         font=(self.app.ui_font, 7, "bold"))
        self.create_text(w - 12, 14, anchor="e",
                         text=T(f"окно: клетки {left} .. {left + n - 1}",
                                f"window: cells {left} .. {left + n - 1}"),
                         fill=FAINT, font=(self.app.mono_font, 8))


class RulesGrid(tk.Frame):
    """Интерактивная матрица правил «Состояние × Символ».

    Клик по чипу меняет свою часть правила: запись 0↔1, сдвиг ←↔→,
    следующее состояние A…N↔СТОП. TNF-строка пересобирается сама.
    """

    def __init__(self, master, app, on_change=None):
        super().__init__(master, bg=BG1)
        self.app = app
        self.on_change = on_change
        self.rows = []            # список строк-чанков ('1RB0LC' / '---')
        self.n_states = 0
        self.chips = {}           # (s, sym) -> (frame, lbl_w, lbl_d, lbl_n)
        self._cur = None          # (s, sym) — подсветка выполняемого перехода
        self._building = False

    # ── сборка/обновление ────────────────────────────────────────────────
    def set_table(self, table_str):
        """Загрузить таблицу (можно частичную, с '---') и перерисовать."""
        self.rows = (table_str or "").split("_") if table_str else []
        self.n_states = len(self.rows)
        self._cur = None
        self._build()

    def set_n_states(self, n):
        """Сменить число состояний: новые строки — '---' (не определено)."""
        n = max(2, min(6, int(n)))
        rows = list(self.rows) or ["---" * 2] * max(1, n)
        while len(rows) < n:
            rows.append("------")
        self.rows = rows[:n]
        self.n_states = n
        self._build()
        self._emit()

    def _build(self):
        self._building = True
        for w in self.winfo_children():
            w.destroy()
        self.chips = {}
        head = tk.Frame(self, bg=BG1)
        head.pack(fill="x", padx=(46, 2), pady=(2, 0))
        for sym in (0, 1):
            lbl = tk.Label(head, text=T(f"если читает {sym}", f"if reads {sym}"),
                           bg=BG1, fg=MUT, font=(self.app.ui_font, 8))
            lbl.pack(side="left", expand=True, fill="x", padx=2)
        for ri in range(self.n_states):
            row = self.rows[ri] if ri < len(self.rows) else "------"
            line = tk.Frame(self, bg=BG1)
            line.pack(fill="x", pady=1)
            scol = STATE_COLORS[ri % len(STATE_COLORS)]
            tk.Label(line, text=f"q{ri}", bg=BG1, fg=scol, width=4,
                     anchor="w", font=(self.app.mono_font, 10, "bold")
                     ).pack(side="left")
            for sym in (0, 1):
                chunk = row[sym * 3:(sym + 1) * 3]
                if len(chunk) < 3:
                    chunk = "---"
                cell = tk.Frame(line, bg=BG3, highlightthickness=1,
                                highlightbackground=BORDER)
                cell.pack(side="left", padx=2, ipady=1)
                lbl_w, lbl_d, lbl_n = (
                    self._chip(cell, chunk, ri, sym, k) for k in range(3))
                for lbl in (lbl_w, lbl_d, lbl_n):
                    lbl.pack(side="left", padx=1, ipadx=1)
                self.chips[(ri, sym)] = (cell, lbl_w, lbl_d, lbl_n)
                self._paint_chip(ri, sym, chunk)
        self._building = False

    def _chip(self, cell, chunk, ri, sym, k):
        text = self._chip_text(chunk, k)
        lbl = tk.Label(cell, text=text, bg=BG3, width=3, cursor="hand2",
                       font=(self.app.mono_font, 9, "bold"))
        lbl.bind("<Button-1>",
                 lambda _e, ri=ri, sym=sym, k=k: self._cycle(ri, sym, k, +1))
        lbl.bind("<Button-3>",
                 lambda _e, ri=ri, sym=sym, k=k: self._cycle(ri, sym, k, -1))
        tip(lbl,
            ("клик — сменить: 0 ↔ 1 (что пишет)" if k == 0 else
             "клик — сменить: сдвиг ← ↔ →" if k == 1 else
             "клик — сменить: куда переходит (A…СТОП)"),
            ("click to toggle: write 0 ↔ 1" if k == 0 else
             "click to toggle: move ← ↔ →" if k == 1 else
             "click to toggle: next state A…STOP"))
        return lbl

    @staticmethod
    def _chip_text(chunk, k):
        if chunk == "---" or len(chunk) < 3:
            return "—"
        ch = chunk[k]
        if k == 1:
            return "→" if ch == "R" else "←"
        return ch

    def _paint_chip(self, ri, sym, chunk):
        cell, lbl_w, lbl_d, lbl_n = self.chips[(ri, sym)]
        undef = chunk == "---" or len(chunk) < 3
        halt = (not undef) and chunk[2] in ("Z", "H")
        is_cur = self._cur == (ri, sym)
        cell.config(bg=BG4 if is_cur else BG3,
                    highlightbackground=ACC if is_cur else BORDER)
        for lbl in (lbl_w, lbl_d, lbl_n):
            lbl.config(bg=BG4 if is_cur else BG3)
        col_w = FAINT if undef else TEXT
        col_d = FAINT if undef else ACC
        if undef:
            col_n = FAINT
        elif halt:
            col_n = HALT_COLOR
        else:
            ti = ord(chunk[2]) - 65
            col_n = STATE_COLORS[ti % len(STATE_COLORS)]
        lbl_w.config(fg=col_w)
        lbl_d.config(fg=col_d)
        lbl_n.config(fg=col_n)

    def _cycle(self, ri, sym, k, step):
        if self._building or ri >= len(self.rows):
            return
        row = self.rows[ri]
        chunk = row[sym * 3:(sym + 1) * 3]
        if len(chunk) < 3:
            chunk = "---"
        if chunk == "---":
            chunk = "1RA" if k != 2 else f"1R{chr(65 + min(ri, self.n_states - 1))}"
        else:
            if k == 0:
                chunk = ("0" if chunk[0] == "1" else "1") + chunk[1:]
            elif k == 1:
                chunk = chunk[0] + ("L" if chunk[1] == "R" else "R") + chunk[2]
            else:
                letters = [chr(65 + i) for i in range(self.n_states)] + ["Z"]
                idx = letters.index(chunk[2]) if chunk[2] in letters else 0
                idx = (idx + step) % len(letters)
                chunk = chunk[:2] + letters[idx]
        row = row[:sym * 3] + chunk + row[sym * 3 + 3:]
        self.rows[ri] = row
        self._paint_chip(ri, sym, chunk)
        self._emit()

    def _emit(self):
        if self.on_change:
            self.on_change("_".join(self.rows))

    # ── подсветка выполняемого перехода (как в старой RulesCanvas) ───────
    def highlight(self, state, sym):
        try:
            self._cur = (ord(state) - 65, sym)
        except (TypeError, ValueError):
            self._cur = None
        self._repaint_all()

    def clear_highlight(self):
        self._cur = None
        self._repaint_all()

    def _repaint_all(self):
        for (ri, sym) in list(self.chips):
            if ri < len(self.rows):
                chunk = self.rows[ri][sym * 3:(sym + 1) * 3]
                self._paint_chip(ri, sym, chunk)


class SpeedChart(tk.Canvas):
    """График скорости (машин/с) и накопленных остановок — живёт в ящике."""

    def __init__(self, master, app, height=210):
        super().__init__(master, height=height, bg=BG2,
                         highlightthickness=1, highlightbackground=BORDER)
        self.app = app
        self.t = []
        self.speed = []
        self.halt = []
        self.t0 = None
        self.bind("<Configure>", lambda e: self.redraw())

    def reset(self):
        self.t = []
        self.speed = []
        self.halt = []
        self.t0 = None
        self.redraw()

    def add(self, speed, halt, t=None):
        # t — метка воркера (секунды от старта прогона); локальные часы
        # UI идут в ход только как запасной путь, когда воркер (ядро lab)
        # ещё не передаёт elapsed. Если строить график по времени прихода
        # сообщений, любое подвисание интерфейса рисует ложные пики и
        # провалы скорости
        if t is None:
            if self.t0 is None:
                self.t0 = time.perf_counter()
            t = time.perf_counter() - self.t0
        self.t.append(max(0.0, float(t)))
        self.speed.append(max(0, speed))
        self.halt.append(max(0, halt))
        self.redraw()

    def redraw(self):
        self.delete("all")
        w = max(self.winfo_width(), 200)
        h = max(int(self.winfo_height()), 120)
        pad_l, pad_r, pad_t, pad_b = 56, 14, 18, 26
        self.create_text(12, 8, anchor="w", fill=FAINT,
                         text=T("СКОРОСТЬ ПРОГОНА", "RUN SPEED"),
                         font=(self.app.ui_font, 7, "bold"))
        if len(self.t) < 2:
            self.create_text(w // 2, h // 2,
                             text=T("нет данных — запустите прогон",
                                    "no data — run a job"),
                             fill=FAINT, font=(self.app.ui_font, 9))
            return
        n = len(self.t)
        tmax = max(self.t[-1], 1e-9)
        smax = max(self.speed) or 1
        hmax = max(self.halt) or 1
        x = lambda tt: pad_l + (w - pad_l - pad_r) * tt / tmax
        y_s = lambda v: pad_t + (h - pad_t - pad_b) * (1 - v / smax)
        y_h = lambda v: pad_t + (h - pad_t - pad_b) * (1 - v / hmax)
        for gy in range(5):
            yy = pad_t + (h - pad_t - pad_b) * gy / 4
            self.create_line(pad_l, yy, w - pad_r, yy, fill=BG4)
        self.create_line(pad_l, pad_t, pad_l, h - pad_b, fill=BORDER)
        self.create_line(pad_l, h - pad_b, w - pad_r, h - pad_b, fill=BORDER)
        pts = []
        for i in range(n):
            pts.extend((x(self.t[i]), y_s(self.speed[i])))
        self.create_line(*pts, fill=ACC, width=2, smooth=True)
        pts = []
        for i in range(n):
            pts.extend((x(self.t[i]), y_h(self.halt[i])))
        self.create_line(*pts, fill=GREEN, width=2, smooth=True)
        self.create_text(w - pad_r, 10, anchor="e", fill=ACC,
                         text=f"{self.speed[-1]:,} маш/с",
                         font=(self.app.mono_font, 9, "bold"))
        self.create_text(w - pad_r, 26, anchor="e", fill=GREEN,
                         text=f"halt: {self.halt[-1]:,}",
                         font=(self.app.mono_font, 9))
        self.create_text(pad_l - 6, pad_t, anchor="e", fill=FAINT,
                         text=f"{smax:,}", font=(self.app.mono_font, 7))
        self.create_text(pad_l - 6, h - pad_b, anchor="e", fill=FAINT,
                         text="0", font=(self.app.mono_font, 7))
        self.create_text((pad_l + w - pad_r) // 2, h - 10, fill=FAINT,
                         text=T(f"время: {self.t[-1]:.1f} с",
                                f"time: {self.t[-1]:.1f} s"),
                         font=(self.app.mono_font, 8))


# ═════════════════════════════════════════════════════════════════════════════
#  ХОЛСТ КОВРА: зум, панорама, HUD, мини-карта
# ═════════════════════════════════════════════════════════════════════════════

class RenderCanvas(tk.Canvas):
    """Ковёр с зумом колесом, панорамированием, HUD под курсором
    и мини-картой-навигатором при зуме >2×."""

    THUMB_W = 150

    def __init__(self, master, app, height=520):
        super().__init__(master, height=height, bg=BG2,
                         highlightthickness=1, highlightbackground=BORDER)
        self.app = app
        self.pil = None
        self.res = None             # словарь render_carpet — геометрия для HUD
        self.zoom = 1.0
        self.offx = 0.0
        self.offy = 0.0
        self._photo = None
        self._thumb_photo = None
        self._thumb = None
        self._thumb_box = None      # (x0, y0, x1, y1) мини-карты на холсте
        self._drag = None
        self._map_drag = False
        self._motion = None
        self._view_key = None      # кэш вида: (gen, zoom, offx, offy, w, h)
        self._view_photo = None
        self._redraw_job = None    # отложенная перерисовка (дебаунс)
        self._gen = 0              # поколение картинки для кэша
        self.bind("<Configure>", lambda e: self._redraw_soon())
        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Button-4>", lambda e: self._zoom_step(1.25, e.x, e.y))
        self.bind("<Button-5>", lambda e: self._zoom_step(0.8, e.x, e.y))
        self.bind("<MouseWheel>", self._on_wheel)
        self.bind("<Double-Button-1>", lambda e: self.reset_view())
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", self._on_leave)
        # правый клик — контекстное меню: «развернуть пошагово вокруг
        # этого места» (из символьного ковра), копирование шага/клетки,
        # сброс вида
        self.bind("<Button-3>", self._on_ctx_menu)
        # плашка «Сброс вида» прямо на холсте: при сильном зуме вид легко
        # потерять, а про двойной клик знает не каждый
        self.btn_reset_view = tk.Button(
            self, text=T("Сброс вида", "Reset view"),
            command=self.reset_view, bd=0, bg=BG3, fg=ACC,
            activebackground=BG4, activeforeground=TEXT, cursor="hand2",
            font=(self.app.ui_font, 8, "bold"), padx=9, pady=3)
        tip(self.btn_reset_view,
            "Вписать ковёр в окно целиком (то же, что двойной клик по "
            "холсту).",
            "Fit the whole carpet to the window (same as double-click on "
            "the canvas).")

    # ── контекстное меню ковра ──────────────────────────────────────────
    def _on_ctx_menu(self, e):
        if self.pil is None or self.res is None:
            return
        menu = tk.Menu(self, tearoff=0, font=(self.app.ui_font, 9))
        pos = self._image_to_view(e.x, e.y)
        if self.res.get("mode") == "symbolic" and pos is not None:
            menu.add_command(
                label=T("Развернуть пошагово вокруг этого места",
                        "Expand step-by-step around this spot"),
                command=lambda: self._expand_symbolic_here(e))
            menu.add_separator()
        if pos is not None:
            ix, iy = pos
            res = self.res
            ru = max(1, int(res.get("rows_used")
                            or res["carpet"].shape[0]))
            thinned = ru != int(res["steps"])
            if thinned:
                step = int(round((iy + 0.5) * int(res["steps"]) / ru))
            else:
                step = iy + 1
            off = self._geometry()
            cell = (off + ix) if off is not None else ix
            menu.add_command(
                label=T(f"Копировать: шаг {fmt_int(step)}, клетка "
                        f"{fmt_int(cell)}",
                        f"Copy: step {step:,}, cell {cell:,}"),
                command=lambda: self._copy_step_cell(step, cell))
            menu.add_separator()
        menu.add_command(label=T("Сброс вида (двойной клик)",
                                 "Reset view (double-click)"),
                         command=self.reset_view)
        try:
            self.tk.call("tk_popup", menu, e.x_root, e.y_root)
        finally:
            try:
                menu.grab_release()
            except Exception:
                pass

    def _copy_step_cell(self, step, cell):
        txt = f"step={step} cell={cell}"
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(txt)
        self.app.log("ok", T(f"Скопировано: {txt}", f"Copied: {txt}"))

    def _expand_symbolic_here(self, e):
        """Правый клик на символьном ковре: строка под курсором →
        пошаговый рендер до соответствующего шага."""
        pos = self._image_to_view(e.x, e.y)
        if pos is None:
            return
        _ix, iy = pos
        self.app.expand_symbolic_row(iy, self.res)

    # ── данные ───────────────────────────────────────────────────────
    def set_image(self, pil, res=None):
        self.pil = pil
        self.res = res
        self._thumb = None
        self._gen += 1             # новая картинка — кэш вида сброшен
        self._view_key = None
        self._view_photo = None
        self.reset_view()

    def _image_to_view(self, e_x, e_y):
        """Пиксель изображения под точкой холста (или None)."""
        if self.pil is None:
            return None
        w = max(self.winfo_width(), 200)
        h = max(self.winfo_height(), 200)
        if self.zoom < 1.0:
            zw = max(1, int(self.pil.width * self.zoom))
            zh = max(1, int(self.pil.height * self.zoom))
            ox, oy = (w - zw) // 2, (h - zh) // 2
            ix = (e_x - ox) / self.zoom
            iy = (e_y - oy) / self.zoom
        else:
            ix = self.offx + e_x / self.zoom
            iy = self.offy + e_y / self.zoom
        if 0 <= ix < self.pil.width and 0 <= iy < self.pil.height:
            return int(ix), int(iy)
        return None

    def _geometry(self):
        """Абсолютная клетка ленты для колонки изображения."""
        res = self.res
        if res is None:
            return None
        lo, hi, span = int(res["lo"]), int(res["hi"]), int(res["span"])
        return ((lo + hi) // 2 - span // 2)

    # ── HUD ──────────────────────────────────────────────────────────────
    def _on_motion(self, e):
        self._motion = (e.x, e.y)
        self._draw_hud()

    def _on_leave(self, _e):
        self._motion = None
        self.delete("hud")

    def _draw_hud(self):
        self.delete("hud")
        if self.pil is None or self.res is None or self._motion is None:
            return
        pos = self._image_to_view(*self._motion)
        if pos is None:
            return
        ix, iy = pos
        res = self.res
        carpet = res["carpet"]
        rows, cols = carpet.shape
        if not (0 <= iy < rows and 0 <= ix < cols):
            return
        # шаг: при прореживании строк — приблизительно (честная «~»)
        ru = max(1, int(res["rows_used"]))
        thinned = ru != int(res["steps"])
        if thinned:
            step = int(round((iy + 0.5) * int(res["steps"]) / ru))
            step_s = "~" + fmt_int(step)
        else:
            step = iy + 1
            step_s = fmt_int(step)
        off = self._geometry()
        cell_abs = (off + ix) if off is not None else ix
        head_col = int(res["head"][iy]) if iy < len(res["head"]) else -1
        state_idx = int(res["head_state"][iy]) if iy < len(res["head_state"]) \
            else -1
        halt_state = int(res.get("halt_state", -1))
        # переход в этом состоянии
        rules = getattr(self.app, "rep_rules", {})
        sym_here = int(carpet[iy, ix])
        rule_txt = ""
        st_letter = "?"
        st_col = MUT
        if 0 <= state_idx < halt_state:
            st_letter = chr(65 + state_idx)
            st_col = STATE_COLORS[state_idx % len(STATE_COLORS)]
            r = rules.get((state_idx, sym_here))
            if r is not None:
                w, d, ns = r
                move = T("сдвиг →", "move →") if d == 1 else T("сдвиг ←", "move ←")
                if ns >= halt_state:
                    rule_txt = T(f"пишет {w}, {move}, СТОП",
                                 f"writes {w}, {move}, STOP")
                else:
                    rule_txt = T(f"пишет {w}, {move}, в {chr(65 + ns)}",
                                 f"writes {w}, {move}, to {chr(65 + ns)}")
        elif state_idx == halt_state:
            st_letter = T("СТОП", "STOP")
            st_col = HALT_COLOR
        line1 = T(f"Шаг: {step_s}   Клетка: {fmt_int(cell_abs)}   "
                  f"Состояние: {st_letter}",
                  f"Step: {step_s}   Cell: {fmt_int(cell_abs)}   "
                  f"State: {st_letter}")
        line2 = rule_txt or T("клетка ленты: ", "tape cell: ") + str(sym_here)
        w = max(self.winfo_width(), 200)
        h = max(self.winfo_height(), 200)
        tx = min(max(self._motion[0] + 16, 8), w - 380)
        ty = min(max(self._motion[1] + 16, 8), h - 56)
        self.create_rectangle(tx, ty, tx + 372, ty + 46, fill=BG3,
                              outline=BORDER_HI, tags="hud")
        self.create_text(tx + 10, ty + 13, anchor="w", text=line1,
                         fill=TEXT, font=(self.app.mono_font, 10, "bold"),
                         tags="hud")
        self.create_text(tx + 10, ty + 32, anchor="w", text=line2,
                         fill=st_col if rule_txt else MUT,
                         font=(self.app.mono_font, 9), tags="hud")
        # маркер головки в этой строке
        if 0 <= head_col < cols and head_col == ix:
            px, py = self._view_point(ix, iy)
            self.create_oval(px - 5, py - 5, px + 5, py + 5,
                             outline=ACC2, width=2, tags="hud")

    def _view_point(self, ix, iy):
        """Обратное преобразование: пиксель изображения → точка холста."""
        w = max(self.winfo_width(), 200)
        h = max(self.winfo_height(), 200)
        if self.zoom < 1.0:
            zw = max(1, int(self.pil.width * self.zoom))
            zh = max(1, int(self.pil.height * self.zoom))
            ox, oy = (w - zw) // 2, (h - zh) // 2
            return ox + ix * self.zoom, oy + iy * self.zoom
        return (ix - self.offx) * self.zoom, (iy - self.offy) * self.zoom

    # ── мини-карта ───────────────────────────────────────────────────────
    def _minimap_visible(self):
        if self.pil is None or self.zoom <= 2.0:
            return False
        w = max(self.winfo_width(), 200)
        h = max(self.winfo_height(), 200)
        return (self.pil.width > w / self.zoom
                or self.pil.height > h / self.zoom)

    def _make_thumb(self):
        if self._thumb is None and self.pil is not None:
            tw = self.THUMB_W
            th = max(24, int(self.pil.height * tw / max(1, self.pil.width)))
            if th > 120:
                th = 120
                tw = max(40, int(self.pil.width * th / max(1, self.pil.height)))
            self._thumb = self.pil.resize((tw, th), Image.NEAREST)
        return self._thumb

    def _minimap_at(self, x, y):
        """Точка мини-карты → (колонка, строка) изображения или None."""
        box = self._thumb_box
        if box is None or not (box[0] <= x <= box[2] and box[1] <= y <= box[3]):
            return None
        thumb = self._make_thumb()
        if thumb is None:
            return None
        fx = (x - box[0]) / max(1, box[2] - box[0]) * self.pil.width
        fy = (y - box[1]) / max(1, box[3] - box[1]) * self.pil.height
        return max(0, min(self.pil.width - 1, fx)), \
            max(0, min(self.pil.height - 1, fy))

    def _center_on(self, ix, iy, defer=False):
        w = max(self.winfo_width(), 200)
        h = max(self.winfo_height(), 200)
        self.offx = ix - w / (2 * self.zoom)
        self.offy = iy - h / (2 * self.zoom)
        self._clamp()
        if defer:
            self._redraw_soon()
        else:
            self.redraw()

    # ── «режиссёр зума»: вид как прямоугольник в клетках ковра ───────────
    def get_view_rect(self):
        """Текущий вид: (x0, y0, w, h) в пикселях изображения (= клетках
        ковра). Для «Зафиксировать кадр финала» и экспорта видео."""
        if self.pil is None:
            return None
        w = max(self.winfo_width(), 200)
        h = max(self.winfo_height(), 200)
        if self.zoom < 1.0:
            return (0, 0, self.pil.width, self.pil.height)
        x0 = max(0, min(int(self.offx), self.pil.width - 2))
        y0 = max(0, min(int(self.offy), self.pil.height - 2))
        vw = max(4, min(self.pil.width - x0, int(w / self.zoom)))
        vh = max(4, min(self.pil.height - y0, int(h / self.zoom)))
        return (x0, y0, vw, vh)

    def set_view_rect(self, rect):
        """Показать прямоугольник (x0, y0, w, h) изображения на экране."""
        if self.pil is None or rect is None:
            return
        x0, y0, vw, vh = rect
        vw = max(4, min(vw, self.pil.width))
        vh = max(4, min(vh, self.pil.height))
        w = max(self.winfo_width(), 200)
        h = max(self.winfo_height(), 200)
        zmin = min(w / self.pil.width, h / self.pil.height, 10.0)
        z = max(zmin, min(64.0, min(w / vw, h / vh)))
        self.zoom = z
        self._center_on(x0 + vw / 2.0, y0 + vh / 2.0)

    # ── зум/панорама (унаследованное поведение) ──────────────────────────
    def set_zoom(self, z):
        if self.pil is None:
            return
        w = max(self.winfo_width(), 200)
        h = max(self.winfo_height(), 200)
        zmin = min(w / self.pil.width, h / self.pil.height, 10.0)
        self.zoom = max(zmin, min(64.0, z))
        self._clamp()
        self.redraw()

    def reset_view(self):
        if self.pil is None:
            self.redraw()
            return
        cw = max(self.winfo_width(), 200)
        ch = max(self.winfo_height(), 200)
        self.zoom = min(cw / self.pil.width, ch / self.pil.height, 10.0)
        self.offx = self.offy = 0.0
        self.redraw()

    def _on_wheel(self, e):
        self._zoom_step(1.25 if e.delta > 0 else 0.8, e.x, e.y)

    def _zoom_step(self, factor, cx, cy):
        if self.pil is None:
            return
        cw = max(self.winfo_width(), 200)
        ch = max(self.winfo_height(), 200)
        zmin = min(cw / self.pil.width, ch / self.pil.height, 10.0)
        nz = max(zmin, min(64.0, self.zoom * factor))
        if nz == self.zoom:
            return
        ax = self.offx + cx / self.zoom
        ay = self.offy + cy / self.zoom
        self.zoom = nz
        self.offx = ax - cx / nz
        self.offy = ay - cy / nz
        self._clamp()
        self.redraw()

    def _clamp(self):
        if self.pil is None:
            return
        cw = max(self.winfo_width(), 200)
        ch = max(self.winfo_height(), 200)
        vw, vh = cw / self.zoom, ch / self.zoom
        self.offx = max(0.0, min(self.offx, max(0.0, self.pil.width - vw)))
        self.offy = max(0.0, min(self.offy, max(0.0, self.pil.height - vh)))

    def _on_press(self, e):
        if self._minimap_at(e.x, e.y) is not None:
            self._map_drag = True
            self._center_on(*self._minimap_at(e.x, e.y))
            return
        self._map_drag = False
        self._drag = (e.x, e.y)

    def _on_drag(self, e):
        if self._map_drag:
            pos = self._minimap_at(e.x, e.y)
            if pos is not None:
                self._center_on(*pos, defer=True)
            return
        if self._drag is None or self.pil is None:
            return
        # панорамирование шлёт десятки событий в секунду — тяжёлую
        # пересборку PhotoImage отдаём дебаунсу, чтобы не проседать
        # на больших мониторах (4K)
        self.offx -= (e.x - self._drag[0]) / self.zoom
        self.offy -= (e.y - self._drag[1]) / self.zoom
        self._drag = (e.x, e.y)
        self._clamp()
        self._redraw_soon()

    def _on_release(self, _e):
        self._drag = None
        self._map_drag = False
        if self._redraw_job is not None:
            # последний кадр панорамирования — сразу, без ожидания
            try:
                self.after_cancel(self._redraw_job)
            except Exception:
                pass
            self._redraw_job = None
            self.redraw()

    # ── отрисовка ────────────────────────────────────────────────────────
    def _redraw_soon(self):
        """Дебаунс тяжёлой перерисовки: не чаще ~30 кадров/с."""
        if self._redraw_job is None:
            self._redraw_job = self.after(33, self._redraw_now)

    def _redraw_now(self):
        self._redraw_job = None
        try:
            self.redraw()
        except tk.TclError:
            pass

    def redraw(self):
        self.delete("all")
        self._thumb_box = None
        w = max(self.winfo_width(), 200)
        h = max(self.winfo_height(), 200)
        if hasattr(self.app, "lbl_zoom"):
            try:
                self.app.lbl_zoom.config(text=f"×{self.zoom:.2f}"
                                         if self.pil else "")
            except tk.TclError:
                pass
        # плашка «Сброс вида» — только когда есть что показывать
        try:
            if self.pil is None:
                self.btn_reset_view.place_forget()
            else:
                self.btn_reset_view.place(relx=1.0, x=-12, y=12,
                                          anchor="ne")
        except tk.TclError:
            pass
        if self.pil is None or not (HAVE_PIL_GUI and HAVE_IMAGETK_GUI):
            if not HAVE_PIL_GUI:
                msg = T("Pillow не установлен — pip install pillow",
                        "Pillow missing — pip install pillow")
            elif not HAVE_IMAGETK_GUI:
                msg = T("Pillow есть, но ImageTk недоступен. "
                        "Linux: sudo apt install python3-tk, затем "
                        "pip install --force-reinstall pillow",
                        "Pillow present, but ImageTk unavailable. "
                        "Linux: sudo apt install python3-tk, then "
                        "pip install --force-reinstall pillow")
            else:
                msg = T("демо-ковёр появляется через пару секунд…",
                        "demo carpet appears in a few seconds…")
            self.create_text(w // 2, h // 2, text=msg, fill=FAINT,
                             font=(self.app.ui_font, 10))
            return
        # кэш вида: PhotoImage пересобираем только когда реально изменился
        # вид (zoom/offx/offy/размер окна/поколение картинки); повторные
        # redraw с тем же ключом переиспользуют готовый снимок
        if self.zoom < 1.0:
            zw = max(1, int(self.pil.width * self.zoom))
            zh = max(1, int(self.pil.height * self.zoom))
            key = (self._gen, round(self.zoom, 4), None, None, w, h)
            ox, oy = (w - zw) // 2, (h - zh) // 2
        else:
            x0 = max(0, min(int(self.offx), self.pil.width - 1))
            y0 = max(0, min(int(self.offy), self.pil.height - 1))
            vw = max(1, min(self.pil.width - x0, int(w / self.zoom) + 2))
            vh = max(1, min(self.pil.height - y0, int(h / self.zoom) + 2))
            key = (self._gen, round(self.zoom, 4), x0, y0, w, h)
            ox = oy = 0
        if key != self._view_key:
            if self.zoom < 1.0:
                zw = max(1, int(self.pil.width * self.zoom))
                zh = max(1, int(self.pil.height * self.zoom))
                view = self.pil.resize((zw, zh), Image.NEAREST)
            else:
                crop = self.pil.crop((x0, y0, x0 + vw, y0 + vh))
                view = crop.resize((int(vw * self.zoom),
                                    int(vh * self.zoom)), Image.NEAREST)
            self._view_photo = ImageTk.PhotoImage(view)
            self._view_key = key
        self._photo = self._view_photo
        self.create_image(ox, oy, anchor="nw", image=self._photo)
        # мини-карта при зуме
        if self._minimap_visible():
            thumb = self._make_thumb()
            if thumb is not None:
                tw, th = thumb.size
                mx1, my1 = w - 12, h - 12
                mx0, my0 = mx1 - tw - 2, my1 - th - 2
                self._thumb_photo = ImageTk.PhotoImage(thumb)
                self.create_image(mx0, my0, anchor="nw",
                                  image=self._thumb_photo,
                                  tags=("minimap",))
                self.create_rectangle(mx0, my0, mx1, my1,
                                      outline=BORDER_HI, tags=("minimap",))
                scx = tw / max(1, self.pil.width)
                scy = th / max(1, self.pil.height)
                vw_i = w / self.zoom
                vh_i = h / self.zoom
                rx0 = mx0 + self.offx * scx
                ry0 = my0 + self.offy * scy
                rx1 = rx0 + vw_i * scx
                ry1 = ry0 + vh_i * scy
                self.create_rectangle(rx0, ry0, rx1, ry1, outline=RED,
                                      width=1, tags=("minimap", "maprect"))
                self._thumb_box = (mx0, my0, mx1, my1)
                # рамка зафиксированного кадра финала на мини-карте
                end_view = getattr(self.app, "view_end", None)
                if end_view is not None:
                    ex0 = mx0 + end_view[0] * scx
                    ey0 = my0 + end_view[1] * scy
                    ex1 = mx0 + min(self.pil.width,
                                    end_view[0] + end_view[2]) * scx
                    ey1 = my0 + min(self.pil.height,
                                    end_view[1] + end_view[3]) * scy
                    self.create_rectangle(ex0, ey0, ex1, ey1,
                                          outline=PURPLE, width=2,
                                          dash=(4, 3),
                                          tags=("minimap", "endframe"))
                    self.create_text(ex0, ey0 - 8, anchor="w", fill=PURPLE,
                                     text=T("финал", "final"),
                                     font=(self.app.ui_font, 7),
                                     tags=("minimap", "endframe"))
                self.create_text(mx0, my0 - 9, anchor="w", fill=FAINT,
                                 text=T("навигатор — клик перейдёт",
                                        "minimap — click to jump"),
                                 font=(self.app.ui_font, 7),
                                 tags=("minimap",))
        # HUD поверх всего
        self._draw_hud()


class DockScroll(tk.Frame):
    """Компактный док со скроллбаром: секции могут не влезать по высоте."""

    def __init__(self, master, app, width=400):
        super().__init__(master, bg=BG1, width=width)
        self.app = app
        self.pack_propagate(False)
        self.canvas = tk.Canvas(self, bg=BG1, highlightthickness=0)
        vbar = ttk.Scrollbar(self, orient="vertical",
                             command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vbar.set)
        vbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=BG1)
        self.canvas.create_window((0, 0), window=self.inner, anchor="nw",
                                  tags="inner")
        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.bind("<Configure>", self._on_canvas)
        # предсказуемый шаг прокрутки: 1 «единица» = 24 пикселя
        self.canvas.configure(yscrollincrement=24)
        # ВАЖНО: обработчик колеса мыши вешается ОДИН раз на уровне
        # BeaverLabApp (_wheel_route → dock.route_wheel). Раньше каждый
        # DockScroll вешал bind_all сам, и после пересборки темы старые
        # обработчики ссылались на уничтоженный док — при нескольких
        # переключениях темы копии накапливались и падали с TclError

    def _on_inner(self, _e):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas(self, e):
        self.canvas.itemconfigure("inner", width=e.width)

    def route_wheel(self, e):
        """Точка входа глобального маршрута колеса (app._wheel_route)."""
        try:
            w = self.winfo_containing(e.x_root, e.y_root)
        except (KeyError, tk.TclError):
            return
        if w is None or not self._over_dock(w):
            return
        # виджеты с собственной прокруткой не отбираем колесо
        if isinstance(w, (tk.Text, tk.Listbox, tk.Spinbox, ttk.Combobox,
                          ttk.Treeview)):
            return
        self._wheel_scroll(e)

    def _wheel_scroll(self, e):
        if getattr(e, "num", 0) == 4:
            n = -1
        elif getattr(e, "num", 0) == 5:
            n = 1
        else:
            d = getattr(e, "delta", 0) or 0
            n = int(round(-d / 120.0))
            if n == 0:
                return
        try:
            first, last = self.canvas.yview()
            if last - first >= 0.999:
                return
            self.canvas.yview_scroll(n, "units")
        except tk.TclError:
            pass

    def _over_dock(self, w):
        """True, если виджет w лежит внутри прокручиваемого дока."""
        while w is not None:
            if w in (self.canvas, self.inner):
                return True
            try:
                parent = w.winfo_parent()
            except (KeyError, tk.TclError):
                return False
            if not parent:
                return False
            try:
                w = self.nametowidget(parent)
            except (KeyError, tk.TclError):
                return False
        return False


class Section(tk.Frame):
    """Секция дока со сворачивающимся заголовком."""

    def __init__(self, master, app, title, opened=True):
        super().__init__(master, bg=BG1)
        self.app = app
        self.title = title
        self.opened = opened
        self.head = tk.Label(self, text="", bg=BG1, fg=ACC, anchor="w",
                             cursor="hand2", font=(app.ui_font, 9, "bold"))
        self.head.pack(fill="x", padx=2, pady=(10, 2))
        self.head.bind("<Button-1>", lambda _e: self.toggle())
        self.body = tk.Frame(self, bg=BG1)
        if self.opened:
            self.body.pack(fill="x", padx=2, pady=(0, 4))
        self._refresh()

    def _refresh(self):
        arrow = "▼" if self.opened else "▶"
        self.head.config(text=f"{arrow} {self.title}")

    def set_open(self, on):
        self.opened = bool(on)
        if self.opened:
            self.body.pack(fill="x", padx=2, pady=(0, 4))
        else:
            self.body.pack_forget()
        self._refresh()

    def toggle(self):
        self.set_open(not self.opened)


class Drawer(tk.Frame):
    """Выдвижной ящик над строкой состояния: журнал, результаты, скорость."""

    def __init__(self, master, app, height=None):
        if height is None:
            height = getattr(app, "_drawer_h", 232)
        super().__init__(master, bg=BG1, height=height)
        self.app = app
        self.is_open = False
        self.pack_propagate(False)
        # грип сверху: высоту ящика можно тянуть мышью (140…560 px);
        # выбранная высота сохраняется в app._drawer_h и переживает
        # пересборку темы
        self.grip = tk.Frame(self, bg=BORDER, height=4,
                             cursor="sb_v_double_arrow")
        self.grip.pack(fill="x", side="top")
        self.grip.bind("<Button-1>", self._on_grip)
        self.grip.bind("<B1-Motion>", self._on_grip)
        tip(self.grip,
            "Потяните, чтобы изменить высоту ящика (140–560 px).",
            "Drag to resize the drawer (140–560 px).")
        self.nb = ttk.Notebook(self, style="Drawer.TNotebook")
        self.nb.pack(fill="both", expand=True, padx=6, pady=6)

        self.tab_log = tk.Frame(self.nb, bg=BG0)
        self.tab_results = tk.Frame(self.nb, bg=BG0)
        self.tab_holdouts = tk.Frame(self.nb, bg=BG0)
        self.tab_speed = tk.Frame(self.nb, bg=BG0)
        self.nb.add(self.tab_log, text="  "
                    + T("ЖУРНАЛ", "LOG") + "  ")
        self.nb.add(self.tab_results, text="  "
                    + T("РЕЗУЛЬТАТЫ", "RESULTS") + "  ")
        self.nb.add(self.tab_holdouts, text="  "
                    + T("ХОЛДАУТЫ", "HOLDOUTS") + "  ")
        self.nb.add(self.tab_speed, text="  "
                    + T("СКОРОСТЬ", "SPEED") + "  ")

    def _on_grip(self, e):
        bottom = self.winfo_rooty() + self.winfo_height()
        new_h = max(140, min(560, bottom - e.y_root))
        if new_h != int(self.cget("height")):
            self.config(height=new_h)
            self.app._drawer_h = new_h

    def open_tab(self, name):
        idx = {"log": 0, "results": 1, "holdouts": 2, "speed": 3}.get(name, 0)
        if not self.is_open:
            self.app.toggle_drawer(True)
        self.nb.select(idx)


class Onboarding:
    """Интерактивные выноски поверх интерфейса (кнопка «?»).

    4 коротких пузыря: пресеты → ковёр → поиск → статус-бар/ящик. Клик
    «Далее» — следующий шаг, Esc или «Понятно» — конец."""

    STEPS = [
        ("cmb_preset",
         "1. Выберите легенду — машина загрузится в инспектор, а её ковёр "
         "начнёт строиться сам. Звёздочка ★ сохранит свою находку в "
         "избранное.",
         "1. Pick a legend — the machine loads into the inspector and "
         "its carpet starts rendering. The ★ button saves your own "
         "finds."),
        ("render_canvas",
         "2. Крутите колесо мыши — зум, перетаскивание — панорама, "
         "двойной клик — вписать. Пробел — пауза, ←/→ — шаг, 1–5 — "
         "скорость повтора.",
         "2. Wheel zooms, drag pans, double-click fits. Space pauses, "
         "←/→ step, 1–5 set replay speed."),
        ("run_btn",
         "3. Здесь начинается поиск: полный перебор, охота на случайных "
         "машинах (включая «умную» TNF-генерацию) и холдауты "
         "bbchallenge. Кандидаты попадают в таблицу результатов.",
         "3. The hunt starts here: full enumeration, random-machine "
         "hunt (with smart TNF generation) and bbchallenge holdouts. "
         "Candidates land in the results table."),
        ("lbl_phase",
         "4. Прогресс — в строке снизу; кнопка-стрелка открывает ящик с "
         "журналом, результатами, холдаутами и графиком скорости. "
         "Клавиша F — режим «Дзен»: только ковёр.",
         "4. Progress lives in the bottom bar; the arrow button opens "
         "the drawer with the log, results, holdouts and the speed "
         "chart. F toggles zen mode: carpet only."),
    ]

    def __init__(self, app):
        self.app = app
        self.root = app.root
        self.step = -1
        self.bubble = None
        self.root.after(120, self.next_step)

    def _widget(self, name):
        w = getattr(self.app, name, None)
        if w is None or not w.winfo_exists():
            return None
        return w

    def next_step(self, _e=None):
        self._close_bubble()
        self.step += 1
        if self.step >= len(self.STEPS):
            self.finish()
            return
        name, ru, en = self.STEPS[self.step]
        w = self._widget(name)
        if w is None:
            self.next_step()
            return
        self.root.update_idletasks()
        self.bubble = tk.Frame(self.root, bg=BG3, highlightthickness=1,
                               highlightbackground=ACC)
        tk.Label(self.bubble, text=T(ru, en), bg=BG3, fg=TEXT,
                 justify="left", wraplength=340, padx=12, pady=8,
                 font=(APP_FONT[0], 9)).pack()
        row = tk.Frame(self.bubble, bg=BG3)
        row.pack(fill="x", padx=12, pady=(0, 8))
        tk.Label(row, text=f"{self.step + 1}/{len(self.STEPS)}", bg=BG3,
                 fg=FAINT, font=(self.app.mono_font, 8)).pack(side="left")
        last = self.step == len(self.STEPS) - 1
        tk.Button(row, text=T("Понятно" if last else "Далее",
                              "Got it" if last else "Next"),
                  command=self.next_step, bd=0, bg=ACC_DIM, fg=ACC,
                  activebackground=ACC, activeforeground=BG0,
                  cursor="hand2", font=(self.app.ui_font, 8, "bold"),
                  padx=10, pady=3).pack(side="right")
        tk.Button(row, text=T("Пропустить", "Skip"), command=self.finish,
                  bd=0, bg=BG3, fg=MUT, activebackground=BG4,
                  cursor="hand2", font=(self.app.ui_font, 8),
                  padx=8, pady=3).pack(side="right", padx=(0, 6))
        # координаты целевого виджета относительно корня
        rx = self.root.winfo_rootx()
        ry = self.root.winfo_rooty()
        wx = w.winfo_rootx() - rx
        wy = w.winfo_rooty() - ry
        bw, bh = 380, 130
        ww = max(self.root.winfo_width(), 800)
        wh = max(self.root.winfo_height(), 600)
        x = min(max(8, wx - 20), ww - bw - 8)
        y = wy + w.winfo_height() + 10
        if y + bh > wh - 8:
            y = max(8, wy - bh - 10)
        self.bubble.place(x=x, y=y)
        self.bubble.lift()

    def _close_bubble(self):
        if self.bubble is not None:
            try:
                self.bubble.destroy()
            except tk.TclError:
                pass
            self.bubble = None

    def finish(self):
        self._close_bubble()
        self.app._onboarding = None


class BeaverLabApp:

    def __init__(self, root):
        self.root = root
        root.title(T("ББ-ЛАБ · лаборатория охоты на бобров",
                     "BB LAB · Busy Beaver hunt laboratory"))
        root.geometry("1440x900")
        root.minsize(1120, 720)
        root.configure(bg=BG0)

        self.ui_font = pick_family(UI_FONTS, "TkDefaultFont")
        self.mono_font = pick_family(MONO_FONTS, "TkFixedFont")
        APP_FONT[0] = self.ui_font

        self._setup_style()
        self._build_vars()
        self._build_presets()
        self._build_toolbar()
        self._build_statusbar()
        self._build_drawer()
        self._build_body()
        self._bind_hotkeys()
        # колесо мыши — один глобальный обработчик на всё приложение:
        # делегирует прокрутку АКТУАЛЬНОМУ self.dock, поэтому переживает
        # пересборку темы (_apply_theme), не накапливая мёртвые bind_all
        # от уничтоженных DockScroll (найдено статическим аудитом)
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.root.bind_all(seq, self._wheel_route, add="+")
        root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.q = queue.Queue()
        self.runner = None
        self.cancel_event = None
        self.job_t0 = None
        self.job_kind = None
        self.job_phase = T("простой", "idle")
        self._scrub_lock = False
        self.demo_active = False

        # повтор
        self.rep_meta = []
        self.rep_snaps = {}
        self._snap_every = self.SNAP_EVERY
        self._snap_keys = []
        self.rep_writes = []
        self.rep_rules = {}
        self.rep_n = 0
        self.rep_idx = 0
        self.rep_playing = False
        self.rep_table = ""
        self.rep_name = ""
        self.rep_final = ""

        # рендер и результаты
        self.render_res = None
        self.result_rows = []
        self.result_metrics = {}
        self._interest_busy = False
        # холдауты
        self.holdout_meta = {}
        self.holdout_rows = []
        self._holdouts_busy = False

        self.set_mode(MODE_INSPECT)
        self._set_search_mode(SEARCH_ENUM)
        self.root.after(60, self._poll)

        self._welcome_logs()
        self.replay_load(self.PRESET_TABLES["bb4"][0], name=T(
            "Чемпион BB(4)", "BB(4) champion"))
        self.replay_set_playing(True)
        self._start_startup_demo()

    # ── стиль ─────────────────────────────────────────────────────────────
    def _setup_style(self):
        st = ttk.Style(self.root)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure("TNotebook", background=BG1, borderwidth=0,
                     tabmargins=[8, 6, 0, 0])
        st.configure("TNotebook.Tab", background=BG1, foreground=MUT,
                     padding=[14, 7], borderwidth=0,
                     font=(self.ui_font, 9, "bold"))
        st.map("TNotebook.Tab",
               background=[("selected", BG2)],
               foreground=[("selected", ACC)])
        st.configure("Drawer.TNotebook", background=BG1, borderwidth=0,
                     tabmargins=[8, 6, 0, 0])
        st.configure("Treeview", background=BG2, foreground=TEXT,
                     fieldbackground=BG2, rowheight=26, borderwidth=0,
                     font=(self.mono_font, 10))
        st.configure("Treeview.Heading", background=BG3, foreground=MUT,
                     borderwidth=0, font=(self.ui_font, 8, "bold"))
        st.map("Treeview",
               background=[("selected", ACC_DIM)],
               foreground=[("selected", TEXT)])
        st.configure("TScrollbar", background=BG3, troughcolor=BG1,
                     bordercolor=BG1, arrowcolor=MUT)
        st.configure("TCombobox", fieldbackground=BG2, background=BG3,
                     foreground=TEXT, arrowcolor=MUT, bordercolor=BORDER,
                     lightcolor=BORDER, darkcolor=BORDER,
                     selectbackground=ACC_DIM, selectforeground=TEXT)
        st.map("TCombobox",
               fieldbackground=[("readonly", BG2)],
               foreground=[("readonly", TEXT)])
        st.configure("BB.Horizontal.TProgressbar", background=ACC,
                     troughcolor=BG3, bordercolor=BG1, lightcolor=ACC,
                     darkcolor=ACC, thickness=12)
        self.root.option_add("*TCombobox*Listbox.background", BG2)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", ACC_DIM)
        self.root.option_add("*TCombobox*Listbox.selectForeground", TEXT)
        self.root.option_add("*TCombobox*Listbox.font",
                             (self.mono_font, 10))

    def _build_vars(self):
        self.cpu_count = os.cpu_count() or 4
        # перебор
        self.v_states = tk.StringVar(value="4")
        self.v_budget = tk.IntVar(value=200)
        self.v_workers = tk.IntVar(value=self.cpu_count)
        self.v_engine = tk.StringVar(value="auto")
        # охота
        self.v_hunt_states = tk.IntVar(value=4)
        self.v_samples = tk.IntVar(value=2000)
        self.v_max_macro = tk.IntVar(value=2000)
        self.v_hunt_engine = tk.StringVar(value="auto")
        self.v_filter_steps = tk.IntVar(value=2000)
        self.v_hunt_gen = tk.StringVar(value=T("Случайная",
                                               "Random"))
        self.v_seed = tk.StringVar(value="")
        # поиск/холдауты
        self.v_search_mode = tk.StringVar(value=SEARCH_ENUM)
        self.v_preset = tk.StringVar()
        self.v_custom = tk.StringVar(value="")
        self.v_n_states = tk.StringVar(value="4")
        self.v_rep_steps = tk.IntVar(value=5000)
        self.v_rep_speed = tk.IntVar(value=2)
        self.v_scrub = tk.IntVar(value=0)
        self.v_holdout_budget = tk.IntVar(value=200_000)
        # рендер
        self.v_render_steps = tk.IntVar(value=200_000)
        self.v_render_span = tk.StringVar(value=T("авто", "auto"))
        self.v_render_rows = tk.StringVar(value=T("авто", "auto"))
        self.v_render_upscale = tk.StringVar(value="8")
        self.var_color_states = tk.BooleanVar(value=False)
        self.var_render_crop = tk.BooleanVar(value=False)
        self.v_render_mode = tk.StringVar(value=T("Пошаговый",
                                                  "Step-by-step"))
        self.var_render_heat = tk.BooleanVar(value=False)
        self.v_theme = tk.StringVar(value=THEMES[CURRENT_THEME]["label"])
        self.v_anim_fmt = tk.StringVar(value="GIF")
        self.v_anim_frames = tk.IntVar(value=150)
        # результаты
        self.v_results_sort = tk.StringVar(value=T("по шагам", "by steps"))
        # статус-бар
        self.v_prog = tk.DoubleVar(value=0.0)
        # избранное (favorites.tnf рядом с программой)
        self.fav_file = os.path.join(_GUI_DIR, "favorites.tnf")
        self.favorites = []                 # [(имя, таблица)]
        self._fav_load()
        # карточки-рекорды, звук, режим «Дзен», зафиксированный кадр финала
        self._cards = {}
        self._card_busy = False
        self._card_pending = None
        self._zen = False
        self._zen_state = {}
        self.view_end = None                # (x0, y0, w, h) в клетках ковра
        self.sound = StepSound()
        self._onboarding = None

    # ── тулбар ────────────────────────────────────────────────────────────
    def _build_toolbar(self):
        bar = tk.Frame(self.root, bg=BG1, height=56)
        self.toolbar = bar
        bar.pack(fill="x", side="top")
        bar.pack_propagate(False)

        dot = tk.Canvas(bar, width=14, height=14, bg=BG1,
                        highlightthickness=0)
        dot.pack(side="left", padx=(14, 8), pady=0)
        dot.create_oval(1, 1, 13, 13, fill=AMBER, outline=AMBER)
        tk.Label(bar, text=T("ББ-ЛАБ", "BB LAB"), bg=BG1, fg=TEXT,
                 font=(self.ui_font, 13, "bold")).pack(side="left")

        self.seg_inspect = self._seg_btn(
            bar, T("1 · ИНСПЕКТОР МАШИНЫ", "1 · MACHINE INSPECTOR"),
            lambda: self.set_mode(MODE_INSPECT))
        self.seg_search = self._seg_btn(
            bar, T("2 · ПОИСК И РЕКОРДЫ", "2 · SEARCH & RECORDS"),
            lambda: self.set_mode(MODE_SEARCH))
        tip(self.seg_inspect,
            "Режим «Инспектор»: сама машина — лента, матрица правил, "
            "повтор шаг за шагом и ковёр.",
            "Inspector mode: the machine itself — tape, rule grid, "
            "step-by-step replay and the carpet.")
        tip(self.seg_search,
            "Режим «Поиск»: полный перебор BB(n), охота на случайных "
            "машинах, рекорды и холдауты bbchallenge.",
            "Search mode: full BB(n) enumeration, random-machine hunt, "
            "records and bbchallenge holdouts.")

        # пресеты — самое видное место
        pk = tk.Frame(bar, bg=BG1)
        pk.pack(side="left", padx=(26, 0))
        tk.Label(pk, text=T("ПРЕСЕТ:", "PRESET:"), bg=BG1, fg=FAINT,
                 font=(self.ui_font, 8, "bold")).pack(side="left",
                                                      padx=(0, 6))
        self.cmb_preset = ttk.Combobox(
            pk, textvariable=self.v_preset, state="readonly", width=42,
            font=(self.mono_font, 10),
            values=[T(ru, en) for _k, ru, en in self.PRESETS])
        self.cmb_preset.pack(side="left")
        self.cmb_preset.bind("<<ComboboxSelected>>",
                             lambda _e: self._load_preset())
        tip(self.cmb_preset,
            "Готовые легенды в один клик: рекордсмены BB(2)…BB(6) и "
            "пример вечной машины. Клик — загрузка в инспектор и ковёр.",
            "One-click legends: BB(2)…BB(6) champions and an eternal "
            "machine demo. Click loads the machine and renders the carpet.")

        self.lbl_engine = tk.Label(bar, text="", bg=BG3, fg=ACC2,
                                   font=(self.mono_font, 9))
        self.lbl_engine.pack(side="right", padx=(8, 14))
        eng_txt = " · " + T("нет BB_LAB_FAST", "no BB_LAB_FAST")
        if fast is not None:
            eng_txt = (" · numba JIT " + str(getattr(fast, "NUMBA_VERSION",
                                                    "?"))
                       if getattr(fast, "HAVE_NUMBA", False)
                       else " · numpy")
        self.lbl_engine.config(text=T("движок", "engine") + eng_txt)
        tip(self.lbl_engine,
            "Вычислительный движок. numba JIT — миллионы машин/с; "
            "numpy — рендер без ускорения. Под free-threaded сборкой "
            "Python (*t) numba пока не работает — запускайте под обычной "
            "(run_gui_jit.bat найдёт сам).",
            "Compute engine. numba JIT — millions of machines/s; numpy — "
            "plain render. numba does not work under free-threaded Python "
            "(*t) yet — run under regular CPython (run_gui_jit.bat finds "
            "it).")

        self.lbl_lang = tk.Label(bar, text="RU · EN", bg=BG1, fg=FAINT,
                                 font=(self.mono_font, 9))
        self.lbl_lang.pack(side="right", padx=8)
        tip(self.lbl_lang,
            "Язык интерфейса: русский по умолчанию; BB_LAB_LANG=en "
            "переключает на английский.",
            "UI language: Russian by default; BB_LAB_LANG=en switches to "
            "English.")
        # кнопка «?» — интерактивный онбординг: 4 короткие выноски поверх
        # интерфейса («выбери машину → крути колесо → запусти поиск…»)
        self.btn_help = tk.Label(bar, text=" ? ", bg=BG3, fg=ACC,
                                 cursor="hand2", font=(self.ui_font, 11,
                                                      "bold"))
        self.btn_help.pack(side="right", padx=(0, 10), pady=8)
        self.btn_help.bind("<Button-1>", lambda _e: self._onboarding_start())
        tip(self.btn_help,
            "Короткая экскурсия: 4 подсказки-выноски поверх интерфейса. "
            "Горячие клавиши: Пробел — пауза, ←/→ — шаг, 1–5 — скорость, "
            "R — сброс вида, F — режим «Дзен».",
            "Quick tour: 4 overlay hints. Hotkeys: Space — pause, "
            "←/→ — step, 1–5 — speed, R — reset view, F — zen mode.")

    def _seg_btn(self, bar, title, command=None):
        """Кнопка-сегмент режима: это tk.Label, поэтому клик ловится
        через <Button-1>. Без bind кнопка выглядит живой, но не
        нажимается — переключение режимов умирало именно на этом."""
        btn = tk.Label(bar, text=title, bg=BG3, fg=MUT, cursor="hand2",
                       padx=14, pady=7,
                       font=(self.ui_font, 10, "bold"))
        btn.pack(side="left", padx=(10, 0))
        if command is not None:
            btn.bind("<Button-1>", lambda _e: command())
        return btn

    def _seg_select(self, which):
        for btn in (self.seg_inspect, self.seg_search):
            btn.config(bg=BG3, fg=MUT)
        (self.seg_inspect if which == MODE_INSPECT else self.seg_search) \
            .config(bg=ACC_DIM, fg=ACC)

    # ── строка состояния + ящик ───────────────────────────────────────────
    def _build_statusbar(self):
        bar = tk.Frame(self.root, bg=BG1, height=40)
        self.statusbar = bar
        bar.pack(fill="x", side="bottom")
        bar.pack_propagate(False)
        self.status_dot = GlowDot(bar, color=GREEN)
        self.status_dot.pack(side="left", padx=(12, 6))
        self.lbl_phase = tk.Label(bar, text=T("простой", "idle"), bg=BG1,
                                  fg=MUT, anchor="w", width=30,
                                  font=(self.ui_font, 9))
        self.lbl_phase.pack(side="left")
        tip(self.lbl_phase,
            "Что сейчас происходит: простой, рендер, перебор, охота…",
            "What is happening now: idle, render, enumeration, hunt…")
        self.lbl_elapsed = tk.Label(bar, text="", bg=BG1, fg=TEXT,
                                    font=(self.mono_font, 9))
        self.lbl_elapsed.pack(side="left", padx=(8, 0))

        self.progress = ttk.Progressbar(bar, style="BB.Horizontal.TProgressbar",
                                        maximum=1.0, length=300,
                                        variable=self.v_prog)
        self.progress.pack(side="left", padx=14)
        tip(self.progress,
            "Единый прогресс: перебор семян TNF-дерева, охота, рендер, "
            "анализ холдаутов.",
            "Unified progress: TNF-tree seeds, hunt, render, holdouts.")

        self.lbl_prog_pct = tk.Label(bar, text="", bg=BG1, fg=MUT,
                                     width=8, font=(self.mono_font, 9))
        self.lbl_prog_pct.pack(side="left")

        self.lbl_counts = tk.Label(bar, text="", bg=BG1, fg=MUT,
                                   font=(self.mono_font, 9))
        self.lbl_counts.pack(side="left", padx=(4, 0))
        tip(self.lbl_counts,
            "Сводка прогона: машин обработано, остановок halt, лучший "
            "результат.",
            "Run summary: machines processed, halts, best result.")

        self.lbl_speed = tk.Label(bar, text="", bg=BG1, fg=ACC,
                                  font=(self.mono_font, 9, "bold"))
        self.lbl_speed.pack(side="right", padx=12)
        self.stop_btn = tk.Button(bar, text=T("СТОП", "STOP"),
                                  command=self.on_stop, bd=0, bg=BG3,
                                  fg=RED, activebackground=RED,
                                  activeforeground=BG0, cursor="hand2",
                                  font=(self.ui_font, 9, "bold"),
                                  padx=12, pady=4)
        self.stop_btn.pack(side="right", padx=8)
        tip(self.stop_btn,
            "Остановить текущий прогон (перебор, охоту, анализ) и "
            "повтор машины.",
            "Stop the current run (enumeration, hunt, analysis) and the "
            "replay.")
        self.drawer_btn = tk.Button(bar, text=T("ЖУРНАЛ ▼", "LOG ▼"),
                                    command=lambda: self.toggle_drawer(),
                                    bd=0, bg=BG3, fg=ACC,
                                    activebackground=BG4, cursor="hand2",
                                    font=(self.ui_font, 9, "bold"),
                                    padx=10, pady=4)
        self.drawer_btn.pack(side="right")
        tip(self.drawer_btn,
            "Выдвижной ящик: журнал событий, таблица результатов, "
            "холдауты, график скорости. Не занимает место, пока закрыт.",
            "Drawer: event log, results table, holdouts, speed chart. "
            "Takes no space while closed.")

    def toggle_drawer(self, force_open=None):
        open_it = (not self.drawer.is_open) if force_open is None \
            else force_open
        if open_it and not self.drawer.is_open:
            self.drawer.pack(fill="x", side="bottom",
                             before=self.statusbar)
            self.drawer.is_open = True
            self.drawer_btn.config(text=T("ЖУРНАЛ ▲", "LOG ▲"))
        elif not open_it and self.drawer.is_open:
            self.drawer.pack_forget()
            self.drawer.is_open = False
            self.drawer_btn.config(text=T("ЖУРНАЛ ▼", "LOG ▼"))

    def _build_drawer(self):
        self.drawer = Drawer(self.root, self)
        # журнал
        f = self.drawer.tab_log
        top = tk.Frame(f, bg=BG0)
        top.pack(fill="x", padx=8, pady=(8, 4))
        tk.Button(top, text=T("Очистить", "Clear"),
                  command=lambda: self.log_txt.delete("1.0", "end"),
                  bd=0, bg=BG3, fg=MUT, activebackground=BG4,
                  cursor="hand2", font=(self.ui_font, 9)).pack(side="right")
        tk.Button(top, text=T("Сохранить .txt", "Save .txt"),
                  command=self._log_save, bd=0, bg=BG3, fg=MUT,
                  activebackground=BG4, cursor="hand2",
                  font=(self.ui_font, 9)).pack(side="right", padx=(0, 8))
        self.log_txt = tk.Text(f, bg=BG2, fg=TEXT, bd=0, relief="flat",
                               font=(self.mono_font, 9), state="normal",
                               wrap="word", padx=10, pady=6, cursor="xterm",
                               height=7)
        self.log_txt.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        for tag, color in (("info", MUT), ("ok", GREEN), ("warn", AMBER),
                           ("err", RED), ("enum", ACC), ("hunt", ACC2),
                           ("rep", PURPLE), ("demo", AMBER)):
            self.log_txt.tag_configure(tag, foreground=color)
        self.log_txt.bind("<Key>", self._log_key)
        self.log_txt.bind("<Control-a>", self._log_select_all)
        self.log_txt.bind("<Control-c>", lambda _e: None)
        self.log_txt.bind("<Button-3>", self._log_menu)
        self.log_txt.bind("<Button-2>", lambda _e: "break")
        self.log_menu = tk.Menu(self.root, tearoff=0, font=(self.ui_font, 9))
        self.log_menu.add_command(label=T("Копировать выделенное",
                                          "Copy selection"),
                                  accelerator="Ctrl+C",
                                  command=self._copy_selection)
        self.log_menu.add_command(label=T("Копировать всё", "Copy all"),
                                  command=self._log_copy_all)
        self.log_menu.add_command(label=T("Копировать строку под курсором",
                                          "Copy line under cursor"),
                                  command=self._log_copy_line)
        self.log_menu.add_separator()
        self.log_menu.add_command(label=T("Сохранить журнал в файл…",
                                          "Save log to file…"),
                                  command=self._log_save)
        # результаты
        f = self.drawer.tab_results
        # карточки-рекорды в реальном времени: «Самый долгий / узорчатый /
        # плотный» с миниатюрами ковров 56×56, обновляются по ходу охоты
        self.cards_fr = tk.Frame(f, bg=BG0)
        self.cards_fr.pack(fill="x", padx=8, pady=(8, 0))
        for key, ttl in (("long", T("Самый долгий", "Longest")),
                         ("pattern", T("Самый узорчатый", "Most complex")),
                         ("dense", T("Самый плотный", "Densest"))):
            card = tk.Frame(self.cards_fr, bg=BG2, highlightthickness=1,
                            highlightbackground=BORDER)
            card.pack(side="left", expand=True, fill="x", padx=(0, 6))
            thumb = tk.Canvas(card, width=56, height=56, bg=CELL0,
                              highlightthickness=0)
            thumb.pack(padx=8, pady=(8, 2))
            lbl_t = tk.Label(card, text=ttl.upper(), bg=BG2, fg=FAINT,
                             font=(self.ui_font, 7, "bold"))
            lbl_t.pack()
            lbl_m = tk.Label(card, text="—", bg=BG2, fg=MUT,
                             font=(self.mono_font, 8), wraplength=140)
            lbl_m.pack(padx=6)
            lbl_v = tk.Label(card, text="", bg=BG2, fg=ACC,
                             font=(self.mono_font, 9, "bold"))
            lbl_v.pack(padx=6, pady=(0, 6))
            # клик по карточке — лидер мгновенно в инспектор с ковром
            for wdg in (card, thumb, lbl_t, lbl_m, lbl_v):
                wdg.config(cursor="hand2")
                wdg.bind("<Button-1>",
                         lambda _e, k=key: self._card_open(k))
            tip(card,
                "Клик — открыть лидера в инспекторе (машина + ковёр). "
                "Карточки обновляются во время охоты/перебора.",
                "Click opens the leader in the inspector (machine + "
                "carpet). Cards update live during hunt/enumeration.")
            self._cards[key] = {"frame": card, "thumb": thumb,
                                "lbl_m": lbl_m, "lbl_v": lbl_v,
                                "photo": None, "val": None,
                                "table": None}
        top = tk.Frame(f, bg=BG0)
        top.pack(fill="x", padx=8, pady=(6, 4))
        self.results_title = tk.Label(top, text="", bg=BG0, fg=ACC,
                                      font=(self.mono_font, 9, "bold"))
        self.results_title.pack(side="left")
        tk.Label(top, text=T("сортировка:", "sort by:"), bg=BG0, fg=FAINT,
                 font=(self.ui_font, 8)).pack(side="right")
        self.cmb_sort = ttk.Combobox(top, textvariable=self.v_results_sort,
                                     values=(T("по шагам", "by steps"),
                                             T("по единицам", "by ones"),
                                             T("по сложности узора",
                                               "by pattern complexity")),
                                     state="readonly", width=18,
                                     font=(self.mono_font, 9))
        self.cmb_sort.pack(side="right", padx=(8, 0))
        self.cmb_sort.bind("<<ComboboxSelected>>",
                           lambda _e: self._render_results())
        tip(self.cmb_sort,
            "Порядок строк: шаги, единицы или «сложность узора» "
            "(звёзды ●○ — место в текущем списке).",
            "Row order: steps, ones, or pattern complexity (●○ stars are "
            "the row's rank in the current list).")
        cols = ("num", "machine", "steps", "ones", "verdict", "score",
                "geo", "ent")
        self.tree = ttk.Treeview(f, columns=cols, show="headings", height=6)
        headers = [("num", "#", 36, "center"),
                   ("machine", T("машина", "machine"), 300, "w"),
                   ("steps", T("шаги", "steps"), 100, "e"),
                   ("ones", T("единицы", "ones"), 78, "e"),
                   ("verdict", T("вердикт", "verdict"), 120, "w"),
                   ("score", T("сложность узора", "pattern complexity"),
                    118, "e"),
                   ("geo", "L2/L3", 58, "e"),
                   ("ent", T("энтропия", "entropy"), 66, "e")]
        for cid, text, width, anchor in headers:
            self.tree.heading(cid, text=text)
            self.tree.column(cid, width=width, anchor=anchor)
        tip(self.tree,
            "Столбец «сложность узора»: энтропия узора, реверсы головки, "
            "прыжки L2/L3. Звёзды ●○ — место строки в текущем списке; "
            "L2/L3 — ускорение времени (RLE и прогрессии).",
            "'Pattern complexity' column: carpet entropy, head reversals, "
            "L2/L3 jumps. ●○ stars are the row's rank; L2/L3 are time "
            "compression (RLE, progressions).")
        self.tree.pack(fill="both", expand=True, padx=8)
        self.tree.bind("<Double-1>", self._on_result_dbl)
        bottom = tk.Frame(f, bg=BG0)
        bottom.pack(fill="x", padx=8, pady=6)
        tk.Label(bottom, text=T("двойной клик — открыть машину в инспекторе",
                                "double-click — open machine in inspector"),
                 bg=BG0, fg=FAINT, font=(self.ui_font, 8)).pack(side="left")
        for txt, cmd in (
                (T("★", "★"), self._fav_selected),
                (T("Оценить сложность", "Score complexity"),
                 self._run_interest_manual),
                (T("Копировать TNF", "Copy TNF"), self._copy_tnf_selected),
                (T("Экспорт TNF…", "Export TNF…"),
                 self._export_tnf_selected),
                (T("В инспектор", "To inspector"),
                 self._load_selected_result)):
            tk.Button(bottom, text=txt, command=cmd, bd=0, bg=BG3,
                      fg=ACC, activebackground=BG4, cursor="hand2",
                      font=(self.ui_font, 8, "bold"), padx=8,
                      pady=4).pack(side="right", padx=(6, 0))
        # холдауты: таблица (ввод списков — в доке, режим ПОИСК)
        f = self.drawer.tab_holdouts
        hb_top = tk.Frame(f, bg=BG0)
        hb_top.pack(fill="x", padx=8, pady=(8, 2))
        tk.Button(hb_top, text=T("Экспорт CSV…", "Export CSV…"),
                  command=self._holdouts_export_csv, bd=0, bg=BG3, fg=ACC,
                  activebackground=BG4, cursor="hand2",
                  font=(self.ui_font, 8, "bold"), padx=8,
                  pady=4).pack(side="right")
        tip(hb_top,
            "Сохранить анализ холдаутов (все колонки) в CSV для Excel.",
            "Save the holdouts report (all columns) to CSV for Excel.")
        cols = ("hnum", "hname", "hmachine", "hverdict", "hsteps", "hones",
                "hscore", "hgeo", "hent", "hnote")
        headers = [("hnum", "#", 32, "center"),
                   ("hname", T("имя", "name"), 130, "w"),
                   ("hmachine", T("машина (TNF-канон)",
                                  "machine (TNF canon)"), 210, "w"),
                   ("hverdict", T("вердикт", "verdict"), 124, "w"),
                   ("hsteps", T("шаги", "steps"), 88, "e"),
                   ("hones", T("единицы", "ones"), 70, "e"),
                   ("hscore", T("сложность", "complexity"), 84, "e"),
                   ("hgeo", "L2/L3", 50, "e"),
                   ("hent", T("энтропия", "entropy"), 60, "e"),
                   ("hnote", T("примечание", "note"), 210, "w")]
        self.tree_holdouts = ttk.Treeview(f, columns=cols, show="headings",
                                          height=7)
        for cid, text, width, anchor in headers:
            self.tree_holdouts.heading(cid, text=text)
            self.tree_holdouts.column(cid, width=width, anchor=anchor)
        self.tree_holdouts.pack(fill="both", expand=True, padx=8)
        self.tree_holdouts.bind("<Double-1>", self._holdouts_open_selected)
        tk.Label(f, text=T("двойной клик — открыть машину в инспекторе · "
                           "пресеты из wiki.bbchallenge.org",
                           "double-click — open in inspector · presets "
                           "from wiki.bbchallenge.org"),
                 bg=BG0, fg=FAINT, font=(self.ui_font, 8),
                 anchor="w").pack(fill="x", padx=10, pady=(2, 6))
        # скорость
        self.chart = SpeedChart(self.drawer.tab_speed, self, height=150)
        self.chart.pack(fill="both", expand=True, padx=8, pady=8)
        # при входе на вкладку — мгновенная перерисовка по текущему размеру
        self.drawer.nb.bind("<<NotebookTabChanged>>",
                            lambda _e: self.chart.redraw())

    # ── тело: холст-центр + компактный док ────────────────────────────────
    def _build_body(self):
        body = tk.Frame(self.root, bg=BG0)
        body.pack(fill="both", expand=True)

        # док справа — 400 px по умолчанию; ширину МОЖНО ТЯНУТЬ МЫШЬЮ
        # за полоску-грип между полем и доком (280…640 px); выбранный
        # размер сохраняется (self._dock_w) и переживает смену темы
        if not hasattr(self, "_dock_w"):
            self._dock_w = 400
        self.dock = DockScroll(body, self, width=self._dock_w)
        self.dock.pack(side="right", fill="y")
        self.dock_grip = tk.Frame(body, bg=BORDER, width=4,
                                  cursor="sb_h_double_arrow")
        self.dock_grip.pack(side="right", fill="y")
        self.dock_grip.bind("<Button-1>", self._on_dock_grip)
        self.dock_grip.bind("<B1-Motion>", self._on_dock_grip)
        tip(self.dock_grip,
            "Потяните, чтобы изменить ширину дока (280–640 px).",
            "Drag to resize the dock (280–640 px).")

        # холст слева — главный экран (~75% площади)
        self.canvas_wrap = tk.Frame(body, bg=BG0)
        self.canvas_wrap.pack(side="left", fill="both", expand=True)

        self.strip = tk.Frame(self.canvas_wrap, bg=ACC_DIM)
        self.lbl_strip = tk.Label(self.strip, text="", bg=ACC_DIM, fg=ACC,
                                  anchor="w", font=(self.mono_font, 10,
                                                    "bold"))
        self.lbl_strip.pack(side="left", padx=12, pady=5)
        self.btn_strip_open = tk.Button(
            self.strip, text=T("Открыть в инспекторе", "Open in inspector"),
            command=self._open_strip_machine, bd=0, bg=BG3, fg=ACC,
            activebackground=BG4, cursor="hand2",
            font=(self.ui_font, 9, "bold"), padx=9, pady=3)
        self.btn_strip_open.pack(side="right", padx=10, pady=4)
        tip(self.btn_strip_open,
            "Загрузить машину-рекордсмен в инспектор: лента, матрица "
            "правил, повтор шаг за шагом.",
            "Load the record machine into the inspector: tape, rule grid, "
            "step-by-step replay.")

        self.render_canvas = RenderCanvas(self.canvas_wrap, self, height=560)
        self.render_canvas.pack(fill="both", expand=True,
                                padx=(8, 6), pady=(8, 0))
        # HUD на холсте заменяет тултип: наведение показывает шаг/клетку/
        # состояние, зум >2× включает мини-карту-навигатор.

        self.canvas_info = tk.Label(self.canvas_wrap, text="", bg=BG0,
                                    fg=MUT, anchor="w",
                                    font=(self.mono_font, 9))
        self.canvas_info.pack(fill="x", padx=12, pady=(4, 6))

        # ── стиль-бар над ковром: тема, окраска, «режиссёр зума» ──
        self.stylebar = tk.Frame(self.canvas_wrap, bg=BG1,
                                 highlightthickness=1,
                                 highlightbackground=BORDER)
        self.stylebar.pack(fill="x", before=self.render_canvas,
                           padx=(8, 6))
        tk.Label(self.stylebar, text=T("ТЕМА", "THEME"), bg=BG1, fg=FAINT,
                 font=(self.ui_font, 7, "bold")).pack(side="left",
                                                      padx=(10, 4), pady=4)
        cmb_theme = ttk.Combobox(self.stylebar, textvariable=self.v_theme,
                                 values=[THEMES["neon"]["label"],
                                         THEMES["paper"]["label"]],
                                 state="readonly", width=8,
                                 font=(self.mono_font, 9))
        cmb_theme.pack(side="left")
        cmb_theme.bind("<<ComboboxSelected>>",
                       lambda _e: self._apply_theme(str(self.v_theme.get())))
        tip(cmb_theme,
            "Тема интерфейса и ковра: «Неон» — обсидиан с кислотными "
            "акцентами; «Бумага» — светлый кремовый для экспорта в "
            "статьи. Пересборка — мгновенная.",
            "UI and carpet theme: 'Neon' — obsidian with acid accents; "
            "'Paper' — light cream for direct article export. Instant "
            "rebuild.")
        self.ck_heat = tk.Checkbutton(
            self.stylebar,
            text=T("Тепловая карта (посещаемость)",
                   "Heatmap (visit counts)"),
            variable=self.var_render_heat,
            command=self._on_heat_toggle, bd=0, bg=BG1, fg=MUT,
            activebackground=BG1, activeforeground=ACC,
            selectcolor=BG2, cursor="hand2",
            font=(self.ui_font, 8))
        self.ck_heat.pack(side="left", padx=(14, 0))
        tip(self.ck_heat,
            "Клетки окрашиваются по частоте посещения головкой — сразу "
            "видны «горячие точки» вычислений. Требует перепрохода ковра.",
            "Cells colored by visit counts — computation hotspots pop "
            "out. Needs a carpet re-render.")
        self.btn_fix_frame = tk.Button(
            self.stylebar,
            text=T("◉ Зафиксировать кадр финала",
                   "◉ Lock final frame"),
            command=self._toggle_fix_frame, bd=0, bg=BG3, fg=PURPLE,
            activebackground=BG4, cursor="hand2",
            font=(self.ui_font, 8, "bold"), padx=9, pady=3)
        self.btn_fix_frame.pack(side="right", padx=8, pady=3)
        tip(self.btn_fix_frame,
            "«Режиссёр зума»: приблизьте мышью красивый фрагмент ковра и "
            "нажмите — рамка появится на мини-карте, а экспорт видео "
            "сам построит плавный пролёт от общего плана до вашего кадра.",
            "Zoom director: zoom to a nice fragment and press — a frame "
            "appears on the minimap and video export flies smoothly from "
            "overview to your shot.")
        self.lbl_fix = tk.Label(self.stylebar, text="", bg=BG1, fg=PURPLE,
                                font=(self.mono_font, 8))
        self.lbl_fix.pack(side="right")

        self._build_player()
        self._build_dock_sections()

    # ── плавающий плеер повтора поверх нижней части ковра ───────────────
    def _build_player(self):
        p = tk.Frame(self.canvas_wrap, bg=BG2, highlightthickness=1,
                     highlightbackground=BORDER_HI)
        self.player = p
        self._pl_btns = {}

        def pbtn(text, cmd, col=TEXT, w=0):
            b = tk.Button(p, text=text, command=cmd, bd=0, bg=BG3, fg=col,
                          activebackground=BG4, cursor="hand2",
                          font=(self.mono_font, 10, "bold"),
                          padx=8, pady=3,
                          width=w if w else None)
            return b

        self.pl_btn_start = pbtn("|<", lambda: self._rep_render(0))
        self.pl_btn_prev = pbtn("<", lambda: self.replay_step(-1))
        self.pl_btn_play = pbtn("||", self.replay_toggle, col=ACC)
        self.pl_btn_next = pbtn(">", lambda: self.replay_step(1))
        self.pl_btn_end = pbtn(">|",
                               lambda: self._rep_render(
                                   max(0, len(self.rep_meta) - 1)))
        for i, b in enumerate((self.pl_btn_start, self.pl_btn_prev,
                               self.pl_btn_play, self.pl_btn_next,
                               self.pl_btn_end)):
            b.pack(side="left", padx=(6 if i == 0 else 2, 0), pady=5)
            self._pl_btns[b["text"]] = b
        self.pl_lbl_pos = tk.Label(p, text="", bg=BG2, fg=MUT,
                                   font=(self.mono_font, 9), width=13)
        self.pl_lbl_pos.pack(side="left", padx=(10, 0))
        self.pl_btn_speed = pbtn(T("×2", "×2"), self._player_cycle_speed,
                                 col=ACC2)
        self.pl_btn_speed.pack(side="left", padx=(6, 0))
        tip(self.pl_btn_speed,
            "Скорость повтора: клик — следующий пресет; клавиши 1–5 — "
            "быстрый выбор.",
            "Replay speed: click for the next preset; keys 1–5 pick "
            "directly.")
        self.pl_btn_sound = pbtn("♪", self._toggle_sound, col=MUT)
        self.pl_btn_sound.pack(side="left", padx=(6, 0), pady=5)
        tip(self.pl_btn_sound,
            "Звук шагов: тихие тональные клики по состояниям A..F "
            "(winsound; на Linux/macOS — simpleaudio или sounddevice, "
            "pip install simpleaudio). Двойной тон — остановка.",
            "Step sound: soft tone clicks per state A..F (winsound; on "
            "Linux/macOS — simpleaudio or sounddevice, pip install "
            "simpleaudio). Double tone — halt.")
        p.place(relx=0.5, rely=1.0, y=-10, anchor="s")
        p.lift(self.render_canvas)
        self.player.place_forget()          # покажем при загрузке машины

    PLAYER_SPEEDS = [1, 2, 5, 20, 100]

    def _player_cycle_speed(self):
        try:
            cur = int(self.v_rep_speed.get())
        except (ValueError, tk.TclError):
            cur = 1
        idx = 0
        for i, v in enumerate(self.PLAYER_SPEEDS):
            if cur <= v:
                idx = (i + 1) % len(self.PLAYER_SPEEDS)
                break
        else:
            idx = 0
        self.v_rep_speed.set(self.PLAYER_SPEEDS[idx])
        self._player_sync()

    def _toggle_sound(self):
        self.sound.enabled = not self.sound.enabled
        self.pl_btn_sound.config(
            fg=ACC2 if self.sound.enabled else MUT)
        if self.sound.enabled and not self.sound.ok:
            self.log("warn", T("Звук шагов недоступен: нет ни winsound "
                                "(Windows), ни simpleaudio/sounddevice. "
                                "Лечение: pip install simpleaudio.",
                                "Step sound unavailable: no winsound "
                                "(Windows) and no simpleaudio/sounddevice. "
                                "Fix: pip install simpleaudio."))
        else:
            self.log("info", T(
                f"Звук шагов: {'включён' if self.sound.enabled else 'выключен'} "
                f"({getattr(self.sound, 'backend', '-')}).",
                f"Step sound: {'on' if self.sound.enabled else 'off'} "
                f"({getattr(self.sound, 'backend', '-')})."))

    def _player_sync(self, i=None, total=None):
        """Синхронизация плавающего плеера с состоянием повтора."""
        if not hasattr(self, "player"):
            return
        meta = getattr(self, "rep_meta", [])
        try:
            self.player.place_forget() if not meta else None
            if meta:
                self.player.place(relx=0.5, rely=1.0, y=-10, anchor="s")
                self.player.lift(self.render_canvas)
        except tk.TclError:
            return
        if i is None:
            i = getattr(self, "rep_idx", 0)
        total = total if total is not None else max(0, len(meta) - 1)
        try:
            self.pl_lbl_pos.config(
                text=f"{fmt_int(i)} / {fmt_int(total)}")
            self.pl_btn_play.config(
                text="||" if self.rep_playing else ">")
            self.pl_btn_speed.config(
                text=f"×{int(self.v_rep_speed.get())}")
        except (tk.TclError, ValueError):
            pass

    def _build_dock_sections(self):
        inner = self.dock.inner
        # ── секция МАШИНА ────────────────────────────────────────────────
        self.sec_machine = Section(inner, self,
                                   T("МАШИНА", "MACHINE"), opened=True)
        self.sec_machine.pack(fill="x")
        m = self.sec_machine.body

        self.tape = TapeCanvas(m, self, height=118)
        self.tape.pack(fill="x")
        tip(self.tape,
            "Лента вокруг головки: янтарные клетки — единицы. В режиме "
            "повтора виден каждый шаг.",
            "Tape around the head: amber cells are ones. In replay mode "
            "every step is visible.")

        chips = tk.Frame(m, bg=BG1)
        chips.pack(fill="x", pady=(8, 0))
        self.chip_step = StatChip(chips, T("шаг", "step"), "0 / 0", app=self)
        self.chip_step.pack(side="left", padx=(0, 6), fill="x", expand=True)
        self.chip_ones = StatChip(chips, T("единиц", "ones"), "0",
                                  color=AMBER, app=self)
        self.chip_ones.pack(side="left", padx=6, fill="x", expand=True)
        self.chip_state = StatChip(chips, T("состояние", "state"), "A",
                                   color=ACC, app=self)
        self.chip_state.pack(side="left", padx=6, fill="x", expand=True)
        self.chip_status = StatChip(chips, T("статус", "status"),
                                    T("повтор", "replay"), color=ACC2,
                                    app=self)
        self.chip_status.pack(side="left", padx=(6, 0), fill="x",
                              expand=True)

        nsrow = tk.Frame(m, bg=BG1)
        nsrow.pack(fill="x", pady=(10, 0))
        tk.Label(nsrow, text=T("СОСТОЯНИЙ (A…)", "STATES (A…)"), bg=BG1,
                 fg=FAINT, font=(self.ui_font, 7, "bold")).pack(side="left")
        sp_ns = self._mk_number(nsrow, self.v_n_states, 2, 6, 1, width=4)
        sp_ns.pack(side="left", padx=(8, 0))
        sp_ns.bind("<Return>", lambda _e: self._on_n_states())
        self.btn_ns_apply = tk.Button(nsrow, text=T("применить", "apply"),
                                      command=self._on_n_states, bd=0,
                                      bg=BG3, fg=ACC,
                                      activebackground=BG4, cursor="hand2",
                                      font=(self.ui_font, 8, "bold"),
                                      padx=8, pady=3)
        self.btn_ns_apply.pack(side="left", padx=(8, 0))
        tip(sp_ns,
            "Сколько состояний у машины (2–6). Новые строки матрицы "
            "появятся как «—» (не определено) — определите их кликами.",
            "How many states the machine has (2–6). New grid rows appear "
            "as '—' (undefined) — define them by clicking.")
        tip(self.btn_ns_apply,
            "Перестроить матрицу правил под новое число состояний.",
            "Rebuild the rule grid for the new number of states.")

        tk.Label(m, text=T("МАТРИЦА ПРАВИЛ — клик меняет правило",
                           "RULE GRID — click to edit a rule"),
                 bg=BG1, fg=FAINT, anchor="w",
                 font=(self.ui_font, 7, "bold")).pack(fill="x",
                                                      pady=(10, 0))
        self.rules_grid = RulesGrid(m, self, on_change=self._on_grid_edit)
        self.rules_grid.pack(fill="x")

        tnf_lbl = tk.Label(m, text=T("КАНОНИЧЕСКАЯ ЗАПИСЬ (TNF)",
                                     "CANONICAL FORM (TNF)"),
                           bg=BG1, fg=FAINT, anchor="w",
                           font=(self.ui_font, 7, "bold"))
        tnf_lbl.pack(fill="x", pady=(10, 0))
        tip(tnf_lbl,
            "Каждый блок — одно правило: «1RB» = если читает 0, запиши 1, "
            "сдвиг вправо, переход в состояние B. Нижний индекс — номер "
            "состояния; Z — остановка.",
            "Each chunk is one rule: '1RB' = if reads 0, write 1, move "
            "right, go to state B. Z means halt.")
        self.ent_custom = tk.Entry(m, textvariable=self.v_custom, bd=0,
                                   bg=BG2, fg=TEXT, insertbackground=TEXT,
                                   relief="flat", highlightthickness=1,
                                   highlightbackground=BORDER,
                                   highlightcolor=ACC,
                                   font=(self.mono_font, 9))
        self.ent_custom.pack(fill="x", ipady=4)
        self.ent_custom.bind("<Return>", self._load_custom_entry)
        tip(self.ent_custom,
            "Можно ввести свою таблицу (1RB0LC_…_1RZ…) и нажать Enter. "
            "Или редактируйте матрицу выше — строка обновится сама.",
            "Type your own table (1RB0LC_…_1RZ…) and press Enter. Or edit "
            "the grid above — the string updates itself.")

        tnfbar = tk.Frame(m, bg=BG1)
        tnfbar.pack(fill="x", pady=(6, 0))
        for txt, cmd in (
                (T("Копировать", "Copy"), self._copy_tnf),
                (T("Экспорт…", "Export…"), self._export_tnf_dialog),
                (T("Импорт…", "Import…"), self._import_tnf_dialog)):
            tk.Button(tnfbar, text=txt, command=cmd, bd=0, bg=BG3,
                      fg=ACC, activebackground=BG4, cursor="hand2",
                      font=(self.ui_font, 8, "bold"), padx=9,
                      pady=4).pack(side="left", padx=(0, 6))

        tk.Label(m, text=T("ПОВТОР ШАГ ЗА ШАГОМ", "STEP-BY-STEP REPLAY"),
                 bg=BG1, fg=FAINT, anchor="w",
                 font=(self.ui_font, 7, "bold")).pack(fill="x",
                                                      pady=(12, 0))
        ctl = tk.Frame(m, bg=BG1)
        ctl.pack(fill="x")
        self.btn_back = tk.Button(ctl, text="<", width=3, bd=0, bg=BG3,
                                  fg=TEXT, activebackground=BG4,
                                  cursor="hand2",
                                  font=(self.mono_font, 11, "bold"),
                                  command=lambda: self.replay_step(-1))
        self.btn_back.pack(side="left")
        self.btn_play = tk.Button(ctl, text="||", width=4, bd=0,
                                  bg=ACC_DIM, fg=ACC,
                                  activebackground=ACC,
                                  activeforeground=BG0, cursor="hand2",
                                  font=(self.mono_font, 11, "bold"),
                                  command=self.replay_toggle)
        self.btn_play.pack(side="left", padx=(6, 0))
        self.btn_fwd = tk.Button(ctl, text=">", width=3, bd=0, bg=BG3,
                                 fg=TEXT, activebackground=BG4,
                                 cursor="hand2",
                                 font=(self.mono_font, 11, "bold"),
                                 command=lambda: self.replay_step(1))
        self.btn_fwd.pack(side="left", padx=(6, 0))
        self.rep_label = tk.Label(ctl, text="", bg=BG1, fg=MUT,
                                  font=(self.mono_font, 9), anchor="e")
        self.rep_label.pack(side="right")
        tip(self.btn_play,
            "Пуск/пауза повтора. Скорость — ползунок «шагов/кадр» ниже.",
            "Play/pause the replay. Speed is the 'steps/frame' slider.")
        scrub_box = tk.Frame(m, bg=BG1)
        scrub_box.pack(fill="x", pady=(4, 0))
        tk.Label(scrub_box, text=T("ПОЗИЦИЯ", "POSITION"), bg=BG1, fg=FAINT,
                 font=(self.ui_font, 7, "bold")).pack(side="left")
        self.scrub = tk.Scale(scrub_box, from_=0, to=100, orient="horizontal",
                              variable=self.v_scrub, bg=BG1, fg=TEXT,
                              highlightthickness=0, troughcolor=BG4,
                              activebackground=ACC, bd=0, showvalue=False,
                              sliderrelief="flat", resolution=1,
                              command=self._on_scrub)
        self.scrub.pack(side="left", fill="x", expand=True, padx=10)
        tk.Label(scrub_box, text=T("ШАГОВ/КАДР", "STEPS/FRAME"), bg=BG1,
                 fg=FAINT, font=(self.ui_font, 7, "bold")).pack(side="left")
        self.sp = tk.Scale(scrub_box, from_=1, to=200, orient="horizontal",
                      variable=self.v_rep_speed, bg=BG1, fg=TEXT,
                      highlightthickness=0, troughcolor=BG4,
                      activebackground=ACC, bd=0, showvalue=False,
                      sliderrelief="flat", length=110)
        self.sp.pack(side="left", padx=(6, 0))
        # ★ в избранное: найденное не должно пропадать при закрытии —
        # favorites.tnf лежит рядом с программой и доступен из пресетов
        self.btn_fav = tk.Button(scrub_box, text="★", bd=0, bg=BG3,
                                 fg=AMBER, activebackground=BG4,
                                 cursor="hand2",
                                 font=(self.ui_font, 11, "bold"),
                                 padx=8, pady=3,
                                 command=self._fav_current)
        self.btn_fav.pack(side="left", padx=(8, 0))
        tip(self.btn_fav,
            "Добавить машину в избранное (favorites.tnf): появится в "
            "секции «★ ИЗБРАННОЕ» дока и в меню пресетов. Правый клик по "
            "звёздочке — показать список.",
            "Add machine to favorites (favorites.tnf): shown in the "
            "'★ FAVORITES' dock section and the preset menu. Right-click "
            "lists them.")
        self.btn_fav.bind("<Button-3>", lambda _e: self._refresh_fav_ui(True))

        # ── секция ГРАФ СОСТОЯНИЙ (живая схема автомата) ─────────────────
        self.sec_graph = Section(inner, self,
                                 T("ГРАФ СОСТОЯНИЙ", "STATE GRAPH"),
                                 opened=True)
        self.sec_graph.pack(fill="x")
        self.state_graph = StateGraph(self.sec_graph.body, self, height=190)
        self.state_graph.pack(fill="x")
        tip(self.state_graph,
            "Кружки — состояния A..F по кругу, дуги — переходы: пунктир — "
            "читает 0, сплошная — читает 1, цвет дуги — целевое "
            "состояние. Во время повтора активная дуга вспыхивает; "
            "наведение на узел подсвечивает его исходящие пути.",
            "Circles are states A..F, arcs are transitions: dashed = "
            "reads 0, solid = reads 1, arc color = target state. The "
            "active arc flashes during replay; hover a node to light up "
            "its outgoing paths.")

        # ── секция ★ ИЗБРАННОЕ ───────────────────────────────────────────
        self.sec_fav = Section(inner, self,
                               T("★ ИЗБРАННОЕ", "★ FAVORITES"),
                               opened=False)
        self.sec_fav.pack(fill="x")
        self.fav_box = tk.Frame(self.sec_fav.body, bg=BG1)
        self.fav_box.pack(fill="x")
        self._refresh_fav_ui()

        # ── секция ПОИСК ─────────────────────────────────────────────────
        self.sec_search = Section(inner, self,
                                  T("ПОИСК И РЕКОРДЫ", "SEARCH & RECORDS"),
                                  opened=False)
        self.sec_search.pack(fill="x")
        # Заголовок секции — не просто «свернуть/развернуть»: раскрытие
        # включает режим «Поиск». Иначе секцию можно раскрыть из режима
        # «Инспектор», и кнопка ЗАПУСТИТЬ молча не срабатывала
        # (воспроизведено: клик по кнопке не давал ни действия, ни лога).
        self.sec_search.head.bind("<Button-1>",
                                  lambda _e: self._search_section_click())
        s = self.sec_search.body

        segs = tk.Frame(s, bg=BG1)
        segs.pack(fill="x")
        self.seg_mode = {}
        for key, title in (
                (SEARCH_ENUM, T("Перебор", "Enumeration")),
                (SEARCH_HUNT, T("Охота", "Hunt")),
                (SEARCH_HOLD, T("Холдауты", "Holdouts"))):
            lbl = tk.Label(segs, text=title, bg=BG3, fg=MUT, cursor="hand2",
                           padx=10, pady=5, font=(self.ui_font, 9, "bold"))
            lbl.pack(side="left", padx=(0, 6), fill="x", expand=True)
            lbl.bind("<Button-1>",
                     lambda _e, k=key: self._set_search_mode(k))
            self.seg_mode[key] = lbl
        tip(list(self.seg_mode.values())[0],
            "Полный канонический перебор всех машин BB(2)…BB(4) по "
            "TNF-дереву bbchallenge.",
            "Full canonical enumeration of all BB(2)…BB(4) machines via "
            "the TNF tree.")
        tip(list(self.seg_mode.values())[1],
            "Охота: миллионы случайных машин через JIT-фильтр; "
            "чемпионы по единицам и «кандидаты».",
            "Hunt: millions of random machines through a JIT filter; "
            "champions by ones and 'candidates'.")
        tip(list(self.seg_mode.values())[2],
            "Списки «нерешённых» машин bbchallenge (криптиды BB(6), "
            "Антигидра): вердикты и метрики.",
            "Lists of 'undecided' bbchallenge machines (BB(6) cryptids, "
            "Antihydra): verdicts and metrics.")

        # перебор
        self.frame_enum = tk.Frame(s, bg=BG1)
        self._param_row(self.frame_enum, T("число состояний",
                                            "number of states"),
                        self._mk_combo(self.frame_enum, self.v_states,
                                       ["2", "3", "4"]))
        self.sp_budget = self._mk_number(self.frame_enum, self.v_budget,
                                         50, 400, 25)
        self._param_row(self.frame_enum,
                        T("порог шагов (budget)", "step budget"),
                        self.sp_budget)
        tip(self.sp_budget,
            "Машины, жившие дольше порога, — бесконечные по теореме "
            "Брэйди (BB(4)=107, порог 200 — как в каноне).",
            "Machines surviving the budget are infinite by Brady's "
            "theorem (BB(4)=107, budget 200 — as in the canon).")
        self._param_row(self.frame_enum, T("воркеры", "workers"),
                        self._mk_number(self.frame_enum, self.v_workers,
                                        1, 64, 1))
        self.cmb_enum_engine = self._mk_combo(
            self.frame_enum, self.v_engine,
            ["auto", "numba JIT", "python"])
        self._param_row(self.frame_enum, T("движок перебора", "engine"),
                        self.cmb_enum_engine)
        tip(self.cmb_enum_engine,
            "«numba JIT» — в разы быстрее. Если numba недоступна, будет "
            "честный откат на python с причиной в журнале.",
            "'numba JIT' is much faster. If numba is unavailable, there "
            "is an honest python fallback with the reason in the log.")

        # охота
        self.frame_hunt = tk.Frame(s, bg=BG1)
        self._param_row(self.frame_hunt, T("состояний", "states"),
                        self._mk_number(self.frame_hunt,
                                        self.v_hunt_states, 2, 6, 1))
        self._param_row(self.frame_hunt, T("машин в выборке",
                                            "machines in sample"),
                        self._mk_number(self.frame_hunt, self.v_samples,
                                        50, 5_000_000, 50))
        self._param_row(self.frame_hunt, T("движок охоты", "hunt engine"),
                        self._mk_combo(self.frame_hunt, self.v_hunt_engine,
                                       ["auto", "numba JIT", "python"]))
        self.cmb_hunt_gen = self._mk_combo(
            self.frame_hunt, self.v_hunt_gen,
            [T("Случайная", "Random"),
             T("TNF-шаблон (умная)", "TNF template (smart)")])
        self._param_row(self.frame_hunt, T("генерация таблиц",
                                            "table generation"),
                        self.cmb_hunt_gen)
        tip(self.cmb_hunt_gen,
            "«TNF-шаблон»: первый переход 1RB, Z запрещён в первых двух "
            "шагах, состояния вводятся по мере достижимости — без "
            "изоморфного мусора. Все состояния достижимы в 100% машин "
            "(у случайной генерации — ~25%); кандидатов больше, "
            "тривиальных бегунов втрое меньше. Только numba-движок.",
            "'TNF template': first transition 1RB, no Z in the first two "
            "steps, states introduced by reachability — no isomorphic "
            "junk. 100% machines have all states reachable (~25% for "
            "random); more candidates, 3× fewer trivial runners. numba "
            "engine only.")
        self.sp_filter = self._mk_number(self.frame_hunt,
                                         self.v_filter_steps,
                                         100, 50_000, 100)
        self._param_row(self.frame_hunt,
                        T("быстрый фильтр (шагов)",
                          "fast filter (steps)"),
                        self.sp_filter)
        tip(self.sp_filter,
            "Сколько шагов дать каждой случайной машине в JIT-фильтре: "
            "не остановилась — отбраковка или «кандидат».",
            "How many steps each random machine gets in the JIT filter: "
            "no halt means rejection or 'candidate'.")
        self.sp_macro = self._mk_number(self.frame_hunt, self.v_max_macro,
                                        100, 50_000, 100)
        self._param_row(self.frame_hunt,
                        T("ускорение времени (RLE + прогрессии)",
                          "time compression (RLE + progressions)"),
                        self.sp_macro)
        tip(self.sp_macro,
            "Ускорение времени: повторы блоков (L2/RLE) и арифметические "
            "прогрессии (L3) считаются за один шаг. Лимит ограничивает "
            "число таких сжатых шагов движка python.",
            "Time compression: block repeats (L2/RLE) and arithmetic "
            "progressions (L3) count as one step. The limit bounds the "
            "number of such compressed python-engine steps.")
        self._param_row(self.frame_hunt,
                        T("seed (пусто = случайный)",
                          "seed (empty = random)"),
                        self._mk_entry(self.frame_hunt, self.v_seed))

        # холдауты
        self.frame_hold = tk.Frame(s, bg=BG1)
        tk.Label(self.frame_hold,
                 text=T("Списки «нерешённых» машин BB(5)/BB(6): вставьте "
                        "TNF-строки или выберите пресет, затем «АНАЛИЗ».",
                        "Lists of 'undecided' BB(5)/BB(6) machines: paste "
                        "TNF strings or pick a preset, then ANALYZE."),
                 bg=BG1, fg=MUT, wraplength=300, justify="left",
                 font=(self.ui_font, 8)).pack(fill="x", pady=(0, 4))
        self.holdout_txt = tk.Text(self.frame_hold, bg=BG2, fg=TEXT, bd=0,
                                   relief="flat", font=(self.mono_font, 9),
                                   height=5, padx=8, pady=6,
                                   insertbackground=TEXT)
        self.holdout_txt.pack(fill="x")
        self.holdout_txt.insert("1.0", T(
            "# пресеты ниже: криптиды BB(6) и эталоны\n"
            "1RB1RA_0LC1LE_1LD1LC_1LA0LB_1LF1RE_---0RA  # Антигидра\n",
            "# presets below: BB(6) cryptids and classics\n"
            "1RB1RA_0LC1LE_1LD1LC_1LA0LB_1LF1RE_---0RA  # Antihydra\n"))
        act = tk.Frame(self.frame_hold, bg=BG1)
        act.pack(fill="x", pady=4)
        for txt, cmd in (
                (T("Криптиды", "Cryptids"),
                 lambda: self._holdouts_preset("cryptids")),
                (T("Топ BB(6)", "Top BB(6)"),
                 lambda: self._holdouts_preset("top")),
                (T("Эталоны", "Classics"),
                 lambda: self._holdouts_preset("classic")),
                (T("Из файла…", "From file…"), self._holdouts_load_file),
                (T("Экспорт CSV", "Export CSV"), self._holdouts_export_csv),
                (T("×", "×"), self._holdouts_clear)):
            tk.Button(act, text=txt, command=cmd, bd=0, bg=BG3, fg=ACC,
                      activebackground=BG4, cursor="hand2",
                      font=(self.ui_font, 8, "bold"), padx=7,
                      pady=4).pack(side="left", padx=(0, 4))
        hb = tk.Frame(self.frame_hold, bg=BG1)
        hb.pack(fill="x", pady=(0, 4))
        tk.Label(hb, text=T("бюджет на машину:", "budget per machine:"),
                 bg=BG1, fg=MUT, font=(self.ui_font, 8)).pack(side="left")
        self._mk_number(hb, self.v_holdout_budget, 1000, 2_000_000,
                        10_000, width=9).pack(side="left", padx=(6, 0))

        # кнопки запуска
        self.run_btn = tk.Button(s, text=T("ЗАПУСТИТЬ ПЕРЕБОР",
                                           "RUN ENUMERATION"),
                                 command=self.on_run, bd=0, bg=ACC_DIM,
                                 fg=ACC, activebackground=ACC,
                                 activeforeground=BG0,
                                 font=(self.ui_font, 11, "bold"),
                                 cursor="hand2", pady=9)
        self.run_btn.pack(fill="x", pady=(12, 4))
        self.run_btn.bind("<Enter>",
                          lambda e: self.run_btn.config(bg="#1C4A6B"))
        self.run_btn.bind("<Leave>",
                          lambda e: self.run_btn.config(bg=ACC_DIM))
        self.btn_records = tk.Button(s, text=T("РЕКОРДЫ BB(5) И BB(6)",
                                               "BB(5) & BB(6) RECORDS"),
                                     command=self._start_records, bd=0,
                                     bg=BG3, fg=AMBER,
                                     activebackground=BG4, cursor="hand2",
                                     font=(self.ui_font, 9, "bold"),
                                     pady=7)
        self.btn_records.pack(fill="x")
        tip(self.btn_records,
            "Точный прогон чемпиона BB(5) (47 176 870 шагов через "
            "сжатие L1) и честная L2/L3-оценка машины Кропица BB(6) "
            "(~10↑↑15 шагов).",
            "Exact BB(5) champion run (47,176,870 steps via L1 "
            "compression) and the honest L2/L3 estimate of the Kropitz "
            "BB(6) machine (~10↑↑15 steps).")

        # ── секция РЕНДЕР ────────────────────────────────────────────────
        self.sec_render = Section(inner, self,
                                  T("РЕНДЕР И ЭКСПОРТ", "RENDER & EXPORT"),
                                  opened=True)
        self.sec_render.pack(fill="x")
        r = self.sec_render.body
        self.sp_render_steps = self._mk_number(r, self.v_render_steps,
                                               1_000, 60_000_000, 1_000)
        self._param_row(r, T("шагов рендера", "render steps"),
                        self.sp_render_steps)
        tip(self.sp_render_steps,
            "Сколько шагов машины нарисовать. Для чемпиона BB(5) "
            "полная биография — 47 176 870 шагов (нужен numba).",
            "How many machine steps to draw. The BB(5) champion's full "
            "life is 47,176,870 steps (numba required).")
        self.cmb_render_span = self._mk_combo(
            r, self.v_render_span,
            [T("авто", "auto"), "201", "401", "801", "1601", "3201",
             "13001"])
        self._param_row(r, T("ширина окна (клеток)",
                             "window width (cells)"),
                        self.cmb_render_span)
        tip(self.cmb_render_span,
            "Ширина ковра в клетках ленты. «авто» подстраивается под "
            "посещённую область; узкое окно даёт плотный кроп, но головка "
            "может выйти за край (честный флаг).",
            "Carpet width in tape cells. 'auto' fits the visited area; a "
            "narrow window crops tight, but the head may leave it "
            "(honest flag).")
        self.cmb_render_rows = self._mk_combo(
            r, self.v_render_rows,
            [T("авто", "auto"), "128", "512", "1536", "3072"])
        self._param_row(r, T("строк ковра", "carpet rows"),
                        self.cmb_render_rows)
        tip(self.cmb_render_rows,
            "Высота ковра в строках-шагах. У длиножителей строки "
            "прореживаются — в HUD шаг будет с «~».",
            "Carpet height in step-rows. Long runners thin rows out — "
            "the HUD shows steps with a '~'.")
        self.cmb_render_mode = self._mk_combo(
            r, self.v_render_mode,
            [T("Пошаговый", "Step-by-step"),
             T("Символьный (макро-шаги L1/L2)",
               "Symbolic (L1/L2 macro-steps)")])
        self._param_row(r, T("режим ковра", "carpet mode"),
                        self.cmb_render_mode)
        tip(self.cmb_render_mode,
            "«Символьный»: каждая строка — один сжатый макро-шаг с "
            "логарифмической шириной RLE-блоков — вся биография машин, "
            "живущих 10^15 и более тактов (Кропиц BB(6), Антигидра), на "
            "одном экране. «шагов рендера» в этом режиме = бюджет "
            "макро-шагов. Нужна полная таблица (без '---').",
            "'Symbolic': each row is one compressed macro-step with "
            "log-width RLE blocks — the whole biography of machines "
            "living 10^15+ ticks on one screen. 'render steps' becomes "
            "the macro-step budget. Full tables only (no '---').")
        self.cmb_render_up = self._mk_combo(r, self.v_render_upscale,
                                            ["1", "2", "4", "8", "16"])
        self._param_row(r, T("масштаб PNG", "PNG upscale"),
                        self.cmb_render_up)
        tip(self.cmb_render_up,
            "Во сколько раз увеличить пиксели в PNG (без размытия). "
            "Выход ограничен ~64 Мп.",
            "PNG pixel upscale factor (blur-free). Output capped at "
            "~64 MP.")
        ck = tk.Frame(r, bg=BG1)
        ck.pack(fill="x", pady=(6, 0))
        tk.Checkbutton(ck, text=T("Цвет по состояниям (A–F)",
                                  "Color by state (A–F)"),
                       variable=self.var_color_states, bd=0, bg=BG1,
                       fg=MUT, activebackground=BG1,
                       activeforeground=ACC, selectcolor=BG2,
                       cursor="hand2",
                       font=(self.ui_font, 8)).pack(side="left")
        tk.Checkbutton(ck, text=T("Кроп PNG", "Crop PNG"),
                       variable=self.var_render_crop, bd=0, bg=BG1,
                       fg=MUT, activebackground=BG1,
                       activeforeground=ACC, selectcolor=BG2,
                       cursor="hand2",
                       font=(self.ui_font, 8)).pack(side="left",
                                                    padx=(12, 0))
        btns = tk.Frame(r, bg=BG1)
        btns.pack(fill="x", pady=(10, 0))
        self.btn_render = tk.Button(btns, text=T("РАЗВЕРНУТЬ КОВЁР",
                                                 "RENDER CARPET"),
                                    command=self._start_render_job, bd=0,
                                    bg=ACC_DIM, fg=ACC,
                                    activebackground=ACC,
                                    activeforeground=BG0, cursor="hand2",
                                    font=(self.ui_font, 10, "bold"),
                                    pady=8)
        self.btn_render.pack(fill="x")
        self.btn_render.bind("<Enter>",
                             lambda e: self.btn_render.config(bg="#1C4A6B"))
        self.btn_render.bind("<Leave>",
                             lambda e: self.btn_render.config(bg=ACC_DIM))
        tip(self.btn_render,
            "Нарисовать ковёр текущей машины из инспектора: первый "
            "проход — разведка границ, второй — честная карта "
            "«шаг × клетка».",
            "Draw the carpet of the current inspector machine: pass 1 "
            "probes bounds, pass 2 draws the honest step-by-cell map.")
        btns2 = tk.Frame(r, bg=BG1)
        btns2.pack(fill="x", pady=(6, 0))
        for txt, cmd in (
                (T("Экспорт PNG…", "Export PNG…"),
                 self._export_render_png),
                (T("Анимация…", "Animation…"), self._export_render_anim),
                (T("Сброс вида", "Reset view"),
                 lambda: self.render_canvas.reset_view())):
            tk.Button(btns2, text=txt, command=cmd, bd=0, bg=BG3, fg=ACC,
                      activebackground=BG4, cursor="hand2",
                      font=(self.ui_font, 8, "bold"), padx=8,
                      pady=4).pack(side="left", padx=(0, 6))
        self.lbl_zoom = tk.Label(btns2, text="", bg=BG1, fg=ACC,
                                 font=(self.mono_font, 9, "bold"))
        self.lbl_zoom.pack(side="right")

    # ── пресеты машин ─────────────────────────────────────────────────────
    PRESETS = [
        ("bb2", "BB(2) — Первая рекордсменка (6 шагов)",
         "BB(2) — First champion (6 steps)"),
        ("bb3", "BB(3) — Классика (21 шаг)", "BB(3) — Classic (21 steps)"),
        ("bb4", "BB(4) — Рекордсмен Брэйди (107 шагов)",
         "BB(4) — Brady's record (107 steps)"),
        ("bb5", "BB(5) — Чемпион (47 176 870 шагов)",
         "BB(5) — Champion (47,176,870 steps)"),
        ("bb6", "BB(6) — Машина Кропица (рекорд ~10↑↑15)",
         "BB(6) — Kropitz machine (~10↑↑15)"),
        ("pend", "Бесконечный бегун — пример не-остановки",
         "Infinite runner — non-halting demo"),
    ]

    PRESET_TABLES = None      # заполняется в __init__ от lab/констант

    def _build_presets(self):
        bb4 = getattr(lab, "CHAMPION_BB4", "1RB1LB_1LA0LC_1RZ1LD_1RD0RA")
        bb5 = getattr(lab, "CHAMPION_BB5",
                      "1RB1LC_1RC1RB_1RD0LE_1LA1LD_1RZ0LA")
        bb6 = getattr(lab, "KROPITZ_BB6",
                      "1RB0LD_1RC0RF_1LC1LA_0LE1RZ_1LF0RB_0RC0RE")
        full_bb5 = (fast is not None and getattr(fast, "HAVE_NUMBA", False))
        self.PRESET_TABLES = {
            "bb2": ("1RB1LB_1LA1RZ",
                    T("BB(2) — первая рекордсменка", "BB(2) — first "
                      "champion"), 6),
            "bb3": ("1RB1RZ_1LB0RC_1LC1LA",
                    T("BB(3) — классика", "BB(3) — classic"), 21),
            "bb4": (bb4, T("Чемпион BB(4)", "BB(4) champion"), None),
            "bb5": (bb5, T("Чемпион BB(5)", "BB(5) champion"),
                    47_176_870 if full_bb5 else 200_000),
            "bb6": (bb6, T("Кропиц BB(6)", "Kropitz BB(6)"), 200_000),
            "pend": ("1RB1LA_1LB1RA",
                     T("Бесконечный бегун", "Infinite runner"), 100_000),
        }
        if not self.v_preset.get():
            self.v_preset.set(T("BB(4) — Рекордсмен Брэйди (107 шагов)",
                                "BB(4) — Brady's record (107 steps)"))

    def _load_preset(self):
        """Клик по пресету: загрузить машину и показать её ковёр."""
        name = self.v_preset.get()
        if name.startswith("★ "):
            fname = name[2:]
            for fn, ftbl in self.favorites:
                if fn == fname:
                    self._fav_open(ftbl, fname)
                    return
            self.log("warn", T("Избранная машина не найдена.",
                               "Favorite machine not found."))
            return
        key = None
        for k, ru, en in self.PRESETS:
            if T(ru, en) == name:
                key = k
                break
        if key is None:
            return
        tbl, pname, steps_hint = self.PRESET_TABLES[key]
        if self.replay_load(tbl, name=pname):
            self.set_mode(MODE_INSPECT)
            self.replay_set_playing(True)
            self._start_render_job(steps_override=steps_hint)
            self.log("rep", T(f"Пресет: {pname} — ковёр строится…",
                              f"Preset: {pname} — rendering carpet…"))

    # ── матрица правил: правки ────────────────────────────────────────────
    def _on_grid_edit(self, table_str):
        self.v_custom.set(table_str)
        if self.replay_load(table_str,
                            name=T("своя матрица", "custom grid")):
            self.log("rep", T("Матрица правил: ", "Rule grid: ")
                     + table_str)

    def _on_n_states(self):
        try:
            n = int(self.v_n_states.get())
        except (ValueError, tk.TclError):
            return
        self.rules_grid.set_n_states(n)

    def _load_custom_entry(self, _e=None):
        tbl = str(self.v_custom.get()).strip()
        if not tbl:
            return
        if self.replay_load(tbl, name=T("своя таблица", "custom table")):
            self.replay_set_playing(True)
            self.log("rep", T(f"Загружена своя таблица: {tbl}",
                              f"Custom table loaded: {tbl}"))

    # ── режимы ────────────────────────────────────────────────────────────
    def set_mode(self, key):
        self.mode = key
        self._seg_select(key)
        if key == MODE_INSPECT:
            self.sec_machine.set_open(True)
            self.sec_search.set_open(False)
            self.sec_render.set_open(True)
        else:
            self.sec_machine.set_open(False)
            self.sec_search.set_open(True)
            self.sec_render.set_open(True)

    def _search_section_click(self):
        """Клик по заголовку «ПОИСК И РЕКОРДЫ».

        Раскрытие = переход в режим «Поиск» (секция без этого режима
        показывала мёртвую кнопку ЗАПУСТИТЬ); сворачивание — просто
        закрывает секцию, режим не трогаем.
        """
        if self.sec_search.opened:
            self.sec_search.set_open(False)
        else:
            self.set_mode(MODE_SEARCH)

    def _set_search_mode(self, key):
        self.search_mode = key
        for k, lbl in self.seg_mode.items():
            lbl.config(bg=ACC_DIM if k == key else BG3,
                       fg=ACC if k == key else MUT)
        for k, fr in ((SEARCH_ENUM, self.frame_enum),
                      (SEARCH_HUNT, self.frame_hunt),
                      (SEARCH_HOLD, self.frame_hold)):
            if k == key:
                # before=run_btn: кадр параметров всегда ложится ровно
                # между вкладками и кнопкой ЗАПУСТИТЬ. Без before каждый
                # повторный pack (переключение вкладок) перекладывал кадр
                # в конец pack-порядка — параметры уезжали под кнопки
                # (воспроизведено: «ЧИСЛО СОСТОЯНИЙ» оказывалось ниже
                # «РЕКОРДЫ BB(5) И BB(6)»).
                fr.pack(fill="x", pady=(6, 0), before=self.run_btn)
            else:
                fr.pack_forget()
        self.run_btn.config(text={
            SEARCH_ENUM: T("ЗАПУСТИТЬ ПЕРЕБОР", "RUN ENUMERATION"),
            SEARCH_HUNT: T("ЗАПУСТИТЬ ОХОТУ", "RUN HUNT"),
            SEARCH_HOLD: T("АНАЛИЗИРОВАТЬ СПИСОК", "ANALYZE LIST"),
        }[key])

    # ── виджеты параметров ────────────────────────────────────────────────
    def _param_row(self, parent, label, widget):
        row = tk.Frame(parent, bg=BG1)
        row.pack(fill="x", pady=3)
        tk.Label(row, text=label.upper(), bg=BG1, fg=FAINT,
                 font=(self.ui_font, 7, "bold")).pack(anchor="w")
        widget.pack(fill="x")
        return row

    def _mk_entry(self, parent, textvar):
        return tk.Entry(parent, textvariable=textvar, bd=0, bg=BG2, fg=TEXT,
                        insertbackground=TEXT, relief="flat",
                        highlightthickness=1, highlightbackground=BORDER,
                        highlightcolor=ACC, font=(self.mono_font, 10))

    def _mk_number(self, parent, textvar, from_, to, increment=1,
                   width=None):
        """Числовой спиннер С ОБЯЗАТЕЛЬНЫМ диапазоном.

        Без явных from_/to стрелки Spinbox мертвы (воспроизведено на
        Tk 9.0: клик по стрелке не меняет значение), поэтому диапазон
        здесь обязателен и совпадает с клампами запуска.
        """
        kw = dict(textvariable=textvar, from_=int(from_), to=int(to),
                  increment=int(increment), bd=0, bg=BG2, fg=TEXT,
                  insertbackground=TEXT, buttonbackground=BG3,
                  relief="flat", highlightthickness=1,
                  highlightbackground=BORDER, highlightcolor=ACC,
                  font=(self.mono_font, 10), buttoncursor="hand2")
        if width:
            kw["width"] = int(width)
        return tk.Spinbox(parent, **kw)

    def _mk_combo(self, parent, textvar, values):
        return ttk.Combobox(parent, textvariable=textvar, values=values,
                            state="readonly", font=(self.mono_font, 10))

    # ── приветствие в журнале ─────────────────────────────────────────────
    def _welcome_logs(self):
        _ver = sys.version.split()[0]
        _ft = "free" in sys.version.lower()
        self.log("info", T("Лаборатория готова. Холст — главный экран; "
                           "детали — в доке справа и в ящике снизу.",
                           "Lab ready. The carpet canvas is the main "
                           "screen; details live in the dock and the "
                           "drawer."))
        self.log("info", T(
            f"Python: {_ver} — {sys.executable}"
            + (" (free-threaded)" if _ft else ""),
            f"Python: {_ver} — {sys.executable}"
            + (" (free-threaded)" if _ft else "")))
        if fast is not None:
            if getattr(fast, "HAVE_NUMBA", False):
                eng = "numba JIT " + str(getattr(fast, "NUMBA_VERSION", "?"))
            else:
                eng = "numpy"
            pil = "есть" if fast.HAVE_PIL else "нет"
            npst = ("есть" if getattr(fast, "HAVE_NUMPY", True)
                    else "НЕТ — сломан")
            self.log("ok", T(
                f"BB_LAB_FAST: движок {eng}, Pillow {pil}, NumPy {npst}.",
                f"BB_LAB_FAST: engine {eng}, Pillow {pil}, NumPy {npst}."))
            if not getattr(fast, "HAVE_NUMBA", False):
                _nerr = str(getattr(fast, "NUMBA_ERR", "")) or T(
                    "не установлена", "not installed")
                self.log("warn", T(
                    f"numba недоступна ({_nerr}) — перебор и охота будут "
                    "работать на python (в разы медленнее). Лечение: "
                    f"{os.path.basename(sys.executable)} -m pip install "
                    "numba. Если это free-threaded сборка (*t.exe) — "
                    "запустите лабораторию под обычным CPython: "
                    "run_gui_jit.bat найдёт её сам.",
                    f"numba unavailable ({_nerr}) — enumeration and hunt "
                    "will run on python (much slower). Fix: "
                    f"{os.path.basename(sys.executable)} -m pip install "
                    "numba. If this is a free-threaded build (*t.exe), "
                    "run the lab under a regular CPython (run_gui_jit.bat "
                    "finds it automatically)."))
            if not getattr(fast, "HAVE_NUMPY", True):
                self.log("err", T(
                    "NumPy не работает — рендер ковра недоступен. "
                    'Лечение: pip install --force-reinstall "numpy<2.6"',
                    "NumPy is broken — carpet render unavailable. Fix: "
                    'pip install --force-reinstall "numpy<2.6"'))
        else:
            self.log("warn", T(
                "BB_LAB_FAST.py не найден — рендер ковра, оценка "
                "сложности и numba-перебор недоступны.",
                "BB_LAB_FAST.py not found — carpet render, complexity "
                "scoring and numba enumeration unavailable."))
        if lab is None:
            self.log("err", T("Ядро BB_LAB_FIXED.py не найдено — запуски "
                              "недоступны, повтор машины работает.",
                              "Core BB_LAB_FIXED.py not found — runs "
                              "unavailable, replay still works."))
        else:
            self.log("ok", "Канонический TNF-перебор: BB(2)=15, BB(3)=1379,"
                           " BB(4)=183 983 halt (wiki.bbchallenge.org).")
            self.log("info", "Чемпион BB(4): " + lab.CHAMPION_BB4 +
                     " — 107 шагов, 13 единиц.")

    # ── запуск/остановка ──────────────────────────────────────────────────
    def on_run(self):
        """Кнопка ЗАПУСТИТЬ в секции ПОИСК: перебор / охота / холдауты.

        Секция доступна из любого режима (раскрывается заголовком),
        поэтому при клике из «Инспектора» молча переключаемся в режим
        «Поиск» и выполняем запуск — никаких тихих отказов.
        """
        if self.mode != MODE_SEARCH:
            self.set_mode(MODE_SEARCH)
        if lab is None:
            self.log("err", "Ядро BB_LAB_FIXED.py не найдено.")
            return
        if self.runner and self.runner.is_alive():
            self.log("warn", T("Прогон уже выполняется — сначала "
                               "остановите его.",
                               "A run is already active — stop it first."))
            return
        if getattr(self, "_holdouts_busy", False):
            self.log("warn", T(
                "Идёт анализ холдаутов — дождитесь конца или нажмите "
                "СТОП: два прогресс-бара перебивали бы друг друга.",
                "Holdouts analysis is running — wait or press STOP: two "
                "progress bars would fight each other."))
            return
        self.demo_active = False
        self.cancel_event = mp.Event()
        self.job_t0 = time.perf_counter()
        self.chart.reset()
        if self.search_mode == SEARCH_ENUM:
            self._start_enum()
        elif self.search_mode == SEARCH_HUNT:
            self._start_hunt()
        else:
            self._holdouts_analyze()

    def _start_enum(self):
        try:
            n = int(self.v_states.get())
            budget = max(50, min(400, int(self.v_budget.get())))
            workers = max(1, min(64, int(self.v_workers.get())))
        except (ValueError, tk.TclError):
            self.log("warn", "Параметры должны быть целыми числами.")
            return
        self.job_kind = "enum"
        self.job_phase = T(f"перебор BB({n})", f"BB({n}) enumeration")
        eng = str(self.v_engine.get())
        use_fast = (fast is not None and fast.HAVE_NUMBA
                    and eng != "python")
        if eng != "python" and not use_fast:
            why = self._fast_engine_reason()
            self.log("warn", T(
                "Выбран движок numba JIT, но он недоступен — откат на "
                f"python. Причина: {why}.",
                "numba JIT engine requested but unavailable — python "
                f"fallback. Reason: {why}."))
        eng_name = "numba JIT" if use_fast else "python"

        def fn_enum():
            if use_fast:
                return fast.enum_tnf_fast(
                    num_states=n, budget=budget, workers=workers,
                    progress_cb=lambda e: self.q.put(("progress", e)),
                    cancel_event=self.cancel_event)
            return lab.enumerate_tnf(
                num_states=n, budget=budget, workers=workers,
                progress_cb=lambda e: self.q.put(("progress", e)),
                cancel_event=self.cancel_event)

        self.runner = JobRunner(self, "enum", fn_enum)
        self.runner.start()
        self._build_cards_reset()
        self._speed_hint()
        self.log("enum", f"Перебор BB({n}): каноническое TNF-дерево, "
                         f"порог {budget} шагов, {workers} воркеров, "
                         f"движок {eng_name}.")

    def _start_hunt(self):
        try:
            n = max(2, min(6, int(self.v_hunt_states.get())))
            samples = max(50, int(self.v_samples.get()))
            max_macro = max(100, min(50_000, int(self.v_max_macro.get())))
            workers = max(1, min(64, int(self.v_workers.get())))
            filter_steps = max(100, min(50_000,
                                        int(self.v_filter_steps.get())))
        except (ValueError, tk.TclError):
            self.log("warn", "Параметры должны быть целыми числами.")
            return
        seed_s = str(self.v_seed.get()).strip()
        seed = int(seed_s) if seed_s.isdigit() else None
        can_fast = (fast is not None
                    and getattr(fast, "hunt_fast", None) is not None
                    and getattr(fast, "HAVE_NUMBA", False)
                    and getattr(fast, "_prange", None) is not None)
        use_fast = can_fast and str(self.v_hunt_engine.get()) != "python"
        if str(self.v_hunt_engine.get()) != "python" and not use_fast:
            why = self._fast_engine_reason()
            if not why and fast is not None:
                why = T("нет JIT-ядра охоты hunt_fast/_prange",
                        "no hunt JIT core hunt_fast/_prange")
            self.log("warn", T(
                f"Выбран движок numba JIT, но он недоступен — откат на "
                f"ускоряющий python (RLE + прогрессии). Причина: {why}.",
                f"numba JIT engine requested but unavailable — falling "
                f"back to the time-compressing python engine. "
                f"Reason: {why}."))
        cap = 5_000_000 if use_fast else 100_000
        if samples > cap:
            samples = cap
            self.log("warn", T(f"Выборка ограничена {cap:,} машинами для "
                               "выбранного движка.",
                               f"Sample capped at {cap:,} machines for "
                               "this engine."))
        self.job_kind = "hunt"
        self.job_phase = T(f"охота BB({n})", f"BB({n}) hunt")
        # всё, что читает Tk-переменные, — заранее, в главном потоке:
        # в воркере обращения к Tk запрещены (main thread is not in main loop)
        smart = str(self.v_hunt_gen.get()).startswith(
            T("TNF-шаблон", "TNF template"))

        def fn_hunt():
            if use_fast:
                return fast.hunt_fast(
                    num_states=n, samples=samples,
                    filter_steps=filter_steps, workers=workers,
                    seed=seed, smart=smart,
                    progress_cb=lambda e: self.q.put(("progress", e)),
                    cancel_event=self.cancel_event)
            return lab.hunt_random(
                num_states=n, samples=samples, max_macro=max_macro,
                workers=workers, seed=seed,
                progress_cb=lambda e: self.q.put(("progress", e)),
                cancel_event=self.cancel_event)

        self.runner = JobRunner(self, "hunt", fn_hunt)
        self.runner.start()
        self._speed_hint()
        smart_s = ""
        if smart:
            if use_fast:
                smart_s = (" · TNF-шаблон (умная генерация: 1RB, без "
                           "мгновенных Z и мёртвых состояний)")
            else:
                self.log("warn", T("«TNF-шаблон» требует numba-движок — "
                                   "используется случайная генерация.",
                                   "'TNF template' needs the numba engine "
                                   "— random generation is used."))
        if use_fast:
            self.log("hunt", f"Охота (numba-фильтр): {samples:,} случайных "
                             f"машин BB({n}), порог фильтра "
                             f"{filter_steps:,} шагов, {workers} потоков, "
                             f"seed={seed}{smart_s}.")
        else:
            self.log("hunt", f"Охота (ускорение времени, python): {samples:,} "
                             f"случайных машин BB({n}), "
                             f"max_macro={max_macro:,}, seed={seed}.")
        self._build_cards_reset()

    def _start_records(self):
        """Рекорды BB(5)/BB(6) — быстрое действие из секции ПОИСК."""
        if lab is None:
            self.log("err", "Ядро BB_LAB_FIXED.py не найдено.")
            return
        if self.runner and self.runner.is_alive():
            self.log("warn", T("Прогон уже выполняется — сначала "
                               "остановите его.",
                               "A run is already active — stop it first."))
            return
        self.demo_active = False
        self.cancel_event = mp.Event()
        self.job_t0 = time.perf_counter()
        self.chart.reset()
        self.job_kind = "records"
        self.job_phase = T("рекорды BB(5)/BB(6)", "BB(5)/BB(6) records")
        self.runner = JobRunner(self, "records", self._fn_records)
        self.runner.start()
        self._speed_hint()
        self.log("enum", "Рекорды: чемпион BB(5) и машина Кропица BB(6).")

    def _fn_records(self):
        """Фоновый прогон рекордов: чемпион BB(5) и Кропиц BB(6)."""
        q = self.q
        out = []
        q.put(("progress", {"phase": "records",
                            "note": T("Чемпион BB(5): симуляция со сжатием "
                                      "шагов (L1)…",
                                      "BB(5) champion: sim with step "
                                      "compression (L1)…")}))
        t0 = time.perf_counter()
        st, steps, m, l2, l3, ones, _tr = lab.run_symbolic_simulator(
            lab.CHAMPION_BB5, max_macro=100_000, enable_l2=False)
        out.append((lab.CHAMPION_BB5, steps.exact, ones.exact, "HALT"))
        q.put(("log", ("ok", f"Чемпион BB(5): HALT — {steps.exact:,} шагов, "
                             f"{ones.exact:,} единиц "
                             f"({time.perf_counter() - t0:.2f} с, "
                             f"макро-шагов {m:,}, сжатие L1).")))
        q.put(("progress", {"phase": "records",
                            "note": T("Машина Кропица BB(6): "
                                      "L2/L3-экстраполяция…",
                                      "Kropitz BB(6): L2/L3 "
                                      "extrapolation…")}))
        t0 = time.perf_counter()
        st, steps, m, l2, l3, ones, _tr = lab.run_symbolic_simulator(
            lab.KROPITZ_BB6, max_macro=500_000, enable_l2=True)
        verdict = ("ОЦЕНКА (предел сжатия)" if st == lab.S_ESTIMATE
                   else lab.STATUS_HUMAN.get(st, (st,))[0])
        out.append((lab.KROPITZ_BB6, None, None, verdict))
        q.put(("log", ("warn", f"Кропиц BB(6): статус — {verdict}; "
                               f"шаги ~ {steps.format_human()} "
                               f"({time.perf_counter() - t0:.2f} с, "
                               f"L2={l2}, L3={l3}).")))
        return out

    # ── рендер ковра ──────────────────────────────────────────────────────
    def _start_render_job(self, steps_override=None):
        if fast is None or not fast.HAVE_PIL:
            self.log("err", T("Нужны BB_LAB_FAST.py и Pillow рядом с GUI: "
                              "pip install numba pillow",
                              "BB_LAB_FAST.py and Pillow are required: "
                              "pip install numba pillow"))
            return
        if lab is None:
            self.log("err", "Ядро BB_LAB_FIXED.py не найдено.")
            return
        if self.runner and self.runner.is_alive():
            self.log("warn", T("Прогон уже выполняется — сначала "
                               "остановите его.",
                               "A run is already active — stop it first."))
            return
        table = self.rep_table
        if not table:
            self.log("warn", T("Сначала загрузите машину (пресет в тулбаре "
                               "или матрица правил).",
                               "Load a machine first (toolbar preset or "
                               "the rule grid)."))
            return
        self.demo_active = False
        self.cancel_event = mp.Event()
        self.job_t0 = time.perf_counter()
        self.chart.reset()
        try:
            steps = max(1000, min(60_000_000, int(self.v_render_steps.get())))
        except (ValueError, tk.TclError):
            steps = 200_000
        if steps_override:
            steps = max(1000, min(60_000_000, int(steps_override)))
        span_s = str(self.v_render_span.get())
        span = None if span_s in (T("авто", "auto"), "") else int(span_s)
        rows_s = str(self.v_render_rows.get())
        rows = None if rows_s in (T("авто", "auto"), "") else int(rows_s)
        engine = "numba JIT" if fast.HAVE_NUMBA else "numpy"
        colored = bool(self.var_color_states.get())
        symbolic = str(self.v_render_mode.get()).startswith(
            T("Символьный", "Symbolic"))
        self._mode_symbolic = symbolic
        heat = bool(self.var_render_heat.get()) and not symbolic
        palette = carpet_palette()
        # числовые Tk-переменные читаем только здесь (см. пометку в fn_hunt)
        rows_s = str(self.v_render_rows.get())
        rows_macro = (288 if rows_s in (T("авто", "auto"), "")
                      else max(32, min(512, int(rows_s))))
        self.job_kind = "render"
        self.job_phase = T("рендер ковра", "carpet render")
        self.v_prog.set(0.02)

        def fn_render():
            if symbolic:
                self.q.put(("progress", {"phase": "render", "frac": 0.2,
                                         "note": T("символьная симуляция: "
                                                   "макро-шаги L1/L2…",
                                                   "symbolic sim: L1/L2 "
                                                   "macro-steps…")}))
                macro = max(1000, min(200_000, steps))
                res = fast.symbolic_carpet(table, max_macro=macro,
                                           max_rows=rows_macro)
                self.q.put(("progress", {"phase": "render", "frac": 0.8,
                                         "note": T("изображение…",
                                                   "image…")}))
                img = fast.carpet_to_image(res, color_states=colored,
                                           palette=palette)
                return res, img
            self.q.put(("progress", {"phase": "render", "frac": 0.15,
                                     "note": T("проход 1: разведка границ "
                                               "ленты…",
                                               "pass 1: tape bounds…")}))
            res = fast.render_carpet(table, max_steps=steps, span=span,
                                     rows=rows, span_cap=35_000,
                                     heatmap=heat)
            self.q.put(("progress", {"phase": "render", "frac": 0.75,
                                     "note": T("проход 2: запись ковра и "
                                               "изображение…",
                                               "pass 2: carpet + image…")}))
            img = fast.carpet_to_image(res, color_states=colored,
                                       palette=palette, heat=heat)
            return res, img

        self.runner = JobRunner(self, "render", fn_render)
        self.runner.start()
        if symbolic:
            self.log("rep", T(
                f"Символьный ковёр: {table} — бюджет {min(200_000, max(1000, steps)):,} "
                "макро-шагов (сжатие L1/L2), движок symbolic.",
                f"Symbolic carpet: {table} — macro budget "
                f"{min(200_000, max(1000, steps)):,}, engine symbolic."))
        else:
            mode_s = (T("цвет по состояниям", "color by state") if colored
                      else T("бинарный режим", "binary mode"))
            if heat:
                mode_s += T(" · тепловая карта", " · heatmap")
            self.log("rep", f"Рендер: {table} — до {steps:,} шагов, "
                            f"окно {span or T('авто', 'auto')}, движок "
                            f"{engine}, {mode_s}.")

    def _speed_hint(self):
        """Одна подсказка за сессию: где смотреть живой график скорости."""
        if getattr(self, "_speed_hinted", False):
            return
        self._speed_hinted = True
        self.log("info", T(
            "Живой график скорости (машин/с и halt-кривая) — в ящике "
            "снизу: кнопка «ЖУРНАЛ ▲», вкладка «СКОРОСТЬ». Короткие "
            "прогоны на numba занимают секунды — график успевает на "
            "длинных hunt BB(5)/BB(6) и больших переборах.",
            "The live speed chart (machines/s and halt curve) lives in "
            "the drawer: 'LOG ▲' button, 'SPEED' tab. Short numba runs "
            "finish in seconds — the chart fills on long BB(5)/BB(6) "
            "hunts and big enumerations."))

    def expand_symbolic_row(self, row, res):
        """Из символьного ковра — сразу в пошаговый микроскоп.

        Строка макро-ковра пропорционально переводится в реальный шаг;
        если итоговое число шагов известно точно — рендерим до этого
        места, иначе честно показываем первые «шагов рендера»."""
        if self.runner and self.runner.is_alive():
            self.log("warn", T("Прогон уже выполняется — сначала "
                               "остановите его.",
                               "A run is already active — stop it first."))
            return
        rows = max(1, int(res["carpet"].shape[0]))
        frac = (row + 0.5) / rows
        total = int(res.get("steps") or 0)
        self.v_render_mode.set(T("Пошаговый", "Step-by-step"))
        self._mode_symbolic = False
        if total > 0:
            target = max(1000, min(60_000_000, int(round(total * frac))))
            self.log("info", T(
                f"Макро-строка {row + 1}/{rows} — шаг ≈ {fmt_int(target)}: "
                "разворачиваю пошаговый ковёр до этого места…",
                f"Macro-row {row + 1}/{rows} — step ≈ {target:,}: "
                "expanding a step-by-step carpet to it…"))
            self._start_render_job(steps_override=target)
        else:
            self.log("warn", T(
                "Машина живёт сверхбольшое число тактов — точная граница "
                "недоступна. Показываю первые «шагов рендера»; увеличьте "
                "бюджет в поле «шагов рендера», чтобы заглянуть дальше.",
                "The machine runs astronomically long — exact bound "
                "unknown. Rendering the first 'render steps'; raise the "
                "budget to look further."))
            self._start_render_job()

    def on_stop(self):
        if self.cancel_event is not None:
            self.cancel_event.set()
            self.log("warn", T("Запрошена остановка прогона…",
                               "Stop requested…"))
        if self.rep_playing:
            self.replay_set_playing(False)

    # ── диагностика движков ───────────────────────────────────────────────
    def _fast_engine_reason(self):
        """Почему numba-движок недоступен (честный лог вместо тихого отката)."""
        if fast is None:
            return T("модуль BB_LAB_FAST.py не найден",
                     "module BB_LAB_FAST.py not found")
        st = getattr(fast, "numba_status", None)
        if st is not None:
            ok, _ver, err = st()
            if not ok:
                msg = T(f"numba не импортировалась ({err or 'не установлена'})",
                        f"numba failed to import ({err or 'not installed'})")
                low = str(err).lower()
                if any(s in low for s in ("dll load failed", "winerror 126",
                                          "winerror 127", "указанный модуль",
                                          "no module named 'numba.")):
                    msg += " " + T(
                        "Типичный признак общего site-packages у обычной и "
                        "free-threaded сборок: бинарники numba подходят "
                        "только одной ABI. Диагностика: check_env.bat.",
                        "Typical sign of a site-packages shared by the "
                        "regular and free-threaded builds: numba binaries "
                        "fit only one ABI. Diagnose with check_env.bat.")
                return msg
        if not getattr(fast, "HAVE_NUMBA", False):
            return T("numba недоступна", "numba unavailable")
        return ""

    # ── стартовая демка ───────────────────────────────────────────────────
    def _start_startup_demo(self):
        """Живой ковёр при старте: рост машины-чемпиона BB(5) на экране.

        С numba ковёр дорисовывается по «лестнице» шагов (80 тыс. → 47,1
        млн); без numba — честный автопуск BB(4)-ковра в фоне.
        """
        if fast is None or not getattr(fast, "HAVE_NUMPY", True) \
                or not getattr(fast, "HAVE_PIL", False):
            return
        if not getattr(fast, "HAVE_NUMBA", False):
            bb4 = getattr(lab, "CHAMPION_BB4",
                          "1RB1LB_1LA0LC_1RZ1LD_1RD0RA") \
                if lab else "1RB1LB_1LA0LC_1RZ1LD_1RD0RA"
            self._spawn_bg(
                lambda: (fast.render_carpet(bb4, max_steps=60_000,
                                            span_cap=35_000),),
                "startup_render")
            return
        self.demo_active = True
        bb5 = self.PRESET_TABLES["bb5"][0]
        ladder = [80_000, 1_000_000, 8_000_000, 20_000_000, 47_176_870]

        def fn_demo():
            wfn = getattr(fast, "warmup_jit", None)
            if wfn is not None:
                try:
                    out = wfn()
                    status = out[1] if isinstance(out, tuple) \
                        and len(out) > 1 and isinstance(out[-1], str) \
                        else "готово"
                    self.q.put(("log", ("info", T(
                        f"Прогрев JIT: {status} — дальше ковёр рисуется "
                        "мгновенно.",
                        f"JIT warmup: {status} — carpets are instant "
                        "now."))))
                except Exception:
                    pass
            for i, ms in enumerate(ladder):
                res = fast.render_carpet(bb5, max_steps=ms,
                                         rows=max(64, min(2048, ms // 9000)),
                                         span_cap=35_000)
                img = fast.carpet_to_image(res)
                final = (i == len(ladder) - 1)
                self.q.put(("bgdone",
                            ("demo_frame", (res, img, final, ms))))
            return None

        self._spawn_bg(fn_demo, "demo")
        self.log("demo", T(
            "Демо: чемпион BB(5) рисует свою биографию — 47 176 870 "
            "шагов — прямо на холсте…",
            "Demo: the BB(5) champion draws its whole life — 47,176,870 "
            "steps — right on the canvas…"))

    # ── журнал ────────────────────────────────────────────────────────────
    def log(self, level, text):
        if not hasattr(self, "log_txt"):
            return
        stamp = time.strftime("%H:%M:%S")
        tag = level if level in ("info", "ok", "warn", "err", "enum",
                                 "hunt", "rep", "demo") else "info"
        has_sel = bool(self.log_txt.tag_ranges("sel"))
        at_end = self.log_txt.yview()[1] > 0.999
        self.log_txt.insert("end", f"[{stamp}] ", ("info", tag))
        self.log_txt.insert("end", text + "\n", tag)
        if at_end and not has_sel:
            self.log_txt.see("end")

    def _log_key(self, _e):
        return "break"

    def _log_select_all(self, _e):
        self.log_txt.tag_add("sel", "1.0", "end")
        return "break"

    def _clipboard_put(self, text):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.log("info", T("Скопировано в буфер обмена.",
                           "Copied to clipboard."))

    def _copy_selection(self):
        try:
            text = self.log_txt.get("sel.first", "sel.last")
        except tk.TclError:
            text = self.log_txt.get("1.0", "end").rstrip()
        if text:
            self._clipboard_put(text)

    def _log_copy_all(self):
        self._clipboard_put(self.log_txt.get("1.0", "end").rstrip())

    def _log_copy_line(self):
        line = self.log_txt.get("insert linestart", "insert lineend").strip()
        if line:
            self._clipboard_put(line)

    def _log_menu(self, e):
        self.log_txt.mark_set("insert", f"@{e.x},{e.y}")
        try:
            self.log_menu.tk_popup(e.x_root, e.y_root)
        finally:
            self.log_menu.grab_release()
        return "break"

    def _log_save(self):
        path = filedialog.asksaveasfilename(
            title=T("Сохранить журнал", "Save log"),
            defaultextension=".txt",
            initialfile=f"bb_lab_log_{time.strftime('%Y%m%d_%H%M%S')}.txt",
            filetypes=[(T("Текстовый файл", "Text file"), "*.txt")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(self.log_txt.get("1.0", "end").rstrip() + "\n")
            self.log("ok", T(f"Журнал сохранён: {path}", f"Log saved: {path}"))
        except OSError as exc:
            self.log("err", T(f"Не удалось сохранить журнал: {exc}",
                              f"Failed to save log: {exc}"))

    # ── результаты ────────────────────────────────────────────────────────
    def fill_results(self, title, rows):
        """rows: список (машина, шаги, единицы, вердикт)."""
        self.results_title.config(text=title)
        self.result_rows = []
        for tbl, steps, ones, verdict in rows:
            self.result_rows.append({"machine": tbl, "steps": steps,
                                     "ones": ones, "verdict": verdict})
        self._render_results()
        self._update_strip(self.result_rows[0] if self.result_rows else None)
        self.drawer.open_tab("results")

    def _update_strip(self, row):
        """Полоска «лучший результат» над холстом — результат сразу виден."""
        if row is None:
            self.strip.pack_forget()
            return
        self.strip_table = row["machine"]
        steps = row["steps"]
        ones = row["ones"]
        parts = []
        if isinstance(steps, (int, float)) and not isinstance(steps, bool):
            parts.append(T(f"{fmt_int(steps)} шагов",
                           f"{steps:,} steps"))
        elif steps:
            parts.append(str(steps))
        if isinstance(ones, (int, float)) and not isinstance(ones, bool):
            parts.append(T(f"{fmt_int(ones)} единиц", f"{ones:,} ones"))
        elif ones:
            parts.append(str(ones))
        short = row["machine"] if len(row["machine"]) <= 40 \
            else row["machine"][:38] + "…"
        self.lbl_strip.config(text=T("Лучший результат: ", "Best result: ")
                              + short
                              + ((" · " + " · ".join(parts)) if parts else ""))
        self.strip.pack(fill="x", padx=(8, 6), pady=(8, 0),
                        before=self.render_canvas)

    def _open_strip_machine(self):
        tbl = getattr(self, "strip_table", None)
        if not tbl:
            return
        if self.replay_load(tbl, name=tbl):
            self.set_mode(MODE_INSPECT)
            self.replay_set_playing(True)

    @staticmethod
    def _fmt_num(v):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return "—" if v is None else str(v)
        return fmt_int(v)

    def _result_sort_key(self, r):
        sort = self.v_results_sort.get()
        if sort == T("по единицам", "by ones"):
            v = r["ones"]
            return v if isinstance(v, (int, float)) and not isinstance(v,
                                                                     bool) \
                else -1
        if sort == T("по сложности узора", "by pattern complexity"):
            m = self.result_metrics.get(r["machine"])
            if m and m.get("score") is not None:
                return m["score"]
            return -1.0
        v = r["steps"]
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) \
            else -1

    def _render_results(self):
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        rows = sorted(self.result_rows, key=self._result_sort_key,
                      reverse=True)
        for i, r in enumerate(rows, 1):
            m = self.result_metrics.get(r["machine"])
            if m and m.get("score") is not None:
                score = (stars_for(i, len(rows)) + " "
                         + f"{m['score']:.1f}")
            else:
                score = "—"
            geo = f"{m['l2']}/{m['l3']}" if m else "—"
            ent = f"{m['entropy']:.2f}" if m and m.get("entropy") is not None \
                else "—"
            self.tree.insert("", "end", values=(
                i, r["machine"], self._fmt_num(r["steps"]),
                self._fmt_num(r["ones"]), r["verdict"], score, geo, ent))

    # ── оценка «сложности узора» (интересность) ───────────────────────────
    def _run_interest_manual(self):
        if fast is None:
            self.log("err", "BB_LAB_FAST.py не найден — оценка недоступна.")
            return
        tbl = self._selected_table()
        if tbl:
            self._spawn_interest([tbl])
        else:
            self._spawn_interest()

    def _spawn_interest(self, tables=None):
        if fast is None or getattr(self, "_interest_busy", False):
            return
        cands = tables
        if cands is None:
            cands = [r["machine"] for r in self.result_rows
                     if r["machine"] and "---" not in r["machine"]]
        cands = [t for t in (cands or []) if t and "---" not in t][:12]
        if not cands:
            return
        self._interest_busy = True
        self.log("info", T(f"Оцениваю сложность узора {len(cands)} маш(ин) "
                           "в фоне…",
                           f"Scoring {len(cands)} machine(s) in "
                           "background…"))

        def fn_interest():
            out = []
            for i, t in enumerate(cands):
                out.append(fast.interest_metrics(t))
                self.q.put(("progress", {"phase": "interest",
                                         "frac": (i + 1) / len(cands),
                                         "note": T(f"оценка {i + 1}/"
                                                   f"{len(cands)}…",
                                                   f"scoring {i + 1}/"
                                                   f"{len(cands)}…")}))
            return out

        self._spawn_bg(fn_interest, "interest")

    def _on_bg_done(self, kind, result):
        if kind == "anim":
            path, cw, ch, nfr = result
            self.v_prog.set(1.0)
            self.lbl_prog_pct.config(text="100%")
            self.log("ok", T(f"Анимация сохранена: {path} — {cw}×{ch} "
                             f"пикселей, кадров: {nfr}.",
                             f"Animation saved: {path} — {cw}×{ch} px, "
                             f"{nfr} frames."))
            return
        if kind == "holdouts":
            self._holdouts_busy = False
            self._fill_holdouts(result)
            return
        if kind == "demo_frame":
            res, img, final, ms = result
            if not self.demo_active:
                return
            self.render_canvas.set_image(img, res)
            frac = min(1.0, ms / 47_176_870)
            self.v_prog.set(frac)
            self.lbl_prog_pct.config(text=f"{frac * 100:.0f}%")
            self.job_phase = T("демо-ковёр BB(5)", "BB(5) demo carpet")
            if final:
                self.render_res = res
                self.canvas_info.config(text=T(
                    f"ДЕМО · чемпион BB(5) · весь прогон: "
                    f"{fmt_int(res['steps'])} шагов · 4 098 единиц · "
                    f"HALT · ковёр {res['carpet'].shape[1]}×"
                    f"{res['carpet'].shape[0]} · движок {res['engine']} · "
                    "колесо мыши — зум, наведение — HUD",
                    f"DEMO · BB(5) champion · full run: "
                    f"{res['steps']:,} steps · 4,098 ones · HALT · carpet "
                    f"{res['carpet'].shape[1]}×{res['carpet'].shape[0]} · "
                    f"engine {res['engine']} · wheel zooms, hover = HUD"))
                self.log("demo", T(
                    "Демо готово: вся биография чемпиона BB(5) — "
                    "47 176 870 шагов. Колесо мыши приближает, наведение "
                    "показывает шаг/клетку/состояние, двойной клик — "
                    "вписать.",
                    "Demo done: the BB(5) champion's whole life — "
                    "47,176,870 steps. Wheel zooms, hover shows step/"
                    "cell/state, double-click fits."))
            else:
                self.canvas_info.config(text=T(
                    f"ДЕМО: чемпион BB(5) растёт — показано "
                    f"{fmt_int(ms)} шагов…",
                    f"DEMO: BB(5) champion growing — {ms:,} steps shown…"))
            return
        if kind == "interest":
            self._interest_busy = False
            for m in result:
                self.result_metrics[m["table"]] = m
            self._render_results()
            if result:
                best = result[0]
                self.log("ok", T(
                    f"Самая сложная: {best['table'][:44]} — оценка "
                    f"{best['score']:.1f} (L2={best['l2']}, L3={best['l3']}, "
                    f"энтропия {best['entropy']:.2f}, реверсов/1000 шагов: "
                    f"{best['rev_rate']:.0f}).",
                    f"Most complex: score {best['score']:.1f}, "
                    f"L2={best['l2']}, L3={best['l3']}, "
                    f"H={best['entropy']:.2f}."))
            return
        if kind == "card":
            # миниатюра карточки-рекорда: img — PIL 56×56
            self._card_busy = False
            try:
                photo = ImageTk.PhotoImage(result)
            except Exception:
                photo = None
            if photo is not None:
                # показать в карточке текущего лидера по значению
                tgt = max(self._cards.values(),
                          key=lambda c: (c.get("val") is not None,
                                         float(c.get("val") or 0)))
                tgt["photo"] = photo
                try:
                    tgt["thumb"].delete("all")
                    tgt["thumb"].create_image(0, 0, anchor="nw",
                                              image=photo)
                except tk.TclError:
                    pass
            if self._card_pending:
                tbl = self._card_pending
                self._card_pending = None
                self._card_thumb_queue(tbl)
            return
        if kind == "retheme_render":
            res, img = result
            if self.render_res is res:
                self.render_canvas.set_image(img, res)
            return
        if kind == "pattern_card":
            if result is None:
                return
            ent, tbl, img = result
            try:
                photo = ImageTk.PhotoImage(img)
            except Exception:
                photo = None
            self._card_update("pattern", ent, T(f"H = {ent:.2f}",
                                                 f"H = {ent:.2f}"),
                              tbl, thumb=False)
            if photo is not None:
                card = self._cards.get("pattern", {})
                card["photo"] = photo
                try:
                    card["thumb"].delete("all")
                    card["thumb"].create_image(0, 0, anchor="nw",
                                               image=photo)
                except tk.TclError:
                    pass
            return
        if kind == "startup_render":
            if isinstance(result, tuple) and len(result) == 2 \
                    and isinstance(result[1], str):
                res, status = result
                if status.startswith("warmup failed"):
                    self.log("err", T(f"Прогрев JIT: {status}",
                                      f"JIT warmup: {status}"))
                else:
                    self.log("info", T(f"Прогрев JIT: {status} — рендер "
                                       "и перебор стартуют мгновенно.",
                                       f"JIT warmup: {status} — render and "
                                       "enumeration start instantly."))
            else:
                res = result[0]
            if res is None or getattr(self, "render_res",
                                      None) is not None:
                return
            self.render_res = res
            img = fast.carpet_to_image(res)
            self.render_canvas.set_image(img, res)
            self.canvas_info.config(text=T(
                f"{res['table']} · шагов {res['steps']:,} · ковёр "
                f"{res['carpet'].shape[1]}×{res['carpet'].shape[0]}",
                f"{res['table']} · {res['steps']:,} steps · carpet "
                f"{res['carpet'].shape[1]}×{res['carpet'].shape[0]}"))

    def _spawn_bg(self, fn, kind):
        """Фоновая задача вне очереди JobRunner (результаты — через очередь)."""

        def wrap():
            try:
                res = fn()
                self.q.put(("bgdone", (kind, res)))
            except Exception:
                self.q.put(("error", (kind, traceback.format_exc())))

        threading.Thread(target=wrap, daemon=True).start()

    # ── TNF-экспорт / импорт ──────────────────────────────────────────────
    def _copy_tnf(self):
        if not self.rep_table:
            self.log("warn", "Нет машины для копирования.")
            return
        tbl = fast.normalize_tnf(self.rep_table) if fast else self.rep_table
        if fast and fast.table_is_partial(tbl):
            self.log("warn", T("Частичная TNF-таблица ('---') скопирована "
                               "как есть — для базы bbchallenge нужна "
                               "полная машина.",
                               "Partial TNF table ('---') copied as-is — "
                               "the bbchallenge database needs a full "
                               "machine."))
        self.root.clipboard_clear()
        self.root.clipboard_append(tbl)
        short = tbl if len(tbl) <= 52 else tbl[:50] + "…"
        self.log("ok", T(f"TNF скопирован в буфер: {short}",
                         f"TNF copied to clipboard: {short}"))

    def _copy_tnf_selected(self):
        tbl = self._selected_table()
        if not tbl:
            self.log("warn", "Сначала выберите машину в списке результатов.")
            return
        if fast:
            tbl = fast.normalize_tnf(tbl)
        self.root.clipboard_clear()
        self.root.clipboard_append(tbl)
        self.log("ok", T(f"TNF скопирован в буфер: {tbl[:52]}",
                         f"TNF copied to clipboard: {tbl[:52]}"))

    def _export_tnf_dialog(self):
        if fast is None:
            self.log("err", "BB_LAB_FAST.py не найден — экспорт недоступен.")
            return
        tbl = self.rep_table
        if not tbl:
            self.log("warn", "Нет машины для экспорта.")
            return
        steps = len(self.rep_meta) - 1 if self.rep_meta else None
        ones = self.rep_meta[-1][2] if self.rep_meta else None
        verdict = ("HALT" if self.rep_final == "HALT"
                   else self._display_final(self.rep_final))
        path = filedialog.asksaveasfilename(
            title=T("Экспорт машины в TNF", "Export machine as TNF"),
            defaultextension=".tnf",
            initialfile="machine.tnf",
            filetypes=[("TNF", "*.tnf"), ("Text", "*.txt")])
        if not path:
            return
        text = fast.tnf_export_text(tbl, name=self.rep_name, steps=steps,
                                    ones=ones, verdict=verdict,
                                    origin="BB_LAB_GUI replay")
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        except OSError as e:
            self.log("err", f"Файл не сохранён: {e}")
            return
        self.log("ok", f"TNF сохранён: {path}")

    def _export_tnf_selected(self):
        if fast is None:
            self.log("err", "BB_LAB_FAST.py не найден — экспорт недоступен.")
            return
        tbl = self._selected_table()
        if not tbl:
            self.log("warn", "Сначала выберите машину в списке результатов.")
            return
        row = next((r for r in self.result_rows if r["machine"] == tbl), None)
        path = filedialog.asksaveasfilename(
            title=T("Экспорт машины в TNF", "Export machine as TNF"),
            defaultextension=".tnf",
            initialfile="machine.tnf",
            filetypes=[("TNF", "*.tnf"), ("Text", "*.txt")])
        if not path:
            return
        text = fast.tnf_export_text(
            tbl, name=tbl,
            steps=row["steps"] if row else None,
            ones=row["ones"] if row else None,
            verdict=row["verdict"] if row else "",
            origin="BB_LAB_GUI results")
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        except OSError as e:
            self.log("err", f"Файл не сохранён: {e}")
            return
        self.log("ok", f"TNF сохранён: {path}")

    def _import_tnf_dialog(self):
        if fast is None:
            self.log("err", "BB_LAB_FAST.py не найден — импорт недоступен.")
            return
        dlg = tk.Toplevel(self.root)
        dlg.title(T("Импорт TNF", "TNF import"))
        dlg.configure(bg=BG0)
        dlg.transient(self.root)
        dlg.geometry("680x380")
        tk.Label(dlg, text=T("Вставьте таблицу (1RB0LC_…) или текст "
                             "экспорта:",
                             "Paste a table (1RB0LC_…) or export text:"),
                 bg=BG0, fg=MUT, font=(self.ui_font, 9),
                 anchor="w").pack(fill="x", padx=14, pady=(12, 4))
        txt = tk.Text(dlg, bg=BG2, fg=TEXT, bd=0, relief="flat",
                      font=(self.mono_font, 10), height=7, padx=10, pady=8,
                      insertbackground=TEXT)
        txt.pack(fill="both", expand=True, padx=14)
        txt.insert("1.0", "1RB1RZ_1RC1RZ_1RD1RZ_1RE1RZ_1LF1RZ_1RZ1LF")
        btns = tk.Frame(dlg, bg=BG0)
        btns.pack(fill="x", padx=14, pady=(6, 0))
        var_canon = tk.BooleanVar(value=True)
        ttk.Checkbutton(btns, text=T("канонизировать состояния "
                                     "(TNF-порядок)",
                                     "canonicalize states (TNF order)"),
                        variable=var_canon).pack(side="left")
        status = tk.Label(dlg, text="", bg=BG0, fg=FAINT,
                          font=(self.ui_font, 9), anchor="w",
                          wraplength=640, justify="left")
        status.pack(fill="x", padx=14, pady=(4, 0))

        def do_file():
            p = filedialog.askopenfilename(
                title=T("Открыть TNF", "Open TNF"),
                filetypes=[("TNF/Text", "*.tnf *.txt"), ("All", "*.*")])
            if not p:
                return
            try:
                with open(p, "r", encoding="utf-8", errors="replace") as fh:
                    data = fh.read()
            except OSError as e:
                status.config(text=f"{T('Файл не прочитан:', 'Read failed:')} "
                                   f"{e}", fg=RED)
                return
            txt.delete("1.0", "end")
            txt.insert("1.0", data)

        def do_load():
            try:
                found = fast.tnf_import_text(txt.get("1.0", "end"))
            except ValueError as e:
                status.config(text=str(e), fg=RED)
                return
            table, _ln = found[0]
            notes = []
            if var_canon.get():
                table, _mapping, notes = fast.canonicalize_tnf(table)
            partial = fast.table_is_partial(table)
            loaded = self.replay_load(table, name=table)
            if loaded:
                self.set_mode(MODE_INSPECT)
                self.replay_set_playing(True)
            msg = T("Загружено: ", "Loaded: ") + table
            if len(found) > 1:
                msg += T(f" (найдено таблиц: {len(found)} — взята первая)",
                         f" ({len(found)} tables found — first used)")
            if notes:
                msg += " · " + "; ".join(notes)
            status.config(text=msg, fg=AMBER if partial else GREEN)
            self.log("ok" if loaded else "warn",
                     T(f"Импорт TNF: {msg}", f"TNF import: {msg}"))
            if loaded:
                dlg.after(1200, dlg.destroy)

        row = tk.Frame(dlg, bg=BG0)
        row.pack(fill="x", padx=14, pady=(8, 12))
        tk.Button(row, text=T("Из файла…", "From file…"), command=do_file,
                  bd=0, bg=BG3, fg=ACC, activebackground=BG4,
                  cursor="hand2", font=(self.ui_font, 9, "bold"),
                  padx=10, pady=6).pack(side="left")
        tk.Button(row, text=T("ЗАГРУЗИТЬ В ИНСПЕКТОР",
                              "LOAD INTO INSPECTOR"),
                  command=do_load, bd=0, bg=ACC_DIM, fg=ACC,
                  activebackground=ACC, activeforeground=BG0,
                  cursor="hand2", font=(self.ui_font, 9, "bold"),
                  padx=12, pady=6).pack(side="left", padx=(8, 0))
        tk.Button(row, text=T("Отмена", "Cancel"), command=dlg.destroy,
                  bd=0, bg=BG3, fg=MUT, activebackground=BG4,
                  cursor="hand2", font=(self.ui_font, 9),
                  padx=10, pady=6).pack(side="right")
        dlg.grab_set()

    # ── рендер: экспорт PNG и анимации ────────────────────────────────────
    def _export_render_png(self):
        if fast is None or not fast.HAVE_PIL:
            self.log("err", T("Нужны BB_LAB_FAST.py и Pillow: "
                              "pip install numba pillow",
                              "BB_LAB_FAST.py and Pillow required: "
                              "pip install numba pillow"))
            return
        if getattr(self, "render_res", None) is None:
            self.log("warn", T("Сначала разверните ковёр.",
                               "Render the carpet first."))
            return
        name = (self.rep_name or "carpet").replace(" ", "_")[:40]
        path = filedialog.asksaveasfilename(
            title=T("Экспорт ковра в PNG", "Export carpet as PNG"),
            defaultextension=".png",
            initialfile=f"carpet_{name}.png",
            filetypes=[("PNG", "*.png")])
        if not path:
            return
        try:
            up = max(1, min(16, int(self.v_render_upscale.get())))
        except (ValueError, tk.TclError):
            up = 1
        crop = bool(getattr(self, "var_render_crop", None)
                    and self.var_render_crop.get())
        out = fast.export_carpet_png(
            self.render_res, path, upscale=up,
            note=self.rep_name,
            color_states=bool(getattr(self, "var_color_states", None)
                              and self.var_color_states.get()),
            crop=crop, palette=carpet_palette(),
            heat=bool(getattr(self, "var_render_heat", None)
                      and self.var_render_heat.get()))
        if isinstance(out, tuple) and len(out) == 3:
            size, up_used = out[:2], out[2]
        else:
            size, up_used = out, up
        crop_s = (T(", поля обрезаны", ", margins cropped") if crop else "")
        if up_used < up:
            self.log("warn", T(
                f"Масштаб ×{up} урезан до ×{up_used}: ковёр слишком "
                "большой, выход ограничен ~64 Мп.",
                f"Scale ×{up} clamped to ×{up_used}: the carpet is too "
                "large, output is capped at ~64 MP."))
        self.log("ok", f"PNG сохранён: {path} — {size[0]}×{size[1]} "
                       f"пикселей (масштаб ×{up_used}{crop_s}, "
                       "метаданные машины в tEXt).")

    def _export_render_anim(self):
        """Диалог экспорта анимации эволюции ковра (GIF/MP4)."""
        if fast is None or not fast.HAVE_PIL:
            self.log("err", T("Нужны BB_LAB_FAST.py и Pillow: "
                              "pip install numba pillow",
                              "BB_LAB_FAST.py and Pillow required: "
                              "pip install numba pillow"))
            return
        if getattr(self, "render_res", None) is None:
            self.log("warn", T("Сначала разверните ковёр.",
                               "Render the carpet first."))
            return
        mp4_ok = fast.mp4_available()
        dlg = tk.Toplevel(self.root)
        dlg.title(T("Экспорт анимации ковра", "Carpet animation export"))
        dlg.configure(bg=BG0)
        dlg.transient(self.root)
        dlg.geometry("540x250")
        tk.Label(dlg, text=T(
            "Кадры: ковёр растёт во времени, затем плавный видеозум "
            "до зигзагов головки. Основой служит текущий ковёр.",
            "Frames: the carpet grows in time, then a smooth video zoom "
            "into the head zigzags. Uses the current carpet."),
            bg=BG0, fg=MUT, font=(self.ui_font, 9), anchor="w",
            wraplength=500, justify="left").pack(fill="x", padx=14,
                                                 pady=(12, 8))
        row1 = tk.Frame(dlg, bg=BG0)
        row1.pack(fill="x", padx=14, pady=3)
        tk.Label(row1, text=T("Формат:", "Format:"), bg=BG0, fg=TEXT,
                 font=(self.ui_font, 9)).pack(side="left")
        fmt_values = ["GIF"] + (["MP4"] if mp4_ok else [])
        ttk.Combobox(row1, textvariable=self.v_anim_fmt, values=fmt_values,
                     state="readonly", width=8).pack(side="left", padx=(8, 0))
        if not mp4_ok:
            tk.Label(row1, text=T("MP4 недоступен: pip install imageio "
                                  "imageio-ffmpeg",
                                  "MP4 unavailable: pip install imageio "
                                  "imageio-ffmpeg"),
                     bg=BG0, fg=AMBER,
                     font=(self.ui_font, 8)).pack(side="left", padx=(8, 0))
        row2 = tk.Frame(dlg, bg=BG0)
        row2.pack(fill="x", padx=14, pady=3)
        tk.Label(row2, text=T("Кадров эволюции:", "Evolution frames:"),
                 bg=BG0, fg=TEXT, font=(self.ui_font, 9)).pack(side="left")
        ttk.Combobox(row2, textvariable=self.v_anim_frames,
                     values=["60", "120", "150", "240", "360"],
                     state="readonly", width=8).pack(side="left", padx=(8, 0))
        # «режиссёр зума»: если кадр финала зафиксирован — пролёт к нему
        end_view = getattr(self, "view_end", None)
        if end_view is not None:
            tk.Label(dlg, text=T(
                "◉ Кадр финала зафиксирован — видео построит плавный "
                "пролёт от общего плана до него (см. рамку на мини-карте).",
                "◉ Final frame locked — the video will fly smoothly from "
                "overview to it (see the minimap frame)."),
                bg=BG0, fg=PURPLE, font=(self.ui_font, 8), anchor="w",
                wraplength=500, justify="left").pack(fill="x", padx=14,
                                                     pady=(0, 4))
        else:
            tk.Label(dlg, text=T(
                "Подсказка: приблизьте красивый фрагмент ковра и нажмите "
                "«◉ Зафиксировать кадр финала» над ковром — тогда камера "
                "«пролетит» именно к вашему кадру.",
                "Tip: zoom to a nice fragment and press 'Lock final "
                "frame' above the carpet — the camera will fly to your "
                "shot."),
                bg=BG0, fg=FAINT, font=(self.ui_font, 8), anchor="w",
                wraplength=500, justify="left").pack(fill="x", padx=14,
                                                     pady=(0, 4))

        def do_export():
            fmt = str(self.v_anim_fmt.get()).lower()
            try:
                nfr = max(20, min(720, int(self.v_anim_frames.get())))
            except (ValueError, tk.TclError):
                nfr = 150
            name = (self.rep_name or "carpet").replace(" ", "_")[:40]
            ext = ".gif" if fmt == "gif" else ".mp4"
            path = filedialog.asksaveasfilename(
                title=T("Сохранить анимацию", "Save animation"),
                defaultextension=ext,
                initialfile=f"carpet_{name}{ext}",
                filetypes=[("GIF", "*.gif") if fmt == "gif"
                           else ("MP4", "*.mp4")])
            if not path:
                return
            res = self.render_res
            colored = bool(getattr(self, "var_color_states", None)
                           and self.var_color_states.get())

            def fn_anim():
                def cb(frac, note):
                    self.q.put(("progress", {"phase": "anim",
                                             "frac": frac, "note": note}))

                cw, ch, nframes = fast.export_carpet_animation(
                    res, path, n_frames=nfr, zoom_frames=45,
                    fmt=fmt, color_states=colored, progress_cb=cb,
                    palette=carpet_palette(),
                    heat=bool(getattr(self, "var_render_heat", None)
                              and self.var_render_heat.get()),
                    end_view=getattr(self, "view_end", None))
                return path, cw, ch, nframes

            self._spawn_bg(fn_anim, "anim")
            self.log("info", T(f"Собираю анимацию ({fmt.upper()}, {nfr} "
                               "кадров эволюции + видеозум)…",
                               f"Building animation ({fmt.upper()}, {nfr} "
                               "evolution frames + video zoom)…"))
            dlg.destroy()

        row3 = tk.Frame(dlg, bg=BG0)
        row3.pack(fill="x", padx=14, pady=(10, 12))
        tk.Button(row3, text=T("СОЗДАТЬ…", "CREATE…"), command=do_export,
                  bd=0, bg=ACC_DIM, fg=ACC, activebackground=ACC,
                  activeforeground=BG0, cursor="hand2",
                  font=(self.ui_font, 9, "bold"),
                  padx=14, pady=6).pack(side="left")
        tk.Button(row3, text=T("Отмена", "Cancel"), command=dlg.destroy,
                  bd=0, bg=BG3, fg=MUT, activebackground=BG4,
                  cursor="hand2", font=(self.ui_font, 9),
                  padx=10, pady=6).pack(side="right")
        dlg.grab_set()

    # ── холдауты: список машин bbchallenge ────────────────────────────────
    HOLDOUT_VERDICTS = {
        "HALT": ("HALT", "HALT"),
        "LIMIT": ("лимит шагов", "step limit"),
        "UNDEF": ("неопредел. переход", "undefined transition"),
        "CYCLE": ("цикл (доказан)", "cycle (proven)"),
        "CYCLE_TRANSLATED": ("цикл со сдвигом", "translated cycle"),
        "OVER": ("не остан. (теорема)", "non-halting (theorem)"),
    }

    def _holdouts_load_file(self):
        p = filedialog.askopenfilename(
            title=T("Открыть список машин", "Open machine list"),
            filetypes=[("TNF/Text", "*.tnf *.txt *.csv"), ("All", "*.*")])
        if not p:
            return
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as fh:
                data = fh.read()
        except OSError as e:
            self.log("err", T(f"Файл не прочитан: {e}", f"Read failed: {e}"))
            return
        self.holdout_txt.insert("end", "\n# — из файла " + os.path.basename(p)
                                + " —\n" + data + "\n")
        self.log("ok", T(f"Список из файла добавлен: {p}",
                         f"List appended from file: {p}"))

    def _holdouts_preset(self, key):
        if key == "cryptids":
            src = getattr(fast, "HOLDOUTS_PRESET_CRYPTIDS", [])
        elif key == "top":
            src = getattr(fast, "HOLDOUTS_PRESET_TOP6", [])
        else:
            src = [("Чемпион BB(4)",
                    getattr(lab, "CHAMPION_BB4",
                            "1RB1LB_1LA0LC_1RZ1LD_1RD0RA"),
                    "107 шагов, 13 единиц (эталон, остановилась)"),
                   ("Чемпион BB(5)",
                    getattr(lab, "CHAMPION_BB5",
                            "1RB1LC_1RC1RB_1RD0LE_1LA1LD_1RZ0LA"),
                    "47 176 870 шагов, 4 098 единиц (эталон)"),
                   ("Кропиц BB(6)",
                    getattr(lab, "KROPITZ_BB6",
                            "1RB0LD_1RC0RF_1LC1LA_0LE1RZ_1LF0RB_0RC0RE"),
                    "рекорд BB(6): > 10↑↑15.6 шагов"),
                   ("Контрпример L0",
                    getattr(lab, "COUNTEREXAMPLE_L0",
                            "1RB1RZ_1RC1RZ_1RD1RZ_1RE1RZ_1LF1RZ_1RZ1LF"),
                    "остановка за 10 шагов (тест детекторов)")]
        if not src:
            self.log("err", "Пресет недоступен (нужен BB_LAB_FAST.py).")
            return
        self.holdout_txt.insert("end", "\n# — пресет —\n")
        for name, tbl, note in src:
            self.holdout_meta[tbl] = (name, note)
            self.holdout_txt.insert("end", f"# {name} — {note}\n{tbl}\n")
        self.log("info", T(f"Пресет загружен: {len(src)} машин.",
                           f"Preset loaded: {len(src)} machines."))

    def _holdouts_clear(self):
        self.holdout_txt.delete("1.0", "end")
        for iid in self.tree_holdouts.get_children():
            self.tree_holdouts.delete(iid)
        self.holdout_rows = []
        self.v_prog.set(0.0)
        self.lbl_prog_pct.config(text="")

    def _holdouts_analyze(self):
        if fast is None or not hasattr(fast, "holdout_metrics"):
            self.log("err", T("Нужен BB_LAB_FAST.py — анализ холдаутов "
                              "недоступен.",
                              "BB_LAB_FAST.py required — holdouts analysis "
                              "unavailable."))
            return
        if self._holdouts_busy:
            self.log("warn", "Анализ уже выполняется — подождите.")
            return
        raw = self.holdout_txt.get("1.0", "end")
        stripped = "\n".join(line.split("#", 1)[0]
                             for line in raw.splitlines())
        try:
            found = fast.tnf_import_text(stripped)
        except ValueError as e:
            self.log("warn", T(f"Список не распознан: {e}",
                               f"List not recognized: {e}"))
            return
        tables = []
        seen = set()
        for tbl, _ln in found:
            if tbl not in seen:
                seen.add(tbl)
                tables.append(tbl)
        tables = tables[:300]
        if not tables:
            self.log("warn", T(
                "Не распознано ни одной машины: вставьте TNF-строки вида "
                "1RB1LA_0RC… (по одной в строке) или нажмите пресет «"
                "Криптиды».",
                "No machines recognized: paste TNF strings like "
                "1RB1LA_0RC… (one per line) or press the 'Cryptids' "
                "preset."))
            return
        try:
            budget = max(1000, min(2_000_000,
                                   int(self.v_holdout_budget.get())))
        except (ValueError, tk.TclError):
            budget = 200_000
        self._holdouts_busy = True
        self.v_prog.set(0.02)
        self.log("info", T(f"Анализ холдаутов: {len(tables)} маш(ин), "
                           f"бюджет {budget:,} шагов на машину…",
                           f"Analyzing holdouts: {len(tables)} machine(s), "
                           f"budget {budget:,} steps each…"))

        def fn_holdouts():
            out = []
            for i, t in enumerate(tables):
                if self.cancel_event is not None \
                        and self.cancel_event.is_set():
                    self.q.put(("log", ("warn", T(
                        "Анализ холдаутов остановлен — показаны "
                        "обработанные машины.",
                        "Holdouts analysis stopped — showing processed "
                        "machines."))))
                    break
                out.append(fast.holdout_metrics(t, budget_steps=budget))
                self.q.put(("progress", {
                    "phase": "holdouts",
                    "frac": 0.02 + 0.96 * (i + 1) / len(tables),
                    "count": i + 1,
                    "note": T(f"холдауты {i + 1}/{len(tables)}…",
                              f"holdouts {i + 1}/{len(tables)}…")}))
            return out

        self._spawn_bg(fn_holdouts, "holdouts")

    def _fill_holdouts(self, rows):
        rows = sorted(rows, key=lambda m: (m.get("score") or 0.0),
                      reverse=True)
        self.holdout_rows = rows
        tree = self.tree_holdouts
        for iid in tree.get_children():
            tree.delete(iid)
        for i, m in enumerate(rows, 1):
            name, note = self.holdout_meta.get(m["table"], ("", ""))
            verd = self._verdict_human(m.get("status", ""))
            steps = m.get("steps")
            ones = m.get("ones")
            notes = m.get("notes") or []
            note_txt = note if note else (notes[0] if notes else "")
            tree.insert("", "end", values=(
                i, name or "—", m.get("canon", m["table"]), verd,
                self._fmt_num(steps), self._fmt_num(ones),
                f"{m['score']:.1f}" if m.get("score") is not None else "—",
                f"{m.get('l2', 0)}/{m.get('l3', 0)}",
                f"{m['entropy']:.2f}" if m.get("entropy") is not None
                else "—",
                note_txt[:120]))
        self.v_prog.set(1.0)
        self.lbl_prog_pct.config(text="100%")
        self.drawer.open_tab("holdouts")
        if rows:
            best = rows[0]
            self.log("ok", T(
                f"Самая интересная: {best['table'][:40]} — оценка "
                f"{best['score']:.1f}, вердикт {best.get('status')}.",
                f"Most interesting: score {best['score']:.1f}, "
                f"verdict {best.get('status')}."))
        self.log("info", T("Анализ холдаутов завершён — отсортировано по "
                           "сложности узора.",
                           "Holdouts analysis done — sorted by pattern "
                           "complexity."))

    def _holdouts_open_selected(self, _e):
        sel = self.tree_holdouts.selection()
        if not sel:
            return
        vals = self.tree_holdouts.item(sel[0], "values")
        tbl = (vals[2].strip() if len(vals) > 2 and vals[2] else "")
        # пустые и «плейсхолдерные» строки (—, ---) — открывать нечего;
        # старое условие «not tbl or "---" not in tbl and "—" in tbl»
        # читалось с чужим приоритетом операторов и отсекало не то
        if not tbl or set(tbl) <= set("-—"):
            return
        name = (vals[1] if len(vals) > 1 and vals[1] and vals[1] != "—"
                else tbl)
        if self.replay_load(tbl, name=name):
            self.set_mode(MODE_INSPECT)
            self.replay_set_playing(True)
            # ковёр строится сразу — как при выборе пресета
            self._start_render_job()

    def _holdouts_export_csv(self):
        if not self.holdout_rows:
            self.log("warn", "Нет результатов анализа для экспорта.")
            return
        path = filedialog.asksaveasfilename(
            title=T("Экспорт анализа холдаутов", "Export holdouts report"),
            defaultextension=".csv",
            initialfile="holdouts_report.csv",
            filetypes=[("CSV", "*.csv")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as fh:
                w = csv.writer(fh, delimiter=";")
                w.writerow(["имя", "машина", "канон", "частичная", "вердикт",
                            "шаги", "единицы", "сложность", "L2", "L3",
                            "энтропия", "реверсы/1000", "размах",
                            "примечания"])
                for m in self.holdout_rows:
                    name, note = self.holdout_meta.get(m["table"], ("", ""))
                    notes = "; ".join(m.get("notes") or [])
                    w.writerow([name, m["table"], m.get("canon", ""),
                                "да" if m.get("partial") else "нет",
                                m.get("status", ""),
                                m.get("steps", ""), m.get("ones", ""),
                                m.get("score", ""), m.get("l2", ""),
                                m.get("l3", ""),
                                f"{m.get('entropy', 0):.3f}",
                                f"{m.get('rev_rate', 0):.1f}",
                                m.get("span_probe", ""),
                                note or notes])
        except OSError as e:
            self.log("err", f"CSV не сохранён: {e}")
            return
        self.log("ok", T(f"CSV сохранён: {path} ({len(self.holdout_rows)} "
                         "строк).",
                         f"CSV saved: {path} ({len(self.holdout_rows)} "
                         "rows)."))

    # ── повтор машины ─────────────────────────────────────────────────────
    SNAP_EVERY = 64

    @staticmethod
    def _parse_rules_gui(table_str):
        # единый символ остановки: «H» (альтернативная запись) сразу
        # сводим к «Z», чтобы весь остальной код сверялся только с Z
        rows = table_str.replace("H", "Z").split("_")
        if not rows or any(len(r) != 6 for r in rows):
            raise ValueError("таблица должна быть вида 1RB1RZ_1LC0RD_… "
                             "(по 6 символов на состояние)")
        n = len(rows)
        rules = {}
        for s, row in enumerate(rows):
            for sym in (0, 1):
                chunk = row[sym * 3:(sym + 1) * 3]
                if chunk == "---":
                    continue
                if chunk[0] not in "01" or chunk[1] not in "LR":
                    raise ValueError(f"неверный переход '{chunk}' "
                                     f"в строке {s}")
                if chunk[2] != "Z" and not ("A" <= chunk[2] <= "Z"):
                    raise ValueError(f"неверное состояние '{chunk[2]}'")
                d = 1 if chunk[1] == "R" else -1
                ns = n if chunk[2] in ("Z", "H") else (ord(chunk[2]) - 65)
                if ns > n:
                    raise ValueError(f"состояние '{chunk[2]}' вне диапазона")
                rules[(s, sym)] = (int(chunk[0]), d, ns)
        return rules, n

    def replay_load(self, table_str, name="", max_steps=None):
        # H → Z и верхний регистр: дальше по коду остановка — только «Z»
        table_str = (table_str or "").strip().upper().replace("H", "Z")
        try:
            rules, n = self._parse_rules_gui(table_str)
        except ValueError as e:
            self.log("err", f"Таблица не принята: {e}")
            return False
        if max_steps is None:
            try:
                max_steps = max(10, min(20_000, int(self.v_rep_steps.get())))
            except Exception:
                max_steps = 5000

        tape = {}
        h = 0
        s = 0
        ones = 0
        meta = [(h, "A", 0, "run")]
        # память: снимок ленты каждые SNAP_EVERY шагов на длинном прогоне
        # раздувает словарь до сотен МБ. Интервал адаптивный — не больше
        # ~1024 снимков на прогон, а сам снимок храним компактным tuple
        # пар (позиция, символ) вместо dict — примерно втрое-вчетверо
        # меньше и без копий хэш-таблиц
        every = max(self.SNAP_EVERY, -(-max_steps // 1024))
        snaps = {0: ()}
        writes = []
        final_status = "ЛИМИТ ЗАПИСИ"
        for step in range(max_steps):
            sym = tape.get(h, 0)
            t = rules.get((s, sym))
            if t is None:
                final_status = "НЕОПРЕДЕЛЁННЫЙ ПЕРЕХОД"
                break
            w, d, ns = t
            writes.append((h, w))
            tape[h] = w
            ones += (w - sym)
            h += d
            s = ns
            if ns >= n:
                final_status = "HALT"
                meta.append((h, "Z", ones, "HALT"))
                if (len(meta) - 1) % every == 0:
                    snaps[len(meta) - 1] = tuple(tape.items())
                break
            meta.append((h, chr(65 + ns), ones, "run"))
            if (len(meta) - 1) % every == 0:
                snaps[len(meta) - 1] = tuple(tape.items())

        self._snap_every = every
        self.rep_rules = rules
        self.rep_n = n
        self.rep_meta = meta
        self.rep_snaps = snaps
        self._snap_keys = sorted(snaps)
        self.rep_writes = writes
        self.rep_final = final_status
        self.rep_idx = 0
        self.rep_table = table_str
        self.rep_name = name or table_str

        self.rules_grid.set_table(table_str)
        self.v_custom.set(table_str)
        if getattr(self, "state_graph", None):
            self.state_graph.set_rules(rules, n)
        self.scrub.config(from_=0, to=max(0, len(meta) - 1))
        self._scrub_lock = True
        self.v_scrub.set(0)
        self._scrub_lock = False
        self._rep_render(0)
        self._player_sync(0, max(0, len(meta) - 1))
        self.log("rep", f"{T('Повтор', 'Replay')}: {self.rep_name} — "
                        f"{T('записано', 'recorded')} {len(meta) - 1:,} "
                        f"{T('шагов, итог', 'steps, result')}: "
                        f"{self._display_final(final_status)}.")
        return True

    def _rep_frame_cells(self, i):
        si = (i // self._snap_every) * self._snap_every
        snap = self.rep_snaps.get(si)
        if snap is None:
            j = bisect.bisect_right(self._snap_keys, si) - 1
            si = self._snap_keys[j] if j >= 0 else 0
            snap = self.rep_snaps.get(si, ())
        cells = dict(snap)          # tuple пар (позиция, символ) → dict
        for k in range(si, i):
            pos, ns = self.rep_writes[k]
            cells[pos] = ns
        return cells

    def _rep_render(self, i):
        meta = self.rep_meta
        i = max(0, min(len(meta) - 1, i))
        self.rep_idx = i
        head, state, ones, status = meta[i]
        cells = self._rep_frame_cells(i)
        halted = status in ("HALT", "НЕОПРЕДЕЛЁННЫЙ ПЕРЕХОД")
        self.tape.show(cells, head, state, self.rep_n, halted=halted)
        if not halted and i < len(meta) - 1 and state not in ("Z", "H"):
            sym = cells.get(head, 0)
            if (ord(state) - 65, sym) in self.rep_rules:
                self.rules_grid.highlight(state, sym)
        else:
            self.rules_grid.clear_highlight()
        self.chip_step.set(f"{fmt_int(i)} / {fmt_int(len(meta) - 1)}")
        self.chip_ones.set(f"{fmt_int(ones)}")
        self.chip_state.set(state,
                            HALT_COLOR if state in ("Z", "H")
                            else STATE_COLORS[
                                (ord(state) - 65) % len(STATE_COLORS)])
        st_text = ("HALT" if status == "HALT"
                   else T("повтор", "replay") if i < len(meta) - 1
                   else self._display_final(self.rep_final))
        self.chip_status.set(st_text,
                             GREEN if status == "HALT" else ACC2)
        self._scrub_lock = True
        self.v_scrub.set(i)
        self._scrub_lock = False
        # живая схема: вспышка активной дуги + звук шага
        if getattr(self, "state_graph", None):
            if halted or state in ("Z", "H"):
                self.state_graph.clear_flash()
            else:
                self.state_graph.flash(state, cells.get(head, 0))
        if self.rep_playing and getattr(self, "sound", None) is not None:
            self.sound.play(state, halted=status == "HALT")
        self._player_sync(i, len(meta) - 1)
        total_steps = len(meta) - 1
        note = self.rep_name if len(self.rep_name) <= 40 \
            else self.rep_name[:38] + "…"
        if self.rep_final == "ЛИМИТ ЗАПИСИ" and i >= total_steps:
            note += (" — " + T(f"показаны первые {fmt_int(total_steps)} "
                               "шагов",
                               f"showing the first {total_steps:,} steps"))
        self.rep_label.config(text=note)

    @staticmethod
    def _display_final(final):
        return {"ЛИМИТ ЗАПИСИ": T("лимит записи", "recording limit"),
                "НЕОПРЕДЕЛЁННЫЙ ПЕРЕХОД": T("неопределённый переход",
                                            "undefined transition")}.get(
            final, final)

    def replay_set_playing(self, on):
        self.rep_playing = bool(on)
        self.btn_play.config(text="||" if self.rep_playing else ">")
        self._player_sync()

    def replay_toggle(self):
        if self.rep_idx >= len(self.rep_meta) - 1 and not self.rep_playing:
            self._rep_render(0)
        self.replay_set_playing(not self.rep_playing)

    def replay_step(self, direction):
        self.replay_set_playing(False)
        self._rep_render(self.rep_idx + direction)

    def _on_scrub(self, _value):
        if getattr(self, "_scrub_lock", False):
            return
        self.replay_set_playing(False)
        try:
            self._rep_render(int(self.v_scrub.get()))
        except Exception:
            pass

    # ── результаты → инспектор ────────────────────────────────────────────
    def _selected_table(self):
        sel = self.tree.selection()
        if not sel:
            return None
        vals = self.tree.item(sel[0], "values")
        return vals[1] if len(vals) > 1 else None

    def _on_result_dbl(self, _e):
        self._load_selected_result()

    def _load_selected_result(self):
        tbl = self._selected_table()
        if not tbl:
            self.log("warn", "Сначала выберите машину в списке результатов.")
            return
        tbl = tbl.strip()
        if not tbl or set(tbl) <= set("-—"):
            self.log("warn", "Эта строка — заглушка, а не машина.")
            return
        if "---" in tbl:
            self.log("warn", "Частичная таблица с '---' не может быть "
                             "воспроизведена напрямую.")
            return
        if self.replay_load(tbl, name=tbl):
            self.set_mode(MODE_INSPECT)
            self.replay_set_playing(True)
            # ковёр строится сразу — не оставляем на холсте чужой ковёр
            self._start_render_job()

    # ── очередь событий ───────────────────────────────────────────────────
    # ── избранное (favorites.tnf) ────────────────────────────────────────
    def _fav_load(self):
        """favorites.tnf: строки «имя;таблица» (или просто таблица)."""
        try:
            with open(self.fav_file, "r", encoding="utf-8",
                      errors="replace") as fh:
                for line in fh:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    if ";" in line:
                        name, tbl = line.split(";", 1)
                        name, tbl = name.strip(), tbl.strip()
                    else:
                        name, tbl = "", line
                    if tbl:
                        self.favorites.append((name or tbl, tbl))
        except (FileNotFoundError, OSError):
            pass

    def _fav_save(self):
        try:
            with open(self.fav_file, "w", encoding="utf-8") as fh:
                fh.write("# BB LAB — избранные машины (имя;TNF)\n")
                for name, tbl in self.favorites:
                    fh.write(f"{name};{tbl}\n")
        except OSError as e:
            self.log("err", T(f"Избранное не сохранено: {e}",
                              f"Favorites not saved: {e}"))

    def _fav_add(self, table, name=None):
        if not table:
            return
        for _n, t in self.favorites:
            if t == table:
                self.log("info", T("Машина уже в избранном.",
                                   "Machine is already in favorites."))
                return
        self.favorites.insert(0, (name or table, table))
        del self.favorites[20:]
        self._fav_save()
        self._refresh_fav_ui()
        self.log("ok", T(f"★ В избранном: {name or table}",
                         f"★ Favorited: {name or table}"))

    def _fav_current(self):
        if not self.rep_table:
            self.log("warn", T("Сначала загрузите машину.",
                               "Load a machine first."))
            return
        self._fav_add(self.rep_table, self.rep_name)

    def _fav_selected(self):
        tbl = self._selected_table()
        if not tbl:
            self.log("warn", "Сначала выберите машину в списке результатов.")
            return
        self._fav_add(tbl.strip(), tbl.strip())

    def _fav_remove(self, table):
        self.favorites = [(n, t) for (n, t) in self.favorites if t != table]
        self._fav_save()
        self._refresh_fav_ui()

    def _refresh_fav_ui(self, show=False):
        """Перестроить секцию «★ ИЗБРАННОЕ» и список пресетов."""
        if hasattr(self, "fav_box"):
            for w in self.fav_box.winfo_children():
                w.destroy()
            if not self.favorites:
                tk.Label(self.fav_box,
                         text=T("пусто — нажмите ★ в инспекторе или в "
                                "таблице результатов",
                                "empty — press ★ in the inspector or "
                                "results table"),
                         bg=BG1, fg=FAINT, wraplength=300, justify="left",
                         font=(self.ui_font, 8)).pack(fill="x", pady=2)
            for name, tbl in self.favorites:
                row = tk.Frame(self.fav_box, bg=BG1)
                row.pack(fill="x", pady=1)
                short = tbl if len(tbl) <= 30 else tbl[:28] + "…"
                tk.Button(row, text=f"★ {name}  ·  {short}",
                          command=lambda t=tbl, n=name:
                          self._fav_open(t, n), bd=0, bg=BG2, fg=ACC,
                          activebackground=BG4, cursor="hand2",
                          font=(self.mono_font, 8), anchor="w",
                          padx=8, pady=3).pack(side="left", fill="x",
                                               expand=True)
                tk.Button(row, text="×", command=lambda t=tbl:
                          self._fav_remove(t), bd=0, bg=BG1, fg=FAINT,
                          activebackground=BG4, cursor="hand2",
                          font=(self.ui_font, 8, "bold"),
                          padx=6).pack(side="right")
        # пресеты: легенды + избранное
        if hasattr(self, "cmb_preset"):
            try:
                fav_vals = [f"★ {n}" for n, _t in self.favorites]
                self.cmb_preset.config(
                    values=[T(ru, en) for _k, ru, en in self.PRESETS]
                    + fav_vals)
            except tk.TclError:
                pass
        if show and hasattr(self, "sec_fav"):
            self.sec_fav.set_open(True)

    def _fav_open(self, table, name):
        if self.replay_load(table, name=name):
            self.set_mode(MODE_INSPECT)
            self.replay_set_playing(True)
            self._start_render_job()
            self.log("rep", T(f"★ Избранное: {name} — ковёр строится…",
                              f"★ Favorite: {name} — rendering…"))

    # ── горячие клавиши и «Дзен» ─────────────────────────────────────────
    def _on_dock_grip(self, e):
        """Тянем грип слева от дока — меняем ширину дока на лету."""
        if not getattr(self, "dock", None):
            return
        body = self.dock_grip.master
        right = body.winfo_rootx() + body.winfo_width()
        new_w = max(280, min(640, right - e.x_root))
        if new_w != self._dock_w:
            self._dock_w = new_w
            self.dock.config(width=new_w)

    def _wheel_route(self, e):
        """Единый обработчик колеса: прокручиваем док, если курсор над ним.

        Привязан один раз в __init__ на root (bind_all) и живёт вечно;
        при смене темы всегда обращается к новому self.dock."""
        dock = getattr(self, "dock", None)
        if dock is None:
            return
        try:
            dock.route_wheel(e)
        except tk.TclError:
            pass

    def _bind_hotkeys(self):
        # пробел — пауза/пуск, ←/→ — шаг, 1–5 — скорость, R — сброс вида,
        # F — «Дзен» (ковёр без панелей). В полях ввода клавиши не отбираем.
        root = self.root
        root.bind("<space>", self._hk_space)
        root.bind("<Left>", self._hk_left)
        root.bind("<Right>", self._hk_right)
        root.bind("<Key-R>", self._hk_reset)
        root.bind("<Key-r>", self._hk_reset)
        root.bind("<Key-F>", self._hk_zen)
        root.bind("<Key-f>", self._hk_zen)
        root.bind("<Escape>", self._hk_escape)
        for d in "12345":
            root.bind(d, self._hk_speed(d))

    def _typing(self):
        """True, если фокус в поле ввода — горячие клавиши не трогаем."""
        try:
            f = self.root.focus_get()
        except (tk.TclError, KeyError):
            return True
        return isinstance(f, (tk.Entry, tk.Text, tk.Spinbox,
                              ttk.Combobox))

    def _hk_space(self, _e):
        if self._typing() or not self.rep_meta:
            return
        self.replay_toggle()
        return "break"

    def _hk_left(self, _e):
        if self._typing() or not self.rep_meta:
            return
        self.replay_step(-1)
        return "break"

    def _hk_right(self, _e):
        if self._typing() or not self.rep_meta:
            return
        self.replay_step(1)
        return "break"

    def _hk_speed(self, d):
        def handler(_e):
            if self._typing():
                return
            idx = int(d) - 1
            if idx < len(self.PLAYER_SPEEDS):
                self.v_rep_speed.set(self.PLAYER_SPEEDS[idx])
                self._player_sync()
            return "break"
        return handler

    def _hk_reset(self, _e):
        if self._typing():
            return
        self.render_canvas.reset_view()
        return "break"

    def _hk_zen(self, _e):
        if self._typing():
            return
        self._toggle_zen()
        return "break"

    def _hk_escape(self, _e):
        if self._onboarding is not None:
            self._onboarding.finish()
            return "break"
        if self._zen:
            self._toggle_zen()
        return "break"

    def _toggle_zen(self):
        """«Дзен»: только ковёр — тулбар, док, полоски и ящик спрятаны."""
        root = self.root
        self._zen = not self._zen
        if self._zen:
            self._zen_state = {
                "toolbar": bool(self.toolbar.winfo_ismapped()),
                "dock": bool(self.dock.winfo_ismapped()),
                "strip": bool(self.strip.winfo_ismapped()),
                "stylebar": bool(self.stylebar.winfo_ismapped()),
                "drawer": bool(self.drawer.is_open),
            }
            self.toolbar.pack_forget()
            self.dock.pack_forget()
            self.strip.pack_forget()
            self.stylebar.pack_forget()
            self.canvas_info.pack_forget()
            if self.drawer.is_open:
                self.drawer.pack_forget()
                self.drawer.is_open = False
            self.log("info", T("Режим «Дзен»: только ковёр. F или Esc — "
                               "вернуть панели.",
                               "Zen mode: carpet only. F or Esc restores "
                               "the panels."))
        else:
            if self._zen_state.get("toolbar"):
                self.toolbar.pack(fill="x", side="top")
            if self._zen_state.get("dock"):
                self.dock.pack(side="right", fill="y")
            if self._zen_state.get("stylebar"):
                self.stylebar.pack(fill="x", before=self.render_canvas,
                                   padx=(8, 6))
            if self._zen_state.get("strip") and \
                    getattr(self, "strip_table", None):
                self._update_strip({"machine": self.strip_table,
                                    "steps": None, "ones": None})
            self.canvas_info.pack(fill="x", padx=12, pady=(4, 6))
            if self._zen_state.get("drawer"):
                self.drawer.pack(fill="x", side="bottom")
                self.drawer.is_open = True
        root.update_idletasks()
        self.render_canvas.redraw()
        self._player_sync()

    # ── темы ─────────────────────────────────────────────────────────────
    def _apply_theme(self, label):
        """Перекраска на ходу: подменяем палитру-глобалы и пересобираем
        все виджеты. Состояние прогона/повтора/результатов сохраняется."""
        want = None
        for key, pal in THEMES.items():
            if pal["label"] == label:
                want = key
                break
        if want is None or want == CURRENT_THEME:
            return
        if self._onboarding is not None:
            self._onboarding.finish()
        try:
            for w in self.root.winfo_children():
                w.destroy()
        except tk.TclError:
            return
        apply_theme(want)
        self.root.configure(bg=BG0)
        self._setup_style()
        self._build_toolbar()
        self._build_statusbar()
        self._build_drawer()
        self._build_body()
        self._build_cards_reset()
        try:
            self.set_mode(getattr(self, "mode", MODE_INSPECT))
            self._set_search_mode(getattr(self, "search_mode", SEARCH_ENUM))
        except Exception:
            pass
        self._welcome_logs()
        self.log("ok", T(f"Тема «{label}» применена — интерфейс и ковёр "
                         "перекрашены.",
                         f"Theme '{label}' applied — UI and carpet "
                         "recolored."))
        if self.rep_meta:
            self.rules_grid.set_table(self.rep_table)
            self.v_custom.set(self.rep_table)
            self.scrub.config(from_=0, to=max(0, len(self.rep_meta) - 1))
            if getattr(self, "state_graph", None):
                self.state_graph.set_rules(self.rep_rules, self.rep_n)
            self._rep_render(self.rep_idx)
            self.replay_set_playing(self.rep_playing)
        if self.result_rows:
            self._render_results()
            self._update_strip(self.result_rows[0])
        if self.holdout_rows:
            self._fill_holdouts(self.holdout_rows)
        if self.render_res is not None and fast is not None \
                and fast.HAVE_PIL:
            colored_r = bool(self.var_color_states.get())
            heat_r = bool(self.var_render_heat.get())
            self._spawn_bg(lambda: self._retheme_render(colored_r, heat_r),
                           "retheme_render")

    def _retheme_render(self, colored, heat):
        res = self.render_res
        img = fast.carpet_to_image(res, color_states=colored,
                                   palette=carpet_palette(), heat=heat)
        return res, img

    def _on_heat_toggle(self):
        if getattr(self, "render_res", None) is None:
            return
        if self.runner and self.runner.is_alive():
            self.log("warn", T("Прогон выполняется — тепловая карта "
                               "применится к следующему рендеру.",
                               "A run is active — the heatmap applies to "
                               "the next render."))
            return
        if (self.render_res.get("mode") == "symbolic") \
                or getattr(self, "_mode_symbolic", False):
            self.log("warn", T("Тепловая карта недоступна в символьном "
                               "режиме (там нет пошаговых посещений).",
                               "Heatmap is unavailable in symbolic mode."))
            self.var_render_heat.set(False)
            return
        self._start_render_job()

    # ── «режиссёр зума» ──────────────────────────────────────────────────
    def _toggle_fix_frame(self):
        if self.render_canvas.pil is None:
            self.log("warn", T("Сначала разверните ковёр.",
                               "Render the carpet first."))
            return
        if self.view_end is None:
            rect = self.render_canvas.get_view_rect()
            if rect is None:
                return
            self.view_end = rect
            self.btn_fix_frame.config(
                text=T("× Кадр зафиксирован — снять",
                       "× Frame locked — clear"), fg=RED)
            self.lbl_fix.config(text=T("финал: ", "final: ")
                                + f"{rect[0]},{rect[1]} "
                                + f"{rect[2]}×{rect[3]}")
            self.render_canvas.redraw()          # рамка на мини-карте
            self.log("ok", T("Кадр финала зафиксирован — рамка на "
                             "мини-карте. Экспорт видео построит пролёт "
                             "от общего плана до него.",
                             "Final frame locked — framed on the minimap. "
                             "Video export will fly to it."))
        else:
            self.view_end = None
            self.btn_fix_frame.config(
                text=T("◉ Зафиксировать кадр финала",
                       "◉ Lock final frame"), fg=PURPLE)
            self.lbl_fix.config(text="")
            self.render_canvas.redraw()
            self.log("info", T("Кадр финала снят.",
                               "Final frame cleared."))

    # ── карточки-рекорды ─────────────────────────────────────────────────
    def _build_cards_reset(self):
        for card in self._cards.values():
            card["val"] = None
            card["table"] = None
            card["photo"] = None
            try:
                card["thumb"].delete("all")
                card["lbl_m"].config(text="—")
                card["lbl_v"].config(text="")
                card["frame"].config(highlightbackground=BORDER)
            except (tk.TclError, KeyError):
                pass

    def _card_better(self, key, val):
        cur = self._cards.get(key, {}).get("val")
        if cur is None:
            return True
        try:
            return float(val) > float(cur)
        except (TypeError, ValueError):
            return False

    def _card_update(self, key, val, val_txt, table, thumb=True):
        """Обновление карточки из потока прогресса (миниатюра — фоном)."""
        card = self._cards.get(key)
        if card is None or table is None:
            return
        if not self._card_better(key, val):
            return
        card["val"] = val
        card["table"] = table
        short = table if len(table) <= 26 else table[:24] + "…"
        try:
            card["lbl_m"].config(text=short)
            card["lbl_v"].config(text=val_txt)
            card["frame"].config(highlightbackground=ACC)
            card["frame"].after(1500, lambda f=card["frame"]:
                                f.config(highlightbackground=BORDER))
        except tk.TclError:
            pass
        if thumb:
            self._card_thumb_queue(table)

    def _card_open(self, key):
        """Клик по карточке-рекорду: лидер мгновенно в инспектор и ковёр."""
        card = self._cards.get(key, {})
        tbl = card.get("table")
        if not tbl:
            self.log("info", T(
                "Карточка пока пуста — запустите перебор или охоту, "
                "лидеры появятся здесь.",
                "The card is empty — run an enumeration or a hunt; "
                "leaders will appear here."))
            return
        if "---" in tbl:
            self.log("warn", T("Частичная таблица с '---' не может быть "
                               "воспроизведена напрямую.",
                               "A partial table with '---' cannot be "
                               "replayed directly."))
            return
        if self.replay_load(tbl, name=tbl):
            self.set_mode(MODE_INSPECT)
            self.replay_set_playing(True)
            self._start_render_job()

    def _spawn_pattern_card(self):
        """Карточка «Самый узорчатый»: энтропия мини-ковра топ-машин
        считается в фоне (полный interest идёт отдельно)."""
        if not (fast is not None and fast.HAVE_PIL and Image is not None):
            return
        cands = [r["machine"] for r in self.result_rows
                 if r["machine"] and "---" not in r["machine"]][:8]
        if not cands:
            return

        def fn():
            best = None
            for t in cands:
                try:
                    res = fast.render_carpet(t, max_steps=2000, rows=64,
                                             span_cap=64)
                except Exception:
                    continue
                ent = fast.carpet_entropy(res["carpet"])
                if best is None or ent > best[0]:
                    best = (ent, t, res)
            if best is None:
                return None
            img = fast.carpet_to_image(best[2]).resize((56, 56),
                                                       Image.NEAREST)
            return best[0], best[1], img

        self._spawn_bg(fn, "pattern_card")

    def _card_thumb_queue(self, table):
        if not (fast is not None and fast.HAVE_PIL):
            return
        if self._card_busy:
            self._card_pending = table
            return
        self._card_busy = True

        def fn():
            res = fast.render_carpet(table, max_steps=2000, rows=56,
                                     span_cap=64)
            img = fast.carpet_to_image(res)
            if Image is not None:
                img = img.resize((56, 56), Image.NEAREST)
            return img

        self._spawn_bg(fn, "card")

    # ── человекочитаемые вердикты ────────────────────────────────────────
    def _verdict_human(self, status, budget=None):
        if status == "HALT":
            return T("Остановилась", "Halted")
        if status == "CYCLE":
            return T("Зациклилась (доказано)", "Proven cycle")
        if status == "CYCLE_TRANSLATED":
            return T("Бесконечный бегун (доказанный сдвиговый цикл)",
                     "Infinite runner (proven translated cycle)")
        if status == "ESTIMATE":
            return T("Астрономический рост (превышен порог 10^1000 шагов)",
                     "Astronomic growth (beyond 10^1000 steps)")
        if status == "OVER":
            return T("Не останавливается (теорема Брэйди)",
                     "Non-halting (Brady theorem)")
        if status == "UNDEF":
            return T("Неопределённый переход", "Undefined transition")
        if status == "LIMIT":
            if budget:
                return T(f"Кандидат: не остановилась за {fmt_int(budget)} "
                         "шагов",
                         f"Candidate: no halt in {budget:,} steps")
            return T("Кандидат (лимит шагов)", "Candidate (step limit)")
        return str(status)

    # ── онбординг «?» ────────────────────────────────────────────────────
    def _onboarding_start(self):
        if self._onboarding is not None:
            self._onboarding.finish()
            return
        self._onboarding = Onboarding(self)
        self.log("info", T("Экскурсия: следуйте подсказкам. Esc — "
                           "закончить.",
                           "Tour: follow the hints. Esc to finish."))

    def _on_close(self):
        """Закрытие: избранное и так сохранены на «+», но продублируем —
        и вежливо остановим фоновые прогоны."""
        try:
            self._fav_save()
        except Exception:
            pass
        try:
            if self.cancel_event is not None:
                self.cancel_event.set()
        except Exception:
            pass
        self.root.destroy()

    def _poll(self):
        try:
            if not self.root.winfo_exists():
                return
        except tk.TclError:
            return
        try:
            try:
                while True:
                    kind, payload = self.q.get_nowait()
                    if kind == "progress":
                        self._on_progress(payload)
                    elif kind == "log":
                        level, text = payload
                        self.log(level, text)
                    elif kind == "done":
                        self._on_done(payload)
                    elif kind == "bgdone":
                        bkind, bres = payload
                        self._on_bg_done(bkind, bres)
                    elif kind == "error":
                        kname, tbtext = payload
                        self.log("err", f"Ошибка прогона ({kname}): "
                                        f"{tbtext.strip().splitlines()[-1]}")
                        self.job_phase = T("ошибка", "error")
                        self.status_dot.set_on(False)
            except queue.Empty:
                pass

            # анимация повтора
            if self.rep_playing and self.rep_meta:
                speed = max(1, int(self.v_rep_speed.get()))
                nxt = self.rep_idx + speed
                if nxt >= len(self.rep_meta) - 1:
                    self._rep_render(len(self.rep_meta) - 1)
                    self.replay_set_playing(False)
                else:
                    self._rep_render(nxt)

            # строка состояния
            self.lbl_phase.config(text=self.job_phase)
            if self.job_t0 is not None:
                el = time.perf_counter() - self.job_t0
                mm, ss = divmod(int(el), 60)
                self.lbl_elapsed.config(text=f"{mm:02d}:{ss:02d}")
            running = bool(self.runner and self.runner.is_alive())
            self.status_dot.set_on(running or self.rep_playing
                                   or self.demo_active)
        except tk.TclError:
            return
        self.root.after(50, self._poll)

    def _on_progress(self, e):
        phase = e.get("phase")
        if phase == "enum":
            done, total = e["done"], max(1, e["total"])
            frac = done / total
            self.v_prog.set(frac)
            self.lbl_prog_pct.config(text=f"{frac * 100:.0f}%")
            best = e.get("best")
            best_s = (T(f"{fmt_int(best[0])} шаг.", f"{best[0]:,} steps")
                      if best else "—")
            self.lbl_counts.config(text=T(
                f"машин {fmt_int(e['sim'])} · halt {fmt_int(e['halt'])} · "
                f"лучший {best_s}",
                f"machines {e['sim']:,} · halts {e['halt']:,} · best "
                f"{best_s}"))
            # карточка «Самый долгий» — живая для перебора
            if best and len(best) > 2:
                self._card_update("long", best[0],
                                  T(f"{fmt_int(best[0])} шагов",
                                    f"{best[0]:,} steps"), best[2])
            # elapsed — из воркера: график скорости не зависит от
            # подвисаний интерфейса
            el = float(e.get("elapsed") or 0.0)
            if el <= 0:
                el = time.perf_counter() - (self.job_t0
                                            or time.perf_counter())
            el = max(el, 1e-9)
            speed = int(e["sim"] / el)
            self.lbl_speed.config(text=T(f"{fmt_int(speed)} маш/с",
                                         f"{speed:,} mach/s"))
            self.chart.add(speed, e["halt"], t=el)
            self.job_phase = T(
                f"перебор BB({e['num_states']}) — семя {done}/{total}",
                f"BB({e['num_states']}) enumeration — seed {done}/{total}")
        elif phase == "hunt":
            done, total = e["done"], max(1, e["total"])
            frac = done / total
            self.v_prog.set(frac)
            self.lbl_prog_pct.config(text=f"{frac * 100:.0f}%")
            halt = e["stats"].get("HALT", 0)
            best = e.get("best")
            best_s = (T(f"{fmt_int(best[0])} ед.", f"{best[0]:,} ones")
                      if best else "—")
            self.lbl_counts.config(text=T(
                f"машин {fmt_int(done)} · halt {fmt_int(halt)} · лучший "
                f"{best_s}",
                f"machines {done:,} · halts {halt:,} · best {best_s}"))
            # карточка «Самый плотный» — живая для охоты (лучший по единицам)
            if best and len(best) > 2:
                self._card_update("dense", best[0],
                                  T(f"{fmt_int(best[0])} единиц",
                                    f"{best[0]:,} ones"), best[2])
            # elapsed — из воркера: график скорости не зависит от
            # подвисаний интерфейса
            el = float(e.get("elapsed") or 0.0)
            if el <= 0:
                el = time.perf_counter() - (self.job_t0
                                            or time.perf_counter())
            el = max(el, 1e-9)
            speed = int(done / el)
            self.lbl_speed.config(text=T(f"{fmt_int(speed)} маш/с",
                                         f"{speed:,} mach/s"))
            self.chart.add(speed, halt, t=el)
            self.job_phase = T(
                f"охота BB({e.get('num_states', 4)}) — {fmt_int(done)} машин",
                f"BB({e.get('num_states', 4)}) hunt — {done:,} machines")
        elif phase in ("render", "interest", "anim", "holdouts", "demo"):
            frac, note = e.get("frac", 0.05), e.get("note", "")
            self.v_prog.set(frac)
            self.lbl_prog_pct.config(text=f"{frac * 100:.0f}%"
                                     if frac else "")
            if note:
                self.job_phase = note
            else:
                self.job_phase = {
                    "render": T("рендер ковра", "carpet render"),
                    "anim": T("сборка анимации", "animation export"),
                    "holdouts": T("анализ холдаутов", "holdouts analysis"),
                }.get(phase, T("оценка сложности узора",
                               "complexity scoring"))
            # график скорости — из ЛЮБОГО прогона с счётчиком (сейчас это
            # холдауты): раньше вкладка «СКОРОСТЬ» наполнялась только
            # перебором и охотой, и пользователю казалось, что она мертва
            cnt = e.get("count")
            if cnt is not None:
                el = max(1e-9, time.perf_counter()
                         - (self.job_t0 or time.perf_counter()))
                speed = int(cnt / el)
                self.lbl_speed.config(
                    text=T(f"{fmt_int(speed)} маш/с", f"{speed:,} mach/s"))
                self.chart.add(speed, 0, t=el)
        elif phase == "records":
            self.v_prog.set(0.05)
            self.job_phase = e.get("note", "") or T(
                "рекорды BB(5)/BB(6)", "BB(5)/BB(6) records")

    def _on_done(self, payload):
        kind, result = payload
        self.job_t0 = None
        self.job_phase = T("готово", "done")
        self.v_prog.set(1.0)
        self.lbl_prog_pct.config(text="100%")
        if kind == "render":
            res, img = result
            self.render_res = res
            self.render_canvas.set_image(img, res)
            if res.get("mode") == "symbolic":
                # символьный ковёр: шаги — сверхбольшое число, вердикт —
                # из символьного симулятора (HALT/ESTIMATE/…)
                verd = res["verdict_text"]
                steps_txt = res.get("steps_note") or fmt_int(res["steps"])
                extra = ("" if res["halted"]
                         else T(f" · макро-шагов {res['macro']:,} · "
                                f"L2={res['l2']}/L3={res['l3']}",
                                f" · macro {res['macro']:,} · "
                                f"L2={res['l2']}/L3={res['l3']}"))
                self.canvas_info.config(text=T(
                    f"СИМВОЛЬНЫЙ · {res['table']} · шагов ~ {steps_txt} · "
                    f"{verd}{extra} · ковёр "
                    f"{res['carpet'].shape[1]}×{res['carpet'].shape[0]} "
                    "макро-строк · движок symbolic",
                    f"SYMBOLIC · {res['table']} · ~ {steps_txt} steps · "
                    f"{verd}{extra} · carpet "
                    f"{res['carpet'].shape[1]}×{res['carpet'].shape[0]} "
                    "macro-rows · engine symbolic"))
                self.log("rep", T(
                    f"Символьный ковёр готов: {res['rows_used']} "
                    f"макро-строк, шагов ~ {steps_txt} — {verd}. Это "
                    "сжатие L1/L2: каждая строка — макро-шаг, блоки — с "
                    "логарифмической шириной.",
                    f"Symbolic carpet done: {res['rows_used']} macro-rows, "
                    f"~ {steps_txt} steps — {verd}."))
                if res.get("status") == "ESTIMATE":
                    self.log("warn", self._verdict_human("ESTIMATE"))
                return
            verd = ("HALT" if res["halted"] else
                    (T("ГОЛОВКА УШЛА ЗА ОКНО", "HEAD LEFT THE WINDOW")
                     if res["overflow"] else T("ЛИМИТ ШАГОВ",
                                               "STEP LIMIT")))
            steps_disp = res.get("steps_note") or fmt_int(res["steps"])
            self.canvas_info.config(text=T(
                f"{res['table']} · шагов {steps_disp} · ковёр "
                f"{res['carpet'].shape[1]}×{res['carpet'].shape[0]} "
                f"пикселей · {verd} · движок: {res['engine']}",
                f"{res['table']} · {steps_disp} steps · carpet "
                f"{res['carpet'].shape[1]}×{res['carpet'].shape[0]} px · "
                f"{verd} · engine: {res['engine']}"))
            self.log("rep", T(
                f"Рендер готов: {res['carpet'].shape[1]}×"
                f"{res['carpet'].shape[0]} пикселей, {res['steps']:,} "
                f"шагов — {verd}. Колесо мыши — зум, перетаскивание — "
                "панорама, двойной клик — вписать, наведение — HUD.",
                f"Render done: {res['carpet'].shape[1]}×"
                f"{res['carpet'].shape[0]} px, {res['steps']:,} steps — "
                f"{verd}. Wheel zooms, drag pans, double-click fits, "
                "hover shows the HUD."))
            if res["overflow"]:
                self.log("warn", T("Головка вышла за окно ковра — "
                                   "увеличьте «ширину окна» в секции "
                                   "РЕНДЕР.",
                                   "The head left the carpet window — "
                                   "increase the window width in the "
                                   "RENDER section."))
            return
        if kind == "enum":
            r = result
            ch = r["champion"]
            self.log("enum", f"Перебор BB({r['num_states']}) завершён: "
                             f"{r['total']:,} листьев, halt {r['halt']:,}, "
                             f"OVER {r['over']:,} — {r['elapsed']:.1f} с, "
                             f"{r['speed']:,} маш/с.")
            if ch:
                self.log("ok", f"Чемпион по шагам: {ch[2]} — {ch[0]:,} "
                               f"шагов, {ch[1]:,} единиц.")
            rows = [(tbl, steps, ones, "HALT")
                    for (steps, ones, tbl) in r["top"]]
            self.fill_results(T(f"перебор BB({r['num_states']}), топ-10 "
                                "по шагам",
                                f"BB({r['num_states']}) enumeration, "
                                "top-10 by steps"), rows)
            if ch and ch[0] == 107:
                self.replay_load(ch[2], name=T("Чемпион BB(4)",
                                               "BB(4) champion"))
                self._start_render_job()
            self._spawn_interest()
            # карточки по итогам: узорчатый — по оценке сложности (фоном),
            # долгий — уже живой; плотный — из топа
            if r["top"]:
                _st, _on, tbl = r["top"][0]
                self._card_update("long", r["top"][0][0],
                                  T(f"{fmt_int(r['top'][0][0])} шагов",
                                    f"{r['top'][0][0]:,} steps"), tbl)
                self._spawn_pattern_card()
        elif kind == "hunt":
            r = result
            halt = r["stats"].get("HALT", 0)
            cyc = r["stats"].get("CYCLE", 0)
            tcyc = r["stats"].get("CYCLE_TRANSLATED", 0)
            eng_name = r.get("engine", "python")
            self.log("hunt", f"Охота завершена ({eng_name}): {r['done']:,} "
                             f"машин за {r['elapsed']:.1f} с "
                             f"({r['speed']:,} маш/с) — halt {halt:,}, "
                             f"точных циклов {cyc:,}, сдвиговых {tcyc:,}.")
            if r["top"]:
                ones, steps, tbl = r["top"][0]
                self.log("ok", f"Чемпион по единицам: {tbl} — {ones:,} ед., "
                               f"{steps:,} шагов.")
            rows = [(tbl, steps, ones, "HALT")
                    for (ones, steps, tbl) in r["top"]]
            survivors = r.get("survivors") or []
            if survivors:
                self.log("info", T(
                    f"Кандидатов (не остановились за "
                    f"{r.get('filter_steps', 0):,} шагов, циклы не "
                    f"доказаны): {r['stats'].get('LIMIT', 0):,} — топ-10 "
                    "в таблице результатов с вердиктом «Кандидат».",
                    f"Candidates (no halt within "
                    f"{r.get('filter_steps', 0):,} steps, cycles unproven): "
                    f"{r['stats'].get('LIMIT', 0):,} — top-10 listed with "
                    "verdict 'Candidate'."))
                for steps_s, ones_s, tbl in survivors[:3]:
                    self.log("hunt", f"  кандидат: {tbl} — {steps_s:,} "
                                     f"шагов, {ones_s:,} ед.")
                rows += [(tbl, steps_s, ones_s, T("Кандидат", "Candidate"))
                         for (steps_s, ones_s, tbl) in survivors]
            rows = [(tbl, steps, ones, self._verdict_human(
                        "HALT" if verdict == "HALT" else "LIMIT",
                        budget=r.get("filter_steps")))
                    for (tbl, steps, ones, verdict) in rows]
            self.fill_results(T(f"охота BB({r['num_states']}, {eng_name}), "
                                "топ-10 halt + кандидаты",
                                f"BB({r['num_states']}) hunt ({eng_name}), "
                                "top-10 halts + candidates"), rows)
            self._spawn_interest()
            if r["top"]:
                ones, steps, tbl = r["top"][0]
                self._card_update("dense", ones,
                                  T(f"{fmt_int(ones)} единиц",
                                    f"{ones:,} ones"), tbl)
                self._spawn_pattern_card()
        elif kind == "records":
            rows = []
            for tbl, steps, ones, verdict in result:
                rows.append((tbl,
                             "—" if steps is None else f"{steps:,}",
                             "—" if ones is None else f"{ones:,}",
                             verdict))
            self.fill_results(T("рекорды BB(5) и BB(6)",
                                "BB(5) & BB(6) records"), rows)


# ═════════════════════════════════════════════════════════════════════════════
#  ФОНОВЫЙ ИСПОЛНИТЕЛЬ ПРОГОНОВ
# ═════════════════════════════════════════════════════════════════════════════

class JobRunner(threading.Thread):
    """Выполняет прогоны ядра в отдельном потоке; события — через очередь."""

    def __init__(self, app, kind, fn):
        super().__init__(daemon=True)
        self.app = app
        self.kind = kind
        self.fn = fn

    def run(self):
        try:
            result = self.fn()
            self.app.q.put(("done", (self.kind, result)))
        except Exception:
            self.app.q.put(("error", (self.kind, traceback.format_exc())))


def main():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    app = BeaverLabApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
