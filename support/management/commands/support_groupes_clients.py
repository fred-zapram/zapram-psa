"""Range les comptes du portail dans le groupe Authentik de leur client.

    python manage.py support_groupes_clients              # montre ce qui serait fait
    python manage.py support_groupes_clients --appliquer  # le fait

Un groupe par client qui a un domaine mail ou un compte invité, nommé par son code client
(« Client - CU2701-0003 ») avec, dans ses attributs, le code client et les domaines.
Ces groupes ne sont liés à aucune application : seul « Support - clients » ouvre le portail.
"""
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from clients.models import Client
from support import authentik
from support.models import InvitationPortail
from django.utils.translation import gettext as _, gettext_lazy


class Command(BaseCommand):
    help = gettext_lazy("Crée ou met à jour les groupes Authentik des clients et y range les comptes du portail.")

    def add_arguments(self, parser):
        parser.add_argument("--appliquer", action="store_true", help=_("Modifier Authentik (sinon simple aperçu)."))

    def handle(self, *args, appliquer=False, **options):
        if not authentik.configure():
            raise CommandError(_("SUPPORT_AUTHENTIK_JETON absent : rien à faire."))
        clients = (Client.objects.filter(Q(domaines_mail__isnull=False)
                                          | Q(contacts__invitation_portail__compte_authentik__isnull=False))
                   .distinct().order_by("code_client"))
        for client in clients:
            comptes = list(InvitationPortail.objects.filter(contact__clients=client, compte_authentik__isnull=False)
                           .values_list("compte_authentik", flat=True))
            nom = authentik.nom_groupe_client(client)
            domaines = ", ".join(authentik.attributs_groupe_client(client)["zapram_psa"]["domaines"]) or _("aucun domaine")
            if not appliquer:
                self.stdout.write((_("%(nom)s (%(domaines)s) : %(len)s compte(s)") % {"nom": nom, "domaines": domaines, "len": len(comptes)}))
                continue
            try:
                authentik.groupe_client(client)
                ranges = sum(1 for pk in comptes if authentik.ranger_dans_groupes_clients(pk, [client]))
            except authentik.ErreurAuthentik as e:
                raise CommandError(f"{nom} : {e}") from e
            self.stdout.write((_("%(nom)s (%(domaines)s) : %(ranges)s/%(len)s compte(s) rangé(s)") % {"nom": nom, "domaines": domaines, "ranges": ranges, "len": len(comptes)}))
        if not appliquer:
            self.stdout.write(_("Aperçu seulement : relancez avec --appliquer pour modifier Authentik."))
