def modules(request):
    """`modules` dans les gabarits : {% if 'commercial' in modules %} ; `ordre_menu` : rang de chaque module."""
    from django.utils.functional import SimpleLazyObject

    from .modules import menu_replis, ordre_menu
    user = getattr(request, "user", None)
    return {"modules": getattr(request, "modules", frozenset()),
            "ordre_menu": SimpleLazyObject(lambda: ordre_menu(user)),
            "menu_replis": SimpleLazyObject(lambda: menu_replis(user))}
