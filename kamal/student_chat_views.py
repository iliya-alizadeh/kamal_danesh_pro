from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from .models import User, Subject, DirectMessage


def is_student(user):
    return user.is_authenticated and user.role == 'student'


def get_student_teachers(student):
    """
    استادهایی که حداقل یک درس در سامانه دارند.
    در حال حاضر همه درس‌ها برای دانش‌آموز قابل مشاهده‌اند.
    """

    teacher_ids = Subject.objects.filter(
        teacher__isnull=False
    ).values_list(
        'teacher_id',
        flat=True
    ).distinct()

    return User.objects.filter(
        role='teacher',
        is_active=True,
        id__in=teacher_ids
    ).prefetch_related(
        'teaching_subjects'
    ).order_by(
        'first_name',
        'last_name',
        'username'
    )


def build_teacher_items(student, teachers):
    """
    ساخت اطلاعات فهرست استادها، آخرین پیام و تعداد پیام‌های خوانده‌نشده.
    """

    teacher_items = []

    for teacher in teachers:

        conversation = DirectMessage.objects.filter(
            Q(sender=student, receiver=teacher)
            | Q(sender=teacher, receiver=student)
        )

        last_message = conversation.order_by(
            '-created_at',
            '-id'
        ).first()

        unread_count = conversation.filter(
            sender=teacher,
            receiver=student,
            is_read=False
        ).count()

        teacher_subjects = list(
            teacher.teaching_subjects.all()
        )

        teacher_items.append({
            'teacher': teacher,
            'subjects': teacher_subjects,
            'last_message': last_message,
            'unread_count': unread_count,
        })

    return teacher_items


@login_required
@user_passes_test(is_student, login_url='login')
def student_messages(request):
    """
    فهرست استادهایی که دانش‌آموز می‌تواند با آن‌ها گفت‌وگو کند.
    """

    teachers = get_student_teachers(request.user)

    teacher_items = build_teacher_items(
        request.user,
        teachers
    )

    context = {
        'student': request.user,
        'teachers': teachers,
        'teacher_items': teacher_items,
        'sidebar_subjects': Subject.objects.all().order_by('name'),
    }

    return render(
        request,
        'kamal/student_messages.html',
        context
    )


@login_required
@user_passes_test(is_student, login_url='login')
def student_chat(request, teacher_id):
    """
    گفت‌وگوی خصوصی دانش‌آموز با یکی از استادهای دارای درس.
    """

    teacher = get_object_or_404(
        User,
        id=teacher_id,
        role='teacher',
        is_active=True
    )

    # دانش‌آموز فقط با استادهایی می‌تواند چت کند که درس دارند.
    if not Subject.objects.filter(
        teacher=teacher
    ).exists():

        messages.error(
            request,
            'این استاد در حال حاضر درسی برای ارائه ندارد.'
        )

        return redirect('student_messages')

    # ارسال پیام
    if request.method == 'POST':

        body = request.POST.get(
            'body',
            ''
        ).strip()

        if not body:

            messages.error(
                request,
                'متن پیام نمی‌تواند خالی باشد.'
            )

        elif len(body) > 10000:

            messages.error(
                request,
                'متن پیام نباید بیشتر از ۱۰ هزار کاراکتر باشد.'
            )

        else:

            DirectMessage.objects.create(
                sender=request.user,
                receiver=teacher,
                body=body
            )

            return redirect(
                'student_chat',
                teacher_id=teacher.id
            )

    # دریافت پیام‌های همین دو کاربر
    conversation = DirectMessage.objects.filter(
        Q(sender=request.user, receiver=teacher)
        | Q(sender=teacher, receiver=request.user)
    ).select_related(
        'sender',
        'receiver'
    ).order_by(
        'created_at',
        'id'
    )

    # فقط پیام‌های دریافتی از همین استاد خوانده‌شده می‌شوند.
    DirectMessage.objects.filter(
        sender=teacher,
        receiver=request.user,
        is_read=False
    ).update(
        is_read=True
    )

    # فهرست استادها و اطلاعات پیام‌ها
    teachers = get_student_teachers(request.user)

    teacher_items = build_teacher_items(
        request.user,
        teachers
    )

    context = {
        'student': request.user,
        'teacher': teacher,
        'teachers': teachers,
        'teacher_items': teacher_items,
        'conversation': conversation,
        'sidebar_subjects': Subject.objects.all().order_by('name'),
    }

    return render(
        request,
        'kamal/student_chat.html',
        context
    )