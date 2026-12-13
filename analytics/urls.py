from django.urls import path

from . import admin_views, views

# Mounted at /Adminpanel/Analytics/
admin_urlpatterns = [
    path("", admin_views.visitors, name="analytics_visitors"),
    path("products/", admin_views.products, name="analytics_products"),
    path("pages/", admin_views.pages, name="analytics_pages"),
    path("geography/", admin_views.geography, name="analytics_geo"),
    path("ips/", admin_views.ips, name="analytics_ips"),
    path("ips/<str:ip>/", admin_views.ip_detail, name="analytics_ip"),
    path("sessions/<str:session_id>/", admin_views.session_detail, name="analytics_session"),
    path("activity/", admin_views.activity, name="analytics_activity"),
    path("orders/", admin_views.order_audits, name="analytics_orders"),
    path("social/", admin_views.social, name="analytics_social"),
    path("settings/", admin_views.privacy_settings, name="analytics_settings"),
    path("settings/action/", admin_views.privacy_action, name="analytics_privacy_action"),
]

# Mounted at /a/ (public beacon)
public_urlpatterns = [
    path("collect/", views.collect, name="analytics_collect"),
    path("share/", views.share, name="analytics_share"),
]
