# Zapram PSA

**🇫🇷 [Français](#-français)** · **🇺🇸 [English (US)](#-english-us)**

[![Contrôles / Checks](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)
[AGPL-3.0-or-later](LICENSE) · Django 5.2 LTS · PostgreSQL · Docker

## 🇫🇷 Français

**Le logiciel de gestion libre des prestataires informatiques** : relation client, ventes,
support, parc, documentation et projets dans une seule application, autour d'un seul fichier
clients. Pensé pour les TPE et PME de services informatiques (infogérance, MSP, intégrateurs).
Interface en français et en anglais (britannique ou américain), au choix de chaque utilisateur.

### Aperçu

<table>
  <tr>
    <td width="50%" valign="top"><a href="docs/images/fr/tableau-de-bord.png"><img src="docs/images/fr/tableau-de-bord.png" alt="Tableau de bord"></a><br><b>Tableau de bord</b><br><sub>Pipeline, prévisions, relances du jour et nouvelles pistes.</sub></td>
    <td width="50%" valign="top"><a href="docs/images/fr/pipeline.png"><img src="docs/images/fr/pipeline.png" alt="Pipeline commercial"></a><br><b>Pipeline commercial</b><br><sub>Les affaires par étape, à glisser-déposer, avec leur prochaine relance.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="docs/images/fr/client.png"><img src="docs/images/fr/client.png" alt="Fiche client"></a><br><b>Fiche client</b><br><sub>Tout ce qui concerne un client : tickets, affaires, relances, contacts, contrats.</sub></td>
    <td width="50%" valign="top"><a href="docs/images/fr/devis.png"><img src="docs/images/fr/devis.png" alt="Devis"></a><br><b>Devis</b><br><sub>Ponctuel et récurrent séparés, versions, annexes, PDF, envoi et signature.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="docs/images/fr/tickets.png"><img src="docs/images/fr/tickets.png" alt="Tickets de support"></a><br><b>Tickets de support</b><br><sub>Mail, portail et téléphone dans une seule file, avec priorités et échéances.</sub></td>
    <td width="50%" valign="top"><a href="docs/images/fr/ticket.png"><img src="docs/images/fr/ticket.png" alt="Un ticket"></a><br><b>Un ticket</b><br><sub>Échanges avec le client, notes internes, chrono, échéances SLA, escalade.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="docs/images/fr/portail.png"><img src="docs/images/fr/portail.png" alt="Portail client"></a><br><b>Portail client</b><br><sub>Vos clients signalent un incident et suivent leurs demandes, à vos couleurs.</sub></td>
    <td width="50%" valign="top"><a href="docs/images/fr/integrations.png"><img src="docs/images/fr/integrations.png" alt="Intégrations"></a><br><b>Intégrations</b><br><sub>Une vingtaine de connecteurs : MDM, RMM, réseau, distributeurs, facturation, visio.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="docs/images/fr/tableau-de-bord-sombre.png"><img src="docs/images/fr/tableau-de-bord-sombre.png" alt="Mode sombre"></a><br><b>Mode sombre</b><br><sub>Chaque écran existe en clair et en sombre, au choix ou selon le système.</sub></td>
    <td width="50%" valign="top"><a href="docs/images/fr/ticket-sombre.png"><img src="docs/images/fr/ticket-sombre.png" alt="Un ticket en mode sombre"></a><br><b>Un ticket en mode sombre</b><br><sub>Les mêmes contrastes lisibles (WCAG AA) dans les deux modes.</sub></td>
  </tr>
</table>

Captures prises avec le thème par défaut et des données fictives. Sa palette décline le Pantone
14-4812 Aqua Splash, avec des contrastes WCAG AA en mode clair et sombre. Les couleurs, le logo et
l'identité des PDF se règlent par un thème ([docs/configuration.md](docs/configuration.md)).

### Ce que fait Zapram PSA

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

### Installer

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

### Documentation

- [Choisir son installation et dimensionner le serveur](docs/installation/README.md)
- [Référence des réglages](docs/configuration.md)
- [Secrets : chiffrés sur le disque, déchiffrés en mémoire](docs/secrets.md)
- [Connexion : Authentik, Keycloak, Microsoft Entra ID](docs/identite.md)
- [Exploitation : sauvegardes, restauration, mises à jour, supervision](docs/exploitation.md)
- [Fonctionnalités et règles métier](docs/fonctionnalites.md)
- [Développer et contribuer](docs/developpement.md) · [CONTRIBUTING.md](CONTRIBUTING.md)
- [Intégrations : écrire un connecteur](integrations/README.md)

### Sécurité

Connexion unique par OpenID Connect (double authentification chez le fournisseur), droits par
module selon les groupes, portail client cloisonné, secrets chiffrés sur le disque et déchiffrés
en mémoire ([docs/secrets.md](docs/secrets.md)), 1Password pour la documentation des clients,
services durcis, image construite et analysée à chaque modification.
Signaler une faille : [SECURITY.md](SECURITY.md).

### Qui est derrière, et prestations

Zapram PSA est conçu et développé par Fred Beurrier, société [Zapram](https://www.zapram.fr), avec l'aide de
Claude Code. Il est né d'un besoin réel : gérer une activité de services informatiques avec un
seul outil.

Le logiciel est libre et gratuit, sans version payante ni fonction bridée. L'entraide passe par les
tickets GitHub, sans engagement de délai.

Zapram propose des prestations sur devis : installation et mise en service, reprise de vos données,
personnalisation, connecteurs sur mesure, hébergement et maintenance, formation, et plus largement
l'infogérance de votre système d'information. Contact : [www.zapram.fr](https://www.zapram.fr).

### Licence

Zapram PSA est un logiciel libre distribué sous la licence
[GNU Affero General Public License, version 3 ou ultérieure](LICENSE). Si vous proposez une version
modifiée à des utilisateurs à travers un réseau, vous devez leur donner accès à son code source.
Composants tiers : voir [NOTICE](NOTICE).

[↑ Haut de page](#zapram-psa)

---

## 🇺🇸 English (US)

**Free and open-source business software for IT service providers**: CRM, sales, support,
assets, documentation and projects in one application, built around a single client database.
Designed for small and mid-sized IT service companies (managed services, MSPs, integrators).
The interface is available in French and English (UK or US), chosen by each user.

### Screenshots

<table>
  <tr>
    <td width="50%" valign="top"><a href="docs/images/en/tableau-de-bord.png"><img src="docs/images/en/tableau-de-bord.png" alt="Dashboard"></a><br><b>Dashboard</b><br><sub>Pipeline, forecast, today's follow-ups and new leads.</sub></td>
    <td width="50%" valign="top"><a href="docs/images/en/pipeline.png"><img src="docs/images/en/pipeline.png" alt="Sales pipeline"></a><br><b>Sales pipeline</b><br><sub>Deals by stage, drag and drop, each with its next follow-up.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="docs/images/en/client.png"><img src="docs/images/en/client.png" alt="Client record"></a><br><b>Client record</b><br><sub>Everything about a client: tickets, deals, follow-ups, contacts, contracts.</sub></td>
    <td width="50%" valign="top"><a href="docs/images/en/devis.png"><img src="docs/images/en/devis.png" alt="Quotes"></a><br><b>Quotes</b><br><sub>One-time and recurring lines kept apart, versions, appendices, PDF, sending and e-signature.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="docs/images/en/tickets.png"><img src="docs/images/en/tickets.png" alt="Support tickets"></a><br><b>Support tickets</b><br><sub>Email, portal and phone in a single queue, with priorities and due dates.</sub></td>
    <td width="50%" valign="top"><a href="docs/images/en/ticket.png"><img src="docs/images/en/ticket.png" alt="A ticket"></a><br><b>A ticket</b><br><sub>Client conversation, internal notes, timer, SLA deadlines, escalation.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="docs/images/en/portail.png"><img src="docs/images/en/portail.png" alt="Client portal"></a><br><b>Client portal</b><br><sub>Your clients report issues and track their requests, in your brand colors.</sub></td>
    <td width="50%" valign="top"><a href="docs/images/en/integrations.png"><img src="docs/images/en/integrations.png" alt="Integrations"></a><br><b>Integrations</b><br><sub>About twenty connectors: MDM, RMM, networking, distributors, billing, video calls.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="docs/images/en/tableau-de-bord-sombre.png"><img src="docs/images/en/tableau-de-bord-sombre.png" alt="Dark mode"></a><br><b>Dark mode</b><br><sub>Every screen comes in light and dark, by choice or following the system.</sub></td>
    <td width="50%" valign="top"><a href="docs/images/en/ticket-sombre.png"><img src="docs/images/en/ticket-sombre.png" alt="A ticket in dark mode"></a><br><b>A ticket in dark mode</b><br><sub>The same readable contrast (WCAG AA) in both modes.</sub></td>
  </tr>
</table>

Screenshots taken with the default theme and sample data. Its palette is built around Pantone
14-4812 Aqua Splash, with WCAG AA contrast in both light and dark mode. Colors, logo and PDF
branding are set through a theme ([docs/configuration.md](docs/configuration.md), in French).

### What Zapram PSA does

| Module | In short |
| --- | --- |
| **Client relations** | Business and individual clients, sites, contacts, contracts, history, French company registry lookup (SIREN), client directory sync (Entra ID, Google Workspace, SCIM, Active Directory) |
| **Sales** | Leads, drag-and-drop pipeline, versioned quotes with appendices and a PDF proposal, e-signature (Docuseal), sales orders and appointments, invoices prepared in the PSA and issued by Pennylane |
| **Support** | Tickets by email, client portal and phone, SLAs in business hours, prepaid hour blocks, timer, knowledge base, problems (ITIL), remote control, isolated client portal |
| **Assets and contracts** | Devices pulled from MDM and RMM tools (Mosyle, Jamf, Intune, Datto, UniFi…), managed services contract scope |
| **Documentation** | Living documentation for each client, secrets read on demand from 1Password (never stored), LaTeX PDFs |
| **Projects** | Projects created from sales orders, task boards, templates, time tracking |

About twenty connectors are switched on from *Settings › Integrations*. Screens and business rules
are described in [docs/fonctionnalites.md](docs/fonctionnalites.md) (in French).

### Install

| Your setup | Guide (in French) |
| --- | --- |
| A Linux server or VM, the recommended path | [Docker Compose](docs/installation/docker-compose.md) |
| You already use Coolify | [Coolify](docs/installation/coolify.md) |
| No containers on the machine | [Ubuntu VM without containers](docs/installation/vm-sans-conteneur.md) |
| An existing cluster | [Kubernetes](docs/installation/kubernetes.md) |

In short, with Docker Compose on an Ubuntu 24.04 VM whose domain name already points to it:

```sh
git clone https://github.com/fred-zapram/zapram-psa.git /opt/zapram-psa && cd /opt/zapram-psa
cp .env.exemple .env && nano .env                # company, domains, sign-in; no passwords
sudo install -m 755 outils/psa-secrets /usr/local/sbin/
sudo psa-secrets generer DJANGO_SECRET_KEY       # secrets encrypted on disk, never displayed
sudo psa-secrets generer POSTGRES_PASSWORD 32
sudo cp systemd/zapram-psa-compose.service /etc/systemd/system/zapram-psa.service
sudo systemctl enable --now zapram-psa
```

Then [connect your identity provider](docs/identite.md), [configure the installation](docs/configuration.md)
and [set up backups](docs/exploitation.md). To show the interface in American English by default,
set `PSA_LANGUE=en-us`.

### Documentation (in French)

- [Choosing an installation and sizing the server](docs/installation/README.md)
- [Settings reference](docs/configuration.md)
- [Secrets: encrypted on disk, decrypted in memory](docs/secrets.md)
- [Sign-in: Authentik, Keycloak, Microsoft Entra ID](docs/identite.md)
- [Operations: backups, restore, updates, monitoring](docs/exploitation.md)
- [Features and business rules](docs/fonctionnalites.md)
- [Development and contributing](docs/developpement.md) · [CONTRIBUTING.md](CONTRIBUTING.md)
- [Integrations: writing a connector](integrations/README.md)

### Security

Single sign-on with OpenID Connect (two-factor authentication at the identity provider),
per-module permissions based on groups, isolated client portal, secrets encrypted on disk and
decrypted in memory ([docs/secrets.md](docs/secrets.md)), 1Password for client documentation,
hardened services, container image built and scanned on every change.
To report a vulnerability: [SECURITY.md](SECURITY.md).

### Who's behind it, and services

Zapram PSA is designed and developed by Fred Beurrier, of [Zapram](https://www.zapram.fr), with
help from Claude Code. It grew out of a real need: running an IT services business with a single
tool.

The software is free and open source, with no paid edition and no locked features. Community help
happens through GitHub issues, with no guaranteed response time.

Zapram offers paid services on quote: installation and setup, data migration, customization,
custom connectors, hosting and maintenance, training, and more broadly managed IT for your
business. Contact: [www.zapram.fr](https://www.zapram.fr).

### License

Zapram PSA is free software distributed under the
[GNU Affero General Public License, version 3 or later](LICENSE). If you make a modified version
available to users over a network, you must give them access to its source code.
Third-party components: see [NOTICE](NOTICE).

[↑ Back to top](#zapram-psa)
