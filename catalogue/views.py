from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import render

from espace.views import ecran

from .models import Article
from django.utils.translation import gettext as _


@ecran
def catalogue(request):
    q = request.GET.get("q", "").strip()
    type_ = request.GET.get("type", "")
    base = Article.objects.filter(actif=True) if request.GET.get("inactifs") != "1" else Article.objects.all()
    if q:
        base = base.filter(Q(libelle__icontains=q) | Q(reference__icontains=q) | Q(marque__icontains=q)
                           | Q(reference_fabricant__icontains=q) | Q(ean__icontains=q)
                           | Q(fournisseur__icontains=q))
    compteurs = dict(base.values_list("type").annotate(n=Count("id")))
    onglets = [("", _("Tous"), sum(compteurs.values()))] + [
        (k, f"{v}s", compteurs.get(k, 0)) for k, v in Article.Type.choices]
    liste = base.filter(type=type_) if type_ in Article.Type.values else base
    page = Paginator(liste, 50).get_page(request.GET.get("page"))
    return render(request, "catalogue/liste.html", {
        "page": page, "q": q, "type": type_, "onglets": onglets, "total": Article.objects.count()})
