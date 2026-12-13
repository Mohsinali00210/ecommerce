from django.urls import path
from . import views

app_name = "home"

urlpatterns = [
    path("", views.home, name="home"),
    path("product/<int:product_id>/quick-view/", views.product_quick_view, name="product_quick_view"),
     path("product/<slug:slug>/", views.ProductDetails, name="Product_Details"),
    path("product/<slug:slug>/<str:sku>/", views.ProductDetails, name="Product_Details"), 
    path("CheckoutPage/", views.CheckoutPage, name="MyCheckoutPage"),
    path("CheckoutPage/shipping-quote/", views.checkout_shipping_quote, name="checkout-shipping-quote"), 
    path("MyCart/", views.MyCart, name="MyCart"), 
        path("Orders/", views.MyOrders, name="Orders"),
        path("orderdetail/<str:order_number>/", views.OrderDetail, name="order-detail"),
        path("Wishlist/", views.Wishlist, name="Wishlist"),
        path("wish-to-buy/", views.wish_to_buy, name="wish-to-buy"),
        path("search-products/", views.search_products, name="search-products"),
        # "Find Best Deal" / "New Arrivals" = product search with those filters
        path("best-deals/", views.best_deals_redirect, name="best-deals"),
        path("new-arrivals/", views.new_arrivals_redirect, name="new-arrivals"),
        path("category/<str:category_slug>/", views.search_products, name="category-products"),
        path("brand/<str:brand_slug>/", views.search_products, name="brand-products"),
        path("user-profile/", views.profile, name="user-profile"),
        path("edit-profile/", views.edit_profile, name="edit-profile"),
        path("change-password/", views.change_password, name="change-password"),
        path("user-wallet/", views.wallet_view, name="user-wallet"),
        path("address-set-default/<int:address_id>/", views.address_set_default, name="address-set-default"),
        path("address-delete/<int:address_id>/", views.address_delete, name="address-delete"),
        path("address-save/", views.address_save, name="address-save"),
        path("address-detail/<int:address_id>/", views.address_detail, name="address-detail"),
        path("user-address/", views.addresses, name="user-address"),
        path("Contact/", views.Contact, name="Contact"),
        path("contact/history/", views.ContactHistory, name="ContactHistory"),
        path("contact/ticket/<int:ticket_id>/", views.TicketDetail, name="TicketDetail"),
        path("blog-detail/<slug:slug>/", views.blog_detail, name="blog-detail"),
        path("blog/", views.blog_list, name="blog"),
        path("notifications/",views.user_notifications,name="notifications"),
        path("all-notifications/",views.all_notifications,name="all-notifications"),
        path("mark-notification-read/<int:recipient_id>/",views.mark_notification_read,name="mark-notification-read"),
        path("mark-all-notification-read/",views.mark_all_notifications_read,name="mark-all-notifications-read"),
        path("header-counts/",views.header_counts,name="header-counts"),
        path("review/submit/", views.submit_review, name="SubmitReview"),
        path('question/submit/', views.submit_question, name='SubmitQuestion'),
        path("track-order/", views.TrackOrderPageView.as_view(), name="track-order"),
        path("api/track-order/verify/", views.TrackOrderVerifyAPIView.as_view(), name="track-order-verify"),
        path("api/track-order/", views.TrackOrderAPIView.as_view(), name="track-order-api"),
        path("api/track-order/<str:number>/", views.TrackOrderAPIView.as_view(), name="track-order-api-detail"),
             path("api/topbar/", views.topbar_items, name="topbar-items"),
        path("wallet/withdraw/", views.wallet_withdraw, name="user-withdraw"),
        path("transactions/", views.transaction_history, name="user-transactions"),

]

# In your project urls.py:
#   from django.urls import include, path
#   urlpatterns = [
#       ...
#       path("", include("home.urls")),
#   ]
