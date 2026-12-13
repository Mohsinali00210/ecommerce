from django.apps import AppConfig


class ProductsConfig(AppConfig):
    name = 'products'

    def ready(self):
        # WebP copies for new uploads. (products/signals.py is deliberately NOT imported here:
        # it would send promotion notifications to every customer.)
        from . import images  # noqa: F401
