
from django.urls import path
from . import announcement_views

urlpatterns = [
    # ==================================================
    # مدیریت اطلاعیه‌ها توسط مدیر
    # ==================================================

    path(
        '',
        announcement_views.admin_announcements,
        name='admin_announcements'
    ),

    path(
        'create/',
        announcement_views.admin_announcement_create,
        name='admin_announcement_create'
    ),

    path(
        '<int:announcement_id>/edit/',
        announcement_views.admin_announcement_edit,
        name='admin_announcement_edit'
    ),

    path(
        '<int:announcement_id>/delete/',
        announcement_views.admin_announcement_delete,
        name='admin_announcement_delete'
    ),

    path(
        '<int:announcement_id>/pin/',
        announcement_views.admin_announcement_toggle_pin,
        name='admin_announcement_toggle_pin'
    ),

    # ==================================================
    # مشاهده اطلاعیه‌ها توسط دبیر و دانش‌آموز
    # ==================================================

    path(
        'my/',
        announcement_views.user_announcements,
        name='user_announcements'
    ),

    path(
        'my/<int:announcement_id>/',
        announcement_views.announcement_detail,
        name='announcement_detail'
    ),

    # ==================================================
    # تأیید و بستن پنجره اطلاعیه
    # ==================================================

    path(
        '<int:announcement_id>/dismiss/',
        announcement_views.dismiss_announcement,
        name='dismiss_announcement'
    ),
]
