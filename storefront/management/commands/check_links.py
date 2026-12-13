"""Find broken links and missing images on the shop: python manage.py check_links [--external]"""
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Crawl the public shop pages and report broken links / missing images (Admin > SEO > Broken links)."

    def add_arguments(self, parser):
        parser.add_argument("--external", action="store_true", help="Also check links to other websites (slower).")
        parser.add_argument("--max-pages", type=int, default=3000)

    def handle(self, *args, **opts):
        from storefront import linkcheck
        if linkcheck.busy():
            self.stderr.write("A link check is already running. Try again later.")
            return
        run = linkcheck.run(max_pages=opts["max_pages"], external=opts["external"], started_by="command line",
                            progress=lambda n: self.stdout.write(f"  {n} pages checked..."))
        self.stdout.write(f"{run.get_status_display()}: {run.pages_checked} pages, {run.links_checked} links, "
                          f"{len(run.broken)} broken. {run.note}")
        for b in run.broken[:50]:
            self.stdout.write(f"  [{b['status'] or 'no answer'}] {b['url']}  <- {', '.join(b['found_on'][:2])}")
