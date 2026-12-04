"""Échanges entre Zapram PSA et Pennylane.

Règle de correspondance : le code client du PSA (CUAAMM-XXXX) est l'« external_reference » du client
Pennylane. Un client créé dans Pennylane à la main est rattaché par cette référence, sinon par son
SIREN (reg_no). Pennylane fait foi pour les devis et factures ; le PSA en garde une copie de lecture.
"""
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from clients.models import Client
from commercial.models import Proposition
from integrations.base import ErreurConnecteur
from integrations.models import LienExterne

from .models import Document
from django.utils.translation import gettext as _

CODE = "pennylane"
GENRE_CLIENT = "client"


# --- Correspondance des clients ---------------------------------------------------------------

def liens():
    return LienExterne.objects.filter(integration=CODE, genre=GENRE_CLIENT)


def lien_de(client):
    return liens().filter(client=client).order_by("pk").first()


def _libelle(c):
    if c.get("customer_type") == "individual" or (c.get("first_name") or c.get("last_name")):
        nom = " ".join(filter(None, [(c.get("last_name") or "").upper(), c.get("first_name") or ""]))
        return (nom or c.get("name") or "").strip()[:255]
    return (c.get("name") or "").strip()[:255]


def _donnees(c):
    return {"type": c.get("customer_type") or "company", "reference": c.get("external_reference") or "",
            "siren": c.get("reg_no") or "", "emails": c.get("emails") or []}


def enregistrer_lien(c, client=None):
    """Crée ou met à jour la ligne LienExterne d'un client Pennylane. Renvoie (lien, créé)."""
    lien, cree = LienExterne.objects.get_or_create(
        integration=CODE, genre=GENRE_CLIENT, id_externe=str(c["id"]),
        defaults={"libelle": _libelle(c), "donnees": _donnees(c), "client": client, "vu_le": timezone.now()})
    if not cree:
        lien.libelle, lien.donnees, lien.vu_le = _libelle(c), _donnees(c), timezone.now()
        if client is not None:
            lien.client = client
        lien.save()
    return lien, cree


def client_correspondant(c):
    """Client du PSA qui correspond à un client Pennylane : par code client, puis par SIREN (si unique)."""
    reference = (c.get("external_reference") or "").strip()
    if reference:
        trouve = Client.objects.filter(code_client=reference).first()
        if trouve:
            return trouve
    siren = (c.get("reg_no") or "").replace(" ", "")
    if len(siren) == 9 and siren.isdigit():
        candidats = list(Client.objects.filter(siren=siren)[:2])
        if len(candidats) == 1:
            return candidats[0]
    return None


def synchroniser_clients(api, journal):
    """Pennylane → PSA : liste des clients Pennylane et rattachement automatique."""
    deja_lies = set(liens().exclude(client=None).values_list("client_id", flat=True))
    for c in api.clients():
        lien = liens().filter(id_externe=str(c["id"])).first()
        client = None
        if lien is None or lien.client_id is None:
            candidat = client_correspondant(c)
            if candidat and candidat.pk not in deja_lies:
                client = candidat
                deja_lies.add(candidat.pk)
        lien, cree = enregistrer_lien(c, client)
        if cree:
            journal.cree()
        else:
            journal.maj()
        if lien.client_id is None:
            journal.ignore()
            journal.note(f"Client Pennylane « {lien.libelle} » sans fiche dans le PSA : à rattacher.")


def _nom_particulier(client):
    """« NOM Prénom » → (prénom, nom). Repli sur le premier contact de la fiche."""
    mots = client.nom.split()
    nom = [m for m in mots if m.isupper() and any(ch.isalpha() for ch in m)]
    prenom = [m for m in mots if m not in nom]
    if nom and prenom:
        return " ".join(prenom), " ".join(nom)
    contact = client.contacts.exclude(prenom="").first()
    if contact:
        return contact.prenom, contact.nom
    if len(mots) > 1:
        return " ".join(mots[1:]), mots[0]
    return client.nom, client.nom


def corps_client(client, creation):
    """Données envoyées à Pennylane pour un client du PSA."""
    site = client.sites.exclude(adresse="").exclude(commune="").order_by("pk").first()
    if site is None or not site.code_postal:
        raise ErreurConnecteur(
            (_("Adresse de facturation manquante pour %(nom)s : renseigner l'adresse, le code postal et la commune d'un site de la fiche client.") % {"nom": client.nom}))
    corps = {
        "billing_address": {"address": site.adresse, "postal_code": site.code_postal, "city": site.commune,
                            "country_alpha2": "FR"},
    }
    if client.est_particulier:
        corps["first_name"], corps["last_name"] = _nom_particulier(client)
    else:
        corps["name"] = client.nom
        if client.siren:
            corps["reg_no"] = client.siren
    if client.email:
        corps["emails"] = [client.email]
    if client.telephone:
        corps["phone"] = client.telephone
    if creation:
        corps["external_reference"] = client.code_client
    from .finance import completer_corps_client  # option « pennylane » : TVA intracom, destinataires
    return completer_corps_client(client, corps)


def type_pennylane(client):
    return "individual" if client.est_particulier else "company"


def pousser_client(api, client, creer=True):
    """PSA → Pennylane : crée le client ou met à jour ses coordonnées. Renvoie (lien, créé chez Pennylane).

    creer=False : refuse de créer un client absent de Pennylane (réglage « Créer les clients au besoin »)."""
    type_client = type_pennylane(client)
    lien = lien_de(client)
    if lien is None:
        existant = api.client_par_reference(client.code_client)
        if existant is None and client.siren:
            existant = api.client_par_siren(client.siren)
            if existant and existant.get("external_reference") not in (None, "", client.code_client):
                autre = Client.objects.filter(code_client=existant["external_reference"]).exclude(pk=client.pk)
                if autre.exists():
                    existant = None  # ce SIREN est déjà rattaché à une autre fiche du PSA
        if existant is not None:
            lien, _x = enregistrer_lien(existant, client)
    if lien is None and not creer:
        raise ErreurConnecteur(
            (_("%(nom)s n'existe pas dans Pennylane (code client %(code_client)s) : le créer là-bas avec ce code en référence externe, ou utiliser « Envoyer à Pennylane » sur la fiche.") % {"nom": client.nom, "code_client": client.code_client}))
    if lien is None:
        reponse = api.creer_client(type_client, corps_client(client, creation=True))
        lien, _x = enregistrer_lien(reponse, client)
        return lien, True
    type_distant = (lien.donnees or {}).get("type") or type_client
    if type_distant != type_client:
        raise ErreurConnecteur(
            ((_("%(nom)s est « particulier » dans Pennylane : corriger le type d'un côté ou de l'autre.")
              if type_distant == "individual" else
              _("%(nom)s est « professionnel » dans Pennylane : corriger le type d'un côté ou de l'autre.")) % {"nom": client.nom}))
    reponse = api.modifier_client(type_client, lien.id_externe, corps_client(client, creation=False))
    if reponse.get("id"):
        enregistrer_lien(reponse, client)
    return lien, False


# --- Devis et factures ------------------------------------------------------------------------

def _decimal(valeur):
    if valeur in (None, ""):
        return None
    try:
        return Decimal(str(valeur)).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def _date(valeur):
    return parse_date(valeur) if isinstance(valeur, str) and valeur else None


def _moment(valeur):
    return parse_datetime(valeur) if isinstance(valeur, str) and valeur else None


def champs_document(genre, d):
    """Élément d'API (devis ou facture) → champs du modèle Document."""
    client_pl = (d.get("customer") or {}).get("id")
    champs = {
        "pennylane_client_id": client_pl,
        "libelle": (d.get("label") or "")[:300],
        "date": _date(d.get("date")),
        "echeance": _date(d.get("deadline")),
        "statut": d.get("status") or "",
        "montant_ttc": _decimal(d.get("currency_amount") or d.get("amount")),
        "montant_ht": _decimal(d.get("currency_amount_before_tax")),
        "reference": (d.get("external_reference") or "")[:100],
        "modifie_chez_pennylane": _moment(d.get("updated_at")),
    }
    if genre == Document.Genre.DEVIS:
        champs["numero"] = (d.get("quote_number") or "")[:60]
    else:
        champs.update(
            numero=(d.get("invoice_number") or "")[:60],
            brouillon=bool(d.get("draft")),
            payee=bool(d.get("paid")),
            reste_ttc=_decimal(d.get("remaining_amount_with_tax")),
        )
    return champs


def enregistrer_document(genre, d, clients_par_id=None, proposition=None):
    """Crée ou met à jour la copie locale d'un devis ou d'une facture. Renvoie (document, créé)."""
    champs = champs_document(genre, d)
    client_pl = champs["pennylane_client_id"]
    if clients_par_id is None:
        clients_par_id = dict(liens().exclude(client=None).values_list("id_externe", "client_id"))
    champs["client_id"] = clients_par_id.get(str(client_pl)) if client_pl else None
    if proposition is not None:
        champs["proposition"] = proposition
    elif genre == Document.Genre.DEVIS and champs["reference"]:
        trouvee = Proposition.objects.filter(numero=champs["reference"]).first()
        if trouvee:
            champs["proposition"] = trouvee
    return Document.objects.update_or_create(genre=genre, pennylane_id=d["id"], defaults=champs)


SUITES_DEVIS = {"accepted": Proposition.Statut.ACCEPTEE, "denied": Proposition.Statut.REFUSEE}


def _suivre_proposition(document, journal):
    """Devis accepté ou refusé dans Pennylane → même statut sur la proposition envoyée du PSA."""
    prop = document.proposition
    nouveau = SUITES_DEVIS.get(document.statut)
    if prop and nouveau and prop.statut == Proposition.Statut.ENVOYEE:
        prop.marquer(nouveau)
        journal.note(f"Proposition {prop.numero} passée à « {prop.get_statut_display()} » d'après Pennylane.")


def synchroniser_documents(api, journal):
    """Pennylane → PSA : devis et factures clients (relecture complète, les disparus sont retirés)."""
    clients_par_id = dict(liens().exclude(client=None).values_list("id_externe", "client_id"))
    for genre, elements in ((Document.Genre.DEVIS, api.devis()), (Document.Genre.FACTURE, api.factures())):
        vus = set()
        for d in elements:
            with transaction.atomic():
                document, cree = enregistrer_document(genre, d, clients_par_id)
            vus.add(document.pennylane_id)
            journal.cree() if cree else journal.maj()
            if genre == Document.Genre.DEVIS:
                _suivre_proposition(document, journal)
            if genre == Document.Genre.FACTURE:
                suivre_facture(document)
        disparus = Document.objects.filter(genre=genre).exclude(pennylane_id__in=vus)
        if genre == Document.Genre.FACTURE:
            from facturation.models import Facture
            from facturation.services import document_disparu
            for f in Facture.objects.filter(pennylane_id__in=disparus.values_list("pennylane_id", flat=True)):
                document_disparu(f)
        retires, _ = disparus.delete()
        if retires:
            journal.note(f"{retires} {genre}(s) supprimé(s) dans Pennylane retiré(s) du PSA.")


def _libelle_ligne(ligne):
    """Libellé envoyé à Pennylane : la remise y est écrite, le prix envoyé est déjà remisé."""
    texte = f"{ligne.libelle} (mensuel)" if ligne.recurrent else ligne.libelle
    if ligne.remise:
        remise = f"{ligne.remise.normalize():f}".replace(".", ",")
        prix = f"{ligne.prix_unitaire:.2f}".replace(".", ",")
        texte += (_(" (remise %(remise)s %% sur %(prix)s €)") % {"remise": remise, "prix": prix})
    return texte


def corps_devis(proposition, lien, taux_tva):
    lignes = list(proposition.lignes.select_related("prestation"))
    if not lignes:
        raise ErreurConnecteur(_("La proposition n'a aucune ligne : rien à envoyer."))
    aujourdhui = timezone.localdate()
    validite = proposition.validite if proposition.validite and proposition.validite >= aujourdhui else aujourdhui
    corps = {
        "customer_id": int(lien.id_externe),
        "date": aujourdhui.isoformat(),
        "deadline": validite.isoformat(),
        "external_reference": proposition.numero,
        "invoice_lines": [{
            "label": _libelle_ligne(l)[:250],
            "quantity": float(l.quantite),
            "raw_currency_unit_price": str(l.prix_remise.quantize(Decimal("0.01"))),
            "unit": (l.prestation.get_unite_display() if l.prestation else ("mois" if l.recurrent else "unité")),
            "vat_rate": taux_tva,
        } for l in lignes],
    }
    if proposition.objet:
        corps["pdf_invoice_subject"] = proposition.objet[:250]
    if proposition.conditions:
        corps["pdf_invoice_free_text"] = proposition.conditions
    return corps


def envoyer_proposition(api, proposition, taux_tva="FR_200", creer_client=True):
    """PSA → Pennylane : crée le devis à partir de la proposition. Renvoie le Document créé."""
    deja = proposition.documents_pennylane.filter(genre=Document.Genre.DEVIS).first()
    if deja:
        raise ErreurConnecteur((_("Cette proposition est déjà dans Pennylane (devis %(valeur)s).") % {"valeur": deja.numero or deja.pennylane_id}))
    client = proposition.opportunite.client
    lien, _x = pousser_client(api, client, creer=creer_client)
    reponse = api.creer_devis(corps_devis(proposition, lien, taux_tva))
    document, _x = enregistrer_document(Document.Genre.DEVIS, reponse, {lien.id_externe: client.pk}, proposition)
    return document


# --- Factures préparées par le PSA (app facturation) -------------------------------------------

def suivre_facture(document):
    """Facture lue dans Pennylane → numéro, statut et paiement sur la facture du PSA correspondante."""
    from facturation.services import suivre_document
    facture = suivre_document(document)
    if facture is not None and document.proposition_id is None and facture.proposition is not None:
        Document.objects.filter(pk=document.pk).update(proposition=facture.proposition)
    return facture


def corps_facture(facture, lien, finaliser):
    lignes = list(facture.lignes.all())
    if not lignes:
        raise ErreurConnecteur(_("La facture n'a aucune ligne : rien à envoyer."))
    corps = {
        "customer_id": int(lien.id_externe),
        "date": facture.date.isoformat(),
        "deadline": max(facture.echeance, facture.date).isoformat(),
        "draft": not finaliser,
        "external_reference": facture.reference,
        "invoice_lines": [{
            "label": l.libelle[:250],
            "quantity": float(l.quantite),
            "raw_currency_unit_price": str(l.prix_unitaire),
            "unit": l.unite or "unité",
            "vat_rate": l.taux_tva,
        } for l in lignes],
    }
    if facture.objet:
        corps["pdf_invoice_subject"] = facture.objet[:250]
    if facture.mentions:
        corps["pdf_invoice_free_text"] = facture.mentions
    if facture.est_avoir:
        origine = facture.facture_origine
        if not (origine and origine.pennylane_id):
            raise ErreurConnecteur(_("La facture corrigée par cet avoir n'est pas dans Pennylane."))
        corps["credited_invoice_id"] = origine.pennylane_id
    return corps


def _apres_envoi(facture, reponse, lien):
    from django.utils import timezone as tz
    document, _ = enregistrer_document(Document.Genre.FACTURE, reponse, {lien.id_externe: facture.client_id},
                                       facture.proposition)
    facture.pennylane_id = document.pennylane_id
    facture.erreur = ""
    facture.emise_le = facture.emise_le or tz.now()
    facture.save(update_fields=["pennylane_id", "erreur", "emise_le", "modifie_le"])
    suivre_facture(document)
    facture.refresh_from_db()
    return facture


def emettre_facture(api, facture, finaliser=False, creer_client=True):
    """PSA → Pennylane : crée la facture (brouillon à relire, ou finalisée et numérotée).

    Sans doublon : si un essai précédent a abouti chez Pennylane sans réponse, la facture portant la même
    référence externe est reprise au lieu d'en créer une seconde."""
    from facturation.models import Facture
    if not facture.envoyable:
        raise ErreurConnecteur(_("Cette facture est déjà dans Pennylane."))
    if facture.genre == Facture.Genre.SOLDE:
        attente = facture.echeancier.acomptes.exclude(statut=Facture.Statut.EMISE)
        if attente.exists():
            raise ErreurConnecteur(_("Émettre d'abord les factures d'acompte."))
    try:
        lien, _x = pousser_client(api, facture.client, creer=creer_client)
        try:
            existante = api.facture_par_reference(facture.reference)
        except ErreurConnecteur as e:
            if getattr(e, "statut", None) not in (400, 422):
                raise
            existante = None  # filtre refusé : on crée
        reponse = existante or api.creer_facture(corps_facture(facture, lien, finaliser))
        if existante and finaliser and existante.get("draft"):
            reponse = api.finaliser_facture(existante["id"])
    except ErreurConnecteur as e:
        facture.statut, facture.erreur = Facture.Statut.ERREUR, str(e)[:1000]
        facture.save(update_fields=["statut", "erreur", "modifie_le"])
        raise
    return _apres_envoi(facture, reponse, lien)


def finaliser_facture(api, facture):
    """Brouillon Pennylane → facture finalisée et numérotée."""
    if not facture.finalisable:
        raise ErreurConnecteur(_("Seul un brouillon déjà dans Pennylane se finalise."))
    reponse = api.finaliser_facture(facture.pennylane_id)
    lien = lien_de(facture.client)
    document, _x = enregistrer_document(Document.Genre.FACTURE, reponse,
                                       {lien.id_externe: facture.client_id} if lien else None,
                                       facture.proposition)
    suivre_facture(document)
    facture.refresh_from_db()
    return facture


def emettre_mensualites(api, journal, creer_client=True):
    """Tâche planifiée : prépare les mensualités dues et les envoie (brouillon ou finalisée selon l'échéancier)."""
    from facturation.models import Facture
    from facturation.services import generer_mensualites
    from facturation import contrats
    for f in generer_mensualites():
        journal.note(f"Mensualité {f.reference} préparée.")
    genres = [Facture.Genre.MENSUELLE]
    if contrats.contrats_actifs():  # option « contrats_recurrents »
        creees, alertes = contrats.generer_echeances()
        for f in creees:
            journal.note(f"Échéance de contrat {f.reference} préparée.")
        for a in alertes:
            journal.erreur(a)
        genres.append(Facture.Genre.CONTRAT)
    a_envoyer = Facture.objects.filter(genre__in=genres, statut=Facture.Statut.A_EMETTRE,
                                       date__lte=timezone.localdate()).select_related("echeancier", "client")
    for f in a_envoyer:
        try:
            emettre_facture(api, f, finaliser=contrats.finaliser(f), creer_client=creer_client)
        except ErreurConnecteur as e:
            journal.erreur(f"{f.reference} : {e}")
            continue
        journal.cree()


def lien_pdf(api, document):
    """Adresse du PDF, redemandée à Pennylane (elle n'est valable que 30 minutes)."""
    d = api.un_devis(document.pennylane_id) if document.genre == Document.Genre.DEVIS \
        else api.une_facture(document.pennylane_id)
    url = d.get("public_file_url")
    if not url or not url.startswith("https://"):
        raise ErreurConnecteur(_("Le PDF n'est pas encore prêt dans Pennylane : réessayer dans un instant."))
    return url


def encours(client):
    """Reste à payer TTC du client (factures finalisées non payées) et nombre de factures en retard."""
    factures = Document.objects.filter(client=client, genre=Document.Genre.FACTURE, brouillon=False, payee=False)
    total = sum((f.reste_ttc or Decimal("0") for f in factures), Decimal("0"))
    return total, sum(1 for f in factures if f.en_retard)
