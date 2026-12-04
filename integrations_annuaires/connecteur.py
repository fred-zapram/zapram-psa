"""Connecteur « Annuaires clients » : contacts des clients synchronisés avec leur annuaire."""
from django.conf import settings

from integrations.base import Champ, Connecteur, ErreurConnecteur, Secret, Synchro
from integrations.registre import enregistrer
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_lazy


@enregistrer
class Annuaires(Connecteur):
    code = "annuaires"
    nom = gettext_lazy("Annuaires clients")
    editeur = gettext_lazy("Microsoft, Google, SCIM 2.0")
    categorie = gettext_lazy("Annuaires")
    description = (_("Les contacts de chaque client tenus à jour depuis son annuaire : Microsoft 365 (Entra ID), "
                   "Google Workspace, tout IDP en SCIM (Okta, JumpCloud, Authentik…) ou Active Directory sur site. "
                   "Un départ dans l'annuaire marque le contact parti et coupe son accès au portail."))
    icone = "contacts"
    aide = (gettext_lazy("Entra ID : votre application « multi-locataire » (portail Entra › Inscriptions d'applications), "
            "permissions d'application Microsoft Graph User.Read.All et GroupMember.Read.All, un secret client. "
            "Google Workspace : votre compte de service (Google Cloud, API Admin SDK activée) et sa clé JSON. "
            "SCIM et Active Directory : rien à régler ici, chaque client reçoit son propre jeton sur sa fiche."))
    module = "support"
    champs = (
        Champ("entra_client_id", gettext_lazy("ID de votre application Entra"),
              aide=gettext_lazy("« ID d'application (client) » de l'application multi-locataire. Vide : Entra ID indisponible.")),
        Champ("entra_url_retour", gettext_lazy("Adresse de retour du consentement Entra"), type="url",
              defaut=settings.SUPPORT_PORTAIL_URL.rstrip("/") + "/",
              aide=gettext_lazy("Déclarée dans l'application Entra (Authentification › URI de redirection, type Web).")),
    )
    secrets = (
        Secret("entra_secret", gettext_lazy("Secret client de l'application Entra"), obligatoire=False,
               aide=gettext_lazy("Certificats et secrets › Nouveau secret client. Noter l'échéance pour le renouveler.")),
        Secret("google_cle", gettext_lazy("Clé JSON du compte de service Google"), obligatoire=False,
               aide=gettext_lazy("Le fichier JSON complet, sur une ligne ou encodé en base64.")),
    )
    synchros = (
        Synchro("annuaires", gettext_lazy("Annuaires Entra ID et Google Workspace"), sens="entrant", intervalle=60,
                description=_("Relit chaque heure les annuaires Microsoft 365 et Google Workspace des clients reliés. "
                            "SCIM et Active Directory poussent leurs changements eux-mêmes.")),
    )
    urls = "integrations_annuaires.urls"
    panneau_client = "integrations_annuaires/panneau.html"

    # Fixé par l'écran d'un client pour ne synchroniser que lui (voir views.py).
    limiter_a = None

    def tester_connexion(self):
        morceaux = []
        if self.reglage("entra_client_id") and self.secret_present("entra_secret"):
            morceaux.append(_("Entra ID prêt"))
        if self.secret_present("google_cle"):
            from .google import cle_compte_service
            cle = cle_compte_service(self)
            morceaux.append((_("Google Workspace prêt (%(valeur)s)") % {"valeur": cle['client_email']}))
        morceaux.append(_("SCIM prêt"))
        from .models import SourceAnnuaire
        n = SourceAnnuaire.objects.filter(active=True).count()
        return " · ".join(morceaux) + (_(" · %(n)s client(s) relié(s). Tester chaque client depuis sa fiche.") % {"n": n})

    def lire(self, source):
        """Liste complète de l'annuaire d'une source Entra ID ou Google Workspace."""
        if source.type == source.Type.ENTRA:
            from . import entra
            return entra.utilisateurs(self, source)
        if source.type == source.Type.GOOGLE:
            from . import google
            return google.utilisateurs(self, source)
        raise ErreurConnecteur(_("Cet annuaire envoie ses changements lui-même (SCIM) : rien à relire."))

    def tester_source(self, source):
        if source.type == source.Type.ENTRA:
            from . import entra
            return entra.tester(self, source)
        if source.type == source.Type.GOOGLE:
            from . import google
            return google.tester(self, source)
        if not source.jeton_empreinte:
            raise ErreurConnecteur(_("Aucun jeton SCIM : en générer un sur la fiche du client."))
        return _("Jeton SCIM en place : l'annuaire du client pousse ses changements.")

    def synchroniser_source(self, source, journal=None):
        from .commun import appliquer
        try:
            bilan = appliquer(source, self.lire(source), journal)
        except ErreurConnecteur as e:
            source.noter(str(e), erreur=True)
            if journal is not None:
                journal.erreur(f"{source.client.code_client or source.client} : {e}")
            return None
        source.noter(f"{source.get_type_display()} : {bilan}")
        if journal is not None:
            journal.note(f"{source.client.code_client or source.client} : {bilan}")
        return bilan

    def synchroniser(self, action, journal):
        from .models import SourceAnnuaire
        sources = (SourceAnnuaire.objects.filter(active=True, type__in=("entra", "google"))
                   .select_related("client"))
        if self.limiter_a is not None:
            sources = sources.filter(client=self.limiter_a)
        for source in sources:
            self.synchroniser_source(source, journal)

    def contexte_client(self, client, request):
        from .forms import SourceAnnuaireForm
        from .models import SourceAnnuaire
        from . import entra, google
        source = SourceAnnuaire.objects.filter(client=client).first()
        membres = source.membres.select_related("contact") if source else []
        return {
            "source": source,
            "form": SourceAnnuaireForm(instance=source or SourceAnnuaire(client=client)),
            "actifs": sum(1 for m in membres if m.actif),
            "partis": sum(1 for m in membres if not m.actif),
            "lien_consentement": entra.lien_consentement(self, source) if source and source.type == "entra" else "",
            "entra_pret": bool(self.reglage("entra_client_id")) and self.secret_present("entra_secret"),
            "google_pret": self.secret_present("google_cle"),
            "google_id_client": google.id_client_delegation(self) if source and source.type == "google" else "",
            "url_scim": request.build_absolute_uri("/integrations/annuaires/scim/v2/"),
        }
