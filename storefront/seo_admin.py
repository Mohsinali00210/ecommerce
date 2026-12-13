"""Admin > Marketing > SEO: per-item editor, bulk editor + CSV, keyword map, redirects and 404 log.

Everything is under /Adminpanel/Storefront/seo/ (accounts.rbac: manage_marketing).
Nothing here changes a product's name, category, price or content - only SEO fields, image alt
texts, and (only when typed on purpose in the item editor) the address, which adds a 301 redirect.
"""
import csv
import io
from collections import defaultdict

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.error_logging import security_event
from payments.validators import validate_image
from products.seo_fields import DESCRIPTION_MAX, TITLE_MAX, validate_canonical

from . import seo, seo_defaults
from .models import NotFoundLog, Redirect, SeoSettings, normalize_path
from .seo_defaults import KIND_LABELS, KIND_ONE, KINDS, model_for

PER_PAGE = 50
MAX_IMPORT_BYTES = 5 * 1024 * 1024
CLEAR = "[clear]"


def _focus_field(kind):
    return "focus_keywords" if kind == "product" else "focus_keyword"


def editable_fields(kind):
    """SEO fields that the bulk editor / CSV may change for this kind (never name, slug or content)."""
    fields = ["meta_title", "meta_description", _focus_field(kind), "related_keywords", "canonical_url",
              "og_title", "og_description", "noindex"]
    if kind != "product":
        fields.append("image_alt")       # products: alt text is per image (item editor)
    return fields


def _kind(kind):
    if kind not in KINDS:
        raise Http404
    return kind


def _queryset(kind):
    qs = model_for(kind)._default_manager.filter(is_deleted=False)
    if kind == "product":
        qs = qs.select_related("brand").prefetch_related("category")
    elif kind == "category":
        qs = qs.select_related("parent")
    return qs


def _name_field(kind):
    return "title" if kind == "post" else "name"


# ---------------------------------------------------------------------------
# Per-item editor
# ---------------------------------------------------------------------------
def _item_form_class(kind):
    model = model_for(kind)
    names = ["meta_title", "meta_description", _focus_field(kind), "related_keywords", "slug", "canonical_url",
             "og_title", "og_description", "og_image", "noindex"]
    if kind != "product":
        names.append("image_alt")
    if kind in ("category", "brand"):
        names.append("description")

    class ItemSeoForm(forms.ModelForm):
        class Meta:
            fields = names
            widgets = {"meta_description": forms.Textarea(attrs={"rows": 3}),
                       "og_description": forms.Textarea(attrs={"rows": 2}),
                       "description": forms.Textarea(attrs={"rows": 4})}
        Meta.model = model

        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            for f in self.fields.values():
                w = f.widget
                if isinstance(w, forms.CheckboxInput):
                    w.attrs["class"] = "form-check-input"
                else:
                    w.attrs["class"] = "form-control"
            self.fields["slug"].required = True
            self.fields["slug"].help_text = ("Part of the page address. Changing it keeps the old address working "
                                             "with a 301 redirect, but Google needs time to update.")
            self.fields["meta_title"].widget.attrs.update({"data-counter": TITLE_MAX, "maxlength": 255})
            self.fields["meta_description"].widget.attrs.update({"data-counter": DESCRIPTION_MAX})
            if kind == "product":
                self.fields["focus_keywords"].label = "Focus keyword"
                self.fields["focus_keywords"].help_text = "The main search phrase for this product."

        def clean_og_image(self):
            img = self.cleaned_data.get("og_image")
            if img and hasattr(img, "content_type"):
                validate_image(img)
            return img

        def clean_meta_title(self):
            return " ".join((self.cleaned_data.get("meta_title") or "").split())

        def clean_meta_description(self):
            return " ".join((self.cleaned_data.get("meta_description") or "").split())

    return ItemSeoForm


def item_edit(request, kind, pk):
    kind = _kind(kind)
    obj = get_object_or_404(_queryset(kind), pk=pk)
    Form = _item_form_class(kind)
    form = Form(request.POST or None, request.FILES or None, instance=obj)
    images = list(obj.images.filter(is_deleted=False).order_by("-is_primary", "id")) if kind == "product" else []
    if request.method == "POST":
        if form.is_valid():
            old_slug = model_for(kind)._default_manager.filter(pk=obj.pk).values_list("slug", flat=True).first()
            with transaction.atomic():
                saved = form.save()
                for im in images:
                    alt = " ".join((request.POST.get(f"alt-{im.pk}") or "").split())[:255]
                    if alt != (im.alt_text or ""):
                        im.alt_text = alt
                        im.save(update_fields=["alt_text"])
            security_event("seo_item_saved", request, severity="INFO", kind=kind, item=obj.pk,
                           slug_changed=old_slug != saved.slug)
            if old_slug != saved.slug:
                messages.info(request, f"Address changed. {seo_defaults.public_url(None, kind, old_slug)} now "
                                       f"redirects (301) to {seo_defaults.public_url(saved)}.")
            messages.success(request, "SEO saved.")
            return redirect("storefront_seo_item", kind, obj.pk)
        messages.error(request, "Please fix the highlighted fields.")
    s = SeoSettings.get()
    return render(request, "storefront/admin/seo_item.html", {
        "kind": kind, "kind_label": KIND_LABELS[kind], "kind_one": KIND_ONE[kind], "obj": obj, "form": form, "images": images,
        "name": seo_defaults.name_of(obj), "auto_title": seo_defaults.auto_title(obj, s),
        "auto_description": seo_defaults.auto_description(obj, s), "checks": seo_defaults.checks(obj, s),
        "public_url": seo_defaults.public_url(obj), "is_public": seo_defaults.is_public(obj),
        "site": seo.site_url(), "title_max": TITLE_MAX, "description_max": DESCRIPTION_MAX,
        "focus_name": _focus_field(kind), "edit_url": _admin_edit_url(kind, obj),
    })


def _admin_edit_url(kind, obj):
    try:
        return {"product": lambda: reverse("product_edit", args=[obj.pk]),
                "category": lambda: reverse("categories"),
                "brand": lambda: reverse("brands"),
                "post": lambda: reverse("Blog-post")}[kind]()
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# Bulk editor
# ---------------------------------------------------------------------------
FILTERS = {
    "": "All",
    "no_title": "No SEO title",
    "no_description": "No meta description",
    "no_keyword": "No focus keyword",
    "noindex": "Hidden from search",
}


def _filtered(kind, request):
    qs = _queryset(kind)
    q = (request.GET.get("q") or "").strip()
    if q:
        name = _name_field(kind)
        qs = qs.filter(Q(**{f"{name}__icontains": q}) | Q(slug__icontains=q) | Q(meta_title__icontains=q)
                       | Q(**{f"{_focus_field(kind)}__icontains": q}))
    f = request.GET.get("filter", "")
    if f == "no_title":
        qs = qs.filter(meta_title="")
    elif f == "no_description":
        qs = qs.filter(meta_description="")
    elif f == "no_keyword":
        qs = qs.filter(**{_focus_field(kind): ""})
    elif f == "noindex":
        qs = qs.filter(noindex=True)
    order = "-id" if kind in ("product", "post") else _name_field(kind)
    return qs.order_by(order)


def bulk(request, kind="product"):
    kind = _kind(kind)
    if request.method == "POST":
        return _bulk_save(request, kind)
    s = SeoSettings.get()
    page = Paginator(_filtered(kind, request), PER_PAGE).get_page(request.GET.get("page"))
    focus = _focus_field(kind)
    rows = [dict(seo_defaults.row(o, s), checks=seo_defaults.checks(o, s), focus_raw=getattr(o, focus) or "")
            for o in page.object_list]
    totals = {k: _queryset(k).count() for k in KINDS}
    return render(request, "storefront/admin/seo_bulk.html", {
        "kind": kind, "kind_label": KIND_LABELS[kind], "kind_one": KIND_ONE[kind], "kinds": KIND_LABELS, "rows": rows, "page": page,
        "filters": FILTERS, "current_filter": request.GET.get("filter", ""), "q": request.GET.get("q", ""),
        "totals": totals, "title_max": TITLE_MAX, "description_max": DESCRIPTION_MAX, "focus_name": "focus",
        "query": request.GET.urlencode(), "settings": s, "placeholders": seo_defaults.PLACEHOLDERS,
    })


def _bulk_save(request, kind):
    """Rows come as <id>:<field>. Only fields that really changed are saved."""
    ids = [int(x) for x in request.POST.getlist("ids") if x.isdigit()][:PER_PAGE * 2]
    focus = _focus_field(kind)
    changed, errors = 0, []
    with transaction.atomic():
        for obj in _queryset(kind).filter(pk__in=ids):
            updates = {}
            for field, post_name in (("meta_title", "meta_title"), ("meta_description", "meta_description"),
                                     (focus, "focus")):
                key = f"{obj.pk}:{post_name}"
                if key in request.POST:
                    value = " ".join(request.POST[key].split())
                    limit = model_for(kind)._meta.get_field(field).max_length
                    if limit and len(value) > limit:
                        errors.append(f"{seo_defaults.name_of(obj)}: {field.replace('_', ' ')} is too long.")
                        continue
                    if value != (getattr(obj, field) or ""):
                        updates[field] = value
            noindex = f"{obj.pk}:noindex" in request.POST
            if f"{obj.pk}:noindex_shown" in request.POST and noindex != obj.noindex:
                updates["noindex"] = noindex
            if updates:
                for k, v in updates.items():
                    setattr(obj, k, v)
                obj.save(update_fields=list(updates))
                changed += 1
    if changed:
        security_event("seo_bulk_saved", request, severity="INFO", kind=kind, items=changed)
        messages.success(request, f"Saved {changed} item{'s' if changed != 1 else ''}.")
    elif not errors:
        messages.info(request, "Nothing changed.")
    for e in errors[:10]:
        messages.error(request, e)
    return redirect(f"{reverse('storefront_seo_bulk', args=[kind])}?{request.POST.get('query', '')}")


class TemplatesForm(forms.ModelForm):
    class Meta:
        model = SeoSettings
        fields = [f"{k}_{p}_template" for k in KINDS for p in ("title", "description")]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        for f in self.fields.values():
            f.widget.attrs["class"] = "form-control form-control-sm font-monospace"

    def clean(self):
        from string import Formatter
        data = super().clean()
        for name, value in list(data.items()):
            try:
                used = {f for _, f, _, _ in Formatter().parse(value or "") if f is not None}
            except ValueError:
                self.add_error(name, "Check the { } brackets.")
                continue
            unknown = used - set(seo_defaults.PLACEHOLDERS) - {""}
            if unknown:
                self.add_error(name, "Unknown: " + ", ".join("{%s}" % u for u in sorted(unknown)))
        return data


@require_POST
def templates_save(request):
    form = TemplatesForm(request.POST, instance=SeoSettings.get())
    if form.is_valid():
        form.save()
        security_event("seo_templates_saved", request, severity="INFO")
        messages.success(request, "Automatic title / description templates saved. "
                                  "Items with their own SEO title or description are not affected.")
    else:
        for field, errs in form.errors.items():
            messages.error(request, f"{field.replace('_', ' ')}: {' '.join(errs)}")
    return redirect(request.POST.get("next") or reverse("storefront_seo_bulk", args=["product"]))


# ---------------------------------------------------------------------------
# CSV export / import
# ---------------------------------------------------------------------------
def _csv_columns(kind):
    return ["id", "name", "url"] + editable_fields(kind) + ["auto_title", "auto_description"]


def export_csv(request, kind):
    kind = _kind(kind)
    s = SeoSettings.get()
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="seo-{kind}-{timezone.localdate():%Y%m%d}.csv"'
    resp.write("﻿")          # Excel opens UTF-8 (Urdu) correctly
    w = csv.writer(resp)
    cols = _csv_columns(kind)
    w.writerow(["focus_keyword" if c == "focus_keywords" else c for c in cols])
    for obj in _filtered(kind, request).iterator(chunk_size=500):
        r = []
        for c in cols:
            if c == "id":
                r.append(obj.pk)
            elif c == "name":
                r.append(seo_defaults.name_of(obj))
            elif c == "url":
                r.append(seo_defaults.public_url(obj))
            elif c == "auto_title":
                r.append(seo_defaults.auto_title(obj, s))
            elif c == "auto_description":
                r.append(seo_defaults.auto_description(obj, s))
            elif c == "noindex":
                r.append("yes" if obj.noindex else "no")
            else:
                r.append(getattr(obj, c) or "")
        w.writerow([_csv_safe(v) for v in r])
    security_event("seo_csv_export", request, severity="INFO", kind=kind)
    return resp


def _csv_safe(value):
    """Stop spreadsheet formula injection (=, +, -, @ at the start of a cell)."""
    value = str(value)
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


YES = {"yes", "y", "1", "true", "noindex"}
NO = {"no", "n", "0", "false", "index"}


def parse_import(kind, fileobj):
    """Returns (changes, errors). changes = [(obj, {field: value})]. A blank cell = leave as it is;
    [clear] = empty the field. Name, address and content are never changed by an import."""
    raw = fileobj.read()
    if len(raw) > MAX_IMPORT_BYTES:
        return [], ["The file is larger than 5 MB. Split it into smaller files."]
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    headers = [h.strip().lower() for h in (reader.fieldnames or [])]
    if "id" not in headers:
        return [], ["The first row must contain the column names, including 'id' (use Export to get the format)."]
    reader.fieldnames = headers
    model = model_for(kind)
    allowed = editable_fields(kind)
    focus = _focus_field(kind)
    changes, errors = [], []
    rows = list(reader)
    ids = [int(r["id"]) for r in rows if (r.get("id") or "").strip().isdigit()]
    objs = {o.pk: o for o in _queryset(kind).filter(pk__in=ids)}
    for n, r in enumerate(rows, start=2):
        rid = (r.get("id") or "").strip()
        if not rid:
            continue
        obj = objs.get(int(rid)) if rid.isdigit() else None
        if obj is None:
            errors.append(f"Row {n}: no {kind} with id {rid}.")
            continue
        upd = {}
        for col, value in r.items():
            if col is None:
                continue
            field = focus if col in ("focus_keyword", "focus_keywords") else col
            if field not in allowed or value is None:
                continue
            value = value.strip()
            if value.startswith("'") and value[1:2] in ("=", "+", "-", "@"):
                value = value[1:]
            if value == "":
                continue
            if field == "noindex":
                low = value.lower()
                if low not in YES | NO:
                    errors.append(f"Row {n}: noindex must be yes or no.")
                    continue
                value = low in YES
            elif value == CLEAR:
                value = ""
            else:
                value = " ".join(value.split())
                limit = model._meta.get_field(field).max_length
                if limit and len(value) > limit:
                    errors.append(f"Row {n}: {col} is longer than {limit} characters.")
                    continue
                if field == "canonical_url":
                    try:
                        validate_canonical(value)
                    except ValidationError as e:
                        errors.append(f"Row {n}: {' '.join(e.messages)}")
                        continue
            if value != getattr(obj, field):
                upd[field] = value
        if upd:
            changes.append((obj, upd))
    return changes, errors


def import_csv(request, kind):
    kind = _kind(kind)
    back = reverse("storefront_seo_bulk", args=[kind])
    if request.method != "POST" or not request.FILES.get("file"):
        messages.error(request, "Choose a CSV file.")
        return redirect(back)
    upload = request.FILES["file"]
    if not upload.name.lower().endswith(".csv"):
        messages.error(request, "Upload a .csv file (Excel: File > Save as > CSV UTF-8).")
        return redirect(back)
    changes, errors = parse_import(kind, upload)
    dry = request.POST.get("dry_run") == "1"
    if not dry and changes:
        with transaction.atomic():
            for obj, upd in changes:
                for k, v in upd.items():
                    setattr(obj, k, v)
                obj.save(update_fields=list(upd))
        security_event("seo_csv_import", request, severity="INFO", kind=kind, items=len(changes))
    return render(request, "storefront/admin/seo_import_result.html", {
        "kind": kind, "kind_label": KIND_LABELS[kind], "dry": dry, "errors": errors,
        "changes": [(seo_defaults.name_of(o), o.pk, u) for o, u in changes[:500]], "count": len(changes),
    })


# ---------------------------------------------------------------------------
# Keyword map: who targets which phrase, and where pages compete with each other
# ---------------------------------------------------------------------------
def keyword_report(limit_per_kind=20000):
    s = SeoSettings.get()
    by_focus, by_title, by_desc, missing = defaultdict(list), defaultdict(list), defaultdict(list), []
    related = defaultdict(list)
    items = 0
    for kind in KINDS:
        qs = _queryset(kind)
        for obj in qs[:limit_per_kind]:
            if not seo_defaults.is_public(obj) or obj.noindex or obj.canonical_url:
                continue
            items += 1
            entry = {"kind": kind, "id": obj.pk, "name": seo_defaults.name_of(obj),
                     "url": seo_defaults.public_url(obj)}
            focus = seo_defaults.focus_of(obj)
            if focus:
                by_focus[focus].append(entry)
            else:
                missing.append(entry)
            for kw in seo_defaults.keyword_list(obj)[1:]:
                related[kw].append(entry)
            by_title[seo_defaults.title(obj, s).lower()].append(entry)
            if obj.meta_description:          # automatic descriptions are allowed to look alike
                by_desc[seo_defaults.clean(obj.meta_description).lower()].append(entry)
    keywords = sorted(({"keyword": k, "items": v, "conflict": len(v) > 1,
                        "also_related": related.get(k, [])} for k, v in by_focus.items()),
                      key=lambda x: (not x["conflict"], x["keyword"]))
    return {
        "keywords": keywords, "conflicts": [k for k in keywords if k["conflict"]],
        "dup_titles": [(t, v) for t, v in by_title.items() if len(v) > 1],
        "dup_descriptions": [(d, v) for d, v in by_desc.items() if len(v) > 1],
        "missing": missing, "items": items,
    }


def keyword_map(request):
    report = keyword_report()
    if request.GET.get("format") == "csv":
        resp = HttpResponse(content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="keyword-map.csv"'
        resp.write("﻿")
        w = csv.writer(resp)
        w.writerow(["keyword", "type", "id", "name", "url", "warning"])
        for k in report["keywords"]:
            for it in k["items"]:
                w.writerow([_csv_safe(x) for x in (k["keyword"], it["kind"], it["id"], it["name"], it["url"],
                                                   "same focus keyword on several pages" if k["conflict"] else "")])
        return resp
    return render(request, "storefront/admin/seo_keywords.html", dict(report, kinds=KIND_LABELS))


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
def dashboard(request):
    from . import search_console, seo_audit
    refresh = request.method == "POST" and request.POST.get("action") == "refresh"
    audit = seo_audit.get(refresh=refresh)
    if refresh:
        messages.success(request, "Checked again.")
        return redirect("storefront_seo_dashboard")
    s = SeoSettings.get()
    return render(request, "storefront/admin/seo_dashboard.html", {
        "a": audit, "s": s, "site": seo.site_url(),
        "sc_ready": bool(s.search_console_property and s.google_service_account),
        "kinds": KIND_LABELS,
    })


@require_POST
def search_console_refresh(request):
    from . import search_console, seo_audit
    report = search_console.fetch()
    if report.ok:
        messages.success(request, f"Search Console: {report.totals.get('clicks', 0)} clicks, "
                                  f"{report.totals.get('impressions', 0)} impressions ({report.start_date:%d %b} – "
                                  f"{report.end_date:%d %b}).")
    else:
        messages.error(request, report.message)
    security_event("search_console_fetch", request, severity="INFO", ok=report.ok)
    seo_audit.get(refresh=True)
    return redirect(reverse("storefront_seo_dashboard") + "#search")


# ---------------------------------------------------------------------------
# Redirects + 404 log
# ---------------------------------------------------------------------------
class RedirectForm(forms.ModelForm):
    class Meta:
        model = Redirect
        fields = ["old_path", "new_path", "status_code", "note", "is_active"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        for f in self.fields.values():
            f.widget.attrs["class"] = ("form-check-input" if isinstance(f.widget, forms.CheckboxInput)
                                       else "form-control form-control-sm")
        self.fields["new_path"].required = False

    def clean(self):
        data = super().clean()
        old = normalize_path(data.get("old_path"))
        new = data.get("new_path") or ""
        if new and not new.startswith(("http://", "https://")):
            new = normalize_path(new)
        data["old_path"], data["new_path"] = old, new
        if new and Redirect.objects.filter(old_path=new, is_active=True).exclude(pk=self.instance.pk).exists():
            self.add_error("new_path", "That address is itself redirected; point straight to the final page.")
        return data


def redirects(request):
    form = RedirectForm(request.POST or None, initial={"old_path": request.GET.get("from", "")})
    if request.method == "POST":
        if form.is_valid():
            obj = form.save()
            NotFoundLog.objects.filter(path=obj.old_path).update(resolved=True)
            security_event("seo_redirect_saved", request, severity="INFO", old=obj.old_path, new=obj.new_path)
            messages.success(request, f"Redirect saved: {obj.old_path}")
            return redirect("storefront_seo_redirects")
        messages.error(request, "Please fix the highlighted fields.")
    qs = Redirect.objects.all()
    q = (request.GET.get("q") or "").strip()
    if q:
        qs = qs.filter(Q(old_path__icontains=q) | Q(new_path__icontains=q) | Q(note__icontains=q))
    if request.GET.get("format") == "csv":
        resp = HttpResponse(content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="redirects.csv"'
        w = csv.writer(resp)
        w.writerow(["old_path", "new_path", "status_code", "note", "hits"])
        for r in qs:
            w.writerow([_csv_safe(x) for x in (r.old_path, r.new_path, r.status_code, r.note, r.hits)])
        return resp
    page = Paginator(qs, 100).get_page(request.GET.get("page"))
    not_found = NotFoundLog.objects.filter(resolved=False).order_by("-hits")[:50]
    return render(request, "storefront/admin/seo_redirects.html", {
        "form": form, "page": page, "q": q, "not_found": not_found,
        "not_found_total": NotFoundLog.objects.filter(resolved=False).count()})


@require_POST
def redirect_action(request, pk, action):
    obj = get_object_or_404(Redirect, pk=pk)
    if action == "delete":
        security_event("seo_redirect_deleted", request, severity="INFO", old=obj.old_path)
        obj.delete()
        messages.success(request, "Redirect removed.")
    elif action == "toggle":
        obj.is_active = not obj.is_active
        obj.save(update_fields=["is_active", "updated_at"])
    return redirect("storefront_seo_redirects")


@require_POST
def redirects_import(request):
    upload = request.FILES.get("file")
    if not upload or upload.size > MAX_IMPORT_BYTES:
        messages.error(request, "Choose a CSV file under 5 MB.")
        return redirect("storefront_seo_redirects")
    text = upload.read().decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text))
    added, errors = 0, []
    for n, row in enumerate(reader, start=1):
        if not row or not row[0].strip() or row[0].strip().lower() in ("old_path", "from", "old"):
            continue
        old, new = row[0].strip(), (row[1].strip() if len(row) > 1 else "")
        status = row[2].strip() if len(row) > 2 and row[2].strip() else ("301" if new else "410")
        form = RedirectForm({"old_path": old, "new_path": new, "status_code": status, "note": "CSV import",
                             "is_active": "on"},
                            instance=Redirect.objects.filter(old_path=normalize_path(old)).first())
        if form.is_valid():
            obj = form.save(commit=False)
            obj.source = "import"
            obj.save()
            added += 1
        else:
            errors.append(f"Line {n}: " + "; ".join(" ".join(v) for v in form.errors.values()))
    security_event("seo_redirect_import", request, severity="INFO", added=added)
    messages.success(request, f"{added} redirect{'s' if added != 1 else ''} imported.")
    for e in errors[:15]:
        messages.error(request, e)
    return redirect("storefront_seo_redirects")


@require_POST
def not_found_action(request, pk):
    obj = get_object_or_404(NotFoundLog, pk=pk)
    if request.POST.get("action") == "delete":
        obj.delete()
    else:
        obj.resolved = True
        obj.save(update_fields=["resolved"])
    return redirect("storefront_seo_redirects")


# ---------------------------------------------------------------------------
# Broken links (storefront.linkcheck)
# ---------------------------------------------------------------------------
def broken_links(request):
    from . import linkcheck
    from .models import LinkCheckRun
    if request.method == "POST":
        if linkcheck.busy():
            messages.info(request, "A check is already running. Refresh this page in a few minutes.")
            return redirect("storefront_seo_links")
        who = getattr(request.user, "email", "") or str(request.user)
        run = LinkCheckRun.objects.create(started_by=who[:150])
        try:
            from .tasks import check_links
            check_links.delay(run.pk, external=request.POST.get("external") == "1")
            messages.success(request, "Link check started. It runs in the background; refresh in a few minutes.")
        except Exception:
            run.status, run.finished_at = "failed", timezone.now()
            run.note = "The background worker is not running. Run: python manage.py check_links"
            run.save()
            messages.error(request, run.note)
        security_event("seo_link_check", request, severity="INFO")
        return redirect("storefront_seo_links")
    runs = list(LinkCheckRun.objects.all()[:LinkCheckRun.KEEP])
    last = next((r for r in runs if r.status == "done"), None)
    if last and request.GET.get("format") == "csv":
        resp = HttpResponse(content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="broken-links.csv"'
        w = csv.writer(resp)
        w.writerow(["url", "status", "kind", "found_on"])
        for b in last.broken:
            w.writerow([_csv_safe(x) for x in (b["url"], b["status"], b["kind"], " ".join(b["found_on"]))])
        return resp
    return render(request, "storefront/admin/seo_links.html", {
        "runs": runs, "last": last, "running": linkcheck.busy(), "tab": "links"})
