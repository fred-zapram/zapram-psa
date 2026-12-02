from django.conf import settings


def oidc(request):
    return {"oidc_active": settings.OIDC_ACTIVE}
