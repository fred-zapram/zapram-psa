# Zapram PSA

**Le logiciel de gestion libre des prestataires informatiques** : relation client, ventes,
support, parc, documentation et projets dans une seule application, autour d'un seul fichier
clients. Pensé pour les TPE et PME de services informatiques (infogérance, MSP, intégrateurs).

[![Contrôles](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)
Licence [AGPL-3.0-or-later](LICENSE) · Django 5.2 LTS · PostgreSQL · Docker

## Aperçu

<table>
  <tr>
    <td width="50%" valign="top"><a href="docs/images/tableau-de-bord.png"><img src="docs/images/tableau-de-bord.png" alt="Tableau de bord"></a><br><b>Tableau de bord</b><br><sub>Pipeline, prévisions, relances du jour et nouvelles pistes.</sub></td>
    <td width="50%" valign="top"><a href="docs/images/pipeline.png"><img src="docs/images/pipeline.png" alt="Pipeline commercial"></a><br><b>Pipeline commercial</b><br><sub>Les affaires par étape, à glisser-déposer, avec leur prochaine relance.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="docs/images/client.png"><img src="docs/images/client.png" alt="Fiche client"></a><br><b>Fiche client</b><br><sub>Tout ce qui concerne un client : tickets, affaires, relances, contacts, contrats.</sub></td>
    <td width="50%" valign="top"><a href="docs/images/devis.png"><img src="docs/images/devis.png" alt="Devis"></a><br><b>Devis</b><br><sub>Ponctuel et récurrent séparés, versions, annexes, PDF, envoi et signature.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="docs/images/tickets.png"><img src="docs/images/tickets.png" alt="Tickets de support"></a><br><b>Tickets de support</b><br><sub>Mail, portail et téléphone dans une seule file, avec priorités et échéances.</sub></td>
    <td width="50%" valign="top"><a href="docs/images/ticket.png"><img src="docs/images/ticket.png" alt="Un ticket"></a><br><b>Un ticket</b><br><sub>Échanges avec le client, notes internes, chrono, échéances SLA, escalade.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="docs/images/portail.png"><img src="docs/images/portail.png" alt="Portail client"></a><br><b>Portail client</b><br><sub>Vos clients signalent un incident et suivent leurs demandes, à vos couleurs.</sub></td>
    <td width="50%" valign="top"><a href="docs/images/integrations.png"><img src="docs/images/integrations.png" alt="Intégrations"></a><br><b>Intégrations</b><br><sub>Une vingtaine de connecteurs : MDM, RMM, réseau, distributeurs, facturation, visio.</sub></td>
  </tr>
</table>

Captures prises avec le thème par défaut et des données fictives. Les couleurs, le logo et
l'identité des PDF se règlent par un thème ([docs/configuration.md](docs/configuration.md)).

## Ce que fait Zapram PSA

| Module | En bref |
| --- | --- |
| **Relation client** | Clients professionnels et particuliers, sites, contacts, contrats, historique, annuaire des entreprises (SIREN), synchronisation des annuaires clients (Entra ID, Google Workspace, SCIM, Active Directory) |
| **Commerce** | Pistes, pipeline à glisser-déposer, devis versionnés avec annexes et proposition commerciale en PDF, signature électronique (Docuseal), bons de commande et rendez-vous, facturation préparée par le PSA et émise par Pennylane |
| **Support** | Tickets par mail, portail client et téléphone, SLA en heures ouvrées, forfaits d'heures prépayés, chrono, base de connaissances, problèmes (ITIL), prise en main à distance, portail client cloisonné |
| **Parc et contrats** | Appareils remontés des MDM et RMM (Mosyle, Jamf, Intune, Datto, UniFi…), périmètre des contrats d'infogérance |
| **Documentation** | Documentation permanente par client, secrets lus à la demande dans 1Password (jamais stockés), PDF LaTeX |
| **Projets** | Projets issus des bons de commande, tâches en tableau, modèles, temps passé |

Une vingtaine de connecteurs se branchent depuis *Réglages › Intégrations*. Le détail des écrans
et des règles métier est dans [docs/fonctionnalites.md](docs/fonctionnalites.md).

## Installer

| Votre cas | Guide |
| --- | --- |
| Un serveur ou une VM Linux, la voie recommandée | [Docker Compose](docs/installation/docker-compose.md) |
| Vous utilisez déjà Coolify | [Coolify](docs/installation/coolify.md) |
| Pas de conteneurs sur la machine | [VM Ubuntu sans conteneur](docs/installation/vm-sans-conteneur.md) |
| Un cluster existant | [Kubernetes](docs/installation/kubernetes.md) |

En bref, avec Docker Compose sur une VM Ubuntu 24.04 dont le nom pointe déjà vers elle :

```sh
git clone https://github.com/fred-zapram/zapram-psa.git /opt/zapram-psa && cd /opt/zapram-psa
cp .env.exemple .env && nano .env                # société, domaines, connexion ; aucun mot de passe
sudo install -m 755 outils/psa-secrets /usr/local/sbin/
sudo psa-secrets generer DJANGO_SECRET_KEY       # secrets chiffrés sur le disque, jamais affichés
sudo psa-secrets generer POSTGRES_PASSWORD 32
sudo cp systemd/zapram-psa-compose.service /etc/systemd/system/zapram-psa.service
sudo systemctl enable --now zapram-psa
```

Puis : [brancher le fournisseur d'identité](docs/identite.md), [régler l'installation](docs/configuration.md)
et [mettre en place les sauvegardes](docs/exploitation.md).

## Documentation

- [Choisir son installation et dimensionner le serveur](docs/installation/README.md)
- [Référence des réglages](docs/configuration.md)
- [Secrets : chiffrés sur le disque, déchiffrés en mémoire](docs/secrets.md)
- [Connexion : Authentik, Keycloak, Microsoft Entra ID](docs/identite.md)
- [Exploitation : sauvegardes, restauration, mises à jour, supervision](docs/exploitation.md)
- [Fonctionnalités et règles métier](docs/fonctionnalites.md)
- [Développer et contribuer](docs/developpement.md) · [CONTRIBUTING.md](CONTRIBUTING.md)
- [Intégrations : écrire un connecteur](integrations/README.md)

## Sécurité

Connexion unique par OpenID Connect (double authentification chez le fournisseur), droits par
module selon les groupes, portail client cloisonné, secrets chiffrés sur le disque et déchiffrés
en mémoire ([docs/secrets.md](docs/secrets.md)), 1Password pour la documentation des clients,
services durcis, image construite et analysée à chaque modification.
Signaler une faille : [SECURITY.md](SECURITY.md).

## Qui est derrière, et prestations

Zapram PSA est conçu et développé par Fred Beurrier, société [Zapram](https://www.zapram.fr), avec l'aide de
Claude Code. Il est né d'un besoin réel : gérer une activité de services informatiques avec un
seul outil.

Le logiciel est libre et gratuit, sans version payante ni fonction bridée. L'entraide passe par les
tickets GitHub, sans engagement de délai.

Zapram propose des prestations sur devis : installation et mise en service, reprise de vos données,
personnalisation, connecteurs sur mesure, hébergement et maintenance, formation, et plus largement
l'infogérance de votre système d'information. Contact : [www.zapram.fr](https://www.zapram.fr).

## Licence

Zapram PSA est un logiciel libre distribué sous la licence
[GNU Affero General Public License, version 3 ou ultérieure](LICENSE). Si vous proposez une version
modifiée à des utilisateurs à travers un réseau, vous devez leur donner accès à son code source.
Composants tiers : voir [NOTICE](NOTICE).
