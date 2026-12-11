@echo off
rem ============================================================
rem  Сборка автономной «лаборатории Busy Beaver» (Windows)
rem  Результат: dist\BB_LAB\BB_LAB.exe  — каталог можно копировать
rem  целиком: Python на машине пользователя не нужен.
rem
rem  Требования: обычный CPython 3.10-3.13 (НЕ *t/free-threaded),
rem  установленные numba и Pillow в ЭТОМ окружении.
rem ============================================================
setlocal
cd /d "%~dp0"

echo [1/4] Проверка окружения...
python -c "import sys; assert not sys.version.endswith('+t') and 't' not in sys.version.split()[0].split('.')[2], 'Нужен обычный CPython, а не free-threaded сборка'; print('  Python', sys.version.split()[0], 'OK')"
if errorlevel 1 goto :fail

python -c "import numba, PIL; print('  numba', numba.__version__, '+ Pillow OK')"
if errorlevel 1 (
  echo   Не хватает numba/Pillow: python -m pip install numba pillow
  goto :fail
)

echo [2/4] Установка PyInstaller (если ещё нет)...
python -m pip show pyinstaller >nul 2>nul || python -m pip install pyinstaller
if errorlevel 1 goto :fail

echo [3/4] Сборка (3-8 минут, numba тянет много библиотек)...
python -m PyInstaller --noconfirm --clean BB_LAB.spec
if errorlevel 1 goto :fail

echo [4/4] Готово: dist\BB_LAB\BB_LAB.exe
echo   Проверьте запуск: dist\BB_LAB\BB_LAB.exe
echo   Раздача: скопируйте весь каталог dist\BB_LAB пользователю.
exit /b 0

:fail
echo.
echo СБОРКА НЕ УДАЛАСЬ — см. сообщения выше.
exit /b 1
