# -*- coding: utf-8 -*-
"""Диагностика окружения лаборатории Busy Beaver.

Печатает: какой это интерпретатор (exe, версия, обычная или
free-threaded сборка), включён ли GIL, где лежит site-packages,
работают ли numpy и numba, и что о numba «думает» BB_LAB_FAST —
тот же вердикт, который GUI показывает в журнале при старте.

Запуск:
    py -3.15 numba_probe.py
или просто check_env.bat — он прогонит этот файл под всеми
установленными сборками Python подряд.

Файл использует только стандартную библиотеку и безопасен при
любом наборе пакетов: ошибки импорта печатаются, а не роняют скрипт.
"""
import os
import sys
import sysconfig


def _line(label, value):
    print(f"{label:<14}: {value}")


def main():
    ft = bool(sysconfig.get_config_var("Py_GIL_DISABLED"))
    try:
        gil = "включён" if sys._is_gil_enabled() else "выключен (free-threaded)"
    except AttributeError:
        gil = "включён (обычная сборка)"
    try:
        purelib = sysconfig.get_paths().get("purelib", "?")
    except Exception:
        purelib = "?"

    _line("exe", sys.executable)
    _line("версия", sys.version.split()[0]
          + (" (free-threaded, *t)" if ft else " (обычная)"))
    _line("GIL", gil)
    _line("site-packages", purelib)

    np_ok = nb_ok = False
    try:
        import numpy
        _line("numpy", numpy.__version__)
        np_ok = True
    except Exception as e:
        _line("numpy", f"НЕ РАБОТАЕТ — {type(e).__name__}: {str(e)[:90]}")

    try:
        import numba
        _line("numba", f"{numba.__version__} — импортируется")
        nb_ok = True
    except Exception as e:
        _line("numba", f"НЕ ИМПОРТИРУЕТСЯ — {type(e).__name__}: {str(e)[:120]}")

    # Тот же вердикт, который при старте видит GUI.
    here = os.path.dirname(os.path.abspath(__file__))
    for d in (os.getcwd(), here):
        if os.path.exists(os.path.join(d, "BB_LAB_FAST.py")):
            sys.path.insert(0, d)
            try:
                import BB_LAB_FAST as F
                ok, ver, err = F.numba_status()
                _line("BB_LAB_FAST", f"HAVE_NUMBA={ok}; версия={ver or '-'}; "
                                     f"причина={err or '-'}")
            except Exception as e:
                _line("BB_LAB_FAST",
                      f"ошибка импорта — {type(e).__name__}: {str(e)[:90]}")
            break
    else:
        _line("BB_LAB_FAST",
              "не найден рядом (запустите из папки лаборатории)")

    print("-" * 56)
    if nb_ok and np_ok:
        print("ВЕРДИКТ: под этим Python движок numba JIT ДОСТУПЕН —")
        print("         можно запускать BB_LAB_GUI.py отсюда.")
    elif nb_ok and not np_ok:
        print("ВЕРДИКТ: numba есть, но numpy сломан — рендер ковра будет")
        print('         недоступен. Лечение: pip install --force-reinstall "numpy<2.6"')
    else:
        if ft:
            print("ВЕРДИКТ: free-threaded сборка без рабочей numba — для")
            print("         лаборатории запустите GUI под ОБЫЧНОЙ сборкой")
            print("         (run_gui_jit.bat сам её найдёт).")
        else:
            print("ВЕРДИКТ: движок numba здесь НЕ работает. Поставьте numba")
            print('         именно под ЭТУ сборку: pip install numba "numpy<2.6" pillow')


if __name__ == "__main__":
    main()
