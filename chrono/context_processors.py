def chronos(request):
    """Chronos de la personne connectée, pour l'indicateur de l'en-tête."""
    user = getattr(request, "user", None)
    if getattr(request, "portail", False) or not (user and user.is_authenticated and user.is_staff):
        return {}
    if request.path.startswith(("/admin/", "/oidc/", "/sante/")):
        return {}
    from .services import chronos_de
    return {"mes_chronos": chronos_de(user)}
