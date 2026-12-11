# Как опубликовать проект на GitHub

> Этот файл — инструкция для владельца проекта. Перед (или после)
> первого push его можно удалить из репозитория — в работу программы
> он не входит.

## 1. Создайте репозиторий

На github.com: **New repository** → имя, например `BB_LAB`
(или `busy-beaver-lab`) → Public / Private по вкусу → **не**
добавляйте README/LICENSE при создании (они уже в папке).

## 2. Инициализация и первый push (Windows, из папки проекта)

```bat
cd /d e:\BB_N        :: папка с файлами программы (BB_LAB_GUI.py и т. д.)
git init
git add .
git commit -m "BB_LAB v6: интерфейс v6, ядро v4.2, документация"
git branch -M main
git remote add origin https://github.com/ВАШ_ЛОГИН/BB_LAB.git
git push -u origin main
```

Пакет в этой папке готов к push как есть: код, скриншоты, docs/ и
.community-файлы (.github, CONTRIBUTING, CODE_OF_CONDUCT, SECURITY,
CHANGELOG, CITATION.cff, .gitignore, README.md).

## 3. После публикации — три мелочи

1. **CITATION.cff и README**: замените `USERNAME` на свой логин
   (один поиск по файлам).
2. **Settings → General → Community standards**: GitHub сам подсветит,
   что README/LICENSE/CONTRIBUTING/CODE_OF_CONDUCT/шаблоны на месте —
   всё из этого пакета.
3. **Branch protection (по желанию)**: Settings → Branches →
   Require a pull request + ветка `main`.

## 4. Что останется вне репозитория (правильно!)

`.gitignore` уже исключает:

- `favorites.tnf` — ваши избранные машины (личные данные);
- `__pycache__/`, `*.nbi`, `*.nbc` — кэши Python и numba;
- `build/`, `dist/` — артефакты PyInstaller;
- `*.csv`, `*.log` — выгрузки расчётов.

## 5. Если хотите выпустить релиз

```bat
git tag -a v6.0 -m "Интерфейс v6, ядро v4.2"
git push origin v6.0
```

Или Releases → Draft a new release → attach: zip папки программы и
`docs/BB_LAB_Руководство_пользователя.pdf`. В теге релиза укажите
те же ключевые числа, что в CHANGELOG (BB(4)=183 983 halt и т. д.).
