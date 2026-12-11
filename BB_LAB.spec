# -*- mode: python ; coding: utf-8 -*-
# Сборка «лаборатории Busy Beaver» в автономный каталог (Windows).
#
# Использование (Windows, обычный CPython, НЕ *t-сборка):
#   pip install pyinstaller
#   pyinstaller --noconfirm --clean BB_LAB.spec
# Результат: dist/BB_LAB/BB_LAB.exe  (+ рядом _internal с библиотеками)
#
# Почему onedir, а не onefile: numba + numpy распаковываются из onefile
# при каждом запуске (старт 20–40 с и антивирусные ложные срабатывания);
# onedir стартует мгновенно, а каталог dist/BB_LAB можно просто
# скопировать пользователю целиком — Python на его машине не нужен.

a = Analysis(
    ['BB_LAB_GUI.py'],
    pathex=['.'],
    binaries=[],
    datas=[
        # ядро и быстрый модуль импортируются как обычные модули, но
        # кладём их рядом с exe и как данные — на случай будущих
        # динамических загрузок из каталога программы
        ('BB_LAB_FIXED.py', '.'),
        ('BB_LAB_FAST.py', '.'),
    ],
    hiddenimports=[
        'BB_LAB_FIXED',
        'BB_LAB_FAST',
        # Pillow + Tk: без этого ImageTk.PhotoImage падает в собранном
        # виде (ModuleNotFoundError: PIL._tkinter_finder) — воспроизведено
        # дымовой сборкой
        'PIL._tkinter_finder',
        'PIL._imagingtk',
        # библиотеки звука — опциональные бэкенды StepSound:
        'simpleaudio',
        'sounddevice',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'tkinter.test', 'test', 'unittest', 'matplotlib', 'scipy',
        'pandas', 'IPython', 'PyQt5', 'PySide2',
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='BB_LAB',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,          # GUI без консоли; журнал — в ящике программы
    icon=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='BB_LAB',
)
