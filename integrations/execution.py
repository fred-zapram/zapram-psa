"""Lancement des tests et des synchronisations, avec écriture du journal et du statut."""
import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .base import ErreurConnecteur
from .models import Integration, JournalSynchro
from django.utils.translation import gettext as _

log = logging.getLogger("integrations")

# Une synchro « en cours » depuis plus longtemps est considérée comme interrompue (redémarrage du conteneur).
DUREE_MAX = timedelta(minutes=30)


def tester(connecteur, par=None):
    """Teste la connexion, enregistre le statut et une ligne de journal. Renvoie (ok, message)."""
    integration = connecteur.integration
    journal = JournalSynchro.objects.create(integration=integration, action="test", libelle=_("Test de connexion"),
                                            origine="test", par=par)
    try:
        manque = connecteur.manquants()
        if manque:
            raise ErreurConnecteur(_("Il manque : %(champs)s.") % {"champs": ", ".join(str(m) for m in manque)})
        reponse = connecteur.tester_connexion()
        if isinstance(reponse, tuple):
            ok, message = reponse
            if not ok:
                raise ErreurConnecteur(message or _("Échec du test."))
        else:
            message = reponse
        ok, message = True, message or _("Connexion réussie.")
    except ErreurConnecteur as e:
        ok, message = False, str(e)
    except Exception as e:  # noqa: BLE001 : un connecteur ne doit jamais faire tomber la page
        log.exception("Test de connexion %s", connecteur.code)
        ok, message = False, (_("Erreur inattendue : %(name)s. Voir les journaux de l'application.") % {"name": e.__class__.__name__})
    maintenant = timezone.now()
    Integration.objects.filter(pk=integration.pk).update(statut="ok" if ok else "erreur", message=message, teste_le=maintenant)
    integration.statut, integration.message, integration.teste_le = ("ok" if ok else "erreur"), message, maintenant
    journal.statut, journal.message, journal.fin = ("ok" if ok else "erreur"), message, maintenant
    journal.save()
    return ok, message


def en_cours(connecteur, action):
    """Une synchro de cette action tourne-t-elle déjà (lancée il y a moins de DUREE_MAX) ?"""
    return JournalSynchro.objects.filter(integration__code=connecteur.code, action=action, statut="en_cours",
                                         debut__gte=timezone.now() - DUREE_MAX).exists()


def lancer(connecteur, action, par=None, origine="manuel"):
    """Exécute une synchro et renvoie sa ligne de journal. Ne lève jamais d'exception.

    Refuse si le connecteur est désactivé, si l'action n'existe pas ou si la même tourne déjà.
    """
    synchro = next((s for s in connecteur.synchros if s.code == action), None)
    integration = connecteur.integration
    journal = JournalSynchro(integration=integration, action=action, libelle=synchro.libelle if synchro else action,
                             sens=synchro.sens if synchro else "entrant", origine=origine, par=par)
    if synchro is None or not integration.active or en_cours(connecteur, action):
        journal.statut = "erreur"
        journal.message = (_("Synchronisation inconnue.") if synchro is None else
                           (_("%(nom)s est désactivé.") % {"nom": connecteur.nom}) if not integration.active else
                           _("Cette synchronisation est déjà en cours."))
        journal.fin = timezone.now()
        journal.save()
        return journal
    journal.save()
    try:
        manque = connecteur.manquants()
        if manque:
            raise ErreurConnecteur(_("Il manque : %(champs)s.") % {"champs": ", ".join(str(m) for m in manque)})
        connecteur.synchroniser(action, journal)
        journal.statut = "partiel" if journal.erreurs else "ok"
        journal.message = journal.message or journal.resume or _("Rien à faire.")
    except ErreurConnecteur as e:
        journal.statut, journal.message = "erreur", str(e)
    except Exception as e:  # noqa: BLE001
        log.exception("Synchro %s/%s", connecteur.code, action)
        journal.statut = "erreur"
        journal.message = (_("Erreur inattendue : %(name)s. Voir les journaux de l'application.") % {"name": e.__class__.__name__})
    journal.fin = timezone.now()
    journal.save()
    maj = {"synchro_le": journal.fin}
    if journal.statut == "erreur":
        maj.update(statut="erreur", message=journal.message)
    elif integration.statut != "ok":
        maj.update(statut="ok", message=journal.message)
    Integration.objects.filter(pk=integration.pk).update(**maj)
    return journal


def a_lancer(connecteur, maintenant=None):
    """Codes des synchros automatiques dont l'intervalle est écoulé depuis le dernier passage."""
    maintenant = maintenant or timezone.now()
    dues = []
    for s in connecteur.synchros:
        if not s.intervalle:
            continue
        dernier = (JournalSynchro.objects.filter(integration__code=connecteur.code, action=s.code)
                   .exclude(origine="test").order_by("-debut").values_list("debut", flat=True).first())
        # Petite marge : une tâche planifiée toutes les 5 min ne doit pas sauter un passage d'1 h à 59 min 58.
        if dernier is None or maintenant - dernier >= timedelta(minutes=s.intervalle) - timedelta(seconds=90):
            dues.append(s.code)
    return dues


def enregistrer_reglages(connecteur, valeurs, par=None):
    """Enregistre les réglages ordinaires (jamais de secret)."""
    with transaction.atomic():
        integration = Integration.objects.select_for_update().get(pk=connecteur.integration.pk)
        reglages = dict(integration.reglages or {})
        reglages.update({c.code: valeurs.get(c.code) for c in connecteur.champs})
        integration.reglages = reglages
        integration.modifie_par = par
        integration.save(update_fields=["reglages", "modifie_par", "modifie_le"])
    connecteur._integration = integration
