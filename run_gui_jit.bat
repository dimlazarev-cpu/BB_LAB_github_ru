@echo off
chcp 65001 >nul
rem ============================================================
rem  Лаунчер лаборатории: ищет ЛЮБУЮ сборку Python, под которой
rem  реально импортируется numba (обычную или free-threaded),
rem  и запускает GUI под ней.
rem  Порядок: 3.15, 3.15t, 3.14, 3.14t, 3.13, 3.12.
rem
rem  ВАЖНО: если обычная 3.15 и free-threaded 3.15t установлены
rem  в один каталог (D:\Python), у них ОБЩИЙ site-packages, а
rem  бинарные модули numba (.pyd) собраны под конкретную ABI —
rem  cp315 или cp315t. Поэтому pip может писать "Requirement
rem  already satisfied" под обеими сборками, а импортироваться
rem  numba будет только под одной. Лаунчер проверяет реальный
rem  импорт, а не наличие пакета.
rem ============================================================
setlocal

if not exist "%~dp0BB_LAB_GUI.py" (
    echo [BB LAB] Рядом с лаунчером нет BB_LAB_GUI.py - положите оба файла в одну папку.
    pause
    exit /b 1
)

for %%V in (3.15 3.15t 3.14 3.14t 3.13 3.12) do (
    py -%%V -c "import numba" >nul 2>&1 && (
        echo [BB LAB] py -%%V: numba импортируется - запускаю GUI.
        py -%%V "%~dp0BB_LAB_GUI.py"
        goto done
    )
)

echo [BB LAB] Не найден ни один Python с работающей numba.
echo.
echo Как починить движок numba JIT:
echo   1. Список сборок:              py -0p
echo   2. Диагностика по каждой:      check_env.bat
echo   3. numba ставится под ту сборку, под которой будете запускать
echo      лабораторию (обычно обычную, не *t):
echo        py -3.15 -m pip install --force-reinstall numba "numpy^<2.6" pillow
echo      Если обычная и free-threaded сборки стоят в одном каталоге,
echo      site-packages у них общий: numba в нём работает только под
echo      одной из двух ABI. Второй сборке нужен отдельный каталог
echo      установки или свой venv.
echo.
echo Без numba лаборатория продолжает работать через run_gui.bat,
echo но перебор и охота идут на движке python - в разы медленнее.
echo.
pause
:done
endlocal
