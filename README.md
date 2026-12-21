# WebGrade

English | [Русский](README.ru.md)

A lightweight CLI tool for analyzing websites without a browser.

WebGrade checks SEO, accessibility, performance, security headers, and best practices, providing scores and recommendations to help improve your website.

![Python](https://img.shields.io/badge/Python-3.11+-18181b?style=flat-square)
![Version](https://img.shields.io/badge/version-0.1.0-18181b?style=flat-square)
![License](https://img.shields.io/badge/license-MIT-18181b?style=flat-square)

![WebGrade HTML Report](docs/screenshots/html-report.png)

## Features

- 41 automated checks across 5 categories
- Weighted scores and letter grades
- Text, JSON, and interactive HTML reports
- Search and filtering in HTML reports
- English and Russian language support
- Customizable TOML configuration
- No browser or JavaScript execution required

## Checks

| Category | Rules |
| --- | ---: |
| SEO | 8 |
| Accessibility | 9 |
| Performance | 8 |
| Security Headers | 8 |
| Best Practices | 8 |

## Installation

Requires Python 3.11 or later.

Clone or download the repository and run:

```bash
python -m venv .venv
source .venv/bin/activate
pip install .
```

For Fish, use `source .venv/bin/activate.fish`.

For Windows PowerShell, use `.\.venv\Scripts\Activate.ps1`.

## Usage

Analyze a website:

```bash
webgrade https://example.com
```

Generate an HTML report:

```bash
webgrade https://example.com -o report.html
```

Export results as JSON:

```bash
webgrade https://example.com -o report.json
```

Analyze specific categories:

```bash
webgrade https://example.com --only seo,performance
```

Exclude a specific rule:

```bash
webgrade https://example.com --exclude seo.robots-txt
```

Enable detailed output:

```bash
webgrade https://example.com --verbose
```

Switch to Russian:

```bash
webgrade https://example.com --lang ru
```

Set a minimum acceptable score:

```bash
webgrade https://example.com --fail-under 80
```

View all available rules and options:

```bash
webgrade --list-rules
webgrade --help
```

## Reports

WebGrade supports three report formats:

- **Text** — colored terminal output with scores, results, and recommendations.
- **JSON** — structured data for scripts and automated workflows.
- **HTML** — standalone interactive reports with charts, filters, search, and detailed results.

HTML reports can be opened locally without an internet connection.

![WebGrade Rule Results](docs/screenshots/html-findings.png)

## Configuration

Use `webgrade.toml` to customize analysis settings, request limits, scoring weights, and language.

```bash
webgrade https://example.com --config webgrade.toml
```

CLI options take priority over configuration file settings.

## Limitations

WebGrade analyzes a single page using static HTML and HTTP responses. It does not execute JavaScript, crawl websites, or detect application-level vulnerabilities.

Scores reflect the implemented checks and should not replace comprehensive website testing.

Use WebGrade locally with trusted URLs. It is not designed as a public scanning service. Reports and verbose logs may contain page data.

## Development

```bash
pip install -e ".[dev]"
pytest
```

More information is available in the [documentation](docs/).

## License

[MIT](LICENSE)