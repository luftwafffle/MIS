"""Middleware и декораторы разграничения доступа по таблице mis_users."""

from functools import wraps

from django.contrib import messages
from django.shortcuts import redirect

from .models import MisUser


class MisAuthMiddleware:
    """Прикрепляет текущего пользователя МИС (request.mis_user) из сессии."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        login = request.session.get('mis_user_login')
        request.mis_user = None
        if login:
            request.mis_user = (
                MisUser.objects.select_related('employee')
                .filter(login=login)
                .first()
            )
            if request.mis_user is None:
                request.session.pop('mis_user_login', None)
        return self.get_response(request)


def mis_login_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not getattr(request, 'mis_user', None):
            return redirect(f'/login/?next={request.path}')
        return view_func(request, *args, **kwargs)

    return _wrapped


def mis_role_required(*allowed_roles):
    """Ограничивает доступ к представлению указанными ролями mis_users.access_level."""

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            user = getattr(request, 'mis_user', None)
            if not user:
                return redirect(f'/login/?next={request.path}')
            if allowed_roles and user.access_level not in allowed_roles:
                messages.error(
                    request,
                    f'Доступ запрещён: операция недоступна для роли «{user.get_access_level_display()}».',
                )
                return redirect('dashboard')
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator
