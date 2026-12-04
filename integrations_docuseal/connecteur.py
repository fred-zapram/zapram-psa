"""Connecteur Sign (Docuseal) de la marketplace des intégrations : signature électronique des devis."""
from integrations.base import Champ, Connecteur, Secret, Synchro
from integrations.registre import enregistrer

from . import services
from django.conf import settings

from .api import URL_DEFAUT, Api
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_lazy


@enregistrer
class Docuseal(Connecteur):
    code = "docuseal"
    nom = "Sign"
    editeur = "Docuseal"
    categorie = gettext_lazy("Signature électronique")
    description = (_("Devis envoyés en signature électronique sur votre instance Docuseal. À la signature : devis "
                   "accepté, affaire gagnée, PDF signé et piste d'audit dans le dossier Nextcloud du client."))
    icone = "signature"
    site = "https://www.docuseal.com"
    aide = (gettext_lazy("Jeton d'API : dans Docuseal, avatar › Réglages › API, copier la clé (compte administrateur). "
            "Webhook : Réglages › Webhooks, adresse <adresse du PSA>/integrations/docuseal/webhook/, "
            "événements form.viewed, form.completed, form.declined, submission.completed, submission.expired "
            "et submission.archived ; « Ajouter un secret » avec l'en-tête ci-dessous et la valeur du "
            "secret INTEGRATION_DOCUSEAL_WEBHOOK. Sans webhook, la synchro de 5 minutes suffit."))
    module = "commercial"
    champs = (
        Champ("url", gettext_lazy("Adresse de Sign"), type="url", obligatoire=True, defaut=URL_DEFAUT),
        Champ("url_psa", gettext_lazy("Adresse publique du PSA"), type="url", obligatoire=True, defaut=settings.SUPPORT_CRM_URL,
              aide=gettext_lazy("Sign y télécharge le PDF du devis au moment de l'import (adresse temporaire, valable 2 h).")),
        Champ("entete_webhook", gettext_lazy("En-tête du secret du webhook"), defaut="X-Zapram-Secret"),
        Champ("repondre_a", gettext_lazy("Adresse de réponse des e-mails"), type="email", defaut=settings.ENVOIS_EMAIL,
              aide=gettext_lazy("Le client qui répond à l'invitation à signer écrit à cette adresse.")),
        Champ("copie_signee", gettext_lazy("Copie cachée du devis signé"), type="email",
              aide=gettext_lazy("Facultatif : adresse qui reçoit aussi le PDF signé par e-mail.")),
    )
    secrets = (
        Secret("jeton", gettext_lazy("Jeton d'API"), aide=gettext_lazy("Clé de Réglages › API dans Sign.")),
        Secret("webhook", gettext_lazy("Secret du webhook"), obligatoire=False,
               aide=gettext_lazy("Valeur de l'en-tête envoyée par Sign avec chaque événement. Sans lui, les événements "
                    "sont refusés et seule la synchro de 5 minutes met les devis à jour.")),
    )
    synchros = (
        Synchro("suivi", gettext_lazy("Suivi des signatures"), sens="entrant", intervalle=5,
                description=_("Repère les devis importés dans Sign, lit l'état des demandes en cours et "
                            "dépose les PDF signés. Rattrape un webhook manqué.")),
    )
    urls = "integrations_docuseal.urls"
    menu = ((gettext_lazy("Signatures"), "docuseal_signatures"),)

    def api(self):
        return Api(self, self.secret("jeton"), self.reglage("url") or URL_DEFAUT)

    def tester_connexion(self):
        moi = self.api().moi()
        nom = " ".join(filter(None, [moi.get("first_name"), moi.get("last_name")])) or moi.get("email") or ""
        return (_("Connecté à Sign (%(reglage)s)") % {"reglage": self.reglage('url')}) + ((_(" en tant que %(nom)s.") % {"nom": nom}) if nom else ".")

    def synchroniser(self, action, journal):
        if action == "suivi":
            services.synchroniser(self, journal)
