from django.contrib import admin
from django.conf import settings
from django.conf.urls.static import static
from django.urls import path, include
from django.shortcuts import redirect
from APP.views import kezdolap


urlpatterns = [
    path('', kezdolap, name='kezdolap'),
    path('hazioldal/', include('APP.urls')),
    path('naplo/', include('app_naplo.urls')),
    path('accounts/', include('django.contrib.auth.urls')),
    path('admin/', admin.site.urls, {'extra_context': {'subtitle': 'alcim'}}),
]

urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

