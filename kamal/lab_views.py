
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render

from .models import Subject


def normalize_subject_name(name):
    """یکسان‌سازی حروف فارسی و عربی برای تشخیص نام درس."""
    return (
        name.strip()
        .replace('ي', 'ی')
        .replace('ك', 'ک')
        .replace('‌', ' ')
        .lower()
    )


def get_lab_subject(subject_id, expected_kind):
    subject = get_object_or_404(Subject, id=subject_id)
    name = normalize_subject_name(subject.name)

    if expected_kind == 'physics':
        valid = 'فیزیک' in name or 'physics' in name
    else:
        valid = 'شیمی' in name or 'chemistry' in name

    if not valid:
        from django.http import Http404
        raise Http404('آزمایشگاه برای این درس فعال نیست.')

    return subject


def render_lab(request, subject_id, kind):
    subject = get_lab_subject(subject_id, kind)

    physics_labs = [
        {
            'id': 'circuit',
            'icon': '💡',
            'title': 'مدار الکتریکی و قانون اهم',
            'description': 'تغییر ولتاژ و مقاومت و مشاهده جریان الکتریکی',
            'level': 'مقدماتی',
            'duration': '۷ دقیقه',
        },
        {
            'id': 'motion',
            'icon': '🚗',
            'title': 'حرکت با شتاب ثابت',
            'description': 'بررسی سرعت اولیه، شتاب و زمان حرکت',
            'level': 'متوسط',
            'duration': '۶ دقیقه',
        },
    ]

    chemistry_labs = [
        {
            'id': 'ph',
            'icon': '🧪',
            'title': 'شناساگر اسید و باز',
            'description': 'بررسی pH و تغییر رنگ محلول‌ها',
            'level': 'مقدماتی',
            'duration': '۵ دقیقه',
        },
        {
            'id': 'solution',
            'icon': '⚗️',
            'title': 'ساخت و بررسی محلول',
            'description': 'تغییر مقدار حل‌شونده و حجم حلال',
            'level': 'متوسط',
            'duration': '۸ دقیقه',
        },
        {
            'id': 'reaction',
            'icon': '🔬',
            'title': 'میز واکنش‌های شیمیایی',
            'description': 'ترکیب مواد و بررسی نشانه‌های واکنش',
            'level': 'متوسط',
            'duration': '۱۰ دقیقه',
        },
    ]

    labs = physics_labs if kind == 'physics' else chemistry_labs

    context = {
        'subject': subject,
        'lab_kind': kind,
        'labs': labs,
        'lab_title': (
            'آزمایشگاه فیزیک'
            if kind == 'physics'
            else 'آزمایشگاه شیمی'
        ),
    }

    return render(request, 'kamal/lab_detail.html', context)


@login_required
def physics_lab(request, subject_id):
    return render_lab(request, subject_id, 'physics')


@login_required
def chemistry_lab(request, subject_id):
    return render_lab(request, subject_id, 'chemistry')
