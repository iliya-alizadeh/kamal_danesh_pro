
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static


urlpatterns = [

    # پنل مدیریت Django
    path(
        'django-admin/',
        admin.site.urls
    ),

    # مسیرهای اپلیکیشن کمال دانش
    path(
        '',
        include('kamal.urls')
    ),

]

# دسترسی به فایل‌های آپلودشده در حالت توسعه
if settings.DEBUG:
    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT
    )
