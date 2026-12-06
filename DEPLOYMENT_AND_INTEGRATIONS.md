# Deployment, server change & integrations

Paths below assume Ubuntu 24.04, the project in `/var/www/shanzeeecommerce`, a virtualenv in
`/var/www/venv`, PostgreSQL + Redis on the same server, nginx in front. Adjust names to yours.

---------------------------------------------------------------------------------------------
## A. Update the current server (this release)
```bash
cd /var/www/shanzeeecommerce
# upload / git pull the new code (whole project, NOT .env, media/, private_media/, backups/)
/var/www/venv/bin/pip install -r requirements.txt     # nothing new, safe to run
/var/www/venv/bin/python manage.py migrate
/var/www/venv/bin/python manage.py collectstatic --noinput
/var/www/venv/bin/python manage.py check --deploy
sudo systemctl restart shanzee-web shanzee-celery shanzee-beat
```
In `.env`: **delete** any `RATELIMIT_IP_META_KEY=` line, add `TRUSTED_PROXIES=127.0.0.1,::1` and
`TERMS_VERSION=2026-11`. Run `makemigrations` only on your PC, never on the server.

---------------------------------------------------------------------------------------------
## B. Moving to a new server
### 1. Prepare the new server
```bash
sudo apt update && sudo apt install -y python3-venv python3-full python3-dev build-essential \
     postgresql redis-server nginx certbot python3-certbot-nginx git
sudo -u postgres createuser shanzee --pwprompt
sudo -u postgres createdb ecommerce -O shanzee
python3 -m venv /var/www/venv
```
### 2. Copy code, settings and files from the old server
```bash
# on the OLD server
sudo -u postgres pg_dump -Fc ecommerce > /tmp/ecommerce.dump
rsync -a /var/www/shanzeeecommerce/ newserver:/var/www/shanzeeecommerce/ \
      --exclude staticfiles --exclude '__pycache__'          # includes .env, media/, private_media/, backups/
scp /tmp/ecommerce.dump newserver:/tmp/
```
Copy `.env` **unchanged**. It holds `DJANGO_SECRET_KEY` and `COURIER_ENCRYPTION_KEY`: with a
different key, saved courier, payment, Meta and Google keys can't be decrypted and must be re-entered.
### 3. Restore and start (new server)
```bash
sudo -u postgres pg_restore -d ecommerce --no-owner --role=shanzee /tmp/ecommerce.dump
cd /var/www/shanzeeecommerce
/var/www/venv/bin/pip install -r requirements.txt
/var/www/venv/bin/python manage.py migrate
/var/www/venv/bin/python manage.py collectstatic --noinput
sudo chown -R www-data:www-data media private_media backups logs
```
(Alternative: Admin > System > Backups > download on the old server, upload + restore on the new one.)

### 4. systemd services  (`/etc/systemd/system/`)
`shanzee-web.service` (daphne: the site uses websockets for chat)
```ini
[Unit]
Description=Shan Zee web
After=network.target postgresql.service redis-server.service
[Service]
User=www-data
WorkingDirectory=/var/www/shanzeeecommerce
EnvironmentFile=/var/www/shanzeeecommerce/.env
ExecStart=/var/www/venv/bin/daphne -b 127.0.0.1 -p 8000 shanzeeecommerce.asgi:application
Restart=always
[Install]
WantedBy=multi-user.target
```
`shanzee-celery.service`: same, with
`ExecStart=/var/www/venv/bin/celery -A shanzeeecommerce worker -l info --concurrency 2`
`shanzee-beat.service`: same, with
`ExecStart=/var/www/venv/bin/celery -A shanzeeecommerce beat -l info --schedule /var/www/shanzeeecommerce/logs/celerybeat-schedule`
```bash
sudo systemctl daemon-reload && sudo systemctl enable --now shanzee-web shanzee-celery shanzee-beat
```
Beat runs: payment expiry, courier tracking, backups, analytics clean-up (also deletes unused guest accounts).

### 5. nginx  (`/etc/nginx/sites-available/shanzee`)
```nginx
server {
    server_name shanzee.com www.shanzee.com;
    client_max_body_size 60M;

    gzip on; gzip_comp_level 5; gzip_min_length 1024;
    gzip_types text/css application/javascript application/json image/svg+xml application/xml text/xml;

    location /static/ { alias /var/www/shanzeeecommerce/staticfiles/;
                        expires 30d; add_header Cache-Control "public"; access_log off; }
    location /media/  { alias /var/www/shanzeeecommerce/media/; expires 30d; access_log off; }
    # never serve private_media/ or backups/

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Upgrade $http_upgrade;          # chat websockets
        proxy_set_header Connection "upgrade";
        proxy_read_timeout 120s;
    }
}
```
```bash
sudo ln -s /etc/nginx/sites-available/shanzee /etc/nginx/sites-enabled/ && sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d shanzee.com -d www.shanzee.com      # free HTTPS, renews itself
```
`.env` for HTTPS behind nginx: `DJANGO_DEBUG=False`, `SITE_URL=https://shanzee.com`,
`DJANGO_ALLOWED_HOSTS=shanzee.com,www.shanzee.com`, `DJANGO_CSRF_TRUSTED_ORIGINS=https://shanzee.com,https://www.shanzee.com`.
Django must know requests arrived over HTTPS: keep `SECURE_PROXY_SSL_HEADER` (X-Forwarded-Proto) as in settings.

### 6. Switch DNS and check
1. Lower the DNS TTL a day before. Point the `A` record (and `www`) to the new IP.
2. Check: home page, product page, add to cart signed out (guest), a COD order, admin login,
   Payments > Logs, `https://shanzee.com/sitemap.xml`, `/feeds/google-merchant.xml`, chat.
3. Update webhook URLs if the domain changed (Safepay / JazzCash / Stripe / Leopards). Same domain: nothing to do.
4. Keep the old server for a week, then cancel.

---------------------------------------------------------------------------------------------
## C. Integrations (in this order)
### 1. Site address (everything else depends on it)
Admin > Storefront > SEO: **Public site address** = `https://shanzee.com`, business phone, e-mail and
address (used in the privacy policy and Google results). Sitemap, feed and schema links use it.

### 2. Google Search Console (indexing)
1. search.google.com/search-console > Add property > **URL prefix** `https://shanzee.com/`.
2. Verify with **HTML tag**: paste the tag in SEO settings > Google verification, save, click Verify.
3. Sitemaps > submit `https://shanzee.com/sitemap.xml`.
   It lists every public product, category (with products), blog post and page. New products
   appear **automatically**; Google re-reads the sitemap on its own (Google removed sitemap
   "pings"), and IndexNow (SEO settings) tells Bing within minutes.
4. URL inspection > a new product URL > *Request indexing* to speed up important launches.
5. Enhancements > *Merchant listings* / *Product snippets*: shows any Product-schema problems.

### 3. GA4
1. analytics.google.com > Admin > Create property (time zone Pakistan, currency PKR) > Web stream
   `https://shanzee.com` > copy the **Measurement ID** `G-XXXXXXX`.
2. Paste it in SEO settings > Google Analytics ID, save.
3. Sent automatically: page views, `view_item`, `add_to_cart`, `begin_checkout`, `purchase`
   (with `transaction_id` = order number, value in PKR).
4. GA4 > Admin > Events: mark **purchase** as a *key event*. Reports > Monetisation shows sales.
5. Link GA4 to Search Console and Google Merchant Center (GA4 Admin > Product links).

### 4. Google Merchant Center (free listings / Shopping)
1. merchants.google.com > set up business, verify and claim `shanzee.com` (Search Console verification works).
2. Settings > Data sources > Add product source > *file from a link*: `https://shanzee.com/feeds/google-merchant.xml`, daily.
   (Or the Merchant API: SEO settings > Merchant API; use one or the other.)
3. Settings > Shipping and returns: shipping rates matching your tariff (Rs 160–250 + extra), 7-day returns.
4. Growth > Manage programs > **Free listings** on. Fix anything under Products > Needs attention.

### 5. Meta Pixel + Conversions API
Admin > Storefront > Meta Pixel (steps on that page). All five events go from the browser **and**
the server with the same event id: PageView, ViewContent, AddToCart, InitiateCheckout, Purchase.
Check Events Manager > Test events shows *Browser + Server, Deduplicated*, then clear the test code.

### 6. Payments, couriers
Admin > Payment gateways (sandbox first, *Test connection*, test order), Shipping > Courier
settings (Leopards keys, pickup address), Shipping rates (check the Leopards tariff and set the
extra-per-500 g charges).

---------------------------------------------------------------------------------------------
## D. Guest checkout
Store settings > *Guest checkout* (on). A signed-out visitor who adds to cart gets a guest account
for that browser; at checkout they give name, phone, address and optionally an e-mail (order
confirmation + private tracking link). If the e-mail belongs to an account they are asked to sign
in; signing in moves their cart over. Guests show in Customers with no password; "forgot password"
with their e-mail turns them into a normal account. Unused guest accounts are deleted after 30 days.

## E. Performance (done + next)
Done: gzip responses, preconnect to font / CDN hosts, lazy product images, emails / courier /
payment / Meta / indexing work in Celery, IP lookups cached, Redis cache.
Next (server): the nginx block above (gzip + 30-day static caching + HTTP/2 via certbot), Redis
enabled (`REDIS_URL`), 2+ CPU cores. Measure with PageSpeed Insights on a product page; the largest
remaining cost is six web-font families loaded on every page (a design choice: drop unused ones).
