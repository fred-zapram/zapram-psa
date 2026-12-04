"""Préparation des factures d'un devis accepté (sans appel à Pennylane).

Règles françaises tenues ici :
- l'acompte porte la mention du devis et du pourcentage ; sa TVA est celle des lignes du devis ;
- la facture de solde reprend toutes les lignes ponctuelles du devis et déduit chaque acompte en
  citant son numéro et sa date : les acomptes doivent donc être émis (numérotés) avant le solde ;
- une facture émise ne se modifie ni ne se supprime : on la corrige par un avoir qui cite son numéro ;
- la numérotation continue est celle de Pennylane, jamais celle du PSA.
"""
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from commercial.models import Proposition
from langues import nombres

from .models import Echeancier, Facture, LigneFacture, arrondi

CENT = Decimal("100")


def _date(d):
    return d.strftime("%d/%m/%Y")


def taux_tva_defaut():
    """Taux du réglage Pennylane (« Taux de TVA des devis ») s'il existe, sinon 20 %."""
    try:
        from integrations.registre import connecteur
        c = connecteur("pennylane")
        return (c.reglage("tva") if c else None) or "FR_200"
    except Exception:  # base pas encore migrée, connecteur absent…
        return "FR_200"


def pourcentage_defaut():
    from django.conf import settings
    return Decimal(str(getattr(settings, "FACTURATION_ACOMPTE_POURCENTAGE", 30)))


# --- Échéancier --------------------------------------------------------------------------------

def ouvrir_echeancier(proposition):
    """Échéancier du devis, créé au premier besoin. Le devis doit être accepté (signé)."""
    if proposition.statut != Proposition.Statut.ACCEPTEE:
        raise ValidationError("Seul un devis accepté se facture.")
    echeancier, cree = Echeancier.objects.get_or_create(
        proposition=proposition,
        defaults={"client": proposition.opportunite.client, "acompte_pourcentage": pourcentage_defaut(),
                  "taux_tva": taux_tva_defaut()})
    return echeancier, cree


def reference(echeancier, suffixe):
    return f"{echeancier.proposition.numero}-{suffixe}"


def _nouvelle_facture(echeancier, genre, suffixe, lignes, utilisateur=None, client=None, base=None,
                      premier_sans_numero=False, **champs):
    """Crée la facture « à émettre » et ses lignes ; suffixe numéroté si déjà pris (AC1, AC2…).

    Sans échéancier (facture d'interventions), `client` et `base` (début de la référence) sont donnés.
    `premier_sans_numero` : « T202701 », puis « T202701-2 »… si la référence est déjà prise."""
    client = client or echeancier.client
    base = base or echeancier.proposition.numero
    if "{n}" in suffixe:
        n = 1
        while True:
            essai = suffixe.format(n="" if premier_sans_numero and n == 1 else
                                   (f"-{n}" if premier_sans_numero else n))
            if not Facture.objects.filter(reference=f"{base}-{essai}").exists():
                break
            n += 1
        suffixe = essai
    facture = Facture.objects.create(
        echeancier=echeancier, client=client, genre=genre, reference=f"{base}-{suffixe}",
        cree_par=utilisateur if (utilisateur and utilisateur.is_authenticated) else None, **champs)
    for i, (libelle, quantite, prix, unite, taux) in enumerate(lignes):
        LigneFacture.objects.create(facture=facture, libelle=libelle[:250], quantite=quantite, prix_unitaire=prix,
                                    unite=unite or "", taux_tva=taux, ordre=i)
    return facture


def _ligne_devis(echeancier, l, suffixe_libelle=""):
    """Ligne du devis → (libellé, quantité, prix unitaire net HT, unité, taux)."""
    quantite = l.quantite or Decimal("1")
    brut = arrondi(quantite * l.prix_unitaire)
    prix = l.prix_unitaire if l.total == brut else arrondi(l.total / quantite)
    libelle = l.libelle
    remise = getattr(l, "remise", None)
    if remise:
        libelle += f" (remise {Decimal(remise).normalize():f} %)".replace(".", ",")
    unite = l.prestation.get_unite_display() if getattr(l, "prestation", None) else ("mois" if l.recurrent else "")
    return (libelle + suffixe_libelle, quantite, prix, unite, echeancier.taux_tva)


# --- Acompte, solde, totale --------------------------------------------------------------------

@transaction.atomic
def preparer_acompte(echeancier, pourcentage=None, utilisateur=None):
    pourcentage = Decimal(str(pourcentage if pourcentage is not None else echeancier.acompte_pourcentage))
    if pourcentage <= 0 or pourcentage > 100:
        raise ValidationError("Le pourcentage d'acompte va de 0 à 100 %.")
    if echeancier.facture_finale:
        raise ValidationError("La facture de solde existe déjà : plus d'acompte possible.")
    if echeancier.total_ponctuel <= 0:
        raise ValidationError("Le devis n'a pas de montant ponctuel : rien à facturer en acompte.")
    deja = echeancier.pourcentage_acomptes
    if deja + pourcentage > 100:
        raise ValidationError(f"Les acomptes dépasseraient le devis ({deja:g} % déjà facturés).")
    prop = echeancier.proposition
    montant = arrondi(echeancier.total_ponctuel * pourcentage / CENT)
    texte_pct = f"{pourcentage:g}".replace(".", ",")
    libelle = f"Acompte de {texte_pct} % sur le devis {prop.numero}"
    if prop.objet:
        libelle += f" : {prop.objet}"
    return _nouvelle_facture(
        echeancier, Facture.Genre.ACOMPTE, "AC{n}", [(libelle, Decimal("1"), montant, "", echeancier.taux_tva)],
        utilisateur, pourcentage=pourcentage, objet=f"Acompte, devis {prop.numero}",
        mentions=(f"Facture d'acompte de {texte_pct} % sur le devis n° {prop.numero} du "
                  f"{_date(timezone.localtime(prop.cree_le).date())}, montant total HT "
                  f"{_euros(echeancier.total_ponctuel)}."))


def _euros(montant):
    """Montant en devise principale, au format de la langue active."""
    return nombres.montant(montant, 2)


@transaction.atomic
def preparer_solde(echeancier, utilisateur=None):
    """Facture de solde (acomptes déduits) ou facture totale (sans acompte)."""
    if echeancier.facture_finale:
        raise ValidationError("La facture de solde existe déjà.")
    if not echeancier.lignes_ponctuelles:
        raise ValidationError("Le devis n'a pas de ligne ponctuelle : seules les mensualités se facturent.")
    acomptes = list(echeancier.acomptes.order_by("date", "pk"))
    attente = [a for a in acomptes if a.statut != Facture.Statut.EMISE or not a.numero]
    if attente:
        raise ValidationError("Émettre d'abord les acomptes dans Pennylane : le solde doit citer leur numéro "
                              f"({', '.join(a.reference for a in attente)}).")
    prop = echeancier.proposition
    lignes = [_ligne_devis(echeancier, l) for l in echeancier.lignes_ponctuelles]
    for a in acomptes:
        lignes.append((f"Acompte déjà facturé : facture n° {a.numero} du {_date(a.date)}", Decimal("1"),
                       -a.total_ht, "", echeancier.taux_tva))
        for avoir in a.avoirs.exclude(statut=Facture.Statut.ANNULEE):
            lignes.append((f"Avoir n° {avoir.numero or avoir.reference} sur cet acompte", Decimal("1"),
                           -avoir.total_ht, "", echeancier.taux_tva))
    genre = Facture.Genre.SOLDE if acomptes else Facture.Genre.TOTALE
    mentions = f"Devis n° {prop.numero}."
    if acomptes:
        mentions = (f"Facture de solde du devis n° {prop.numero}. Acomptes déduits : "
                    + ", ".join(f"n° {a.numero} du {_date(a.date)}" for a in acomptes) + ".")
    facture = _nouvelle_facture(echeancier, genre, "SOL" if acomptes else "FAC", lignes, utilisateur,
                                objet=prop.objet or f"Devis {prop.numero}", mentions=mentions)
    if facture.total_ht < 0:
        raise ValidationError("Les acomptes dépassent le devis : faire plutôt un avoir.")
    return facture


# --- Mensualités -------------------------------------------------------------------------------

@transaction.atomic
def preparer_mensualite(echeancier, debut, fin, utilisateur=None):
    if echeancier.factures.filter(genre=Facture.Genre.MENSUELLE, periode_debut=debut).exclude(
            statut=Facture.Statut.ANNULEE).exists():
        raise ValidationError(f"La mensualité du {_date(debut)} existe déjà.")
    if not echeancier.lignes_mensuelles:
        raise ValidationError("Le devis n'a pas de ligne mensuelle.")
    periode = f" : du {_date(debut)} au {_date(fin)}"
    lignes = [_ligne_devis(echeancier, l, periode) for l in echeancier.lignes_mensuelles]
    prop = echeancier.proposition
    date = debut if echeancier.terme == Echeancier.Terme.ECHOIR else fin + timedelta(days=1)
    return _nouvelle_facture(
        echeancier, Facture.Genre.MENSUELLE, f"M{debut:%Y%m%d}", lignes, utilisateur,
        date=max(date, timezone.localdate()), periode_debut=debut, periode_fin=fin,
        objet=f"Abonnement {debut:%m/%Y}, devis {prop.numero}",
        mentions=f"Abonnement selon le devis n° {prop.numero}, période du {_date(debut)} au {_date(fin)}.")


def generer_mensualites(jusquau=None, utilisateur=None):
    """Prépare toutes les mensualités dues des échéanciers actifs. Renvoie les factures créées."""
    creees = []
    for e in Echeancier.objects.filter(actif=True, mensuel_debut__isnull=False).select_related("proposition"):
        for debut, fin in e.periodes_a_facturer(jusquau):
            creees.append(preparer_mensualite(e, debut, fin, utilisateur))
    return creees


# --- Avoirs et annulation ----------------------------------------------------------------------

@transaction.atomic
def preparer_avoir(facture, utilisateur=None):
    """Avoir total d'une facture émise : mêmes lignes en négatif, numéro d'origine cité."""
    if facture.est_avoir:
        raise ValidationError("On ne fait pas d'avoir sur un avoir.")
    if facture.statut != Facture.Statut.EMISE or not facture.numero:
        raise ValidationError("Seule une facture émise (numérotée) se corrige par un avoir. "
                              "Une facture pas encore émise s'annule simplement.")
    if facture.avoirs.exclude(statut=Facture.Statut.ANNULEE).exists():
        raise ValidationError("Cette facture a déjà un avoir.")
    lignes = [(l.libelle, l.quantite, -l.prix_unitaire, l.unite, l.taux_tva) for l in facture.lignes.all()]
    if facture.genre == Facture.Genre.TICKETS:
        from .tickets import liberer
        liberer(facture)  # le temps annulé redevient à facturer (facture corrigée à refaire)
    return _nouvelle_facture(
        facture.echeancier, Facture.Genre.AVOIR, "AV{n}", lignes, utilisateur, facture_origine=facture,
        client=facture.client, base=None if facture.echeancier_id else facture.reference,
        objet=f"Avoir sur la facture n° {facture.numero}",
        mentions=f"Avoir annulant la facture n° {facture.numero} du {_date(facture.date)}.",
        periode_debut=facture.periode_debut, periode_fin=facture.periode_fin)


def annuler(facture):
    """Abandonne une facture qui n'est pas encore partie chez Pennylane."""
    if not facture.envoyable:
        raise ValidationError("Facture déjà dans Pennylane : la supprimer là-bas si c'est un brouillon, "
                              "sinon faire un avoir.")
    facture.statut = Facture.Statut.ANNULEE
    facture.save(update_fields=["statut", "modifie_le"])
    if facture.genre == Facture.Genre.TICKETS:
        from .tickets import liberer
        liberer(facture)


# --- Retour de Pennylane -----------------------------------------------------------------------

def suivre_document(document):
    """Copie le numéro, le statut et le paiement d'une facture lue dans Pennylane sur la facture du PSA."""
    facture = Facture.objects.filter(pennylane_id=document.pennylane_id).first()
    if facture is None and document.reference:
        facture = Facture.objects.filter(reference=document.reference, pennylane_id__isnull=True).first()
    if facture is None:
        return None
    facture.pennylane_id = document.pennylane_id
    facture.numero = document.numero or facture.numero
    facture.statut_pennylane = document.statut
    facture.payee = document.payee
    if facture.statut != Facture.Statut.ANNULEE:
        facture.statut = Facture.Statut.BROUILLON if document.brouillon else Facture.Statut.EMISE
    if document.date and not document.brouillon:
        facture.date = document.date
    facture.save()
    return facture


def document_disparu(facture):
    """Brouillon supprimé dans Pennylane : la facture redevient « à émettre » (rien n'était numéroté)."""
    if facture.statut == Facture.Statut.BROUILLON:
        facture.statut, facture.pennylane_id, facture.statut_pennylane = Facture.Statut.A_EMETTRE, None, ""
        facture.save()
