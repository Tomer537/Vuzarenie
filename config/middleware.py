"""Middleware для локальной разработки."""
from django.views.defaults import page_not_found


class DebugNotFoundMiddleware:
    """При DEBUG показывает нашу 404 (templates/404.html) вместо отладочной страницы Django.

    Подключается в settings.py только при DEBUG. Отладочная страница со списком адресов —
    по ?debug в адресе. Админку не трогаем: там отладочная полезнее.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (
            response.status_code == 404
            and response.get("Content-Type", "").startswith("text/html")
            and "debug" not in request.GET
            and not request.path.startswith("/admin/")
        ):
            return page_not_found(request, None)
        return response
