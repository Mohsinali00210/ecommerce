# Shan Zee Admin Panel: User Guide

For everyone who runs the shop: owners, managers, order, catalogue and support staff.
It walks through every menu in the order of the sidebar, explains what each setting does,
and ends with step-by-step daily workflows and a troubleshooting list.

**Address:** `https://shanzee.com/Adminpanel/` (sign in with your staff account).

---

## Contents
1. [Getting started](#1-getting-started): signing in, sessions, roles, the screen layout
2. [Overview](#2-overview): Dashboard, Reports, Analytics
3. [Sales](#3-sales): Orders, Return requests, Payments, Shipping, Withdrawals, Transactions, Payout settings, Payment gateways
4. [Catalog](#4-catalog): Products, Categories, Brands, Attributes, Inventory
5. [Marketing](#5-marketing): Promotions, Blog, Top bar, Home page features, SEO, Meta Pixel, Pictures, Wishlist, Wish to buy
6. [Customers & Support](#6-customers--support): Customers, Tickets, Product messages, Questions, Reviews
7. [System](#7-system): Store settings, Backups, Team & roles, Logs & audit
8. [Everyday workflows](#8-everyday-workflows)
9. [Troubleshooting](#9-troubleshooting)
10. [Glossary](#10-glossary)

---

## 1. Getting started

### 1.1 Signing in and staying signed in
* Sign in with your staff e-mail and password. Staff go straight to the Dashboard.
* **A countdown in the top bar** shows how long until you're signed out. Click it to extend.
* **Idle sign-out:** after 60 minutes without using the page (mouse, keyboard, clicks). Two minutes before, a *"Still there?"* box offers **Stay signed in** or **Sign out**.
* **Hard limit:** 12 hours after sign-in, even if you're active. Closing the browser also signs staff out.
* Tabs stay in sync: extending or signing out in one tab does the same in all tabs.

### 1.2 What you can see depends on your role
Staff accounts have **no access until a role is given** (System → Team & roles). Super admins see everything.

| Role | Can do |
|---|---|
| **Administrator** | Everything below, plus finance, logs, visitor IP history and store settings |
| **Store Manager** | Dashboard, catalogue, orders, shipping, customers (view), support, marketing |
| **Catalog Manager** | Dashboard, products and marketing |
| **Order Manager** | Dashboard, orders, shipping, view catalogue and customers |
| **Support Agent** | View catalogue, orders and customers; answer support |
| **Analyst** | Dashboard, reports and analytics (read-only); no visitor IPs |

Menus you can't use are hidden; opening a page without permission shows "Access denied" (and is logged).

### 1.3 Reading the screen
* **Sidebar (left):** grouped as Overview, Sales, Catalog, Marketing, Customers, System.
* **Red badges** = new items since *you* last opened that section (each staff member has their own).
  **Yellow badges** = items still waiting for action (they stay until handled). Badges refresh every minute.
* **Green / red pop-ups (toasts)** confirm success or show an error. Destructive actions ask for confirmation first.
* Most lists have **search, filters and page numbers** at the top or bottom.

---

## 2. Overview

### 2.1 Dashboard
The first page after sign-in.
* **Date range:** presets (today, 7, 30, 90 days…) or custom dates. Every number follows it.
* **KPI cards:** revenue, orders, average order value, items sold, new customers, cancel/return rate, each with the change versus the previous period.
* **Charts:** revenue & orders trend, orders by status, top products, sales by category, payment methods, new customers, orders by hour.
* **Lists:** recent orders, low-stock items, recent activity.
* Use it every morning to see what happened since yesterday and what needs attention.

### 2.2 Reports (Overview → Reports)
| Report | Shows | Use it to |
|---|---|---|
| **Sales** | Sales by period and product | Know what sells, plan stock |
| **Revenue & profit** | Revenue, costs, profit | Check margins (needs product costs filled in) |
| **Order stats** | Orders by status, cancellations, returns | Spot delivery or quality problems |
| **Customer analytics** | Top buyers, repeat customers | Reward loyal customers |
| **Inventory** | Stock levels and value | Reorder before items run out |

### 2.3 Analytics (Overview → Analytics)
Built-in visitor tracking (no Google needed). Every page has **date range**, **Group by day/week/month/year**, **CSV** download and **PDF / print** (opens the print dialog: choose *Save as PDF*).

| Page | What you see |
|---|---|
| **Visitors & traffic** | Visits, unique and returning visitors, *active right now*, page views, average visit length, bounce rate (left after one page), traffic trend chart, devices and traffic-source pies, browsers, operating systems, languages |
| **Products** | Funnel (viewed → added to cart → checkout → purchased), most-viewed chart, trending products (last 7 days vs the 7 before), a table per product (views, unique viewers, clicks, variant views, average viewing time, cart, wishlist, checkout, purchases, conversion %), variant table (size, colour, SKU, price), least-viewed products |
| **Pages** | Views and average time per page, entrances and exits, landing pages, exit pages, navigation paths (page → next page), low-performing pages |
| **Locations map** | World map of visits, countries, provinces, cities, local (Pakistan) vs international |
| **IP history** * | Every visitor IP with sessions, visitors, accounts, first/last seen; click an IP for its sessions, activity and orders |
| **Activity & security** * | Sign-ups, sign-ins, **failed sign-ins**, logouts, password changes, add to cart, wishlist, orders, with IP, device and approximate location. **Flagged** rows: 5+ failed sign-ins from one IP in 15 min, first sign-in from a new device or country |
| **Order audit** * | For each order: IP, device, browser, language, approximate location, shipping city, payment, terms version and risk flags (several orders from one IP in 24 h, ordered from abroad, brand-new account, automated client) |
| **Privacy settings** ** | What's recorded and for how long (see below) |

\* needs the *visitor IP history* permission (Administrator). Others see masked IPs like `39.45.x.x`. Opening or exporting IP data is logged.
\*\* needs *store settings* permission.

**Good to know**
* Locations come from the IP address and are **approximate** (often the internet provider's city). Never treat them as a customer's address.
* Bots, staff (optional) and browsers with *Do Not Track* aren't counted.
* Websites can't see a device's MAC address; the visitor id, browser and IP are recorded instead.

**Privacy settings** (Analytics → Privacy settings)
| Setting | Meaning | Default |
|---|---|---|
| Enabled | Record visits at all | On |
| Respect Do Not Track / GPC | Skip browsers that ask not to be tracked | On |
| Store full IP | Off = only a shortened IP is ever saved | On |
| IP retention days | Full IPs shortened after this many days | 90 |
| Data retention days | Visits / page views / product events deleted after | 395 |
| Activity retention days | Activity log and order audit deleted after | 730 |
| Geo provider / token | Service that turns IPs into locations (each IP looked up once) | ipapi.co |
| Home country | Counted as "local" | PK |
| Session timeout | Minutes of inactivity that end a visit | 30 |
| Exclude staff | Don't count staff browsing the shop | On |

Buttons: **Apply retention now** (also runs nightly) and **Erase** (deletes one customer's or one IP's analytics; order audit records are kept but anonymised).

---

## 3. Sales

### 3.1 Orders
**Sales → Orders** with shortcuts per status.

**Order statuses**
| Status | Meaning |
|---|---|
| Pending | Just placed. COD: confirm by phone if needed. Online: waiting for payment |
| Submitted | Received and accepted |
| Processing | Being packed |
| Booked with courier | Courier booking made (CN number exists) |
| Shipped / Dispatch | With the courier |
| Out for delivery | Rider has it |
| Delivered / Success | Completed |
| Cancelled | Stopped; **stock is returned automatically** |
| Returning / Returned | Coming back / back in the warehouse (stock returned) |
| Payment failed | Online payment didn't complete |

**On an order you can:** see items, prices, discounts, shipping, customer, address, payment and courier tracking; change the status (the customer gets an e-mail for the statuses ticked in Store settings); book the courier (truck icon); add notes.

**Payment status** is separate: Pending, Paid, Failed, Cancelled, Refunded (see Payments).

**Guest orders:** customers can order without an account (see 7.1). Their order shows a guest customer; the e-mail is optional.

### 3.2 Return requests
Customers request a **cancel** or **return** (refund or replacement) from their account.
* Open the request, read the reason and photos, **Approve** or **Reject** with a comment the customer sees.
* An approved refund is credited to the customer's **wallet** (they can spend it or withdraw it).
* Only items from that order can be included.

### 3.3 Payments
**Sales → Payments**: every payment attempt (COD, bank transfer, online).
* Summary per status; filters by status and method; search by order number, reference or e-mail.
* **Receipts to review** (yellow badge): bank-transfer customers upload a receipt. Open it, check your bank, then:
  * **Mark paid** (enter the bank reference): the order becomes paid and the customer is told.
  * **Reject receipt** (with a note): the customer can upload a new one.
* **Check status with [gateway]**: asks Stripe / Easypaisa directly whether a pending online payment went through.
* **Record refund**: after refunding in the gateway or your bank, mark it here.
* **Logs** button: every event (session started, customer returned, webhook accepted / rejected, checks, staff actions).
* **Transactions** button: see 3.6.

### 3.4 Shipping
**Shipments & booking**: all shipments, their CN numbers and courier status.
* **Book**: on an order (truck icon) the form is pre-filled (name, phone, address, city, weight, pieces, description, COD amount = order total for COD, 0 if prepaid). Check and press **Book**: you get the CN number and the slip, and the customer is notified.
* **Bulk book**: tick several orders → **Book selected**.
* **Auto-book** (optional, in Courier settings): orders are booked automatically when they reach a status (default *Processing*) for chosen payment methods (default COD).
* **Needs attention** (red badge): failed bookings, unknown cities, unmapped courier statuses. Fix and retry.
* **Cancel** a shipment to re-book (also cancels it with the courier). One live shipment per order.
* Status updates arrive every 30 minutes (and instantly if the courier's webhook is enabled). The order status follows automatically; customers see the tracking history on *Track order* and in e-mails.

**Shipping rates (by weight)**: what customers pay for delivery.
* Default tariff: **Leopards Overnight – COD**

  | Weight | Within city | Zone A (same province) | Zone B (other province) |
  |---|---|---|---|
  | 0 – 250 g | Rs 160 | Rs 180 | Rs 200 |
  | 250 – 500 g | Rs 180 | Rs 200 | Rs 230 |
  | 500 g – 1 kg | Rs 180 | Rs 230 | Rs 250 |

* **Extra per step**: price for each further 500 g above 1 kg, per zone. **Set these**: they start at Rs 0.
* **Ships from**: origin city / province (empty = the default pickup address city).
* How the zone is chosen: same city → within city; same province → Zone A; anything else or unknown → Zone B.
* All weighed items in one order travel as **one parcel**. Products marked *free shipping* add no weight; products with no weight keep their own flat charge.
* **Rate calculator** on the page: enter grams and a city to see the price.
* **Turn on / off** button (also in Store settings). Add other tariffs and choose the **default**.

**Courier settings**: courier accounts (Leopards and a *manual* courier for others).
* Credentials (sandbox / live API key and password), **Test connection**, **Sync cities**.
* **Pickup & return details**: your address sent with every booking.
* **Webhook URL** per credential (give it to Leopards for instant status updates; rotate the token any time).
* **Status mapping**: turns courier wording ("Being return", "Delivered to…") into shop statuses. Unmapped wording shows a **Map it** link.

### 3.5 Withdrawals
Customers can withdraw their wallet balance (refunds, credits).
* The list shows amount, **charge**, **amount to send**, method, account title / number, status.
* **Approve**:
  * *Manual* methods: send the money yourself (bank app, JazzCash / Easypaisa business portal), then enter the **transaction reference** and approve.
  * *Automatic* methods: the money is sent through the payout provider when you approve.
* **Reject** (with a reason the customer sees): the full amount goes back to their wallet.
* **Failed** payouts can be retried. **Processing** ones (provider accepted, not settled yet) are finished with **Confirm paid**.
* Eye icon: the customer's wallet history.

### 3.6 Transactions
One history of all money: order payments, wallet credits/debits and withdrawals, for every customer. Totals at the top (payments received, credited to wallets, withdrawn, charges kept). Filters by type, status, search; customers see their own version under *Account → Transactions*.

### 3.7 Payout settings
One row per withdrawal method (JazzCash, Easypaisa, Bank transfer, Stripe).
| Setting | Meaning |
|---|---|
| Customers can choose | Show the method on the withdraw page |
| Fixed charge / % charge / minimum / maximum charge | The withdrawal fee. Customers see it before submitting ("you will receive") |
| Min / max amount | Limits per request |
| Processing time | Shown to customers, e.g. "within 2 working days" |
| Mode | *Manual* (staff transfer + reference) or *Automatic* |
| Provider (automatic) | *Test payout* (sandbox, no real money; account numbers ending 0000 fail), *Stripe Connect transfer*, *Generic payout API* (your bank / payout service) |

**Charges start at Rs 0: set your real charges.** The edit page shows examples (Rs 500 / 1,000 / 5,000 / 20,000).
**Payout logs**: every step (requested, sent, paid, failed, rejected) with reference and who did it.

### 3.8 Payment gateways
| Gateway | Notes |
|---|---|
| Cash on delivery | Always first and pre-selected at checkout (switch and limit in Store settings) |
| Bank transfer | Customer uploads a receipt; you confirm in Payments |
| Safepay | Cards / JazzCash / Easypaisa through Safepay |
| JazzCash | Merchant ID, integrity salt, password |
| Easypaisa | Store ID, hash key; inquiry API login confirms payments |
| Stripe | Cards; secret key + webhook secret |
| Test gateway | Simulated payments, **shown to staff only**, for testing |

For each: **Settings** → credentials (stored encrypted, never shown again), Sandbox / Live, *Offer at checkout*, **Test connection**, and the **webhook URL** to paste in the provider's dashboard. Online gateways only appear when *Online payments* is on in Store settings.
**Going live:** sandbox credentials → test connection → test order → check Payment logs → switch to Live credentials.

---

## 4. Catalog

### 4.1 Products
**All products**: search, filter, edit, bulk edit, add.

Product fields:
| Section | Fields | Notes |
|---|---|---|
| General | Name, quote, product type (*Simple* or *Grouped*), **SKU** (unique), slug (web address), categories, brand, status (*Active / Inactive / Featured*), stock status, description, brief description, admin comment, available from / to | SKU is the id used by Google and Meta; keep it stable |
| Display | Allow reviews, customers can see stock, mark as new, available for pre-order, disable buy / wishlist button, show on home page, display order, visible individually, video | Pre-order ignores stock limits |
| Pricing | Price, old price, original price, other cost, compare-at, discount %, bulk rules, tax | Promotions (4.6) apply on top; costs feed the profit report |
| Shipping | **Weight (kg)**, size, free shipping, handling time (days, used for the delivery estimate), shipping enabled, flat charges | **Enter the weight** so weight-based shipping works (0.25 = 250 g) |
| SEO | Meta title, meta description, focus keywords, size chart | Shown in Google results |

After saving: add **images** (the first is the main photo; Google needs at least one), **variants** (size, colour…, each with its own SKU, price and stock) and options.

What happens automatically when you save a product: it appears in the **sitemap**, the **Google product feed** and (if on) the Merchant API; IndexNow tells Bing; inactive products disappear from all of them.

### 4.2 Categories
Tree of categories with any depth. **Explore** drills down with breadcrumbs; add / edit / delete at each level. Names must be unique under the same parent; a category can't be moved under its own child. Delete hides the whole branch (soft delete). Images: JPG / PNG / WEBP / GIF up to 2 MB.

### 4.3 Brands
Brand names (and logos) shown on products and sent to Google. Products without a brand use the default brand from SEO settings.

### 4.4 Attributes
Reusable product properties (material, fit…) that you attach to products and show on product pages.

### 4.5 Inventory
Stock per product / variant, low-stock warnings, warehouse. Keep it accurate: the cart blocks quantities above stock (except pre-order) and the Google feed shows *in stock / out of stock* from it.

---

## 5. Marketing

### 5.1 Promotions
Discounts with a start and end date.
* Name, description, promo code, images (mobile, web, banner), *show on home*.
* **Discount type**: percentage or fixed amount; value.
* **Minimum quantity** (compare-at): the discount applies only when the customer buys at least this many.
* Choose the products. The newest running promotion wins; prices update everywhere (product page, cart, checkout, feed).

### 5.2 Blog posts
Articles with categories and tags. Published posts go into the sitemap and IndexNow automatically. Write size guides and styling tips that link to products: they bring search visitors.

### 5.3 Top bar
The thin strip at the very top of the shop: text, links or dividers, on the left or right, with visibility options.

### 5.4 Home page features
The tiles under the home banner (e.g. *Free shipping over Rs {threshold}*). `{threshold}` is replaced by the free-shipping amount from Store settings. Icon, title, subtitle, link, order.

### 5.5 SEO & search engines
| Section | What to fill in |
|---|---|
| Site & business | **Public site address** `https://shanzee.com` (used by sitemap, feed, links), site name, titles, default description, logo, share image, phone, e-mail, address, social links, return days |
| Verification | Google and Bing verification codes (paste the whole meta tag) |
| Google Analytics | GA4 measurement id `G-…` (page views + ecommerce events are sent automatically) |
| Robots & sitemap | *Hide from search engines* (keep **off** on the live shop), extra robots rules, pages in the sitemap |
| Instant indexing | IndexNow (Bing & others, automatic), Google Indexing API (optional, service account key) |
| Google Merchant Center | Product feed on/off, default brand, Google category; **Merchant API**: account id, API data source id, feed label, language, auto-sync |

Buttons: send a page / all pages to IndexNow, test the Google key, **Test Merchant connection**, **Send all products now**, **Preview API data** (the exact JSON sent for a product). The checklist at the top shows what's missing; the logs at the bottom show every submission.

Public links: `/sitemap.xml`, `/robots.txt`, `/feeds/google-merchant.xml`, `/privacy-policy/`.

### 5.6 Meta Pixel & Conversions API
Tracks visitors and sales for Facebook / Instagram ads.
* Fields: Pixel ID, **Meta Pixel** (browser) switch, **Conversions API** (server) switch, access token (encrypted), **test event code**, API version.
* Events: **PageView, ViewContent, AddToCart, InitiateCheckout, Purchase**, each sent from the browser **and** the server with the same id, so Meta counts them once.
* **Send test event**, and a log of recent server calls (green = accepted).
* Testing: put the code from Events Manager → Test events, browse and order, check *Browser + Server / Deduplicated*, then **clear the test code**.
* Full setup steps are on the page.

### 5.7 Pictures
Images for banners, sliders, thumbnails and galleries on the shop: picture, type, alt text (describe the image: helps Google and accessibility), title, description, slide text and button link, active.

### 5.8 Wishlist
What customers saved to their wishlists: shows demand for products, useful for restocking and promotions.

### 5.9 Wish to buy
Customers asking for a product or size that's out of stock. Contact them (or restock) when it's available again.

---

## 6. Customers & Support

### 6.1 Customers
All accounts with search and filters.
* View details, addresses, orders, wallet.
* **Block from ordering**: temporary (until a date) or permanent, with a reason.
* **Activate / deactivate** an account, **reset password**. These actions are logged.
* **Guest** customers (guest checkout) have no password; if they use "forgot password" with their e-mail they become normal customers. Unused guest accounts are removed after 30 days.

### 6.2 Contact tickets
Messages from the contact form. Reply in the ticket; the customer sees the conversation under *My tickets*. Close tickets when solved.

### 6.3 Product messages
Live chat started from product pages. Answer quickly: it's often a customer about to buy.

### 6.4 Product questions
Public questions on product pages. Answers are shown to all visitors: keep them clear and complete.

### 6.5 Reviews
Customer reviews (1-5 stars and a comment) appear on the product as soon as they're posted. Read them here and hide any that are abusive or spam. Ratings also appear in Google results (stars).

---

## 7. System

### 7.1 Store settings
| Section | Setting | What it does |
|---|---|---|
| Checkout | **Guest checkout** | Signed-out visitors can add to cart and order; e-mail optional |
| Payments | **Online payments** master switch | Off = no online gateway at checkout, and the server refuses them |
| | Cash on delivery + maximum amount | Hide COD above an order total (empty = no limit) |
| | Bank transfer + details | Your account details shown to customers |
| | Unpaid online order timeout | Cancel and release stock after N minutes (default 60) |
| Shipping | Free shipping above an amount + threshold | Orders at or above it (after discounts) ship free |
| | Maximum shipping per order | Cap (0 = no cap) |
| | **Weight-based shipping** | Use the default tariff (3.4) |
| E-mails | Order confirmation, status e-mails (and which statuses), new-order e-mail to admin | Customer and staff notifications |
| Backups | Scheduled backup, hour, how many to keep, include images | Automatic daily backups |

### 7.2 Backups (super admins)
* **Back up now** (with or without images), **Import** a backup file, **Download**, **Restore**, **Delete**.
* Download and restore need a **6-digit code e-mailed to you** (valid 10 minutes). Restore also needs you to type `RESTORE`.
* Restore checks the file, **makes a safety backup first**, and replaces everything in one go: if anything fails, nothing changes. Everyone is signed out.
* Copy backups off the server regularly (another disk or cloud storage).

### 7.3 Team & roles
Give each staff member a role (1.2). Staff without a role can't open anything. Remove access when someone leaves (deactivate the account).

### 7.4 Logs & audit
* **Error log**: application errors with a reference code (the code customers see on an error page), request, user, stack trace.
* **Security log**: sign-ins, failed sign-ins, sign-outs, access denied, and sensitive admin actions (payment marked paid, refund, gateway / payout / SEO / Meta settings changed, backups, IP data viewed or exported).
* Filter by type, severity, user and date. Use the reference code to find exactly what went wrong.

---

## 8. Everyday workflows

### 8.1 Process a COD order (start to finish)
1. **Orders → Pending**: open the new order. Check address, phone and items. Call the customer if anything looks wrong (check *Order audit* for risk flags on large orders).
2. Change status to **Processing** and pack it.
3. **Book the courier** (truck icon) → check weight / COD amount → **Book**. Print the slip from the link. (With auto-book on, step 3 happens by itself.)
4. Hand the parcel to the rider. Statuses then update by themselves (Shipped → Out for delivery → Delivered) and the customer gets e-mails.
5. When Leopards pays you the COD amount, the order is complete. If it comes back, it moves to *Returned* and the stock is returned.

### 8.2 Confirm a bank transfer
Payments → *Receipts to review* → open → compare with your bank → **Mark paid** with the bank reference (or **Reject** with a reason).

### 8.3 Handle a return
Return requests → open → check photos and reason → **Approve** (refund goes to the wallet, or arrange a replacement) or **Reject** with a reason → when the parcel is back, set the order to *Returned*.

### 8.4 Pay a withdrawal
Withdrawals → **Approve** → (manual) send *Amount to send* to the shown account, enter the transaction reference → confirm. The customer sees it as paid with the reference.

### 8.5 Add a new product
Products → Add → name, SKU, category, brand, price, **weight**, description, SEO title / description → Save → add photos (main photo first) → add variants with stock → set status *Active*. It's live, in the sitemap and in the Google feed straight away.

### 8.6 Run a sale
Marketing → Promotions → new → percentage or fixed, dates, products, banner image, *show on home* → Save. It starts and ends by itself.

### 8.7 Check how the shop is doing (weekly)
Dashboard (last 7 days) → Analytics → Products (trending, conversion, least viewed) → Pages (exit pages) → Reports → Inventory (low stock).

### 8.8 Spot fraud or abuse
Analytics → Activity & security → **Flagged**; Order audit → **Flagged only**; IP history → several accounts on one IP. Block a customer from ordering if needed (6.1).

---

## 9. Troubleshooting

| Problem | What to check |
|---|---|
| "Access denied" | Your role doesn't include that page: ask an Administrator (Team & roles) |
| Signed out unexpectedly | 60 minutes idle or 12 hours since sign-in; closing the browser also signs out |
| Shipping charge looks wrong | Product weight entered? Free shipping ticked? Free-shipping threshold or maximum cap in Store settings? Use the rate calculator |
| Online payment missing at checkout | Online payments on (Store settings)? Gateway *Offer at checkout* ticked and credentials complete? (Test gateway shows to staff only) |
| Online payment stuck "pending" | Payment → *Check status*; Payment logs for webhook errors; the order auto-cancels after the timeout |
| Booking failed | Needs attention list: usually an unknown city (Sync cities, or fix the city) or wrong credentials (Test connection) |
| Courier status not updating | Celery must be running; webhook URL given to Leopards; unmapped status → *Map it* |
| Product not on Google | Has a photo? Active and visible? Public site address set? Merchant Center → Products → issues |
| Meta events missing | Pixel / CAPI switched on, token saved, log shows green; clear the test code when live |
| Customer says the e-mail never came | Guest without an e-mail gets none; check spam; Logs → Error log for mail errors |
| An error page shows a reference code | Logs & audit → search that code |

---

## 10. Glossary
| Term | Meaning |
|---|---|
| **COD** | Cash on delivery: the rider collects the money |
| **CN number** | Courier consignment number (tracking number) |
| **SKU** | Your unique product / variant code |
| **Variant** | One version of a product (e.g. size M, colour red) with its own stock and price |
| **Tariff / slab** | Courier price list by weight band |
| **Zone A / Zone B** | Same province / other province delivery |
| **Wallet** | Customer balance from refunds or credits; can be spent or withdrawn |
| **Payout** | Sending a withdrawal to the customer's account |
| **Gateway** | Online payment provider (JazzCash, Easypaisa, Safepay, Stripe) |
| **Sandbox** | Test mode: no real money |
| **Webhook** | A provider telling the shop about a change (payment paid, parcel delivered) |
| **Sitemap** | List of shop pages for Google |
| **Feed** | Product list for Google Merchant Center / Meta catalogue |
| **Pixel / Conversions API** | Meta tracking from the browser / from the server |
| **Bounce rate** | Share of visits that saw only one page |
| **Conversion rate** | Purchases ÷ people who viewed the product |
| **Guest checkout** | Ordering without creating an account |
