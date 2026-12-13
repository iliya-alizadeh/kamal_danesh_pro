
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.views.decorators.http import require_POST
from django.db.models import Q

from .models import (
    Announcement,
    AnnouncementRead,
    AnnouncementDismissal,
    ClassRoom,
    ClassTeacher,
)


# ==================================================
# بررسی نقش کاربران
# ==================================================

def is_site_admin(user):
    return user.is_authenticated and user.role == 'admin'


def get_user_announcements(user):
    """
    دریافت اطلاعیه‌های منتشرشده و مرتبط با کاربر.
    مدیر از بخش مدیریت اطلاعیه‌ها استفاده می‌کند.
    """

    announcements = Announcement.objects.filter(
        is_published=True
    ).select_related(
        'created_by',
        'classroom'
    )

    if user.role == 'student':

        visible_announcements = Q(audience='all') | Q(
            audience='students'
        )

        if user.classroom_id:
            visible_announcements |= Q(
                audience='classroom',
                classroom_id=user.classroom_id
            )

        announcements = announcements.filter(
            visible_announcements
        )

    elif user.role == 'teacher':

        teacher_classroom_ids = ClassTeacher.objects.filter(
            teacher=user
        ).values_list(
            'classroom_id',
            flat=True
        )

        visible_announcements = (
            Q(audience='all') |
            Q(audience='teachers') |
            Q(
                audience='classroom',
                classroom_id__in=teacher_classroom_ids
            )
        )

        announcements = announcements.filter(
            visible_announcements
        ).distinct()

    else:
        return Announcement.objects.none()

    return announcements.order_by(
        '-is_pinned',
        '-published_at',
        '-created_at'
    )


# ==================================================
# مدیریت اطلاعیه‌ها توسط مدیر
# ==================================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_announcements(request):

    announcements = Announcement.objects.select_related(
        'created_by',
        'classroom'
    ).prefetch_related(
        'read_records'
    )

    search = request.GET.get('q', '').strip()
    priority = request.GET.get('priority', '').strip()
    status = request.GET.get('status', '').strip()

    if search:
        announcements = announcements.filter(
            title__icontains=search
        )

    if priority in ['normal', 'important', 'urgent']:
        announcements = announcements.filter(
            priority=priority
        )

    if status == 'published':
        announcements = announcements.filter(
            is_published=True
        )
    elif status == 'draft':
        announcements = announcements.filter(
            is_published=False
        )

    context = {
        'announcements': announcements,
        'classrooms': ClassRoom.objects.filter(
            is_active=True
        ).order_by('grade', 'name'),

        'announcement_count': Announcement.objects.count(),

        'published_count': Announcement.objects.filter(
            is_published=True
        ).count(),

        'draft_count': Announcement.objects.filter(
            is_published=False
        ).count(),

        'urgent_count': Announcement.objects.filter(
            priority='urgent',
            is_published=True
        ).count(),

        'search': search,
        'selected_priority': priority,
        'selected_status': status,
    }

    return render(
        request,
        'kamal/admin_announcements.html',
        context
    )


# ==================================================
# ایجاد اطلاعیه توسط مدیر
# ==================================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_announcement_create(request):

    classrooms = ClassRoom.objects.filter(
        is_active=True
    ).order_by('grade', 'name')

    if request.method == 'POST':

        title = request.POST.get('title', '').strip()
        content = request.POST.get('content', '').strip()
        audience = request.POST.get('audience', 'all')
        priority = request.POST.get('priority', 'normal')
        classroom_id = request.POST.get('classroom_id', '').strip()

        is_published = request.POST.get('is_published') == 'on'
        is_pinned = request.POST.get('is_pinned') == 'on'

        if not title or not content:
            messages.error(
                request,
                'عنوان و متن اطلاعیه الزامی است.'
            )
            return redirect('admin_announcement_create')

        if len(title) > 200:
            messages.error(
                request,
                'عنوان اطلاعیه بیش از حد طولانی است.'
            )
            return redirect('admin_announcement_create')

        if audience not in ['all', 'students', 'teachers', 'classroom']:
            messages.error(
                request,
                'مخاطب انتخاب‌شده معتبر نیست.'
            )
            return redirect('admin_announcement_create')

        if priority not in ['normal', 'important', 'urgent']:
            messages.error(
                request,
                'اهمیت انتخاب‌شده معتبر نیست.'
            )
            return redirect('admin_announcement_create')

        classroom = None

        if audience == 'classroom':

            classroom = ClassRoom.objects.filter(
                id=classroom_id,
                is_active=True
            ).first()

            if classroom is None:
                messages.error(
                    request,
                    'لطفاً یک کلاس معتبر انتخاب کنید.'
                )
                return redirect('admin_announcement_create')

        announcement = Announcement.objects.create(
            title=title,
            content=content,
            audience=audience,
            classroom=classroom,
            priority=priority,
            is_published=is_published,
            is_pinned=is_pinned,
            created_by=request.user,
        )

        messages.success(
            request,
            'اطلاعیه با موفقیت ایجاد شد.'
            if not announcement.is_published
            else 'اطلاعیه با موفقیت منتشر شد.'
        )

        return redirect('admin_announcements')

    return render(
        request,
        'kamal/admin_announcement_form.html',
        {
            'classrooms': classrooms,
            'page_title': 'ایجاد اطلاعیه جدید',
            'announcement': None,
        }
    )


# ==================================================
# ویرایش اطلاعیه توسط مدیر
# ==================================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_announcement_edit(request, announcement_id):

    announcement = get_object_or_404(
        Announcement,
        id=announcement_id
    )

    classrooms = ClassRoom.objects.filter(
        is_active=True
    ).order_by('grade', 'name')

    if request.method == 'POST':

        title = request.POST.get('title', '').strip()
        content = request.POST.get('content', '').strip()
        audience = request.POST.get('audience', 'all')
        priority = request.POST.get('priority', 'normal')
        classroom_id = request.POST.get('classroom_id', '').strip()

        if not title or not content:
            messages.error(
                request,
                'عنوان و متن اطلاعیه الزامی است.'
            )
            return redirect(
                'admin_announcement_edit',
                announcement_id=announcement.id
            )

        if len(title) > 200:
            messages.error(
                request,
                'عنوان اطلاعیه بیش از حد طولانی است.'
            )
            return redirect(
                'admin_announcement_edit',
                announcement_id=announcement.id
            )

        if audience not in ['all', 'students', 'teachers', 'classroom']:
            messages.error(
                request,
                'مخاطب انتخاب‌شده معتبر نیست.'
            )
            return redirect(
                'admin_announcement_edit',
                announcement_id=announcement.id
            )

        if priority not in ['normal', 'important', 'urgent']:
            messages.error(
                request,
                'اهمیت انتخاب‌شده معتبر نیست.'
            )
            return redirect(
                'admin_announcement_edit',
                announcement_id=announcement.id
            )

        classroom = None

        if audience == 'classroom':

            classroom = ClassRoom.objects.filter(
                id=classroom_id,
                is_active=True
            ).first()

            if classroom is None:
                messages.error(
                    request,
                    'کلاس انتخاب‌شده معتبر نیست.'
                )
                return redirect(
                    'admin_announcement_edit',
                    announcement_id=announcement.id
                )

        announcement.title = title
        announcement.content = content
        announcement.audience = audience
        announcement.classroom = classroom
        announcement.priority = priority
        announcement.is_published = (
            request.POST.get('is_published') == 'on'
        )
        announcement.is_pinned = (
            request.POST.get('is_pinned') == 'on'
        )

        announcement.save()

        messages.success(
            request,
            'اطلاعیه ویرایش شد.'
        )

        return redirect('admin_announcements')

    return render(
        request,
        'kamal/admin_announcement_form.html',
        {
            'classrooms': classrooms,
            'page_title': 'ویرایش اطلاعیه',
            'announcement': announcement,
        }
    )


# ==================================================
# حذف اطلاعیه توسط مدیر
# ==================================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
@require_POST
def admin_announcement_delete(request, announcement_id):

    announcement = get_object_or_404(
        Announcement,
        id=announcement_id
    )

    title = announcement.title
    announcement.delete()

    messages.success(
        request,
        f'اطلاعیه «{title}» حذف شد.'
    )

    return redirect('admin_announcements')


# ==================================================
# سنجاق کردن اطلاعیه توسط مدیر
# ==================================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
@require_POST
def admin_announcement_toggle_pin(request, announcement_id):

    announcement = get_object_or_404(
        Announcement,
        id=announcement_id
    )

    announcement.is_pinned = not announcement.is_pinned

    announcement.save(
        update_fields=['is_pinned', 'updated_at']
    )

    messages.success(
        request,
        'وضعیت سنجاق اطلاعیه تغییر کرد.'
    )

    return redirect('admin_announcements')


# ==================================================
# مشاهده اطلاعیه‌ها توسط دبیر و دانش‌آموز
# ==================================================

@login_required
def user_announcements(request):

    if request.user.role == 'admin':
        return redirect('admin_announcements')

    if request.user.role not in ['student', 'teacher']:
        messages.error(
            request,
            'شما اجازه مشاهده اطلاعیه‌ها را ندارید.'
        )
        return redirect('login')

    announcements = get_user_announcements(
        request.user
    )

    read_ids = set(
        AnnouncementRead.objects.filter(
            user=request.user,
            announcement__in=announcements
        ).values_list(
            'announcement_id',
            flat=True
        )
    )

    context = {
        'announcements': announcements,
        'read_ids': read_ids,
        'unread_count': announcements.exclude(
            read_records__user=request.user
        ).distinct().count(),
    }

    return render(
        request,
        'kamal/user_announcements.html',
        context
    )


# ==================================================
# مشاهده جزئیات و ثبت مطالعه اطلاعیه
# ==================================================

@login_required
def announcement_detail(request, announcement_id):

    if request.user.role == 'admin':
        return redirect('admin_announcements')

    if request.user.role not in ['student', 'teacher']:
        messages.error(
            request,
            'شما اجازه مشاهده این اطلاعیه را ندارید.'
        )
        return redirect('login')

    announcement = get_object_or_404(
        get_user_announcements(request.user),
        id=announcement_id
    )

    read_record, created = AnnouncementRead.objects.get_or_create(
        announcement=announcement,
        user=request.user
    )

    return render(
        request,
        'kamal/announcement_detail.html',
        {
            'announcement': announcement,
            'read_record': read_record,
        }
    )


# ==================================================
# تأیید و بستن پنجره اطلاعیه
# ==================================================

@login_required
@require_POST
def dismiss_announcement(request, announcement_id):
    """
    ثبت تأیید کاربر برای بستن Popup.
    این عملیات اطلاعیه را خوانده‌شده محسوب نمی‌کند.
    """

    if request.user.role not in ['student', 'teacher']:
        messages.error(
            request,
            'شما اجازه انجام این عملیات را ندارید.'
        )
        return redirect('login')

    announcement = get_object_or_404(
        get_user_announcements(request.user),
        id=announcement_id
    )

    AnnouncementDismissal.objects.get_or_create(
        announcement=announcement,
        user=request.user
    )

    if request.user.role == 'student':
        return redirect('dashboard')

    return redirect('teacher_panel')
