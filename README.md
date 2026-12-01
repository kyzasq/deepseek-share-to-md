# DeepSeek Share → Markdown

Программа с окном: вставил share-ссылку DeepSeek → сохранил диалог в `.md`.

**Логин не нужен.** Работает через публичный API.

---

## Скачать EXE (Windows)

1. Открой вкладку **[Releases](../../releases)** справа на GitHub
2. Скачай `DeepSeekShareToMD.exe`
3. Запусти файл

Антивирус иногда ругается на PyInstaller-сборки — это нормально для новых unsigned exe. Можно собрать сам (см. ниже).

---

## Запуск из Python

```bash
python share_to_md_gui.py
```

или двойной клик по `START.bat`.

Нужен **Python 3.9+**. Зависимостей нет (только стандартная библиотека + tkinter).

---

## Как пользоваться

1. В DeepSeek открой чат → **Share** → скопируй ссылку  
   `https://chat.deepseek.com/share/....`
2. В программе: **Ctrl+V** или кнопка «Вставить из буфера»
3. Нажми **Импорт → сохранить .md**
4. Выбери куда сохранить файл

---

## Собрать EXE самому

На Windows:

```bat
build_exe.bat
```

Или вручную:

```bat
pip install pyinstaller
pyinstaller --onefile --windowed --name DeepSeekShareToMD share_to_md_gui.py
```

Готовый файл: `dist\DeepSeekShareToMD.exe`

---

## Выложить на GitHub (чтобы люди качали EXE)

### 1. Создай репозиторий

- Зайди на https://github.com/new  
- Имя, например: `deepseek-share-to-md`  
- Public → Create repository  

### 2. Залей код

В папке проекта:

```bat
git init
git add .
git commit -m "Initial commit"
git branch -M main
git remote add origin https://github.com/ТВОЙ_ЛОГИН/deepseek-share-to-md.git
git push -u origin main
```

(GitHub попросит войти / токен)

### 3. Сделай Release с EXE

**Вариант А — автоматически (рекомендуется)**

В репозитории уже есть GitHub Action `.github/workflows/build-exe.yml`.

1. На GitHub: **Releases → Draft a new release**
2. Tag: `v1.0.0` → Publish release
3. Action сам соберёт EXE и **прикрепит к релизу**

**Вариант Б — вручную**

1. Собери EXE у себя (`build_exe.bat`)
2. Releases → Draft a new release → Tag `v1.0.0`
3. Прикрепи `DeepSeekShareToMD.exe` → Publish

После этого любой человек открывает **Releases** и качает один `.exe`.

---

## Файлы

| Файл | Назначение |
|------|------------|
| `share_to_md_gui.py` | GUI-программа |
| `share_to_md.py` | Версия из командной строки |
| `START.bat` | Запуск GUI |
| `build_exe.bat` | Сборка EXE |
| `.github/workflows/build-exe.yml` | Автосборка EXE на GitHub |

## Лицензия

MIT
