# SmartMatch

Учебный Django-сервис для анализа резюме и вакансий. Соискатель анализирует резюме, работодатель — вакансию. В обоих режимах можно сопоставить документы, получить оценки требований и вернуться к результатам через личную историю.

## Установка и запуск в Windows

Понадобятся Git и Python 3.13 с доступной командой `py`. Склонируйте репозиторий и выполните команды в PowerShell:

```powershell
git clone --branch master https://github.com/andegaven/SmartMatch.git
Set-Location SmartMatch
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe manage.py migrate --noinput
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Откройте [SmartMatch](http://127.0.0.1:8000/) и зарегистрируйте учётную запись. После миграций база SQLite создаётся локально. Сервер предназначен для локальной демонстрации. Для интеллектуального анализа настройте доступ к GigaChat по инструкции ниже.

## Структура проекта

- `smartmatch/settings.py` — настройки Django и загрузка локального `.env`.
- `accounts/` — регистрация, вход и выход.
- `analysis/` — формы анализа, GigaChat и расчёт процента соответствия.
- `results/` — модели, сохранение и история. Форма фильтров находится в `results/views.py`.
- `templates/` и `static/` — шаблоны, стили и JavaScript приложения. CSS Bootstrap и его лицензия хранятся в `static/vendor/bootstrap/`.

## Настройки GigaChat

Заполните `.env` в формате `ИМЯ=значение`. Значения из переменных процесса имеют приоритет. Файл `.env` исключён из Git.

| Переменная | Настройка |
| --- | --- |
| `DJANGO_DEBUG` | `1` для локального запуска и выдачи статических файлов. |
| `DJANGO_SECRET_KEY` | Локальный ключ Django. Если он пуст, в режиме отладки при запуске генерируется временный ключ, поэтому сессия может сброситься после перезапуска. |
| `GIGACHAT_CREDENTIALS` | Ключ авторизации из личного кабинета GigaChat API. |
| `GIGACHAT_SCOPE` | Тип доступа проекта. По умолчанию `GIGACHAT_API_PERS`. |
| `GIGACHAT_MODEL` | `GigaChat-2-Pro` по умолчанию. |
| `GIGACHAT_CA_FILE` | При необходимости путь к доверенному PEM-файлу сертификата Минцифры. При пустом значении используются системные сертификаты и файл `.runtime/russian_trusted_root_ca_pem.crt`, если он существует. |

Следуйте инструкции по установке доверенного сертификата. При использовании PEM на уровне приложения создайте каталог `.runtime` и поместите туда проверенный файл `russian_trusted_root_ca_pem.crt` либо задайте путь к файлу в `GIGACHAT_CA_FILE`. Проверка TLS включена. [Сертификаты Минцифры](https://developers.sber.ru/docs/ru/gigachat/certificates)

Для демонстрации используйте вымышленные документы. Например, для сопоставления можно ввести резюме «Учебный проект: реализовал каталог книг на Python. Опыт разработки — шесть месяцев» и вакансию «Требуется опыт работы с Python и не менее двух лет разработки. Владение Git будет преимуществом».

При HTTP 402 проверьте доступ выбранной модели в проекте GigaChat и соответствие ключа этому проекту. [Описание ошибок GigaChat](https://developers.sber.ru/docs/ru/gigachat/api/errors-description)

## Проверки

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py migrate --check
.\.venv\Scripts\python.exe manage.py test
```

Тесты используют отдельную SQLite-базу и подменяют вызовы GigaChat. Для их запуска ключ API не требуется.
