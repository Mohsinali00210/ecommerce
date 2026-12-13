from django.urls import path, re_path

from . import admin_views, public_views, seo_admin

# Mounted at /Adminpanel/Storefront/
admin_urlpatterns = [
    path("home-features/", admin_views.home_features, name="storefront_home_features"),
    path("seo/", admin_views.seo_settings, name="storefront_seo"),
    path("seo/dashboard/", seo_admin.dashboard, name="storefront_seo_dashboard"),
    path("seo/dashboard/search-console/", seo_admin.search_console_refresh, name="storefront_seo_search_console"),
    path("seo/tool/<slug:action>/", admin_views.seo_tool, name="storefront_seo_tool"),
    path("seo/merchant/preview/<int:pk>/", admin_views.merchant_preview, name="storefront_merchant_preview"),
    path("seo/meta/", admin_views.meta_settings, name="storefront_meta"),
    path("seo/items/<slug:kind>/", seo_admin.bulk, name="storefront_seo_bulk"),
    path("seo/items/<slug:kind>/<int:pk>/", seo_admin.item_edit, name="storefront_seo_item"),
    path("seo/items/<slug:kind>/export.csv", seo_admin.export_csv, name="storefront_seo_export"),
    path("seo/items/<slug:kind>/import/", seo_admin.import_csv, name="storefront_seo_import"),
    path("seo/templates/", seo_admin.templates_save, name="storefront_seo_templates"),
    path("seo/keywords/", seo_admin.keyword_map, name="storefront_seo_keywords"),
    path("seo/redirects/", seo_admin.redirects, name="storefront_seo_redirects"),
    path("seo/redirects/import/", seo_admin.redirects_import, name="storefront_seo_redirects_import"),
    path("seo/redirects/<int:pk>/<slug:action>/", seo_admin.redirect_action, name="storefront_seo_redirect_action"),
    path("seo/not-found/<int:pk>/", seo_admin.not_found_action, name="storefront_seo_not_found"),
    path("seo/broken-links/", seo_admin.broken_links, name="storefront_seo_links"),
    path("pages/", admin_views.pages_list, name="storefront_pages"),
    path("pages/new/", admin_views.page_edit, name="storefront_page_new"),
    path("pages/<int:pk>/", admin_views.page_edit, name="storefront_page_edit"),
    path("pages/<int:pk>/delete/", admin_views.page_delete, name="storefront_page_delete"),
]

# Mounted at the site root
public_urlpatterns = [
    path("robots.txt", public_views.robots_txt, name="robots_txt"),
    path("sitemap.xml", public_views.sitemap_index, name="storefront_sitemap"),
    path("sitemap-<section>.xml", public_views.sitemap_section, name="storefront_sitemap_section"),
    path("feeds/google-merchant.xml", public_views.google_merchant_feed, name="storefront_merchant_feed"),
    path("meta/pending-events/", public_views.meta_pending_events, name="storefront_meta_pending"),
    path("privacy-policy/", public_views.privacy_policy, name="storefront_privacy"),
    # Store pages (Admin > Marketing > Store pages)
    path("about-us/", public_views.store_page, {"slug": "about-us"}, name="storefront_page_about"),
    path("terms-and-conditions/", public_views.store_page, {"slug": "terms-and-conditions"},
         name="storefront_page_terms"),
    path("shipping-policy/", public_views.store_page, {"slug": "shipping-policy"}, name="storefront_page_shipping"),
    path("return-policy/", public_views.store_page, {"slug": "return-policy"}, name="storefront_page_returns"),
    path("pages/<slug:slug>/", public_views.store_page, name="storefront_page"),
    re_path(r"^(?P<key>[A-Za-z0-9-]{8,128})\.txt$", public_views.indexnow_key, name="indexnow_key"),
]
