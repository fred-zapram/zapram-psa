from django.contrib import admin
from django.utils.html import format_html

from langues.nombres import montant

from .models import Client, Contact, Contrat, DomaineMail, Note, Site, TrancheDeplacement
from django.utils.translation import gettext as _, gettext_lazy


class SiteInline(admin.StackedInline):
    model = Site
    extra = 0
    fields = [("nom", "commune", "code_postal"), "adresse", ("distance_ar_km", "peage_ar", "montagne"),
              "deplacement", "notes_acces"]
    readonly_fields = ["deplacement"]

    @admin.display(description=_("prix du déplacement"))
    def deplacement(self, obj):
        if not obj.pk or obj.distance_ar_km is None:
            return _("Renseigner la distance aller-retour")
        prix = obj.prix_deplacement()
        if prix is None:
            return _("Sur devis (plus de 50 km aller-retour)")
        return f"{montant(prix, 2)} {'TTC' if obj.client.est_particulier else 'HT'}"


class ContactInline(admin.TabularInline):
    model = Contact.clients.through
    extra = 0
    autocomplete_fields = ["contact"]
    verbose_name = "contact"
    verbose_name_plural = "contacts"


class ContratInline(admin.TabularInline):
    model = Contrat
    extra = 0
    fields = ["type", "intitule", "debut", "fin", "heures_incluses", "montant_ht"]


class NoteInline(admin.TabularInline):
    model = Note
    extra = 1
    fields = ["date", "type", "texte", "auteur"]
    readonly_fields = ["auteur"]


class DomaineMailInline(admin.TabularInline):
    model = DomaineMail
    extra = 0
    fields = ["domaine", "inscription"]


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = ["code_client", "nom", "code", "type_badge", "statut", "source", "commune", "responsable"]
    list_filter = ["statut", "categorie", "type", "source"]
    search_fields = ["code_client", "nom", "code", "siren", "duns", "compte_apple", "email", "telephone", "contacts__nom", "sites__commune"]
    list_per_page = 50
    readonly_fields = ["code_client", "type", "dossier_nextcloud", "cree_le", "modifie_le"]
    autocomplete_fields = []
    fieldsets = [
        (None, {"fields": [("code_client", "type"), ("categorie", "statut"), ("nom", "code"), ("email", "telephone")]}),
        (gettext_lazy("Entreprise"), {"fields": [("siren", "secteur", "effectif"), ("duns", "compte_apple")], "classes": ["collapse"]}),
        (gettext_lazy("Commercial"), {"fields": [("source", "apporteur"), "responsable"]}),
        (gettext_lazy("Dossier"), {"fields": ["dossier_nextcloud", "notes", "note_privee", ("cree_le", "modifie_le")]}),
    ]
    inlines = [SiteInline, ContactInline, DomaineMailInline, ContratInline, NoteInline]

    @admin.display(description="type", ordering="type")
    def type_badge(self, obj):
        couleur = "#7DA2FF" if obj.est_particulier else "#002395"
        return format_html('<span style="color:#fff;background:{};padding:2px 8px;border-radius:10px">{}</span>',
                           couleur, obj.get_categorie_display() or obj.get_type_display())

    @admin.display(description="commune")
    def commune(self, obj):
        site = obj.sites.first()
        return site.commune if site else ""

    def save_formset(self, request, form, formset, change):
        for obj in formset.save(commit=False):
            if isinstance(obj, Note) and not obj.auteur_id:
                obj.auteur = request.user
            obj.save()
        for obj in formset.deleted_objects:
            obj.delete()
        formset.save_m2m()

    def save_model(self, request, obj, form, change):
        if not obj.responsable_id:
            obj.responsable = request.user
        super().save_model(request, obj, form, change)


@admin.register(Contact)
class ContactAdmin(admin.ModelAdmin):
    list_display = ["nom", "prenom", "role", "email", "telephone", "mobile", "parti_le"]
    list_filter = [("parti_le", admin.EmptyFieldListFilter)]
    search_fields = ["nom", "prenom", "email", "telephone", "mobile", "clients__nom"]
    filter_horizontal = ["clients"]


@admin.register(Contrat)
class ContratAdmin(admin.ModelAdmin):
    list_display = ["client", "type", "intitule", "debut", "fin", "heures_incluses", "montant_ht"]
    list_filter = ["type"]
    search_fields = ["client__nom", "intitule"]
    autocomplete_fields = ["client"]
    date_hierarchy = "debut"


@admin.register(TrancheDeplacement)
class TrancheAdmin(admin.ModelAdmin):
    list_display = ["__str__", "jusqu_a_km", "prix"]
    list_editable = ["prix"]
    list_display_links = ["__str__"]
