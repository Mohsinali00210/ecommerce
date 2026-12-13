from celery import shared_task


@shared_task(ignore_result=True)
def notify_search_engines(urls, deleted=False):
    from .indexing import notify
    notify(urls, deleted=deleted)


@shared_task(ignore_result=True)
def submit_all_urls(user_id=None):
    """Send every public product, category and post URL to IndexNow (admin button)."""
    from django.contrib.auth import get_user_model

    from . import seo
    from .indexing import indexnow_submit
    user = get_user_model().objects.filter(pk=user_id).first() if user_id else None
    urls = [seo.absolute("/")]
    urls += [seo.product_url(p) for p in seo.public_products().only("slug")]
    urls += [seo.category_url(c) for c in seo.public_categories().only("pk")]
    urls += [seo.post_url(p) for p in seo.public_posts().only("slug")]
    for i in range(0, len(urls), 10000):
        indexnow_submit(urls[i:i + 10000], user=user, force=True)


@shared_task(ignore_result=True)
def search_console_refresh():
    """Daily: download Search Console clicks / impressions (only when the property is set)."""
    from .models import SeoSettings
    s = SeoSettings.get()
    if s.search_console_property and s.google_service_account:
        from . import search_console
        search_console.fetch()


@shared_task(ignore_result=True)
def merchant_sync_product(product_id):
    from .merchant import sync_product
    sync_product(product_id)


@shared_task(ignore_result=True)
def merchant_sync_all(user_id=None):
    from django.contrib.auth import get_user_model

    from .merchant import sync_all
    user = get_user_model().objects.filter(pk=user_id).first() if user_id else None
    sync_all(user=user)


@shared_task(ignore_result=True, autoretry_for=(Exception,), retry_backoff=30, max_retries=3)
def meta_send_event(event):
    from .meta import send_capi
    send_capi([event])


@shared_task(ignore_result=True, soft_time_limit=3 * 3600)
def check_links(run_id=None, external=False):
    """Weekly broken link check (and the "Check now" button in Admin > SEO > Broken links)."""
    from . import linkcheck
    from .models import LinkCheckRun
    run = LinkCheckRun.objects.filter(pk=run_id).first() if run_id else None
    if run is None and linkcheck.busy():
        return
    linkcheck.run(external=external, run_obj=run, started_by="" if run is None else run.started_by)
