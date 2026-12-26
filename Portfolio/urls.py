"""
URL configuration for Portfolio project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.1/topics/http/urls/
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
from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from portman.views_admin import admin_login, stats_view
from portman.views_media import media


urlpatterns = [

    path('admin/portman-stats/', admin.site.admin_view(stats_view), name='portman_stats'),
    path('admin/login/', admin_login),
    path('admin/', admin.site.urls),
    re_path(r'^%s(?P<path>.*)$' % settings.MEDIA_URL.lstrip('/'), media, name='media'),
    path('', include('portman.urls')),
]
