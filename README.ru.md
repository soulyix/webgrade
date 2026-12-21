# WebGrade

[English](README.md) | Русский

Лёгкий CLI-инструмент для анализа сайтов без использования браузера.

WebGrade проверяет SEO, доступность, производительность, заголовки безопасности и лучшие практики веб-разработки, предоставляя оценки и рекомендации по улучшению сайта.

![Python](https://img.shields.io/badge/Python-3.11+-18181b?style=flat-square)
![Version](https://img.shields.io/badge/version-0.1.0-18181b?style=flat-square)
![License](https://img.shields.io/badge/license-MIT-18181b?style=flat-square)

![HTML-отчёт WebGrade](docs/screenshots/html-report.png)

## Возможности

- 41 автоматическая проверка по 5 категориям
- Взвешенные оценки и буквенные рейтинги
- Текстовые, JSON и интерактивные HTML-отчёты
- Поиск и фильтрация в HTML-отчётах
- Поддержка русского и английского языков
- Настройка через TOML-конфигурацию
- Работа без браузера и выполнения JavaScript

## Проверки

| Категория | Количество |
| --- | ---: |
| SEO | 8 |
| Доступность | 9 |
| Производительность | 8 |
| Заголовки безопасности | 8 |
| Лучшие практики | 8 |

## Установка

Требуется Python 3.11 или новее.

Склонируйте или скачайте репозиторий и выполните:

```bash
python -m venv .venv
source .venv/bin/activate
pip install .
```

Для Fish используйте `source .venv/bin/activate.fish`.

Для Windows PowerShell — `.\.venv\Scripts\Activate.ps1`.

## Использование

Анализ сайта:

```bash
webgrade https://example.com
```

Создание HTML-отчёта:

```bash
webgrade https://example.com -o report.html
```

Экспорт результатов в JSON:

```bash
webgrade https://example.com -o report.json
```

Анализ отдельных категорий:

```bash
webgrade https://example.com --only seo,performance
```

Исключение отдельного правила:

```bash
webgrade https://example.com --exclude seo.robots-txt
```

Подробный вывод:

```bash
webgrade https://example.com --verbose
```

Переключение на русский язык:

```bash
webgrade https://example.com --lang ru
```

Установка минимальной допустимой оценки:

```bash
webgrade https://example.com --fail-under 80
```

Список доступных правил и параметров:

```bash
webgrade --list-rules
webgrade --help
```

## Отчёты

WebGrade поддерживает три формата отчётов:

- **Text** — цветной терминальный вывод с оценками, результатами и рекомендациями.
- **JSON** — структурированные данные для скриптов и автоматизации.
- **HTML** — автономные интерактивные отчёты с графиками, фильтрами, поиском и подробными результатами.

HTML-отчёты можно открывать локально без подключения к интернету.

![Результаты проверок WebGrade](docs/screenshots/html-findings.png)

## Конфигурация

Используйте `webgrade.toml` для настройки параметров анализа, ограничений запросов, весов оценок и языка.

```bash
webgrade https://example.com --config webgrade.toml
```

Параметры командной строки имеют приоритет над настройками файла конфигурации.

## Ограничения

WebGrade анализирует одну страницу на основе статического HTML и HTTP-ответов. Он не выполняет JavaScript, не обходит весь сайт и не обнаруживает уязвимости на уровне приложения.

Оценки отражают результаты реализованных проверок и не заменяют комплексное тестирование сайта.

Используйте WebGrade локально с доверенными URL. Инструмент не предназначен для использования в качестве публичного сервиса сканирования. Отчёты и подробные логи могут содержать данные анализируемой страницы.

## Разработка

```bash
pip install -e ".[dev]"
pytest
```

Дополнительная информация доступна в [документации](docs/).

## Лицензия

[MIT](LICENSE)