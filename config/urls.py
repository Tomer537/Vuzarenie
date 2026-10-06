"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.contrib import admin
from django.urls import path, include
from apps.catalog import views


# Подписи админки (вместо «Администрирование Django»)
admin.site.site_header = "Navigator"
admin.site.site_title = "Navigator · админка"
admin.site.index_title = "Панель управления"

urlpatterns = [
    path('admin/', admin.site.urls),
    path("", views.home, name="home"),
    path("", include("apps.catalog.urls")),
    path("", include("apps.accounts.urls")),
    path("", include("apps.quiz.urls")),
    path("", include("apps.comments.urls")),
    path("", include("apps.podbor.urls")),
    path("", include("apps.recs.urls")),
]

# Служебные страницы для разработки: только при DEBUG=True
if settings.DEBUG:
    from django.views.defaults import page_not_found
    from apps.quiz.views import dev_figures

    urlpatterns += [
        path("dev/figures/", dev_figures, name="dev_figures"),
        # Страница 404 как на сервере: при DEBUG Django вместо неё показывает отладочную
        path("dev/404/", page_not_found, {"exception": None}, name="dev_404"),
    ]
    # Фото вузов из media/ (на сервере их отдаёт Caddy)
    from django.conf.urls.static import static

    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
