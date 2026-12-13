from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Recalculate every product's 'sold' count from confirmed orders (products/sold.py)."

    def handle(self, *args, **opts):
        from products import sold
        changed = sold.recalculate()
        self.stdout.write(self.style.SUCCESS(f"Sold counts recalculated ({changed} products changed)."))
