"""Connecteur UniFi : sites et équipements réseau des clients, lus dans l'API Site Manager (api.ui.com)."""
from django.db import transaction
from django.utils import timezone
from django.utils.formats import date_format

from integrations.base import Champ, Connecteur, ErreurConnecteur, Secret, Synchro
from integrations.models import LienExterne
from integrations.registre import enregistrer

from . import api
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_lazy
from django.utils.translation import ngettext

GENRE = "site"


@enregistrer
class UniFi(Connecteur):
    code = "unifi"
    nom = "UniFi"
    editeur = "Ubiquiti"
    categorie = gettext_lazy("Réseau")
    description = (_("Sites et équipements réseau des clients (passerelles, commutateurs, bornes Wi-Fi) "
                   "avec leur état en ligne, sur la fiche client."))
    icone = "reseau"
    site = "https://unifi.ui.com"
    aide = (gettext_lazy("Clé d'API à créer sur unifi.ui.com › Paramètres › Clés API (« Créer une clé API »), avec le "
            "compte UI propriétaire des consoles des clients. Une clé ne voit que l'organisation (Fabric) où elle "
            "a été créée, ou les « Sites indépendants » : ajoutez-en une par organisation dans « Clés API UniFi ». "
            "Pour rattacher un site tout seul, écrivez le code client "
            "(CUAAMM-XXXX) dans le nom de la console ou du site sur UniFi ; sinon rattachez-le dans « Sites UniFi »."))
    module = "support"
    champs = (Champ("url_api", gettext_lazy("Adresse de l'API"), type="url", obligatoire=True, defaut="https://api.ui.com",
                    aide=gettext_lazy("API Site Manager d'Ubiquiti. Ne changer que pour un essai.")),)
    secrets = (Secret("cle", gettext_lazy("Clé d'API"), obligatoire=False,
                      aide=gettext_lazy("Facultatif : les clés se saisissent dans « Clés API UniFi ». Ici, une ou "
                                        "plusieurs clés séparées par des espaces, des virgules ou des retours à la "
                                        "ligne, ajoutées à celles de l'écran.")),)
    synchros = (Synchro("sites", gettext_lazy("Sites et équipements"), sens="entrant", intervalle=15,
                        description=_("Relit les sites, leurs compteurs et l'état des équipements.")),)
    urls = "integrations_unifi.urls"
    menu = ((gettext_lazy("Sites UniFi"), "unifi_sites"),)
    panneau_client = "integrations_unifi/panneau.html"
    bloc_reglages = "integrations_unifi/cles.html"
    urls_reglages = "integrations_unifi.urls_reglages"

    # --- API ----------------------------------------------------------------------------------
    def cles(self):
        """(nom, valeur) de chaque clé : celles de l'écran « Clés API UniFi », puis celles du secret du serveur.

        Une clé ne voit que l'organisation UniFi (Fabric) où elle a été créée. Doublons ignorés.
        """
        from .models import CleUniFi
        resultat, vues = [], set()
        for c in CleUniFi.objects.all():
            valeur = c.valeur
            if valeur and valeur not in vues:
                vues.add(valeur)
                resultat.append((c.libelle, valeur))
        serveur = [v for v in api.cles(self.secret("cle")) if v not in vues]
        for numero, valeur in enumerate(serveur, 1):
            nom = _("secret du serveur") if len(serveur) == 1 else _("secret du serveur n° %(n)s") % {"n": numero}
            resultat.append((str(nom), valeur))
        return resultat

    def manquants(self):
        manque = super().manquants()
        if not self.cles():
            manque.append(_("Clé d'API (au moins une, dans « Clés API UniFi »)"))
        return manque

    def _lire(self, cle, chemin, params=None):
        url = str(self.reglage("url_api")).rstrip("/") + chemin
        return self.requete("GET", url, entetes={"X-API-Key": cle}, params=params)

    def lire_avec(self, cle, chemin):
        return api.liste(lambda url, params: self._lire(cle, url, params), chemin)

    def _liste(self, chemin):
        """Liste lue avec chaque clé. Une clé refusée arrête tout, en la nommant (jamais sa valeur)."""
        cles = self.cles()
        if not cles:
            raise ErreurConnecteur(_("Aucune clé d'API UniFi : en ajouter une dans « Clés API UniFi »."))
        resultats = []
        for nom, cle in cles:
            try:
                resultats.extend(self.lire_avec(cle, chemin))
            except ErreurConnecteur as e:
                if len(cles) == 1:
                    raise
                raise ErreurConnecteur(_("Clé « %(nom)s » : %(erreur)s") % {"nom": nom, "erreur": e}) from e
        return resultats

    def verifier(self, cle):
        """Essaie une clé seule. Renvoie (nb de consoles, nb de sites) ; lève ErreurConnecteur si refusée."""
        consoles = self.lire_avec(cle, "/v1/hosts")
        sites = self.lire_avec(cle, "/v1/sites")
        return len(consoles), len(sites)

    def contexte_reglages(self, request):
        from .models import CleUniFi
        return {"cles": CleUniFi.objects.select_related("ajoutee_par"),
                "serveur": len(api.cles(self.secret("cle")))}

    def lire_sites(self):
        return api.assembler(api.sans_doublon(self._liste("/v1/sites"), api.cle_brute),
                             api.sans_doublon(self._liste("/v1/devices"), lambda g: str(g.get("hostId") or "")))

    # --- Contrat du socle -----------------------------------------------------------------------
    def tester_connexion(self):
        consoles = api.sans_doublon(self._liste("/v1/hosts"), lambda h: str(h.get("id") or ""))
        sites = api.sans_doublon(self._liste("/v1/sites"), api.cle_brute)
        if not consoles:
            raise ErreurConnecteur(_("Clé acceptée, mais aucune console UniFi n'est visible avec ce compte."))
        n_consoles, n_sites, n_cles = len(consoles), len(sites), len(self.cles())
        message = _("Connecté à UniFi : %(consoles)s, %(sites)s.") % {
            "consoles": ngettext("%(n)s console", "%(n)s consoles", n_consoles) % {"n": n_consoles},
            "sites": ngettext("%(n)s site", "%(n)s sites", n_sites) % {"n": n_sites},
        }
        if n_cles > 1:
            message = message[:-1] + " " + (_("(%(n)s clés).") % {"n": n_cles})
        return message

    def synchroniser(self, action, journal):
        if action != "sites":
            raise ErreurConnecteur(_("Synchronisation inconnue."))
        from clients.models import Client

        sites = self.lire_sites()
        maintenant = timezone.now()
        par_code = {}
        codes = {c for c in (api.code_client(s) for s in sites) if c}
        if codes:
            par_code = {c.code_client.upper(): c for c in Client.objects.filter(code_client__in=codes)}
        vus = set()
        with transaction.atomic():
            for s in sites:
                cle = api.cle(s)
                if not s["site_id"] or not s["host_id"]:
                    journal.erreur(f"Site « {s['nom']} » sans identifiant, ignoré.")
                    continue
                vus.add(cle)
                lien, cree = LienExterne.objects.get_or_create(
                    integration=self.code, genre=GENRE, id_externe=cle,
                    defaults={"libelle": s["nom"][:255]})
                lien.libelle, lien.donnees, lien.vu_le = s["nom"][:255], s, maintenant
                code = api.code_client(s)
                if lien.client_id is None and code:
                    if code in par_code:
                        lien.client = par_code[code]
                        journal.note(f"« {s['nom']} » rattaché à {lien.client} (code {code}).")
                    else:
                        journal.note(f"« {s['nom']} » cite le code {code}, inconnu dans le PSA.")
                lien.save()
                if cree:
                    journal.cree()
                else:
                    journal.maj()
            disparus = (LienExterne.objects.filter(integration=self.code, genre=GENRE)
                        .exclude(id_externe__in=vus))
            for lien in disparus:
                journal.ignore()
                if lien.vu_le:
                    journal.note(_("« %(site)s » n'apparaît plus dans UniFi (vu le %(date)s).") % {
                        "site": lien.libelle, "date": date_format(timezone.localtime(lien.vu_le), "SHORT_DATE_FORMAT")})
                else:
                    journal.note(_("« %(site)s » n'apparaît plus dans UniFi.") % {"site": lien.libelle})
        a_rattacher = LienExterne.objects.filter(integration=self.code, genre=GENRE, client__isnull=True,
                                                 id_externe__in=vus).count()
        if a_rattacher:
            journal.note(f"{a_rattacher} site{'s' if a_rattacher > 1 else ''} à rattacher à un client.")

    def contexte_client(self, client, request):
        liens = list(LienExterne.objects.filter(integration=self.code, genre=GENRE, client=client)
                     .order_by("libelle"))
        if not liens:
            return None
        return {"sites": [presenter(lien) for lien in liens]}


def presenter(lien):
    """Ce qu'affichent le panneau et la liste des sites pour un lien."""
    s = dict(lien.donnees or {})
    ton, texte = api.etat(s) if s else ("neutre", _("Jamais lu"))
    perime = bool(lien.vu_le and (timezone.now() - lien.vu_le).total_seconds() > 24 * 3600)
    if perime:
        ton, texte = "neutre", _("Plus vu dans UniFi")
    return {
        "lien": lien, "site": s, "ton": ton, "etat": texte, "perime": perime,
        "en_ligne": max(0, s.get("equipements", 0) - s.get("hors_ligne", 0)),
        "adresse": api.lien_console(s) if s.get("host_id") else "",
    }
