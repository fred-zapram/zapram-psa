"""Catalogue des modules de Zapram PSA et calcul de ce que chacun peut ouvrir.

Un module = un groupe de la barre latérale. Il est ouvert à tous les utilisateurs du PSA
ou réservé à des groupes Authentik, réglés dans « Droits d'accès » (/reglages/droits/).
Le blocage se fait côté serveur par adresse (droits.middleware) : masquer le menu ne suffit pas.
Les administrateurs (groupe « PSA - administrateurs ») voient tout.
"""
from dataclasses import dataclass, field
from django.utils.translation import gettext_lazy as _


@dataclass(frozen=True)
class Definition:
    code: str
    nom: str
    description: str
    adresses: tuple  # débuts d'adresse servis par le module
    icone: str = "autre"
    tous: bool = False  # réglage de départ
    groupes: tuple = field(default=())  # réglage de départ (noms de groupes Authentik)
    option: str = ""  # option d'installation requise (PSA_OPTIONS) ; vide = toujours présent


CATALOGUE = (
    Definition("relation_client", _("Relation client"),
               _("Clients et contacts."),
               ("/clients/", "/sites/", "/contacts/"),
               icone="clients", tous=True),
    Definition("commercial", _("Commerce"), _("Pipeline, pistes, devis, facturation, contrats, relances."),
               ("/pipeline/", "/affaires/", "/pistes/", "/propositions/", "/relances/", "/facturation/", "/contrats/"),
               icone="pipeline", groupes=("Sales",)),
    Definition("commandes", _("Bons de commande"),
               _("Bons de commande issus des devis signés : rendez-vous à prendre, commandes fournisseurs. "
               "Rangés dans le menu Commerce, entre Devis et Facturation."),
               ("/commandes/",), icone="bon_commande", groupes=("Sales", "IT")),
    Definition("support", _("Support"), _("Tickets, base de connaissances, rapports, invitations au portail."),
               ("/support/",), icone="support", groupes=("IT",)),
    Definition("documentation", _("Documentation"), _("Documentation permanente des clients et accès aux secrets 1Password. "
               "Rangée dans le menu Relation client, mais réservée à ses propres groupes."),
               ("/documentation/",), icone="documentation", groupes=("IT",)),
    Definition("projet", _("Projet"), _("Projets clients, tâches, modèles de tâches, temps passé."),
               ("/projets/",), icone="projet", groupes=("IT",)),
    Definition("produits", _("Produits et services"), _("Catalogue des produits et services, grille des déplacements."),
               ("/produits/", "/deplacements/"), icone="produits", groupes=("Office",)),
    Definition("achats", "Achats et stock",
               "Fournisseurs, commandes fournisseurs, réceptions, stock par entrepôt, numéros de série, "
               "bons de livraison. Option d'installation « achats_stock ».",
               ("/achats/",), icone="achats", groupes=("Office",), option="achats_stock"),
)
PAR_CODE = {d.code: d for d in CATALOGUE}
TOUS_LES_CODES = frozenset(PAR_CODE)
# Réservé aux administrateurs, quel que soit le réglage.
ADRESSES_ADMIN = ("/admin/", "/reglages/")


def option_active(code_option):
    """Option d'installation active (PSA_OPTIONS ou case cochée dans l'assistant)."""
    from installation.options import option_active as active
    return active(code_option)


def disponibles():
    """Modules présents sur cette installation : ceux sans option, et ceux dont l'option est activée."""
    return [d for d in CATALOGUE if not d.option or option_active(d.option)]


def module_de(chemin):
    """Code du module qui sert cette adresse, ou None (tableau de bord, recherche, connexion…)."""
    for d in CATALOGUE:
        if chemin.startswith(d.adresses):
            return d.code
    return None


def creer_modules_manquants():
    """Crée les modules absents avec leur réglage de départ ; ne touche jamais un réglage existant."""
    from .models import GroupeAuthentik, Module
    for i, d in enumerate(CATALOGUE):
        module, cree = Module.objects.get_or_create(code=d.code, defaults={"tous": d.tous, "ordre": i})
        if cree:
            for nom in d.groupes:
                groupe, _ = GroupeAuthentik.objects.get_or_create(nom=nom)
                module.groupes.add(groupe)


def modules_de(user):
    """Codes des modules que ce compte peut ouvrir."""
    if not (user and user.is_authenticated and user.is_active and user.is_staff):
        return frozenset()
    presents = {d.code for d in disponibles()}
    if user.is_superuser:
        return frozenset(presents)
    from .models import Module
    siens = set(user.groupes_authentik.values_list("pk", flat=True))
    ouverts = set()
    for m in Module.objects.prefetch_related("groupes"):
        if m.code in presents and (m.tous or siens & {g.pk for g in m.groupes.all()}):
            ouverts.add(m.code)
    return frozenset(ouverts)


def utilisateurs_du_module(code):
    """Comptes actifs de l'équipe qui ouvrent ce module (groupes liés, ou administrateurs)."""
    from django.contrib.auth.models import User
    from django.db.models import Q

    from .models import Module
    qs = User.objects.filter(is_active=True, is_staff=True)
    module = Module.objects.filter(code=code).first()
    if module and module.tous:
        return qs
    groupes = module.groupes.all() if module else []
    return qs.filter(Q(is_superuser=True) | Q(groupes_authentik__in=groupes)).distinct()


def peut(request, code):
    return code in getattr(request, "modules", frozenset())


def ordre_menu(user):
    """{code: rang} pour la barre latérale : l'ordre choisi par la personne, sinon celui du catalogue.

    Un module absent de son ordre enregistré (module nouveau) se range après les autres.
    """
    choisi = []
    if user and user.is_authenticated:
        from .models import PreferenceMenu
        choisi = PreferenceMenu.objects.filter(user=user).values_list("ordre", flat=True).first() or []
    codes = [c for c in choisi if c in PAR_CODE] + [d.code for d in CATALOGUE if d.code not in choisi]
    return {code: i + 1 for i, code in enumerate(codes)}


# Groupes de la barre latérale qu'on peut replier : les modules, plus « Réglages ».
REPLIABLES = TOUS_LES_CODES | {"reglages"}


def menu_replis(user):
    """Codes des groupes que cette personne a repliés dans la barre latérale."""
    if not (user and user.is_authenticated):
        return frozenset()
    from .models import PreferenceMenu
    replis = PreferenceMenu.objects.filter(user=user).values_list("replis", flat=True).first() or []
    return frozenset(c for c in replis if c in REPLIABLES)
