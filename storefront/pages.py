"""Store pages (About, Terms, Shipping, Returns...): safe text -> HTML and the starting texts.

Admins write plain text, so nothing they type can inject scripts or break the layout:
    ## Heading            -> <h2>
    ### Smaller heading   -> <h3>
    - item / * item       -> bullet list
    1. item               -> numbered list
    blank line            -> new paragraph
    **bold**              -> <strong>
    [text](/path/ or https://...)  -> link
"""
import re
from decimal import Decimal

from django.utils.html import escape

_LINK = re.compile(r"\[([^\]]{1,120})\]\(((?:https?://|/(?!/))[^\s)]{0,300})\)")
_BOLD = re.compile(r"\*\*(.+?)\*\*")


def _inline(text):
    out = escape(text)
    out = _BOLD.sub(r"<strong>\1</strong>", out)

    def link(m):
        label, href = m.group(1), m.group(2)
        ext = href.startswith("http")
        extra = ' target="_blank" rel="noopener"' if ext else ""
        return f'<a href="{href}"{extra}>{label}</a>'
    return _LINK.sub(link, out)


def render(text):
    html, para, lst, lst_tag = [], [], [], None

    def flush_para():
        if para:
            html.append("<p>" + "<br>".join(_inline(x) for x in para) + "</p>")
            para.clear()

    def flush_list():
        nonlocal lst_tag
        if lst:
            html.append(f"<{lst_tag}>" + "".join(f"<li>{_inline(x)}</li>" for x in lst) + f"</{lst_tag}>")
            lst.clear()
        lst_tag = None

    for raw in (text or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            flush_para()
            flush_list()
            continue
        if line.startswith("### ") or line.startswith("## "):
            flush_para()
            flush_list()
            level = 3 if line.startswith("### ") else 2
            css = "h5 mt-4" if level == 2 else "h6 mt-3"
            html.append(f'<h{level} class="{css}">{_inline(line[level + 1:])}</h{level}>')
            continue
        m = re.match(r"^(?:[-*]|\d{1,2}[.)])\s+(.*)$", line)
        if m:
            flush_para()
            tag = "ol" if line[0].isdigit() else "ul"
            if lst_tag and lst_tag != tag:
                flush_list()
            lst_tag = tag
            lst.append(m.group(1))
            continue
        flush_list()
        para.append(line)
    flush_para()
    flush_list()
    return "\n".join(html)


def variables():
    """Values for {placeholders} in page texts, from the live settings."""
    from adminpanel.models import StoreSettings

    from .models import SeoSettings
    seo = SeoSettings.get()
    st = StoreSettings.get()

    def rs(v):
        v = Decimal(v or 0)
        return f"Rs {v:,.0f}"
    address = ", ".join(x for x in (seo.street_address, seo.city, seo.region) if x) or "Pakistan"
    return {
        "site_name": seo.site_name or "Shan Zee",
        "email": seo.email or "support@shanzee.com",
        "phone": seo.phone or "our WhatsApp / phone number on the Contact page",
        "return_days": str(seo.return_days or 7),
        "free_shipping_from": rs(st.free_shipping_threshold) if st.free_shipping_enabled else "—",
        "max_shipping": rs(st.max_shipping_charge) if st.max_shipping_charge else "—",
        "address": address,
    }


def fill(text):
    vals = variables()
    return re.sub(r"\{(\w+)\}", lambda m: vals.get(m.group(1), m.group(0)), text or "")


# ---------------------------------------------------------------------------
# Starting texts (seeded once by migration 0006; edit them in the admin)
# ---------------------------------------------------------------------------
DEFAULTS = [
    {
        "slug": "about-us", "title": "About Us", "sort_order": 1,
        "meta_description": "{site_name} is an online store in Pakistan for considered, well-made goods, "
                            "with cash on delivery, nationwide shipping and easy returns.",
        "body": """{site_name} is an online store based in Pakistan. We pick products we would use ourselves: well made, fairly priced and built to last.

## What we promise
- Honest product photos and descriptions, with real prices in Pakistani Rupees.
- Cash on delivery across Pakistan, plus online and bank payments.
- Free shipping on orders from {free_shipping_from}.
- {return_days}-day returns on eligible items. See our [Return & Refund Policy](/return-policy/).

## Talk to us
Questions about a product, a size or an order? Email {email}, call {phone}, or open a ticket on our [Contact page](/Contact/). We usually reply within one working day.""",
    },
    {
        "slug": "terms-and-conditions", "title": "Terms & Conditions", "sort_order": 2,
        "meta_description": "The terms for using the {site_name} website and buying from us: orders, prices, "
                            "payment, delivery, returns and your account.",
        "body": """These terms apply when you use the {site_name} website or buy from us. By placing an order you agree to them. Please also read our [Privacy Policy](/privacy-policy/), [Shipping Policy](/shipping-policy/) and [Return & Refund Policy](/return-policy/).

## 1. Who we are
{site_name}, {address}. Contact: {email}, {phone}.

## 2. Your account
- You can order as a guest or with an account. Keep your password private; you are responsible for activity on your account.
- Give us correct contact and delivery details. We may cancel orders with false or incomplete information.

## 3. Products and prices
- Prices are in Pakistani Rupees (PKR) and include applicable taxes unless stated. Shipping is shown at checkout before you pay.
- We try to show products accurately. Colours can look slightly different on different screens.
- If a product is listed at a clearly wrong price because of an error, we will contact you and you may confirm at the correct price or cancel.

## 4. Orders
- Your order is an offer to buy. It is accepted when we confirm or dispatch it.
- We may refuse or cancel an order, for example if an item is out of stock, the address cannot be served, or we suspect fraud. Any payment for a cancelled order is refunded in full.
- Cash-on-delivery orders may be confirmed by phone or WhatsApp before dispatch.

## 5. Payment
- Cash on delivery, bank transfer and the online methods shown at checkout.
- Card and wallet payments are processed by our payment partners; we never see or store your full card number.

## 6. Delivery
Delivery times and charges are explained in our [Shipping Policy](/shipping-policy/). Please check the parcel when it arrives and tell us about any damage within 48 hours.

## 7. Returns and refunds
You can return eligible items within {return_days} days of delivery, as explained in our [Return & Refund Policy](/return-policy/).

## 8. Reviews and content you send us
Reviews and questions must be honest and about the product. We may remove content that is abusive, misleading, spam or breaks the law.

## 9. Liability
We are responsible for loss caused by our failure to meet these terms, up to the value of your order, except where the law does not allow such limits.

## 10. Changes and law
We may update these terms; the version shown when you order applies to that order. These terms are governed by the laws of Pakistan.""",
    },
    {
        "slug": "shipping-policy", "title": "Shipping Policy", "sort_order": 3,
        "meta_description": "Delivery across Pakistan: charges, free shipping from {free_shipping_from}, "
                            "delivery times, cash on delivery and order tracking at {site_name}.",
        "body": """We deliver to cities and towns across Pakistan through trusted courier partners.

## Delivery charges
- Free shipping on orders from {free_shipping_from} (after discounts).
- Below that, the charge is shown in your cart and at checkout before you place the order. It never exceeds {max_shipping} per order.

## Delivery times
- Major cities: usually 2-4 working days after dispatch.
- Other areas: usually 3-7 working days.
- Orders are normally dispatched within 1-2 working days. Pre-order items are dispatched when stock arrives, as shown on the product page.

## Cash on delivery
Pay in cash when the parcel arrives. Please keep the exact amount ready. We may call or message you to confirm your order before dispatch.

## Tracking your order
You get an e-mail with your order link, and a tracking number once the parcel is booked. You can also use [Track Order](/track-order/) with your order number.

## If something goes wrong
If a parcel is late, damaged or not what you ordered, contact us at {email} or {phone} within 48 hours of delivery and we will sort it out.""",
    },
    {
        "slug": "return-policy", "title": "Return & Refund Policy", "sort_order": 4,
        "meta_description": "{return_days}-day returns at {site_name}: what can be returned, how to request a "
                            "return or exchange, and how refunds are paid.",
        "body": """Not happy with your order? You can return eligible items within {return_days} days of delivery.

## What can be returned
- Unused items in their original condition and packaging, with tags attached.
- Wrong, damaged or faulty items: always accepted. Please tell us within 48 hours of delivery and send a photo.

## What cannot be returned
- Items that have been used, washed, altered or damaged after delivery.
- Personal-care, beauty and intimate items once opened, for hygiene reasons.
- Items marked "final sale" on the product page.

## How to return
1. Open your order (My Orders, or the link in your order e-mail) and choose **Return / exchange**, or contact us at {email} / {phone} with your order number.
2. We confirm the return and arrange pickup or tell you where to send it.
3. Once we receive and check the item, we process your refund or exchange.

## Refunds
- Refunds are made within 7 working days after we receive the item.
- Online payments are refunded to the same card or wallet. Cash-on-delivery and bank-transfer orders are refunded by bank transfer or to your {site_name} wallet, as you prefer.
- Shipping charges are refunded when the item was wrong, damaged or faulty.

## Exchanges
Want a different size or colour? Ask for an exchange in the same way; we send the new item as soon as the return is on its way, subject to stock.""",
    },
]
