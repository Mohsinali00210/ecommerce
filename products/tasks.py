from celery import shared_task


@shared_task(ignore_result=True, soft_time_limit=600)
def optimize_images_task(names):
    """WebP copies for freshly uploaded images (products.images.queue)."""
    from .images import optimize
    for name in names:
        optimize(name)
