"""WebP copies (400 / 800 / 1600 px) for every existing shop image: python manage.py optimize_images

Originals are never changed or deleted, so nothing is lost; the copies go in _opt/ folders next to them.
Safe to stop and run again: images that already have copies are skipped (use --force to redo them).
"""
from django.apps import apps
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Create optimised WebP copies of product, category, brand, banner, slider and blog images."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Re-create copies that already exist.")
        parser.add_argument("--dry-run", action="store_true", help="Only count what would be processed.")
        parser.add_argument("--limit", type=int, default=0, help="Stop after this many images (0 = all).")

    def handle(self, *args, **opts):
        from products import images
        names = []
        for label, fields in images.SOURCES.items():
            model = apps.get_model(label)
            manager = getattr(model, "_base_manager", model.objects)
            for row in manager.values_list(*fields):
                names += [n for n in row if n]
        names = list(dict.fromkeys(names))
        self.stdout.write(f"{len(names)} images found.")
        done = skipped = failed = before = after = 0
        for i, name in enumerate(names, 1):
            if opts["limit"] and done >= opts["limit"]:
                break
            if not opts["force"] and images.info(name).get("widths"):
                skipped += 1
                continue
            if opts["dry_run"]:
                done += 1
                continue
            data = images.optimize(name, force=opts["force"])
            if not data:
                failed += 1
                self.stderr.write(f"  could not read {name}")
                continue
            done += 1
            try:
                before += default_storage.size(name)
                after += default_storage.size(images.derived_name(name, 800))
            except Exception:
                pass
            if done % 25 == 0:
                self.stdout.write(f"  {i}/{len(names)} ...")
        verb = "would be optimised" if opts["dry_run"] else "optimised"
        self.stdout.write(self.style.SUCCESS(f"{done} {verb}, {skipped} already done, {failed} unreadable."))
        if before:
            self.stdout.write(f"Originals {before / 1048576:.1f} MB -> 800px WebP {after / 1048576:.1f} MB "
                              f"({100 - after * 100 / before:.0f}% smaller on product cards).")
