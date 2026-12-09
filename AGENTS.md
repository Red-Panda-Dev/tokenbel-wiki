# AGENTS.md

Руководство для AI-агентов по репозиторию TokenBel Wiki.

## Scope and inheritance

Applies to: entire repository.
This is the root instruction file; all other `AGENTS.md` files inherit from and refine this guidance.

## Обзор репозитория

Статическая русскоязычная база знаний TokenBel, собираемая Hugo и публикуемая на `https://wiki.tokenbel.info/` как Cloudflare Worker со Static Assets с runtime-скриптом `worker.js` (content negotiation `Accept: text/markdown` и обогащение агентного обнаружения: Link-заголовки главной, канонические content-type discovery-документов, каталог API `/.well-known/api-catalog`; без KV/bindings, кроме `ASSETS`). Внешних Hugo-тем нет — вся вёрстка локальная.

## Где работать

```text
content/               Markdown-контент и front matter (основная поверхность редактирования)
layouts/               Локальные Hugo-шаблоны и partials (без темы)
static/css/input.css  Tailwind CSS 4 source; output.css и tailwind.min.css — committed CLI output
static/                Статики, включая committed Tailwind output и favicon.svg
archetypes/            Шаблоны `hugo new`
assets/                Hugo собирает assets/js/diagrams.js с pinned Pele только для страниц с Mermaid-схемами; CSS-pipeline использует static/
scripts/               Зарезервировано (пусто; сборка — через Makefile/build.sh, а не скрипты здесь)
docs/                  Документация развёртывания (deployment.md)
tools/                 Изолированный Python CLI wiki-media (публикация изображений в Cloudflare R2)
.agents/skills/        Проектные скиллы агентов (digest-to-news: новость из дайджеста; dataset-to-market-report: статья статистики рынка токенов из датасета)
hugo.yaml              Конфигурация сайта (язык ru, секции меню, taxonomies)
Makefile               Локальная Docker-обёртка над Hugo
build.sh               Pinned-сборка для Cloudflare (только Linux x86_64)
wrangler.toml         Конфиг Cloudflare Worker (static assets dir = ./public, run_worker_first)
worker.js             Единственный runtime-скрипт Worker: Accept-негоциация text/markdown → index.md
```

**Не коммитьте и не правьте:** `public/`, `resources/`, `.cache/`, `.wrangler/`, `.hugo_build.lock`, `node_modules/` — это артефакты сборки.

## Архитектурные инварианты

- Единая редакция Hugo (с v0.170.0 extended-сборка и LibSass упразднены): Tailwind CSS 4 предварительно собирается pinned `@tailwindcss/cli` из `static/css/input.css`; Hugo только копирует committed static CSS. Dart Sass / `.scss` запрещены. Обоснование — в `docs/deployment.md`.
- `enableGitInfo: false` → даты берутся только из front matter (`date`/`lastmod`); `lastmod` показывается в UI.
- Все тексты интерфейса и контента — на русском (locale `ru-BY`).
- Разделы (`news`, `statistics`, `guides`, `policies`, `about`) автособираются из `content/`; пункты меню — в `hugo.yaml`.
- Worker имеет ровно две runtime-обязанности: (1) content negotiation — запросы с `Accept: text/markdown` получают Hugo-generated `index.md` (output format `Markdown` в `hugo.yaml`), остальное проходит в статику без изменений; нет md-варианта (404, `/page/N/`) — прозрачный фолбэк на HTML; (2) обогащение агентного обнаружения — Link-заголовки главной (RFC 8288/9727): `describedby` на `/llms.txt` и `/sitemap.xml`, и явный `charset=utf-8` у discovery-документов `/llms.txt` и `/auth.md` (Static Assets отдаёт `text/markdown` и `text/plain` без charset — клиенты неверно декодируют кириллицу; файл `_headers` не применяется к ответам, прошедшим через Worker при `run_worker_first`) и `application/linkset+json` у каталога API `/.well-known/api-catalog` (RFC 9727; у файла нет расширения, поэтому Static Assets не определяет тип) — проверяет `tests/check_link_headers.mjs`. Relation types из RFC 8631 применяются только внутри каталога; Link-заголовки главной остаются ровно двумя `describedby`. Новая runtime-логика — только по отдельному архитектурному решению.
- Агентные discovery-документы лежат в `static/` и публикуются дословно: `/llms.txt` (описание базы), `/auth.md` (правила доступа по спецификации auth.md — самодостаточный документ: только анонимный доступ, без регистрации и OAuth-метаданных), `/.well-known/api-catalog` (каталог API по RFC 9727: единственный API — фактический read-only HTTP-интерфейс вики; `service-desc` → `/openapi.json`, `service-doc` → `/llms.txt`, `service-meta` → `/auth.md`; relation `status` намеренно отсутствует — health-эндпоинта нет) и `/openapi.json` (OpenAPI 3.1, описание фактического поведения: анонимный read-only + markdown-неготиация). H1 в `auth.md` обязан содержать `auth.md` — проверяет `make check`.

## Маршрутизация контекста

Читайте по необходимости:

- Архитектурные или кросс-модульные правки → `ARCHITECTURE.md` (каноническая карта слоёв, зависимостей и инвариантов)
- Правки UI, визуального стиля, дизайн-системы → `DESIGN.md` (визуальный контракт, цветовая палитра, типографика)
- Правки контента, front matter, структуры разделов → `content/AGENTS.md`
- Новость из дайджеста (путь к md-файлу) → `.agents/skills/digest-to-news/SKILL.md`
- Месячная «Статистика рынка токенов за MM.YYYY» из JSON-датасета за месяц (путь к файлу; строится скиллом `token-market-dataset`) → `.agents/skills/dataset-to-market-report/SKILL.md`
- Правки шаблонов, SEO-мета, иконок, CSS-подключения → `layouts/AGENTS.md`
- Правки media-publisher CLI `wiki-media` (Python, R2) → `tools/wiki-media/AGENTS.md`
- Развёртывание, staging, rollback, pinned-инструменты → `docs/deployment.md`

## Правила изменений

- Новый раздел: `content/<section>/_index.md` с `title`, `description`, `weight`, `icon` ∈ {news, chart, guide, document, info}; при необходимости добавьте пункт в `menus.main` в `hugo.yaml`.
- Новая статья: leaf bundle `content/<section>/<slug>/index.md` с вложениями рядом.
- Одноразовая миграция BookStack создаёт чистый Hugo content без `url`, `aliases`, legacy-адресов и BookStack metadata в `content/`. Связи с исходными страницами хранятся только в gitignored migration artifacts; изображения используют абсолютные CDN URL `https://cdn-wiki.tokenbel.info/wiki/assets/...`.
- Не добавляйте внешние Hugo-темы и Sass-зависимости.
- Для новых изображений не используйте article bundles: положите файл в gitignored `.wiki-media/inbox/`, добавьте image-only marker `upload:<inbox-relative-path>` и опубликуйте через `wiki-media`. CLI находится в `tools/wiki-media/`, публикует immutable R2 objects и не выполняет Git commit; старые `https://cdn-wiki.tokenbel.info/wiki/assets/...` не переписываются.
- Визуальный reference — основной сайт TokenBel (`https://tokenbel.info/`): его стили, базовый шаблон и шапка. Локальные пути к другим репозиториям в этот публичный репозиторий не записываются. Не переносите dashboard-компоненты, AlpineJS или аналитику.
- Для уникального layout используйте Tailwind utilities; для повторяющихся wiki-компонентов — стабильные semantic classes через `@apply` в `static/css/input.css`. Не формируйте Tailwind class names динамически.
- После изменения `input.css` или Tailwind classes в шаблонах запустите `make css-build` и закоммитьте оба output-файла.
- Не правьте `public/` — это результат сборки.

## Валидация

```bash
npm ci        # установить pinned build dependencies, включая Tailwind CSS 4
make css-build # пересобрать committed static/css/output.css и tailwind.min.css
make dev       # live-reload сервер (Docker, Hugo 0.172.0 через официальный образ ghcr.io/gohugoio/hugo)
make check     # проверить актуальность committed CSS и HTML-вывод
```

`make check` жёстко проверяет: наличие `База знаний TokenBel` в `index.html`, `Страница не найдена` и `noindex, follow` в `404.html`, существование `worker.js` и `public/index.md`, а также `tests/check_markdown.py` — парность `index.md` у каждой `index.html` (кроме пагинатора). Не ломайте эти строки при рефакторинге.

Перед завершением: `npm ci`, `make check` (или `hugo --gc --minify`), проверка 320 px, и наличие `public/index.html`, `public/404.html`. Изменения в `tools/wiki-media/` (Python) валидируются отдельно (`make lint`/`make test` и `make publish-dry-run`), см. `tools/wiki-media/AGENTS.md`.

## Потенциальные ловушки

- Канонический URL всегда `https://wiki.tokenbel.info/` (включая staging) — не вставляйте `localhost`/порт в canonical или ссылки.
- Пагинация списков использует нативные Hugo-маршруты `/page/N/`. Не добавляйте клиентскую пагинацию или runtime-rewrite без отдельного архитектурного решения.
- Страница 404 должна отдавать `noindex, follow` и текст `Страница не найдена`.
- Параметр `excludeFromRecent: true` исключает страницу из блока «Последние обновления».
- Локальный путь сборки (Docker `make`) и Cloudflare (`build.sh`, Linux x86_64) различаются — не запускайте `build.sh` вне Linux x86_64.
