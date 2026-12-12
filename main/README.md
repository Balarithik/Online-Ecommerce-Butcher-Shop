# Django backend (`main/`)

This folder is the **production deploy unit** for Lakshmi Broliers: WSGI app, migrations, static assets, templates, and platform config.

## Tech stack (this package)

- **Django 6.0.9** — apps: `home`, `store`, `orders`, `aboutus`, `admin_dashboard`
- **Gunicorn** — process model in `Procfile`
- **WhiteNoise** — hashed static files
- **Cloudinary** — product image storage (optional; falls back to filesystem)
- **PostgreSQL** via `DATABASE_URL` (SQLite when unset)
- **python-dotenv** — loads `main/.env`
- **MSG91 Flow API** — queued transactional SMS order notifications
- **Pillow** — admin image validation before Cloudinary upload

## Environment

Copy repo-root `.env.example` to `main/.env` (never commit `.env`).

| Variable | Use |
|----------|-----|
| `SECRET_KEY` | Django secret (required when `DEBUG=False`) |
| `DJANGO_SUPERUSER_USERNAME` | Initial admin username (required for automatic bootstrap) |
| `DJANGO_SUPERUSER_EMAIL` | Initial admin email (required for automatic bootstrap) |
| `DJANGO_SUPERUSER_PASSWORD` | Initial admin password (required for automatic bootstrap) |
| `DEBUG` | `True` locally; `False` in production |
| `ALLOWED_HOSTS` | Comma-separated hostnames |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated origins with scheme (e.g. `https://lakshmi-broliers.onrender.com`) |
| `DATABASE_URL` | Postgres URL in production |
| `WHATSAPP_NUMBER` | Shop WhatsApp contact link only |
| `DELIVERY_SERVICEABLE_CITIES` | Optional comma-separated approved village/city allowlist; names are case-insensitive |
| `CLOUDINARY_*` / `CLOUDINARY_URL` | Product image uploads |
| `MSG91_AUTH_KEY`, `MSG91_SMS_TEMPLATE_ID` | Transactional SMS order notifications |
| `SECURE_SSL_REDIRECT` | HTTPS redirect when not DEBUG |
| `CONTENT_SECURITY_POLICY_REPORT_ONLY` | Optional report-only CSP override after browser asset review |

### Cloudinary

Either:

```dotenv
CLOUDINARY_URL=cloudinary://API_KEY:API_SECRET@CLOUD_NAME
```

or:

```dotenv
CLOUDINARY_CLOUD_NAME=...
CLOUDINARY_API_KEY=...
CLOUDINARY_API_SECRET=...
```

Admin create/edit uploads go through a signed Django endpoint (`upload_product_image`). JPG/PNG/WebP up to 5 MB; public IDs stored under `products_images/`.

### Village-based distance pricing

The current V1 checkout does not call Google Maps, OpenStreetMap, geocoding, or routing APIs. Village autocomplete is backed by a curated local catalog in `orders/delivery_areas.py`. Each listed village has an approximate distance from the shared Uchipuli map-pin centre; the quote and final order are validated server-side.

| Approximate distance | Delivery fee |
|---|---:|
| 0–3 km | ₹10 |
| Above 3–7 km | ₹20 |
| Above 7–12 km | ₹30 |
| Above 12–16 km | ₹40 |
| Above 16–20 km | ₹50 |
| Beyond 20 km / not listed | Not serviceable |

The first successful order per customer remains free, enforced again on the server when the order is created. Catalog distances are approximate locality estimates, not live road-route measurements. Confirm the outermost villages and rider travel costs with the shop before expanding coverage. Unlisted places are rejected rather than silently receiving a fee.

### Order notifications

The application queues transactional order and delivery-status updates through MSG91 SMS only. Email and WhatsApp notification delivery are not used. Configure `MSG91_AUTH_KEY`, `MSG91_SMS_TEMPLATE_ID`, and a running worker to enable delivery.


## Commands

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver          # local only
python manage.py check
python manage.py test
python manage.py collectstatic      # production / WhiteNoise
```

Production entry: Gunicorn via `Procfile`. Build helper: `build.sh` (install dependencies → collectstatic). Apply committed migrations with `python manage.py migrate --noinput` during deployment. The `bootstrap_superuser` management command creates the initial superuser when all three `DJANGO_SUPERUSER_*` variables are set. The native Render Procfile and Docker entrypoint both run this command on startup; it is safe on restarts and never resets an existing account's password.

---

## File & folder map

### Root of `main/`

| File / folder | Purpose |
|---------------|---------|
| `manage.py` | Django CLI entrypoint. |
| `requirements.txt` | Pip dependencies for deploy and local install. |
| `pyproject.toml` / `uv.lock` | Optional uv/project metadata; pip still uses `requirements.txt`. |
| `Procfile` | Gunicorn web process for Render/EB/Heroku-style hosts. |
| `build.sh` | Install dependencies and collect static files; does not generate migrations or create accounts. |
| `.python-version` | Preferred Python version for platform tooling. |
| `.env` | Local secrets (gitignored). |
| `.ebignore` | Files excluded from EB bundles. |
| `.ebextensions/01-django.config` | EB container options / Django deploy hooks. |
| `.elasticbeanstalk/config.yml` | Local EB CLI environment linkage. |
| `db.sqlite3` | Local SQLite DB (gitignored; not for production). |
| `README.md` | This document. |
| `static/` | Project static sources (icons, CSS assets) collected into `staticfiles/`. |
| `staticfiles/` | Output of `collectstatic` (served by WhiteNoise). |


### Project package `main/main/`

| File | Purpose |
|------|---------|
| `settings.py` | Apps, middleware, DB, CSRF/session security, Cloudinary, WhiteNoise, timezone `Asia/Kolkata`. |
| `urls.py` | Root URLconf: healthz, admin, dashboard, about, products, orders, home. |
| `wsgi.py` | WSGI application for Gunicorn. |
| `asgi.py` | ASGI entry (unused by current Procfile). |
| `views.py` | `/healthz/` and custom `csrf_failure` view. |
| `security.py` | Production CSP report-only and browser security headers. |
| `context_processors.py` | Exposes shared shop settings to templates (e.g. contact number). |
| `templates/` | All HTML templates (base, home, store, orders, accounts, admin, about). |
| `templates/base/base.html` | Global chrome, cart drawer, CSRF sync, Tailwind config. |
| `templates/accounts/` | Signup, login, account management. |
| `templates/orders/` | Cart, checkout, confirmation, my orders. |
| `templates/store/` | Product list / detail. |
| `templates/admin/` | Custom staff dashboard UI (not Django admin skin only). |
| `templates/aboutus/` | About page. |
| `templates/403_csrf.html` | Friendly page when CSRF check fails. |
| `media/` | Local media root when Cloudinary is off. |

### App: `home/`

| File | Purpose |
|------|---------|
| `views.py` | Home page; customer login/signup/logout/account/delete (CSRF-safe auth and rate limiting). |
| `forms.py` | Signup, profile, address forms. |
| `rate_limits.py` | Cache-backed customer login/signup attempt limits. |
| `models.py` | `CustomerProfile`, `CustomerAddress`. |
| `urls.py` | `/`, `/login/`, `/signup/`, `/account/`, etc. |
| `admin.py` | Registers customer models in Django admin. |
| `tests.py` | Auth, account, health, CSRF regression tests. |
| `migrations/` | Schema history for customer models. |

### App: `store/`

| File | Purpose |
|------|---------|
| `models.py` | `Products` (images, price, availability). |
| `views.py` | Product listing / detail / buy-now routes. |
| `urls.py` | Under `/products/`. |
| `admin.py` | Product admin registration. |
| `tests.py` | Store view tests. |
| `migrations/` | Product schema (images, price, availability). |

### App: `orders/`

| File | Purpose |
|------|---------|
| `models.py` | `Order`, `OrderItem`, `Cart`, `CartItem`, delivery pricing settings and distance slabs. |
| `views.py` | Cart APIs, village autocomplete and delivery quote endpoints, checkout, place order, my orders, confirmation. |
| `forms.py` | `OrderForm` with server-side address/payment/cut/slot validation. |
| `notifications.py` | MSG91 transactional SMS delivery and retry helpers. |
| `delivery.py` | Server-side village validation and distance-slab delivery fee rules. |
| `delivery_areas.py` | Curated Uchipuli-area village catalog, autocomplete matching, approximate distances and fee slabs. |
| `urls.py` | Under `/orders/` and checkout paths used by store. |
| `admin.py` | Order admin. |
| `tests.py` | Cart, checkout, idempotency, auth gating tests. |
| `migrations/` | Order/cart evolution including multi-item and tokens. |

### App: `admin_dashboard/`

| File | Purpose |
|------|---------|
| `views.py` | Superuser dashboard, products CRUD, Cloudinary upload, order updates, CSRF-safe admin login. |
| `forms.py` | Product forms with Cloudinary public ID fields. |
| `urls.py` | Under `/admin_dashboard/`. |
| `tests.py` | Dashboard auth, CSRF, UI/layout tests. |
| `models.py` | Placeholder (logic uses `store` / `orders` models). |

### App: `aboutus/`

| File | Purpose |
|------|---------|
| `views.py` / `urls.py` | About page route. |
| `models.py` / `migrations/` | Any about-page content models. |
| `tests.py` | About page tests. |

---

## Production hardening

- Customer login is limited to 5 failed attempts per source IP per 15-minute cache window; signup is limited to 10. Local development and tests use Django's local-memory cache. Production uses Django's database-backed cache (`django_cache`), shared by Gunicorn workers and app instances connected to the same database. The cache table is created automatically by the Docker entrypoint and native Procfile.
- Production responses add a CSP in report-only mode, `Permissions-Policy`, and `Cross-Origin-Opener-Policy`. Review browser console reports and third-party assets before changing CSP to enforcement mode.
- HSTS is enabled for one year and includes subdomains when `DEBUG=False`; serve the site only over HTTPS.
- The delivery allowlist is optional for backward compatibility. Configure the complete owner-approved list before public launch; do not copy the example list without verifying delivery coverage.

## Production hardening\n\n- Customer login is limited to 5 failed attempts per source IP per 15-minute cache window; signup is limited to 10. The default local-memory cache is suitable for a single web instance. Configure a shared cache before running multiple web instances.\n- Production responses add CSP in report-only mode, `Permissions-Policy`, and `Cross-Origin-Opener-Policy`. Review browser console reports and third-party assets before enforcing CSP.\n- HSTS is enabled for one year and includes subdomains when `DEBUG=False`; serve the site only over HTTPS.\n- Configure the complete owner-approved delivery allowlist before public launch.\n\n## CSRF / auth notes

Customer `/signup/` and `/login/` (and admin login) use `@never_cache` + `@ensure_csrf_cookie` so browsers/proxies do not cache a stale CSRF form token. Production must set `CSRF_TRUSTED_ORIGINS` to the public HTTPS origin. `base.html` also re-syncs hidden CSRF fields from the `csrftoken` cookie on `pageshow`/`submit` (helps mobile back-forward cache).

## Customer order notifications

The notification system uses a database-backed SMS outbox. Order placement and subsequent order status transitions enqueue SMS when the customer leaves SMS updates enabled at checkout. A unique `(order, channel, event)` constraint prevents duplicate queue rows. Email and WhatsApp notification channels are not available.

### Docker environment variables

Set these values in the root `.env` file (copy `.env.example`). Docker Compose passes them into the Django container, which runs both Gunicorn and the notification queue consumer under `container_supervisor.py`.

- `MSG91_AUTH_KEY`: MSG91 API auth key (secret).
- `MSG91_SMS_TEMPLATE_ID`: active MSG91 Flow template ID mapped to your approved Indian DLT template.
- `NOTIFICATION_POLL_INTERVAL`: worker polling interval in seconds (default `15`, minimum `5`).
- `NOTIFICATION_BATCH_LIMIT`: maximum deliveries processed per poll (default `50`).

For MSG91, create an SMS Flow template with three variables in this order: `VAR1` = order ID, `VAR2` = current status, `VAR3` = order total. Map it to your approved DLT template and sender ID in India. Never commit API keys or tokens.

### SMS worker deployment

- **Docker deployment:** `main/Dockerfile` uses `container_supervisor.py` to run the SMS notification worker and Gunicorn together. Both processes share the same environment and database. If either exits, the container exits so the platform can restart it.
- **Native Render / Procfile deployment:** `main/Procfile` starts Gunicorn only. To actually send queued SMS, create a separate Render Background Worker with root directory `main`, the same build/dependencies and `DATABASE_URL`, plus `MSG91_AUTH_KEY`, `MSG91_SMS_TEMPLATE_ID`, `ORDER_NOTIFICATION_COUNTRY_CODE=91`, and `SKIP_DJANGO_STARTUP_TASKS=1`. Use start command: `python manage.py process_notifications --loop --interval 15 --limit 50`. Do not assume queued SMS are delivered if only the Procfile web service is running.

The worker retries transient SMS failures with increasing delays, up to six attempts. Check Django Admin → Notification Deliveries after a real test order.

For Docker Compose, copy the root `.env.example` to `.env`, configure provider credentials, then rebuild and recreate the app:

```bash
docker compose up -d --build --force-recreate main
docker compose logs -f main
```

Look for both `Starting notification worker` and `Starting Gunicorn web server` in the logs. After a test order, check Django Admin → Notification Deliveries. Pending rows should be processed; successful provider requests become Sent, while provider errors remain visible in Last error and are retried.

The worker retries SMS provider failures with increasing delays, up to six attempts. SMS updates are enabled by default at checkout and customers can opt out. MSG91 requires an active template mapped to the approved DLT template and sender ID in India.

