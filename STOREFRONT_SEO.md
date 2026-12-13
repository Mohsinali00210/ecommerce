# Storefront, free shipping & SEO

## After uploading
```bash
pip install -r requirements.txt
python manage.py migrate        # adds shipping settings, home features (seeded with your 4 tiles), SEO tables
```
`.env` must have your real domain: `SITE_URL=https://shanzee.com`. Sitemap, feed, canonical links and webhook links all use it.

## What's new in the admin panel
| Page | Where | Who |
|---|---|---|
| Home page features | Marketing → Home page features | view: catalog roles, edit: `manage_marketing` |
| SEO & search engines | Marketing → SEO & search engines | `manage_marketing` |
| Shipping rules | System → Store settings → Shipping | `manage_settings` |
| Webhook URL edit | Shipping → Courier settings → credential → Edit | `manage_shipping` |

### Free shipping
Store settings → Shipping: **free shipping from Rs 3,500** (after discounts) and **max shipping Rs 450 per order** (0 = no cap).
The same rule (adminpanel/shipping.py) is used by the cart, checkout, **order placement on the server**, product page, quick view,
the home tile (`{threshold}`) and the Google feed. Before this the cart only *displayed* a 3,500 goal; it was never applied.

### Webhook URL
Each courier credential has an editable **Webhook token** (16-64 letters/digits/-/_) with a live preview, a copy button and "New token".
Empty = keep the current one. Optional per-courier **Webhook site address** overrides SITE_URL in the link.

## Public SEO URLs
| URL | Purpose |
|---|---|
| `/sitemap.xml` | index → `/sitemap-pages.xml`, `-products`, `-categories`, `-blog` |
| `/robots.txt` | blocks admin, account, cart, checkout, filter URLs; points to the sitemap |
| `/feeds/google-merchant.xml` | Google Merchant Center product feed (products with a photo) |
| `/<indexnow-key>.txt` | IndexNow key file |

Every storefront page now gets: a unique `<title>`, meta description, canonical link, robots tag, Open Graph + Twitter tags,
and JSON-LD (Organization + WebSite search box on home; Product with price, stock, shipping, returns and rating + breadcrumbs on
products; BlogPosting on posts). Search/filter pages and private pages are `noindex`.

---

## 1. Google Search Console
1. Go to search.google.com/search-console → **Add property** → **URL prefix** → `https://shanzee.com`.
2. Choose **HTML tag**, copy the tag, paste it (whole tag is fine) into *SEO → Google site verification*, **Save**, then click **Verify** in Google.
3. **Sitemaps** → enter `sitemap.xml` → Submit.
4. **URL inspection** → paste your home page → **Request indexing**. Repeat for 5-10 key products.
   (Domain-property verification via DNS TXT also works — add the TXT record at your domain registrar instead.)

## 2. Bing Webmaster Tools
Fastest: bing.com/webmasters → **Import from Google Search Console** (takes sites and sitemaps across).
Or add the site manually → **HTML Meta tag** → paste into *SEO → Bing site verification* → Save → Verify → submit `https://shanzee.com/sitemap.xml`.

## 3. IndexNow (instant indexing: Bing, Yandex, Seznam, Naver, Yep)
Turn on *SEO → IndexNow* and Save. Open the key file link on the page to check it loads. Then click **Send all pages to IndexNow** once.
From then on every new/changed product or blog post is sent automatically (same URL at most once per 10 min). Results appear in the Indexing log.

## 4. Google Indexing API (optional)
1. console.cloud.google.com → new project → enable **Web Search Indexing API**.
2. IAM → Service accounts → create one → Keys → **Add key → JSON** → download.
3. Search Console → Settings → Users and permissions → add the service account e-mail as **Owner**.
4. Paste the JSON into *SEO → Service account JSON key*, tick Google Indexing API, Save, click **Test Google key**.
Note: Google officially supports this API only for job-posting and live-stream pages and allows 200 URLs/day. For products the
sitemap + Search Console is the reliable route; treat this as a bonus.

## 5. Google listing (getting the shop onto Google)
**a) Google Business Profile** — your shop on Google Maps / Search with phone, hours, reviews.
business.google.com → add business "Shan Zee" → category e.g. *Clothing store* / *Online retailer* → if you have no walk-in shop,
choose **"I deliver goods and services to my customers"** and hide the address, set service area (Pakistan / cities) → verify
(postcard, phone or video) → add logo, cover photo, website `https://shanzee.com`, WhatsApp number, hours, products.
Ask happy customers for Google reviews (add the review link to the order-delivered email or WhatsApp).

**b) Google Merchant Center** — free product listings in Google Shopping, Images and Search.
1. merchants.google.com → create account, business name, country **Pakistan**, website `https://shanzee.com` → verify & claim the site
   (easiest: link the Search Console account you set up above).
2. Settings → **Shipping & returns**: add a Pakistan shipping service matching the shop (e.g. Rs 200, free over Rs 3,500, 2-5 days)
   and a **7-day return policy**. Add business phone and address.
3. Products → **Add products → Add from file → Enter a link to your file (scheduled fetch)** →
   `https://shanzee.com/feeds/google-merchant.xml`, daily. Currency PKR, language English.
4. Make sure the shop has visible **Contact, Return policy, Privacy policy and Terms** pages and correct prices — Merchant
   Center rejects stores without them. Fix any item issues it reports (usually photos or missing details).
5. Under **Growth → Manage programs** turn on **Free listings**.

**c) Fill in SEO → Business details** (logo, phone, address, social links) — this feeds Google's knowledge panel and rich results.
Check product pages with search.google.com/test/rich-results.

## Tips
- Give every product a clear name, a 150-300 word description and good photos; set Meta title/description in the product editor for top sellers.
- Write blog posts (styling guides, size guides) and link to products — they bring search traffic.
- Keep "Hide the whole site from search engines" **off** on the live shop.


---

# Phase 1 additions (December 2026)

| What | Where |
|---|---|
| **Store pages**: About us, Terms & Conditions, Shipping policy, Return & refund policy (+ your own pages) | Marketing → Store pages · public at `/about-us/`, `/terms-and-conditions/`, `/shipping-policy/`, `/return-policy/`, `/pages/<slug>/` |
| **Cookie banner** (Accept all / Necessary only / Choose). GA4 uses Consent Mode v2; Meta Pixel + Conversions API wait for marketing consent | Marketing → SEO & search engines → Cookie consent banner |
| **Share button** on product pages (WhatsApp, Facebook, Instagram, TikTok, Messenger, X, Pinterest, Telegram, e-mail, copy, phone share sheet) | — |
| **Social & shares report**: visits / orders / revenue per Facebook, Instagram, TikTok, WhatsApp…; shares → visits → carts → checkouts → orders per app and product | Analytics → Social & shares |
| **Sold count** from confirmed orders only (COD or paid; not cancelled / returned / failed) | Settings → Store settings → Product page |
| **Cloudflare Turnstile** spam protection + hidden honeypot on sign-up, contact, newsletter, guest checkout, reviews, questions, track-order verification | Settings → Store settings → Spam protection |
| **Guest orders**: "My Orders" works without an account (this browser, 6 months) | `/Orders/` |
| **Track order privacy**: strangers see status + delivery progress only; owners see everything; guests unlock with their phone / e-mail | `/track-order/` |
| **One address**: `www.shanzee.com` → `https://shanzee.com` (single 301), HSTS 1 year | `.env`: `CANONICAL_HOST`, `DJANGO_HSTS_SECONDS` |
| **Default share image** 1200×630 (`static/images/og-default.jpg`) when no share image is set | SEO → Social sharing |
| Single-category filters / old `?category=3` links → `/category/<slug>/` | — |

After deploying: `python manage.py migrate` (creates the pages and recalculates every product's sold count),
`python manage.py collectstatic`, then in Cloudflare create a Turnstile widget for `shanzee.com` and paste the keys.

# Phase 2 additions (December 2026): SEO fields, editor, keyword map, redirects

**Admin > Marketing**: *SEO editor*, *Keyword map*, *Redirects & broken links* (tabs also on the SEO settings page).
All pages need the `manage_marketing` permission.

## SEO fields
Products, categories, brands and blog posts now have: SEO title, meta description, focus keyword,
related keywords, social title/description/image, canonical address, *hide from search engines* (noindex)
and image alt text. Categories and brands also get an **intro text** shown above their products.

* **Empty = automatic.** Empty fields use the templates under *SEO editor > Automatic text*
  (placeholders `{name} {site_name} {suffix} {category} {brand} {price} {summary} {default_description}`).
  The automatic text is worked out when the page is shown and never saved, so a value typed by hand is
  never overwritten by a later edit, an import or a template change.
* **Category modal** (Catalogue > Categories): has an *SEO* section with a live Google preview.
* **Brands**: the *SEO* button on each row opens the full editor.
* **Product form**: the slug and SKU of an *existing* product no longer change when you rename it.
  New products still get them generated.
* `noindex` or a canonical that points elsewhere also drops the item from the sitemap.

## Per-item editor
*SEO editor > the sliders icon*: every field, a Google preview with counters, plain-language checks
(title length, focus keyword in title / description / address), alt text for every product photo, and
the address (slug). Changing the address adds a **301 redirect** from the old one automatically.

## Bulk editor + CSV
* Edit title / description / focus keyword / noindex for 50 rows at a time. Only the fields you changed are saved.
* **Export CSV** gives the format, including the automatic text for reference.
* **Import CSV** matches rows by `id`. A blank cell leaves the field as it is and `[clear]` empties it.
  *Check only* is ticked by default. Names, addresses and content are never changed by an import.
  Cells starting with `= + - @` are escaped on export (spreadsheet formula injection).

## Keyword map
Lists every focus keyword with the page that targets it, and warns about:
* the same focus keyword on several pages (keyword cannibalization),
* pages with the same title,
* the same hand-written description,
* pages with no focus keyword.

Only visible, indexable pages are counted. A CSV download is available.

## Redirects, 410 and the 404 log
* Changing a product / category / brand / post address creates a 301. Chains are collapsed (A→B→C becomes A→C),
  and moving back to an old address removes its redirect.
* Manual redirects: 301 / 302 / 410. Old addresses may include a query, e.g. `/search-products/?category=2`.
  CSV import (`old_path,new_path,status_code`) is there for moving from an old site.
* Redirects only apply when the address would otherwise be *page not found*, so they can never hide a live page.
  Query strings such as `utm_*` or `page` are carried over to the new address.
* A **deleted product answers 410 Gone** (with a noindex "no longer available" page and a search box),
  so Google drops it quickly.
* **Broken links people opened** are logged (address, visits, referring page). Use *Redirect* to fix one in a click.
  Bot noise (`.php`, WordPress probes, requests with no browser) is not stored. The log is capped at 5,000 addresses.

## Deploy
`python manage.py migrate` adds:
* products 0051 (SEO fields),
* UserPanel 0003 (blog SEO fields),
* storefront 0008 (Redirect, NotFoundLog, title templates).

No existing title, description, URL or content changes. Pages look exactly as before until you fill a field in.

---

# Phase 3 additions (December 2026): technical SEO

## robots.txt
* Blocks admin, accounts, APIs, cart, checkout, wishlist, customer pages, the old duplicate `/web` shop pages,
  quick-view pop-ups, internal search results (`?q=`) and sort / price / option filter combinations.
* Never blocks `/static/` or `/media/` (Google needs CSS, JS and images to render the pages).
* Explicitly allows `/webget_cat/` and `/api/topbar/`: the header menu is loaded with JavaScript and Google
  must be able to load it to see the category links.

## Sitemaps
* `/sitemap.xml` is an index; each section is split into files of 5,000 addresses (`?p=2`...) as the catalogue grows.
* Product entries list up to 10 photos (`<image:image>`), category entries their image (Google Images).
* Built once and cached. Saving or deleting a product, photo, category, brand, blog post, store page or the SEO
  settings refreshes them on the next request; otherwise they are rebuilt every 6 hours.

## Canonicals and noindex
* Paginated listings point at themselves (`/category/lawn/?page=2`) and get "- Page 2" in the title.
  A page number past the end uses the real last page.
* Sort / price / colour filter combinations: `noindex, follow` (Google follows the product links but doesn't
  list the combinations).
* A draft / inactive / hidden product opened by its link is `noindex`.

## Structured data
* A product with variants is described as a **ProductGroup** with one Product per variant: its own SKU, URL
  (`/product/<slug>/<sku>/`), price (after the running promotion), stock and image, and `color` / `size` /
  `material` / `pattern` taken from the variant options. Simple products stay a single Product.
* Ratings only come from the shop's own published reviews.
* Check a product with Google's Rich Results Test after deploying: https://search.google.com/test/rich-results

## 404 page
* Shoppers get a shop-styled "We couldn't find that page" with a search box and the main categories
  (`noindex`). Bot probes (`.php`, WordPress...) and API calls still get the small plain answer.

## Broken links
* Admin > Marketing > SEO > **Broken links**: every public page is opened and each link and image is checked
  (shop pages must answer, /media/ and /static/ files must exist; other websites optional).
* Runs every Sunday at 02:23 (Celery beat), with **Check now**, or `python manage.py check_links [--external]`.
* Last 10 runs are kept; CSV export.

## Removed
* 13 unused "copy" templates and the unused `UserPanel/shanzee_ui_v2/` folder (none was loaded by any view;
  still in git history and in the backup).

## Deploy
`python manage.py migrate` adds storefront 0009 (LinkCheckRun). Restart Celery beat for the weekly check.

---

# Phase 4 additions (December 2026): images and speed

## WebP copies of every image
* Product photos, category images, brand logos, promotion banners, home slider pictures and blog images get
  WebP copies at 400, 800 and 1600 px wide (quality 80): turned upright (phone rotation), metadata (GPS, camera)
  removed, never enlarged.
* **The uploaded original is never changed or deleted.** Copies live next to it in an `_opt/` folder
  (`products/2026/12/_opt/photo-800.webp`) with a small `photo.json` holding the size, so nothing to back up
  and nothing to undo: delete the `_opt` folders and the shop shows the originals again.
* New uploads are processed automatically in the background (Celery; straight away if no worker is running).
* Existing images: `python manage.py optimize_images` (add `--dry-run` to count first). Safe to stop and run
  again; done images are skipped (`--force` redoes them).

## Pages use them
* Product cards: 800 px WebP with `srcset` (400/800/1600) and `sizes`, `loading="lazy"`, width/height
  (no layout shift).
* Product page: main photo 1600 px WebP with `fetchpriority="high"` (the LCP image), thumbnails 400 px,
  zoom / full screen / variant photos 1600 px. Quick view the same at 800 px.
* Home slider: first slide `fetchpriority="high"`, the others lazy. Category tiles and circles: small copies.
* Until an image has copies the original is shown, so nothing breaks before the command has run.
* Template tags for other pages: `<img src="{% img_src field 800 %}" {% img_attrs field sizes="..." %} alt="...">`.

## Lighter pages
* The 440-line style block in `base2.html` moved to `static/css/storefront-base.css` (cached by browsers
  instead of re-sent in every page).
* Font Awesome (a render-blocking stylesheet + icon fonts) removed from the shop: its 7 icons were swapped for
  the same Bootstrap Icons the rest of the shop uses.
* Header category menu (`/webget_cat/`, loaded by every page): cached on the server until a product or
  category changes, and 5 minutes in the browser.
* Database indexes for the listing filters (deleted / active / status), best sellers and new arrivals.

## Static files with long cache times
With `DJANGO_DEBUG=False`, static files get the content hash in their name (`storefront-base.62db9054.css`),
so they can be cached for a year and every deploy still loads the new files. Run `collectstatic` on every
deploy (missing files fall back to the plain name instead of an error). Add to the nginx site:

```nginx
location /static/ {
    alias /path/to/shanzeeecommerce/staticfiles/;
    access_log off;
    expires 1y;
    add_header Cache-Control "public, max-age=31536000, immutable";
}
location /media/ {
    alias /path/to/shanzeeecommerce/media/;
    expires 30d;
    add_header Cache-Control "public, max-age=2592000";
}
gzip on;
gzip_types text/css application/javascript application/json image/svg+xml application/xml;
```
Set `STATIC_MANIFEST=0` in `.env` to switch hashed names off.

## Deploy
1. `python manage.py migrate` (products 0052: indexes; fast).
2. `python manage.py collectstatic --noinput`
3. `python manage.py optimize_images` (about 1 second per photo; run it in `screen`/`tmux` for big catalogues).
4. Add the nginx block above and `nginx -s reload`.
5. Measure: PageSpeed Insights (https://pagespeed.web.dev/) on the home, a category and a product page,
   mobile tab, before and after.

---

# Phase 5 additions (December 2026): content and on-page

## Headings
* One `<h1>` per page. Home slider: only the first slide's title is the `<h1>`; the others are `<h2>` with
  the same look. Empty-result messages and blog cards use `<h2>` instead of skipping levels.

## Breadcrumbs
* `{% breadcrumbs %}` (storefront_tags) shows the trail on product, category, brand, shop, blog, blog post,
  Best Deals, Contact, store pages and the Privacy Policy.
* The visible trail and the BreadcrumbList schema come from the same list (`seo.breadcrumb_items`), so they
  always match. Category trails include parent categories (Home › Women › Lawn › Product). The product uses
  its deepest visible category; the Product schema's `category` uses the same one.

## Internal links
* Product page: the category name above the title links to the category; "Related Products" now shows up
  to 8 items (same brand first, then the rest of the category), with a "More from {category}" button.
* Category pages: links to visible sub-categories under the intro text.
* Blog post: "Shop the story" shows up to 4 products matching the post's focus keyword, related keywords or
  tags (best sellers when nothing matches), plus "Shop by category" links in the sidebar.
* Blog content supports `## Heading`, `- list`, `**bold**` and links `[lawn suits](/category/lawn/)`.
  Plain text shows exactly as before. Anything else (HTML, scripts) is shown as text.

## Blog
* Author and date (`<time datetime>`), featured image alt text (SEO editor > Blog posts > image alt; falls back
  to the title), WebP images, BlogPosting schema with datePublished / dateModified / author. Posts saved as
  "published" always get a publish date. The blog admin has an SEO button per post and a formatting hint.

## Fixed along the way
* "Shop the Edit" / "Shop Sale" buttons on the home page linked to `products:shop` (a dead link).
* The floating WhatsApp button pointed to the placeholder `wa.me/10000000000` on 12 pages. It now uses the
  phone in Marketing > SEO > Business details (`0300-1234567` → `wa.me/923001234567`) and is hidden when no
  phone is set. **Fill in that phone number.**
* Blog admin: the Edit button broke for any post containing an apostrophe; titles are now escaped.
* Blog pages no longer crash when a post has no picture.

## Deploy
No migrations. `collectstatic` (storefront-base.css changed).

---

# Phase 6 additions (December 2026): forms and spam

## One set of rules for every form (`adminpanel/validation.py`)
| Field | Rule |
|---|---|
| Mobile | Pakistani mobile only. `0300-1234567`, `0300 1234567`, `+92 300 1234567`, `923001234567` are all accepted and saved as `03001234567`. |
| Names | 2–100 characters; letters in any script (Urdu names work), spaces, `. ' -`; no digits or links. |
| Email | Valid format, at most 254 characters, saved in lower case. |
| City / postal code | City name; postal code 5 digits (`54000`). |
| Free text | Length limits, control characters removed, at most 0–3 links depending on the form. |

| Form | Limits |
|---|---|
| Contact | subject 3–200, message 10–5000; errors now show **under each field**, typed values kept |
| Review | 10–2000 characters, 1 link |
| Question | 5–1000 characters, 1 link |
| Checkout address | name, mobile, address 5–255, city, postal code; errors shown under each field |
| Sign-up (pop-up and page) | name, email, mobile as above + Django's password rules (8+ characters, not common, not all digits, not like the name/email) |

## Spam
* Hidden trap field (Phase 1) + **minimum fill time**: every form with `{% turnstile %}` carries a signed
  time stamp; a form sent back within 3 seconds, or with a forged stamp, is refused with a friendly message.
* Cloudflare Turnstile (Phase 1), on/off per form in Admin > Settings > Spam protection.
* Rate limits: contact 5/h per IP, newsletter 10/h, sign-up 10/h, track-order check 10/15 min, review and
  question 10/h per account, and new: **placing an order 30/h and adding an address 60/h** (per account when
  signed in, per IP for guests; generous because mobile networks share IPs). Over the limit = a clear
  "Too many attempts" message (HTTP 429).

## Fixed along the way
* Sign-up without a mobile number saved `""`. The column is unique, so the second person to skip it got an
  error. It now saves "no number".
* The sign-up page (`/accounts/register/`) did not check the email format or password strength. It now
  uses the same rules as the pop-up.
* Guests changing their default address caused an error.
* Review / question with a malformed product id caused a server error; deleted products can't be reviewed.
* The old `/web` storefront: its review API now has the same spam check and limits, and its contact
  form forwards to the main Contact page.

## Deploy
No migrations. Existing addresses and phone numbers are not changed; the rules apply when something is
saved.

---

# Phase 7 additions (December 2026): SEO dashboard and integrations

## Marketing › SEO dashboard (`/Adminpanel/Storefront/seo/dashboard/`)
One page with:
* **SEO health score** and a **to-do list** sorted by importance (Now / Soon / Later), each with a "Fix" link.
* **Pages Google may index**: products, categories, brands, blog posts and store pages that are visible,
  not hidden and not pointing their canonical elsewhere.
* **Titles, descriptions, keywords** per type: how many have their own title / description, and how many
  have short titles, titles too long for Google, short descriptions, no focus keyword, or the focus keyword
  missing from the title (with an example to open).
* **Images**: product photos using the product name as alt text, visible products without a photo, category
  and blog pictures without alt text.
* **Broken links / 404s** (last link check, unresolved 404 log), **sitemaps** (item count per section,
  errors), **instant indexing log** (IndexNow / Google, last 7 days).
* **Google Merchant feed vs. the shop**: products where Google would see a different price or stock than a
  shopper. Covers promotions with a minimum quantity (the feed shows the sale price, one item costs full
  price), variant prices that differ from the product price, and stock that disagrees with the variants.
  Google suspends listings for these mismatches.
* **GA4** status (Consent Mode v2 from Phase 1: no analytics cookies until the visitor accepts).
The audit is cached for 10 minutes; "Re-check now" runs it again.

## Google Search Console API (optional)
1. Settings: paste the **service account JSON key** (the same key the Google Indexing API uses).
2. Search Console › Settings › Users and permissions › Add user: the service account e-mail
   (`…@….iam.gserviceaccount.com`), permission **Restricted**.
3. Settings: **Search Console property** = `sc-domain:shanzee.com` (domain property) or
   `https://shanzee.com/` (URL-prefix property), exactly as Search Console shows it.
4. Dashboard › Google Search Console › **Fetch now**. After that it refreshes daily at 06:17 (Celery beat).

The dashboard then shows clicks, impressions, CTR and position for the last 28 days with data (Google is 3 days
behind), top pages, top searches, pages **almost on page 1** (position 4–15 with 50+ impressions: improve these
first) and pages with a high position but few clicks (rewrite their title / description).
Errors are explained in plain words (e.g. "add the service account e-mail as a user of this property").

## Deploy
`python manage.py migrate` (storefront 0010: Search Console report table + property field). Restart Celery
beat for the daily Search Console download.
