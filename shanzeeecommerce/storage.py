"""Static files with the content hash in the name (style.3f9a1c.css), so the web server can tell
browsers to keep them for a year and every deploy still loads the new version.

Tolerant on purpose: a template that points at a missing file gets the plain name instead of a 500,
and url(...) references inside CSS are left as they are (no collectstatic failure on an old missing font).
"""
from django.contrib.staticfiles.storage import ManifestStaticFilesStorage, StaticFilesStorage


class ShopStaticStorage(ManifestStaticFilesStorage):
    manifest_strict = False
    patterns = ()          # don't rewrite url() inside CSS/JS: missing old assets must not break collectstatic

    def url(self, name, force=False):
        try:
            return super().url(name, force)
        except ValueError:          # file not collected (or no manifest yet): unhashed name
            return StaticFilesStorage.url(self, name)
