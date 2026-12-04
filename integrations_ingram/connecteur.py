"""Connecteur Ingram Micro (grossiste) : catalogue, prix et stock en direct, commandes et suivi."""
import re
from datetime import datetime, timezone as tz
from decimal import Decimal, InvalidOperation

from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from integrations.base import Champ, Connecteur, ErreurConnecteur, Secret, Synchro
from integrations.registre import enregistrer

from .api import ClientIngram, lignes_commande, suivis, val
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_lazy

CODE_CLIENT = re.compile(r"CU\d{4}-\d{4}", re.I)
STATUTS = {"OPEN": "ouverte", "CLOSED": "fermee", "CANCELLED": "annulee", "CANCELED": "annulee"}


@enregistrer
class Ingram(Connecteur):
    code = "ingram"
    nom = gettext_lazy("Ingram Micro")
    editeur = gettext_lazy("Ingram Micro (Xvantage)")
    categorie = gettext_lazy("Grossistes")
    description = (_("Catalogue, prix d'achat et stock en direct, commandes et numéros de suivi, "
                   "rattachés aux fiches clients."))
    icone = "colis"
    site = "https://developer.ingrammicro.com/reseller"
    aide = (gettext_lazy("Sur developer.ingrammicro.com (compte revendeur Ingram Micro France), créer une application "
            "« Zapram PSA » liée à l'API Reseller v6 : elle donne un identifiant client (Client ID) et un "
            "secret (Client Secret), d'abord pour le bac à sable puis pour la production après validation "
            "par Ingram. Ranger chacun dans votre coffre à secrets, le déclarer en "
            "variable d'environnement secrète puis redémarrer le PSA. Pour rattacher une commande à un client, mettre son code client "
            "(CUAAMM-XXXX) dans la référence de commande."))
    module = "produits"
    champs = (
        Champ("numero_client", gettext_lazy("Numéro de compte revendeur"), obligatoire=True,
              aide=gettext_lazy("Numéro client Ingram Micro (en-tête IM-CustomerNumber), ex. 20-222222.")),
        Champ("pays", gettext_lazy("Pays du compte"), defaut="FR", aide=gettext_lazy("Code pays à deux lettres (en-tête IM-CountryCode).")),
        Champ("environnement", gettext_lazy("Environnement"), type="choix", defaut="production",
              choix=(("production", "Production"), ("sandbox", gettext_lazy("Bac à sable (données de test)")))),
        Champ("expediteur", gettext_lazy("Nom de l'application"), defaut="Zapram-PSA",
              aide=gettext_lazy("Envoyé à Ingram Micro dans l'en-tête IM-SenderID.")),
        Champ("pages_commandes", gettext_lazy("Pages de commandes lues à chaque synchro"), type="nombre", defaut=3,
              aide=gettext_lazy("100 commandes par page, les plus récentes d'abord.")),
    )
    secrets = (
        Secret("client_id", gettext_lazy("Identifiant de l'application (Client ID)")),
        Secret("client_secret", gettext_lazy("Secret de l'application (Client Secret)")),
    )
    synchros = (
        Synchro("commandes", gettext_lazy("Commandes et suivi"), sens="entrant", intervalle=60,
                description=_("Commandes récentes, statut, lignes et numéros de suivi des colis.")),
    )
    urls = "integrations_ingram.urls"
    menu = ((gettext_lazy("Catalogue"), "ingram_catalogue"), (gettext_lazy("Commandes"), "ingram_commandes"))
    panneau_client = "integrations_ingram/panneau.html"

    @property
    def api(self):
        return ClientIngram(self)

    def tester_connexion(self):
        self.api.jeton(renouveler=True)
        _x, total = self.api.rechercher("apple", par_page=1)
        lieu = _("bac à sable") if self.api.bac_a_sable else "production"
        return (_("Connecté à Ingram Micro (%(lieu)s, compte %(reglage)s) : %(total)s produits pour « apple ».") % {"lieu": lieu, "reglage": self.reglage('numero_client'), "total": total})

    # --- Synchro des commandes ----------------------------------------------------------------
    def synchroniser(self, action, journal):
        if action != "commandes":
            raise ErreurConnecteur((_("Synchro inconnue : %(action)s") % {"action": action}))
        from .models import CommandeIngram
        maintenant = timezone.now()
        try:
            pages = max(1, min(int(self.reglage("pages_commandes") or 3), 20))
        except (TypeError, ValueError):
            pages = 3
        a_detailler = []
        for page in range(1, pages + 1):
            lignes, suivante = self.api.commandes(page=page)
            for donnees in lignes:
                numero = str(val(donnees, "ingramOrderNumber", defaut="")).strip()
                if not numero:
                    journal.ignore()
                    continue
                cmd = CommandeIngram.objects.filter(numero=numero).first()
                nouvelle = cmd is None
                cmd = cmd or CommandeIngram(numero=numero)
                avant = (cmd.statut_ingram, cmd.total, cmd.client_id)
                self._remplir(cmd, donnees)
                cmd.vu_le = maintenant
                cmd.save()
                if nouvelle:
                    journal.cree()
                elif avant != (cmd.statut_ingram, cmd.total, cmd.client_id):
                    journal.maj()
                if cmd.statut == "ouverte" or nouvelle or not cmd.detail_le or avant[0] != cmd.statut_ingram:
                    a_detailler.append(cmd)
            if not suivante:
                break
        for cmd in a_detailler:
            try:
                self._detailler(cmd)
            except ErreurConnecteur as e:
                journal.erreur(f"Commande {cmd.numero} : {e}")
        journal.note(f"{len(a_detailler)} commande(s) relue(s) en détail (lignes et suivi).")

    def _remplir(self, cmd, d):
        cmd.date = _date(val(d, "ingramOrderDate")) or cmd.date
        cmd.reference = (val(d, "customerOrderNumber", defaut="") or "")[:100]
        cmd.client_final = (val(d, "endUserCompanyName", defaut="") or "")[:200]
        cmd.fabricant = (val(d, "vendorName", defaut="") or "")[:200]
        cmd.statut_ingram = str(val(d, "orderStatus", defaut="") or "")[:40]
        cmd.statut = STATUTS.get(cmd.statut_ingram.upper(), cmd.statut or "ouverte")
        cmd.total = _decimal(val(d, "orderTotal"), cmd.total)
        cmd.client = rattacher(cmd) or cmd.client

    def _detailler(self, cmd):
        detail = self.api.commande(cmd.numero)
        cmd.lignes = lignes_commande(detail)
        cmd.suivis = suivis(detail)
        cmd.devise = val(detail, "currencyCode", defaut=cmd.devise or "EUR")[:3]
        cmd.total = _decimal(val(detail, "orderTotal"), cmd.total)
        cmd.detail_le = timezone.now()
        cmd.save()

    # --- Fiche client -------------------------------------------------------------------------
    def contexte_client(self, client, request):
        commandes = list(client.commandes_ingram.all()[:8])
        if not commandes:
            return None
        return {"commandes": commandes, "en_cours": sum(c.statut == "ouverte" for c in commandes)}


def rattacher(cmd):
    """Client du PSA d'une commande : code client dans la référence, sinon lien « client final »."""
    from clients.models import Client
    from integrations.models import LienExterne
    if (m := CODE_CLIENT.search(cmd.reference or "")):
        if (client := Client.objects.filter(code_client__iexact=m.group(0)).first()):
            return client
    nom = (cmd.client_final or "").strip()
    if not nom:
        return None
    lien, _ = LienExterne.objects.get_or_create(
        integration="ingram", genre="client", id_externe=nom.upper()[:200], defaults={"libelle": nom[:255]})
    lien.vu_le = timezone.now()
    lien.save(update_fields=["vu_le", "modifie_le"])
    return lien.client


def _date(texte):
    if not texte:
        return None
    d = parse_datetime(str(texte))
    if d is None and (j := parse_date(str(texte)[:10])):
        d = datetime(j.year, j.month, j.day)
    if d is not None and timezone.is_naive(d):
        d = timezone.make_aware(d, tz.utc)
    return d


def _decimal(v, defaut=None):
    if v in (None, ""):
        return defaut
    try:
        return Decimal(str(v)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return defaut
