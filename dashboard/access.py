from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

STAFF_ROLES = ("ADMIN",)


def staff_required(view):
    """Logged-out -> login page. Logged-in but not admin -> 403."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_superuser and getattr(request.user, "role", None) not in STAFF_ROLES:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return login_required(wrapper)