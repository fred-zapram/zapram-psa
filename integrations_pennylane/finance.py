"""Finance via Pennylane : trésorerie, factures fournisseurs, mandats de prélèvement, export FEC.

Option « pennylane » de PSA_OPTIONS, désactivée par défaut : sans elle, ni écran, ni synchro, ni
alerte. Pennylane fait foi : le PSA lit et affiche, il n'écrit que deux choses à la demande d'un
utilisateur (demande de mandat GoCardless envoyée au client, demande d'export FEC).
"""
from datetime import date, timedelta
from decimal import Decimal

from django.apps import apps
from django.db import transaction as transaction_db
from django.utils import timezone

from integrations.base import ErreurConnecteur

from . import services
from .models import CompteBancaire, ExportFec, FactureFournisseur, Mandat, Transaction

OPTION = "pennylane"
JOURS_TRANSACTIONS = 120   # fenêtre des opérations bancaires copiées
JOURS_ACHATS = 400         # fenêtre des factures fournisseurs copiées (date de facture)


def option_active():
    """Option « pennylane » active (PSA_OPTIONS ou case cochée dans l'assistant)."""
    from installation.options import option_active as active
    return active(OPTION)


def _clients_par_id():
    return dict(services.liens().exclude(client=None).values_list("id_externe", "client_id"))


def _id(objet):
    return (objet or {}).get("id") if isinstance(objet, dict) else None


# --- Banque ----------------------------------------------------------------------------------------

def synchroniser_banque(api, journal):
    """Pennylane → PSA : comptes bancaires (soldes) et opérations des JOURS_TRANSACTIONS derniers jours."""
    comptes = {}
    vus = set()
    for c in api.comptes_bancaires():
        compte, cree = CompteBancaire.objects.update_or_create(pennylane_id=c["id"], defaults={
            "nom": (c.get("name") or f"Compte {c['id']}")[:200],
            "devise": (c.get("currency") or "EUR")[:3],
            "solde": services._decimal(c.get("balance")),
            "modifie_chez_pennylane": services._moment(c.get("updated_at")),
        })
        comptes[compte.pennylane_id] = compte
        vus.add(compte.pennylane_id)
        journal.cree() if cree else journal.maj()
    fermes, _ = CompteBancaire.objects.exclude(pennylane_id__in=vus).delete()
    if fermes:
        journal.note(f"{fermes} compte(s) bancaire(s) retiré(s) de Pennylane.")

    depuis = timezone.localdate() - timedelta(days=JOURS_TRANSACTIONS)
    clients = _clients_par_id()
    for t in api.transactions(depuis):
        if t.get("archived_at"):
            Transaction.objects.filter(pennylane_id=t["id"]).delete()
            continue
        montant = services._decimal(t.get("amount"))
        jour = services._date(t.get("date"))
        if montant is None or jour is None:
            journal.ignore()
            continue
        client_pl = _id(t.get("customer"))
        _, cree = Transaction.objects.update_or_create(pennylane_id=t["id"], defaults={
            "compte": comptes.get(_id(t.get("bank_account"))),
            "date": jour,
            "libelle": (t.get("label") or "")[:300],
            "montant": montant,
            "devise": (t.get("currency") or "EUR")[:3],
            "a_justifier": bool(t.get("attachment_required")),
            "pennylane_client_id": client_pl,
            "client_id": clients.get(str(client_pl)) if client_pl else None,
            "pennylane_fournisseur_id": _id(t.get("supplier")),
        })
        journal.cree() if cree else journal.maj()
    Transaction.objects.filter(date__lt=depuis).delete()


def tresorerie():
    """Soldes par compte et total en euros (les comptes en devise sont listés à part)."""
    comptes = list(CompteBancaire.objects.all())
    total = sum((c.solde or Decimal("0") for c in comptes if c.devise == "EUR"), Decimal("0"))
    return comptes, total


# --- Achats ----------------------------------------------------------------------------------------

def synchroniser_fournisseurs(api, journal):
    """Pennylane → PSA : factures fournisseurs des JOURS_ACHATS derniers jours (reste à payer, statut)."""
    fournisseurs = {f["id"]: f for f in api.fournisseurs()}
    depuis = timezone.localdate() - timedelta(days=JOURS_ACHATS)
    vus = set()
    for f in api.factures_fournisseurs(depuis):
        if f.get("archived_at"):
            continue
        fournisseur = fournisseurs.get(_id(f.get("supplier"))) or {}
        payee = bool(f.get("paid"))
        _, cree = FactureFournisseur.objects.update_or_create(pennylane_id=f["id"], defaults={
            "pennylane_fournisseur_id": _id(f.get("supplier")),
            "fournisseur": (fournisseur.get("name") or "")[:255],
            "siren": ((fournisseur.get("reg_no") or "").replace(" ", ""))[:9],
            "numero": (f.get("invoice_number") or "")[:100],
            "libelle": (f.get("label") or "")[:300],
            "date": services._date(f.get("date")),
            "echeance": services._date(f.get("deadline")),
            "montant_ht": services._decimal(f.get("currency_amount_before_tax")),
            "montant_ttc": services._decimal(f.get("currency_amount") or f.get("amount")),
            "reste_ttc": Decimal("0.00") if payee else services._decimal(f.get("remaining_amount_with_tax")),
            "statut_paiement": (f.get("payment_status") or "")[:30],
            "payee": payee,
            "rapprochee": bool(f.get("reconciled")),
            "modifie_chez_pennylane": services._moment(f.get("updated_at")),
        })
        vus.add(f["id"])
        journal.cree() if cree else journal.maj()
    disparues = FactureFournisseur.objects.exclude(pennylane_id__in=vus).filter(date__gte=depuis)
    retirees, _ = disparues.delete()
    if retirees:
        journal.note(f"{retirees} facture(s) fournisseur(s) supprimée(s) ou archivée(s) dans Pennylane retirée(s).")
    FactureFournisseur.objects.filter(date__lt=depuis).delete()


def a_payer():
    """Factures fournisseurs non payées, de la plus urgente à la moins urgente."""
    return FactureFournisseur.objects.filter(payee=False).order_by("echeance", "pk")


def fournisseur_psa(facture):
    """Fiche fournisseur du PSA (option achats_stock) correspondant au SIREN, si elle existe."""
    if not facture.siren or not apps.is_installed("achats"):
        return None
    try:
        Fournisseur = apps.get_model("achats", "Fournisseur")
    except LookupError:
        return None
    candidats = list(Fournisseur.objects.filter(siren=facture.siren)[:2])
    return candidats[0] if len(candidats) == 1 else None


# --- Mandats de prélèvement -----------------------------------------------------------------------

def synchroniser_mandats(api, journal):
    """Pennylane → PSA : mandats SEPA et GoCardless, rattachés aux fiches par le client Pennylane."""
    clients = _clients_par_id()
    for genre, elements in ((Mandat.Genre.SEPA, api.mandats_sepa()),
                            (Mandat.Genre.GOCARDLESS, api.mandats_gocardless())):
        vus = set()
        try:
            for m in elements:
                client_pl = _id(m.get("customer"))
                if genre == Mandat.Genre.SEPA:
                    champs = {"reference": (m.get("identifier") or "")[:100], "banque": (m.get("bank") or "")[:100],
                              "iban_fin": (m.get("iban") or "").replace(" ", "")[-4:],
                              "signe_le": services._date(m.get("signed_at")), "statut": ""}
                else:
                    champs = {"reference": (m.get("external_reference") or "")[:100],
                              "banque": (m.get("external_customer_label") or "")[:100], "iban_fin": "",
                              "signe_le": (services._moment(m.get("created_at")) or timezone.now()).date(),
                              "statut": (m.get("status") or "")[:30]}
                champs.update(pennylane_client_id=client_pl,
                              client_id=clients.get(str(client_pl)) if client_pl else None)
                _, cree = Mandat.objects.update_or_create(genre=genre, pennylane_id=m["id"], defaults=champs)
                vus.add(m["id"])
                journal.cree() if cree else journal.maj()
        except ErreurConnecteur as e:
            if getattr(e, "statut", None) in (403, 404):
                # Jeton sans la portée customer_mandates, ou GoCardless non branché : on n'efface rien.
                journal.note(f"Mandats {genre} non lus : {e}")
                continue
            raise
        Mandat.objects.filter(genre=genre).exclude(pennylane_id__in=vus).delete()


def mandat_actif(client):
    return next((m for m in Mandat.objects.filter(client=client) if m.actif), None)


def demander_mandat(api, client):
    """Demande à Pennylane d'envoyer au client l'e-mail de mise en place du prélèvement GoCardless."""
    lien = services.lien_de(client)
    if lien is None:
        raise ErreurConnecteur(f"{client.nom} n'est pas dans Pennylane : l'envoyer d'abord.")
    destinataires = destinataires_facturation(client)
    if not destinataires:
        raise ErreurConnecteur(f"Aucune adresse e-mail de facturation pour {client.nom}.")
    api.demander_mandat_gocardless(lien.id_externe, destinataires)
    return destinataires


# --- Fiche client (envoi à Pennylane) -------------------------------------------------------------

def tva_intracom(siren):
    """Numéro de TVA intracommunautaire français calculé depuis le SIREN (clé = (12 + 3 × (SIREN mod 97)) mod 97)."""
    siren = (siren or "").replace(" ", "")
    if len(siren) != 9 or not siren.isdigit():
        return ""
    return f"FR{(12 + 3 * (int(siren) % 97)) % 97:02d}{siren}"


def destinataires_facturation(client):
    """E-mail principal puis e-mails des contacts de facturation, sans doublon."""
    adresses = [client.email] + list(client.contacts_facturation.exclude(email="").values_list("email", flat=True))
    vus, resultat = set(), []
    for a in adresses:
        cle = (a or "").strip().lower()
        if cle and cle not in vus:
            vus.add(cle)
            resultat.append(a.strip())
    return resultat


def completer_corps_client(client, corps):
    """Option active : TVA intracommunautaire et tous les destinataires de facturation."""
    if not option_active():
        return corps
    if not client.est_particulier and client.siren and "vat_number" not in corps:
        tva = tva_intracom(client.siren)
        if tva:
            corps["vat_number"] = tva
    emails = destinataires_facturation(client)
    if emails:
        corps["emails"] = emails
    return corps


# --- Alerte impayés (ticket, proposition) ---------------------------------------------------------

def alerte_impayes(client):
    """(reste dû TTC, factures en retard) si le client a des factures en retard, sinon None."""
    if client is None or not option_active():
        return None
    total, retards = services.encours(client)
    if not retards:
        return None
    return {"reste": total, "retards": retards}


# --- Export FEC -----------------------------------------------------------------------------------

def periode_par_defaut(aujourdhui=None):
    """Année civile précédente (exercice le plus souvent demandé par le cabinet)."""
    aujourdhui = aujourdhui or timezone.localdate()
    return date(aujourdhui.year - 1, 1, 1), date(aujourdhui.year - 1, 12, 31)


def demander_fec(api, debut, fin, par=None):
    if fin < debut:
        raise ErreurConnecteur("La fin de la période précède son début.")
    reponse = api.demander_fec(debut, fin)
    with transaction_db.atomic():
        return ExportFec.objects.create(pennylane_id=reponse["id"], debut=debut, fin=fin,
                                        statut=reponse.get("status") or "pending", demande_par=par)


def lien_fec(api, export):
    """Adresse du fichier, redemandée à Pennylane (valable 30 minutes). Met à jour le statut."""
    reponse = api.export_fec(export.pennylane_id)
    statut = reponse.get("status") or export.statut
    if statut != export.statut:
        export.statut = statut
        export.save(update_fields=["statut"])
    if statut == "error":
        raise ErreurConnecteur("Pennylane n'a pas pu produire ce FEC : le redemander.")
    url = reponse.get("file_url")
    if statut != "ready" or not url or not url.startswith("https://"):
        raise ErreurConnecteur("Le FEC est encore en préparation chez Pennylane : réessayer dans un instant.")
    return url
