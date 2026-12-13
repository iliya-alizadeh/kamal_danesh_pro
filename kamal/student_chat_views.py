
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from .models import (
    User,
    Subject,
    DirectMessage,
    ClassTeacher,
)


def is_student(user):
    return user.is_authenticated and user.role == 'student'


def get_student_teacher_assignments(student):
    """
    دریافت استادها و درس‌های اختصاص‌یافته به کلاس همین دانش‌آموز.
    """

    if not student.classroom_id:
        return ClassTeacher.objects.none()

    if not student.classroom.is_active:
        return ClassTeacher.objects.none()

    return ClassTeacher.objects.filter(
        classroom=student.classroom,
        classroom__is_active=True,
        teacher__role='teacher',
        teacher__is_active=True,
    ).select_related(
        'teacher',
        'subject',
        'classroom',
    ).order_by(
        'teacher__first_name',
        'teacher__last_name',
        'subject__name',
    )


def get_student_teachers(student):
    """
    فقط استادهای اختصاص‌یافته به کلاس دانش‌آموز.
    """

    assignments = get_student_teacher_assignments(student)

    teacher_ids = assignments.values_list(
        'teacher_id',
        flat=True
    ).distinct()

    return User.objects.filter(
        id__in=teacher_ids,
        role='teacher',
        is_active=True,
    ).order_by(
        'first_name',
        'last_name',
        'username',
    )


def get_student_subjects(student):
    """
    درس‌های اختصاص‌یافته به کلاس دانش‌آموز.
    """

    assignments = get_student_teacher_assignments(student)

    subject_ids = assignments.values_list(
        'subject_id',
        flat=True
    ).distinct()

    return Subject.objects.filter(
        id__in=subject_ids
    ).order_by('name')


def build_teacher_items(student, assignments):
    """
    ساخت کارت استادها همراه درس‌ها، آخرین پیام و پیام‌های خوانده‌نشده.
    استادهایی که هنوز پیامی ندارند نیز نمایش داده می‌شوند.
    """

    teacher_data = {}

    for assignment in assignments:

        teacher = assignment.teacher

        if teacher.id not in teacher_data:
            teacher_data[teacher.id] = {
                'teacher': teacher,
                'subjects': [],
            }

        if assignment.subject not in teacher_data[teacher.id]['subjects']:
            teacher_data[teacher.id]['subjects'].append(
                assignment.subject
            )

    teacher_items = []

    for teacher_id, data in teacher_data.items():

        teacher = data['teacher']

        conversation = DirectMessage.objects.filter(
            Q(sender=student, receiver=teacher)
            | Q(sender=teacher, receiver=student)
        ).filter(
            Q(classroom=student.classroom)
            | Q(classroom__isnull=True)
        )

        last_message = conversation.order_by(
            '-created_at',
            '-id',
        ).first()

        unread_count = conversation.filter(
            sender=teacher,
            receiver=student,
            is_read=False,
        ).count()

        teacher_items.append({
            'teacher': teacher,
            'subjects': data['subjects'],
            'last_message': last_message,
            'unread_count': unread_count,
        })

    # استادهای دارای پیام خوانده‌نشده بالاتر قرار می‌گیرند.
    # سپس آخرین گفت‌وگوها نمایش داده می‌شوند.
    # استادهای بدون پیام نیز بدون ایجاد خطا در انتهای فهرست قرار می‌گیرند.
    teacher_items.sort(
        key=lambda item: (
            item['unread_count'] == 0,
            -item['last_message'].created_at.timestamp()
            if item['last_message'] else float('inf'),
        )
    )

    return teacher_items


@login_required
@user_passes_test(is_student, login_url='login')
def student_messages(request):
    """
    فهرست استادهای کلاس دانش‌آموز.
    دانش‌آموز می‌تواند با استاد بدون سابقه پیام نیز گفتگو را آغاز کند.
    """

    student = request.user

    assignments = get_student_teacher_assignments(student)

    teachers = get_student_teachers(student)

    teacher_items = build_teacher_items(
        student,
        assignments,
    )

    unread_total = sum(
        item['unread_count']
        for item in teacher_items
    )

    context = {
        'student': student,
        'teachers': teachers,
        'teacher_items': teacher_items,
        'unread_total': unread_total,
        'sidebar_subjects': get_student_subjects(student),
    }

    return render(
        request,
        'kamal/student_messages.html',
        context,
    )


@login_required
@user_passes_test(is_student, login_url='login')
def student_chat(request, teacher_id):
    """
    گفتگوی خصوصی دانش‌آموز با استاد کلاس خودش.
    امکان شروع گفتگو بدون پیام قبلی وجود دارد.
    """

    student = request.user

    # دانش‌آموز باید کلاس فعال داشته باشد.
    if not student.classroom_id or not student.classroom.is_active:

        messages.error(
            request,
            'برای دسترسی به پیام‌رسان، ابتدا باید کلاس شما مشخص شود.'
        )

        return redirect('student_messages')

    # استاد باید واقعاً به کلاس این دانش‌آموز اختصاص داده شده باشد.
    assignments = get_student_teacher_assignments(student)

    teacher_assignments = assignments.filter(
        teacher_id=teacher_id
    )

    teacher = get_object_or_404(
        User,
        id=teacher_id,
        role='teacher',
        is_active=True,
        pk__in=teacher_assignments.values_list(
            'teacher_id',
            flat=True
        ),
    )

    # دریافت پیام‌های همین دانش‌آموز و همین استاد
    conversation = DirectMessage.objects.filter(
        Q(sender=student, receiver=teacher)
        | Q(sender=teacher, receiver=student)
    ).filter(
        Q(classroom=student.classroom)
        | Q(classroom__isnull=True)
    ).select_related(
        'sender',
        'receiver',
    ).order_by(
        'created_at',
        'id',
    )

    # ارسال پیام جدید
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
                sender=student,
                receiver=teacher,
                classroom=student.classroom,
                body=body,
            )

            messages.success(
                request,
                'پیام شما با موفقیت ارسال شد.'
            )

            return redirect(
                'student_chat',
                teacher_id=teacher.id,
            )

    # خوانده‌شدن پیام‌های دریافتی از همین استاد
    DirectMessage.objects.filter(
        sender=teacher,
        receiver=student,
        is_read=False,
    ).filter(
        Q(classroom=student.classroom)
        | Q(classroom__isnull=True)
    ).update(
        is_read=True,
    )

    # به‌روزرسانی فهرست استادها
    assignments = get_student_teacher_assignments(student)

    teachers = get_student_teachers(student)

    teacher_items = build_teacher_items(
        student,
        assignments,
    )

    unread_total = sum(
        item['unread_count']
        for item in teacher_items
    )

    context = {
        'student': student,
        'teacher': teacher,
        'teachers': teachers,
        'teacher_items': teacher_items,
        'conversation': conversation,
        'unread_total': unread_total,
        'sidebar_subjects': get_student_subjects(student),
    }

    return render(
        request,
        'kamal/student_chat.html',
        context,
    )
