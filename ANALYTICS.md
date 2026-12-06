# Visitor, product & security analytics  (Admin > Analytics)

## Deploy
```bash
python3 manage.py migrate            # analytics tables + new "view_visitor_ips" permission
python3 manage.py collectstatic --noinput
# restart the web server, the Celery worker AND Celery beat (nightly clean-up + IP lookups)
```
Server `.env` (optional):
```
TRUSTED_PROXIES=127.0.0.1,::1      # proxies allowed to send X-Forwarded-For (nginx on the same machine)
TERMS_VERSION=2026-11              # stored with every order; change when your terms change
```
nginx must pass the client address:
```
proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
proxy_set_header X-Real-IP $remote_addr;
```
If `RATELIMIT_IP_META_KEY` is set in `.env`, remove it: the default now uses the same
trusted-proxy logic, so rate limits apply per visitor instead of per nginx.

## What is recorded
| Table | Contents |
|---|---|
| VisitorSession | IP, visitor id (cookie), session id, country/region/city/lat/lon/timezone, device, browser, OS, language, referrer, traffic source, UTM, landing/exit page, started / last activity / ended, duration, pages, returning |
| PageView | session, visitor, URL, title, referrer, previous page, entered/exited, time spent, entry/exit |
| ProductEvent | product, variant (SKU, size, colour, price), visitor, session, IP, event (view, click, variant view, time, add to cart, wishlist, checkout, purchase), time |
| VisitorLocation | cached IP lookups: country, region, city, lat/lon, timezone, network |
| ActivityLog | signup, login, failed login, logout, password change, add to cart, wishlist, order placed: IP, proxy chain, device, browser, OS, language, approx. location, visitor/session, risk flags |
| OrderAudit | per order: IP, device, browser, OS, language, location, payment, total, shipping city, terms version, risk flags |

Bots, staff (optional), browsers sending Do-Not-Track / GPC, admin/API/static URLs and fetched
partials are not counted as visits. Time on page and product comes from `analytics/sz-analytics.js`
(sendBeacon, first-party, no third-party trackers).

**MAC address: not possible.** Browsers never send a device's MAC address to websites (it doesn't
leave the local network). The visitor-id cookie, user agent and IP are recorded instead.

## Reports
Visitors (KPIs, traffic line chart, device / source pies, browsers, OS, languages), Products (funnel,
most-viewed bar chart, trending, all products with views / unique / clicks / time / cart / wishlist /
checkout / purchases / conversion, variants, least viewed), Pages (top / low pages, landing, exit,
navigation paths), Locations (map, countries, regions, cities, local vs international), IP history,
Activity & security, Order audit. Every page has date range + day/week/month/year grouping,
**CSV** export and **PDF / print** (opens the browser's print dialog: choose "Save as PDF").

## Access & privacy
* Reports: `view_dashboard`. IP history, activity log, order audit: new **view_visitor_ips** permission
  (Administrator role and superusers). Others see masked IPs (`1.2.x.x`). IP views/exports are logged.
* Forwarded headers are only trusted from `TRUSTED_PROXIES`; spoofed `X-Forwarded-For` is ignored.
* Analytics > Privacy: store full or masked IPs, mask after N days (default 90), delete visits after
  N days (395), delete activity / order audits after N days (730), IP lookup provider, home country,
  exclude staff, respect DNT. Nightly task applies them; "Erase" removes one customer's / IP's data.
* IP locations are approximate (often the provider's city). Never use them as an address.
* Update your privacy policy: say you record IP, device and pages visited for analytics and fraud
  prevention, how long, and how customers can ask for deletion.

## Tests
`python manage.py test analytics` (16 tests).
