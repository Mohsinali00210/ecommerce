# Marketplace readiness (plan only, nothing switched on)

Today the shop has one seller (Shan Zee). This note lists what already fits a multi-seller
marketplace, what would change, and the rules to follow now so that step stays small.

## Already marketplace-friendly
| Area | Why it fits |
|---|---|
| Payments (`payments/gateways/*`) | Adapter per gateway, every attempt logged (`PaymentEvent`). Split payouts can be one more adapter. |
| Payouts (`PayoutMethod`, `PayoutEvent`, `UserPanel/payouts.py`) | Charges, manual / API payouts, audit log. Seller payouts reuse it. |
| Wallet (`UserWallet`, `UserWalletTransaction`) | Ledger with holds and refunds; a seller balance is the same model. |
| Shipping (`couriers`: providers, adapters, `ShippingTariff`) | Tariffs and pickup addresses (`ShipperProfile`) are rows, not constants. |
| Access control (`accounts/rbac.py`) | Permission per URL; a "Seller" role is one more entry. |
| Analytics (`analytics`) | Every product event carries the product id, so per-seller reports are a filter. |
| Feeds / SEO / Meta | Built per product from shared helpers; seller name can become the brand field. |
| Orders (`OrderAudit`, payment per order, courier shipment per order) | Each piece keys on the order, so it can key on a sub-order later. |

## What a marketplace would add (when you decide to)
1. **`Seller`** model: name, slug, owner user, status (pending / active / suspended), commission %, payout method, pickup address (`ShipperProfile` FK), return address, documents (CNIC / NTN).
2. **`Product.seller`** FK (nullable; a data migration puts every current product on a "Shan Zee" seller).
3. **Order split:** keep one customer `Order`; add **`SellerOrder`** (order, seller, items subtotal, shipping, commission, status, shipment). `OrderItem.seller` copied at purchase time. Courier booking and status move to `SellerOrder`.
4. **Shipping per seller:** `ShippingTariff.seller` (nullable = store default); cart shipping = sum per seller parcel (`adminpanel/shipping.summarize` already groups weight; group by seller first).
5. **Money:** on delivery, credit the seller wallet `subtotal - commission`; seller withdrawals use the existing payout flow; commission report from `SellerOrder`.
6. **Seller panel:** products, stock, their `SellerOrder`s, payouts, analytics, all filtered by `seller` with a "Seller" RBAC role.
7. **Reviews, returns, support** gain a seller FK; returns refund from the seller balance.

## Rules to follow now (cheap, keeps the door open)
* Don't hard-code "the store" in new code: read store details from `SeoSettings` / `ShipperProfile`, not literals.
* Money only through the wallet / payment / payout models (never adjust balances ad hoc); always log an event.
* New order logic per **order item** where possible (stock, shipping weight, refunds), not per order.
* Keep product ids / SKUs unique across the whole catalogue (feeds and Meta use SKUs).
* New admin pages get an RBAC rule; new background work goes to Celery.

## Rough size of the change
Models + migrations (Seller, SellerOrder, FKs) and data migration: 1 week. Checkout split +
shipping per seller + seller wallet credits: 1-2 weeks. Seller panel + onboarding + reports:
2-3 weeks. Plus testing. Nothing above needs rewriting what exists today.
