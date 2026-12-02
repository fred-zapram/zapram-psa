"""Jeu de données fictif pour essayer les écrans en local. Refusé hors DEBUG."""
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from clients.models import Client, Contact, Contrat, Note, Site, creer_grille_exemple
from commercial.models import (Activite, Etape, LigneProposition, Opportunite, Piste, Prestation,
                               Proposition)


class Command(BaseCommand):
    help = "Crée des sociétés, affaires et relances fictives (essai local uniquement)."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Réservé à l'essai local (DJANGO_DEBUG=1) : jamais en production.")
        if Client.objects.exists():
            raise CommandError("La base contient déjà des sociétés.")
        j = timezone.localdate()
        creer_grille_exemple()
        demo, _ = User.objects.get_or_create(username="demo", defaults={
            "first_name": "Camille", "last_name": "Martin", "is_staff": True, "is_superuser": True})
        demo.set_password("demo-psa")
        demo.save()

        def societe(nom, statut, type_="pro", secteur="", commune="", cp="", km=None, montagne=False, **k):
            c = Client.objects.create(nom=nom, statut=statut, type=type_, secteur=secteur,
                                      responsable=demo, **k)
            if commune:
                Site.objects.create(client=c, commune=commune, code_postal=cp, distance_ar_km=km,
                                    montagne=montagne)
            return c

        def contact(c, prenom, nom, role, mobile, email=""):
            p = Contact.objects.create(prenom=prenom, nom=nom, role=role, mobile=mobile, email=email)
            p.clients.add(c)
            return p

        menuiserie = societe("Menuiserie Duval", "client", secteur="Artisanat", commune="Valence", cp="26000",
                             km=Decimal("4"), source="recommandation", telephone="04 65 71 11 22",
                             email="atelier@menuiserie-duval.example", siren="812345678", effectif=6)
        cabinet = societe("Cabinet infirmier Rivière", "client", secteur="Santé", commune="Tournon", cp="07300",
                          km=Decimal("16"), source="reseau", telephone="04 65 71 44 55")
        garage = societe("Garage des Alpes", "prospect", secteur="Automobile", commune="Die",
                         cp="26150", km=Decimal("34"), montagne=True, source="site", telephone="04 65 71 66 77")
        boulangerie = societe("Boulangerie Le Fournil", "prospect", secteur="Commerce", commune="Chabeuil",
                              cp="26120", km=Decimal("22"), source="recommandation", apporteur="Sophie Duval")
        avocats = societe("Cabinet Martin Avocats", "prospect", secteur="Juridique", commune="Montélimar",
                          cp="26200", km=Decimal("56"), source="linkedin")
        durand = societe("DURAND Marie", "client", type_="part", commune="Bourg-lès-Valence", cp="26500",
                         km=Decimal("7"), source="appel", telephone="06 12 00 11 22")
        societe("Transports Benoît", "ancien", secteur="Transport", commune="Crest", cp="26400", km=Decimal("28"))
        societe("Scierie du Vercors", "suspect", secteur="Bois", commune="La Chapelle-en-Vercors", cp="26420",
                km=Decimal("88"))

        sophie = contact(menuiserie, "Sophie", "Duval", "Dirigeante", "06 22 33 44 55", "sophie@menuiserie-duval.example")
        marc = contact(cabinet, "Marc", "Rivière", "Infirmier titulaire", "06 33 44 55 66")
        paul = contact(garage, "Paul", "Ferrand", "Gérant", "06 44 55 66 77", "paul@garage-des-alpes.example")
        thomas = contact(boulangerie, "Thomas", "Girard", "Gérant", "06 55 66 77 88")
        claire = contact(avocats, "Claire", "Martin", "Associée", "06 66 77 88 99", "c.martin@martin-avocats.example")

        Contrat.objects.create(client=menuiserie, type="maintenance", intitule="Maintenance 6 postes + NAS",
                               debut=j - timedelta(days=200), fin=j + timedelta(days=45),
                               heures_incluses=24, montant_ht=Decimal("2880"))
        Contrat.objects.create(client=cabinet, type="maintenance", intitule="Maintenance cabinet",
                               debut=j - timedelta(days=90), montant_ht=Decimal("1440"))
        Contrat.objects.create(client=durand, type="heures", intitule="Forfait 5 h",
                               debut=j - timedelta(days=30), fin=j + timedelta(days=335),
                               heures_incluses=5, montant_ht=Decimal("300"))

        for c, d, t, texte in [
            (menuiserie, 1, "appel", "Sophie demande un devis pour un poste DAO supplémentaire à l'atelier."),
            (cabinet, 3, "visite", "Remplacement du lecteur de carte Vitale, test avec le logiciel métier : OK."),
            (garage, 5, "mail", "Envoi de notre présentation et de deux références dans l'automobile."),
            (boulangerie, 8, "visite", "Premier rendez-vous découverte : caisse vieillissante, pas de sauvegarde."),
            (durand, 12, "appel", "Imprimante Wi-Fi perdue après changement de box. Réglé à distance en 20 min."),
        ]:
            Note.objects.create(client=c, date=j - timedelta(days=d), type=t, texte=texte, auteur=demo)

        for lib, prix, unite, rec in [
            ("Audit du système d'information", "650", "forfait", False),
            ("Installation et configuration d'un poste", "180", "forfait", False),
            ("Maintenance et supervision", "39", "poste_mois", True),
            ("Sauvegarde externalisée", "29", "mois", True),
            ("Assistance et régie", "72", "heure", False),
            ("Mise en place Microsoft 365", "480", "forfait", False),
        ]:
            Prestation.objects.create(libelle=lib, prix_unitaire=Decimal(prix), unite=unite, recurrent=rec)
        presta = {p.libelle: p for p in Prestation.objects.all()}
        etape = {e.nom: e for e in Etape.objects.all()}

        def affaire(c, intitule, nom_etape, ponctuel, mensuel, jours, ct=None, **k):
            o = Opportunite.objects.create(client=c, intitule=intitule, etape=etape[nom_etape],
                                           montant_ht=Decimal(ponctuel), montant_mensuel=Decimal(mensuel),
                                           cloture_prevue=j + timedelta(days=jours), contact=ct,
                                           responsable=demo, **k)
            if etape[nom_etape].est_close:
                o.changer_etape(etape[nom_etape])
            return o

        a1 = affaire(garage, "Refonte du réseau et sauvegarde", "Proposition envoyée", 2400, 97, 20, paul,
                     concurrents="Prestataire actuel (indépendant)")
        a2 = affaire(boulangerie, "Caisse, Wi-Fi client et sauvegarde", "Qualification", 1800, 29, 35, thomas)
        a3 = affaire(avocats, "Infogérance 8 postes", "Découverte", 650, 312, 60, claire)
        a4 = affaire(menuiserie, "Poste DAO pour l'atelier", "Négociation", 2150, 39, 10, sophie)
        affaire(cabinet, "Migration Microsoft 365", "Gagnée", 480, 0, -4, marc)
        affaire(durand, "Renouvellement du forfait 10 h", "Découverte", 550, 0, 25)
        affaire(garage, "Téléphonie IP", "Perdue", 1200, 45, -10, paul, motif_perte="Concurrent retenu")

        p = Proposition.objects.create(opportunite=a1, objet="Refonte du réseau et sauvegarde")
        for lib, q in [("Audit du système d'information", 1), ("Installation et configuration d'un poste", 5),
                       ("Maintenance et supervision", 5), ("Sauvegarde externalisée", 1)]:
            pr = presta[lib]
            LigneProposition.objects.create(proposition=p, prestation=pr, libelle=lib, quantite=q,
                                            prix_unitaire=pr.prix_unitaire, recurrent=pr.recurrent)
        p.marquer(Proposition.Statut.ENVOYEE)
        Proposition.objects.filter(pk=p.pk).update(envoyee_le=j - timedelta(days=11))
        Activite.objects.filter(opportunite=a1).update(echeance=j - timedelta(days=1))
        p2 = Proposition.objects.create(opportunite=a4, objet="Poste DAO pour l'atelier")
        LigneProposition.objects.create(proposition=p2, libelle="Station de travail DAO, écran 27 pouces",
                                        quantite=1, prix_unitaire=Decimal("1970"))
        LigneProposition.objects.create(proposition=p2, prestation=presta["Installation et configuration d'un poste"],
                                        libelle="Installation et configuration d'un poste", quantite=1,
                                        prix_unitaire=Decimal("180"))

        for o, t, objet, d in [
            (a2, "rdv", "Visite sur place : relevé du câblage", 0),
            (a4, "appel", "Valider la configuration avec Sophie", 0),
            (a3, "mail", "Envoyer le questionnaire d'audit", 2),
            (a2, "tache", "Préparer la proposition", 5),
        ]:
            Activite.objects.create(opportunite=o, type=t, objet=objet, echeance=j + timedelta(days=d),
                                    responsable=demo)
        Activite.objects.create(client=durand, type="appel", objet="Proposer le renouvellement du forfait",
                                echeance=j + timedelta(days=3), responsable=demo)
        Activite.objects.create(opportunite=a1, type="rdv", objet="Rendez-vous découverte au garage", fait=True,
                                echeance=j - timedelta(days=18), resultat="Réseau vieillissant, aucune sauvegarde.")

        for nom, soc, ct, source, score, besoin in [
            ("Demande de devis : 3 postes et une imprimante", "Fleuriste Les Jardins d'Élise", "Élise Bernard",
             "site", 70, "Ouverture d'une seconde boutique en mars, besoin de 3 postes et d'une imprimante."),
            ("Sauvegarde après une panne de disque", "Cabinet comptable Perrin", "Luc Perrin", "recommandation", 85,
             "A perdu une journée de travail la semaine dernière. Recommandé par Marc Rivière."),
            ("Aide pour un nouvel ordinateur", "", "Jeanne Faure", "appel", 40,
             "Particulier, souhaite un transfert de ses photos et de sa messagerie."),
        ]:
            Piste.objects.create(nom=nom, societe=soc, contact_nom=ct, source=source, score=score,
                                 besoin=besoin, responsable=demo)
        self.stdout.write(self.style.SUCCESS("Données de démonstration créées. Compte : demo / demo-psa"))
