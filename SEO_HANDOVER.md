# Shan Zee: SEO overhaul handover (Phases 0–8, December 2026)

Branch: `seo-overhaul` (not committed or deployed yet). Details for each phase are in `STOREFRONT_SEO.md`.
No product URLs, names, categories or product content were changed. Every address change goes through the
SEO editor and adds a 301 redirect automatically.

---

## 1. Before you deploy (must do)

- [ ] **Back up the live database.** Admin › Backups, or on the server:
      `pg_dump -Fc ecommerce > shanzee-before-seo-$(date +%F).dump`.
      The local backup is only of code, media and `.env`: `D:/shanzee/backups-seo-20261206-144517`.
- [ ] **Rotate leaked secrets.** The old admin password `Today@123` and the SMTP password were in templates
      and `.env.example`. They have been removed from the files, but they are still in the git history and
      on the remote. Change both passwords now.
- [ ] Review the drafted texts of About, Terms, Shipping and Return policy (Admin › Marketing › Store pages).

## 2. Deploy runbook

```bash
git pull                      # branch seo-overhaul (or after merging into main)
pip install -r requirements.txt
python manage.py migrate      # see the list below
python manage.py collectstatic --noinput
python manage.py optimize_images          # WebP copies of existing photos (≈1 s per photo; use screen/tmux)
sudo systemctl restart gunicorn celery celerybeat   # names as on your server
```

Migrations added (all additive, no data removed):

| Migration | What it does |
|---|---|
| adminpanel 0006 | sold-count and Turnstile settings |
| analytics 0002 | share links, social network on visits / orders |
| products 0050 | recalculates every product's "sold" count from real orders |
| products 0051 | SEO fields on products, categories, brands |
| products 0052 | database indexes for listing pages |
| UserPanel 0003 | SEO fields on blog posts |
| storefront 0006–0010 | cookie banner, store pages (+ seeds the 4 pages), redirects, 404 log, templates, link checker, Search Console |

`.env` on the server:
```
CANONICAL_HOST=shanzee.com
CANONICAL_HOST_REDIRECT=1
DJANGO_HSTS_SECONDS=31536000
```
Add the nginx static/media cache block from `STOREFRONT_SEO.md` › Phase 4 and run `nginx -s reload`.

## 3. Settings to fill in after deploy (Admin panel)

- [ ] Marketing › SEO & search engines: **public site address** `https://shanzee.com`, logo, share image,
      **business phone** (also used for the WhatsApp button, which stays hidden until it is set), address.
- [ ] Settings › Spam protection: create a **Cloudflare Turnstile** widget for `shanzee.com`
      (dash.cloudflare.com › Turnstile), paste the site key + secret key, tick the forms to protect.
- [ ] Marketing › SEO editor › Automatic text: check the title / description templates.
- [ ] Marketing › SEO editor: focus keyword + description for each **category** first (they rank for the
      broad searches), then best-selling products.
- [ ] GA4 measurement ID (if you use GA4), IndexNow on.

## 4. Things only you can do

### Google Search Console
1. https://search.google.com/search-console › Add property › **Domain** › `shanzee.com` › add the TXT
   record at your DNS provider (or URL-prefix property + paste the HTML tag in SEO settings).
2. Sitemaps › submit `https://shanzee.com/sitemap.xml`.
3. Settings › Users and permissions › add the **service account e-mail** as *Restricted*; put
   `sc-domain:shanzee.com` in SEO settings › Search Console property. The SEO dashboard then shows clicks.
4. After 1–2 weeks: Pages › "Crawled – currently not indexed" / "Discovered – not indexed". Usually thin or
   duplicate pages: give those products a real description and their own title (SEO editor).
5. URL inspection › "Request indexing" for the home page and top categories after launch.

### Bing Webmaster Tools
https://www.bing.com/webmasters › **Import from Google Search Console** (one click), then check the sitemap
was imported. IndexNow (already built in) tells Bing about every change within minutes.

### Google Merchant Center (free product listings)
1. https://merchants.google.com › create the account, business info, verify + claim `shanzee.com`.
2. Shipping (Pakistan, your rates) and return policy (link `https://shanzee.com/return-policy/`).
3. Products › Feeds › add `https://shanzee.com/feeds/google-merchant.xml` (scheduled fetch, daily).
4. Fix anything the SEO dashboard lists under "Google Merchant feed vs. the shop" first: Google
   suspends listings whose price or stock disagree with the site.

### Backlinks (ethical outreach, no paid links / link farms)
Track progress in `docs/backlinks_tracker.csv`. Aim for 2–4 good links a month.
1. **Local directories and maps**: Google Business Profile (if you have a pickup point / office), Bing
   Places, Pakistani business directories that are real (no "submit to 500 directories" services).
2. **Fashion & beauty bloggers / Instagram & TikTok creators in Pakistan**: send a product for an honest
   review. Ask for a link to the product or category page. Mark sponsored posts as sponsored (`rel="sponsored"`).
3. **Brand mentions**: search your brand name; where someone mentions Shan Zee without a link, ask politely
   for one.
4. **Useful content**: blog guides (fabric care, size guides, Eid / wedding season edits) that others want to
   link to; link from each guide to the right category (the blog already shows "Shop the story").
5. **Suppliers / brands you stock**: ask for a "where to buy" link.

## 5. Manual checks before announcing (phone + desktop)

Test on a real Android phone (Chrome) and a desktop browser, signed out and signed in:

- [ ] Home: slider, category strip, product cards (images sharp, no layout jump), cookie banner buttons work.
- [ ] Category page: breadcrumb, intro text, sub-category pills, filters, page 2 → address has `?page=2`.
- [ ] Product page: breadcrumb, photos + zoom, variant switch changes price/photo, sold count, share button
      (WhatsApp, Facebook, copy link), related products + "More from …".
- [ ] Cart → checkout as **guest**: wrong phone shows an error under the field; order placed; "My orders"
      shows it on that browser; order tracking shows limited info and unlocks with the phone number.
- [ ] Contact form: empty / wrong fields show errors under each field; a real message arrives in Admin.
- [ ] Review + question on a delivered product; sign-up pop-up with `0300-1234567`.
- [ ] Old links: an old product address after an SEO-editor address change → lands on the new page.
- [ ] `https://www.shanzee.com/…` → `https://shanzee.com/…`; `http://` → `https://`.
- [ ] Share a product link on WhatsApp: preview shows the photo, name and price.
- [ ] PageSpeed Insights (mobile) for home, a category, a product: note the scores
      (https://pagespeed.web.dev/).
- [ ] Rich Results Test (https://search.google.com/test/rich-results) on a product and a blog post: Product /
      ProductGroup, BreadcrumbList, BlogPosting found, no errors.

## 6. Completed / pending

| Requirement | Status | Where |
|---|---|---|
| Backup first | ✅ code + media + .env backed up · ⚠️ live DB: you (step 1) | — |
| Sitemap (index + sections, images), robots.txt | ✅ | `/sitemap.xml`, `/robots.txt` |
| Privacy policy, terms, shipping, returns, about | ✅ (review the texts) | Admin › Store pages |
| Cookie consent banner (Consent Mode v2, Meta consent) | ✅ | SEO settings |
| Secrets off the front end | ✅ removed · ⚠️ rotate the passwords (step 1) | — |
| Social preview image | ✅ default 1200×630 + per item | SEO editor |
| Force HTTPS, one domain (shanzee.com), HSTS | ✅ (set `.env`) | — |
| Mobile-responsive user panel, page speed | ✅ WebP + srcset + lazy loading, CSS moved out, Font Awesome removed | Phase 4 |
| Meta titles & descriptions: automatic + overrides | ✅ | SEO editor, templates |
| Canonicals, noindex, structured data | ✅ Product/ProductGroup, Offer, Breadcrumb, BlogPosting, Organization | — |
| Image alt text | ✅ per photo, category, blog | SEO editor |
| Image compression / WebP, new + existing | ✅ (run `optimize_images` once) | Phase 4 |
| Broken links | ✅ weekly checker + 404 log + redirects | SEO › Redirects & 404s |
| Category slugs instead of `?category=` | ✅ (+ 301 from the old style) | — |
| SEO fields on categories (and brands, products, posts) | ✅ | category modal, SEO editor |
| Bulk SEO + CSV import/export | ✅ | SEO editor |
| Keyword map / cannibalization | ✅ | SEO › Keyword map |
| SEO dashboard with suggested fixes | ✅ | SEO › Dashboard |
| Search Console API, GA4, Merchant check, IndexNow, Bing | ✅ built · ⚠️ accounts / keys: you (section 4) | — |
| Blog SEO (author, date, alt, schema, links to shop) | ✅ | Phase 5 |
| Headings, breadcrumbs, internal links | ✅ | Phase 5 |
| Form validation, spam protection (Turnstile, honeypot, timing, rate limits) | ✅ · ⚠️ Turnstile keys: you | Phase 6 |
| Share button + social traffic analytics (FB, TikTok, Instagram…) incl. orders from shares | ✅ | Analytics › Social & shares |
| Guest orders without guest accounts, guest "My orders" | ✅ | Phase 1 |
| Order tracking: full / limited view | ✅ | Phase 1 |
| Accurate, public sold count | ✅ | Settings › Product page |
| Backlinks strategy | ✅ plan + tracker · ⚠️ outreach: you | section 4 |
| Manual mobile / desktop QA | ⚠️ you (section 5) | — |

### Known limits / later ideas
- Search Console data appears after the property is connected and Google has data (2–3 days delay).
- Sold counts include COD orders and paid online orders, and leave out cancelled, returned and failed orders.
- The old `/web` storefront is still reachable but blocked for search engines in `robots.txt`.
  Removing it completely is a separate clean-up.
- Product descriptions are the biggest remaining SEO lever: unique, helpful text (fabric, fit, care, occasion)
  for the top 50 products will do more than any technical change.
