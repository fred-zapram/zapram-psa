from django.utils import translation

from .catalogue import LANGUES, langue


def langues(request):
    """Le sélecteur de langue : la langue active et celles proposées."""
    active = langue(translation.get_language())
    return {"langue_active": active, "langues_proposees": LANGUES}
