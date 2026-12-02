# Deployment guide

Two ways to run the system. Pick the one that matches your situation.

## A. Demo on your laptop (for the presentation)

1. Run the server with waitress, which handles many users better than `runserver`:
   `$env:DJANGO_SETTINGS_MODULE="config.settings.development"` then
   `.\venv\Scripts\python.exe -m waitress --threads=16 --port=8000 config.wsgi:application`
2. In a second terminal, keep the background jobs running:
   `.\venv\Scripts\python.exe manage.py expire_orders --loop 60`
   and in a third: `.\venv\Scripts\python.exe manage.py expire_payments --loop 30`
3. For a live M-Pesa test, expose the server with a tunnel (ngrok) and put its address in
   `DARAJA_CALLBACK_BASE_URL` and `DJANGO_ALLOWED_HOSTS`. See `LIVE-TEST.md`.

## B. A Linux server (Ubuntu 22.04 or newer, with a domain name)

Replace `cafeteria.example.com` everywhere with your domain.

1. Install packages:
   `sudo apt update && sudo apt install -y python3-venv python3-dev libmariadb-dev build-essential mariadb-server nginx certbot python3-certbot-nginx git`
2. Create the database and a user with a **new** strong password:
   `sudo mariadb`, then
   `CREATE DATABASE cafeteria_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;`
   `CREATE USER 'cafeteria_user'@'localhost' IDENTIFIED BY 'NEW-STRONG-PASSWORD';`
   `GRANT ALL ON cafeteria_db.* TO 'cafeteria_user'@'localhost'; FLUSH PRIVILEGES;`
3. Create a service user and get the code:
   `sudo adduser --system --group --home /srv/cafeteria cafeteria`
   then clone the repository into `/srv/cafeteria` (as that user).
4. Make the virtual environment:
   `python3 -m venv venv && ./venv/bin/pip install -r requirements.txt mysqlclient`
5. Create `/srv/cafeteria/.env` from `.env.example`. Use **new** values for the secret key and the
   database password. Set `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `DJANGO_CSRF_TRUSTED_ORIGINS`
   and `TRUST_X_FORWARDED_FOR=true`. Protect it: `chmod 600 .env`.
6. Prepare Django:
   `export DJANGO_SETTINGS_MODULE=config.settings.production`
   `./venv/bin/python manage.py migrate`
   `./venv/bin/python manage.py createcachetable`
   `./venv/bin/python manage.py collectstatic --noinput`
   `./venv/bin/python manage.py createsuperuser`
7. Check the settings: `./venv/bin/python manage.py check --deploy`
8. Install the services:
   `sudo cp deploy/cafeteria-*.service /etc/systemd/system/`
   `sudo systemctl daemon-reload`
   `sudo systemctl enable --now cafeteria-web cafeteria-expire-orders cafeteria-expire-payments`
9. Install nginx and HTTPS:
   `sudo cp deploy/nginx-cafeteria.conf /etc/nginx/sites-available/cafeteria`
   `sudo ln -s /etc/nginx/sites-available/cafeteria /etc/nginx/sites-enabled/`
   `sudo certbot --nginx -d cafeteria.example.com`
   `sudo nginx -t && sudo systemctl reload nginx`
10. Set `DJANGO_HSTS_SECONDS=3600` once HTTPS works, then restart: `sudo systemctl restart cafeteria-web`.
11. Payments: set `DARAJA_CALLBACK_BASE_URL=https://cafeteria.example.com`, and in the Paystack dashboard set
    the webhook to `https://cafeteria.example.com/api/payments/card/webhook/`. Switch Daraja to
    production only after Safaricom approves your go-live.

## Before going live: checklist

* New secret key, new database password, new admin password (the old `onyii123` was exposed).
* `.env` is not in git (`git ls-files .env` prints nothing).
* `check --deploy` shows no warnings you cannot explain.
* `DEBUG` is off (`production.py` forces it).
* Backups: `mysqldump cafeteria_db > backup.sql` on a schedule (cron).
* Daraja and Paystack keys are production keys, not sandbox.

## Known limits

Refunds are handled manually by the manager. There is no email verification. Counters for rate limits
are shared through the database cache; this is correct for one server but not for several.
