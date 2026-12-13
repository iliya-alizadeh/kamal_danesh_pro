
import os
import re
from datetime import datetime

from django.db import models, transaction
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db.models import Sum, Avg, F, Count
from django.views.decorators.http import require_POST

from .models import (
    User,
    Subject,
    Section,
    LessonNote,
    StudySession,
    GradeRecord,
    Challenge,
    Quiz,
    Question,
    Choice,
    QuizAttempt,
    StudentAnswer,
    Attendance,
    ClassRoom,
    ClassTeacher,
)


# ==========================================
# بررسی دسترسی مدیر
# ==========================================

def is_site_admin(user):
    return user.is_authenticated and user.role == 'admin'


admin_required = [
    login_required,
    user_passes_test(is_site_admin, login_url='login'),
]


# ==========================================
# اطلاعات مشترک صفحات مدیریت
# ==========================================

def admin_base_context(request):
    return {
        'admin_user': request.user,
        'sidebar_subjects': Subject.objects.all().order_by('name'),
    }


def admin_user_redirect(role):
    if role == 'teacher':
        return redirect('admin_teachers')
    return redirect('admin_students')


def get_teacher_subject_ids(request):
    subject_ids = request.POST.getlist('subject_ids')

    if not subject_ids:
        single_id = request.POST.get('subject_id', '').strip()
        if single_id:
            subject_ids = [single_id]

    return list(dict.fromkeys(subject_ids))


# ==========================================
# خانه پنل مدیریت
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_panel(request):

    context = admin_base_context(request)

    teachers = User.objects.filter(
        role='teacher'
    ).prefetch_related(
        'class_assignments__classroom',
        'class_assignments__subject',
        'subjects'
    ).order_by(
        'first_name',
        'last_name',
        'username'
    )

    students = User.objects.filter(
        role='student'
    ).annotate(
        admin_grade_average=Avg('grades__score')
    ).order_by(
        'first_name',
        'last_name',
        'username'
    )

    ranking_students = User.objects.filter(
        role='student'
    ).annotate(
        admin_grade_average=Avg('grades__score')
    ).order_by(
        F('admin_grade_average').desc(nulls_last=True),
        'first_name',
        'last_name'
    )

    for rank, student in enumerate(ranking_students, start=1):
        student.admin_rank = rank
        student.admin_grade_average = (
            round(float(student.admin_grade_average), 2)
            if student.admin_grade_average is not None
            else 0
        )

    context.update({
        'student_count': students.count(),
        'teacher_count': teachers.count(),
        'subject_count': Subject.objects.count(),
        'challenge_count': Challenge.objects.count(),
        'note_count': LessonNote.objects.count(),
        'teachers': teachers,
        'students': students,
        'subjects': Subject.objects.all().order_by('name'),
        'ranking_students': ranking_students,
        'classroom_count': ClassRoom.objects.count(),
    })

    return render(request, 'kamal/admin_panel.html', context)


# ==========================================
# فهرست استادها
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_teachers(request):

    teachers = User.objects.filter(
        role='teacher'
    ).prefetch_related(
        'class_assignments__classroom',
        'class_assignments__subject',
        'subjects'
    ).order_by(
        'first_name',
        'last_name',
        'username'
    )

    context = admin_base_context(request)

    context.update({
        'teachers': teachers,
        'teacher_count': teachers.count(),
    })

    return render(request, 'kamal/admin_teachers.html', context)


# ==========================================
# فهرست دانش‌آموزان
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_students(request):

    students = User.objects.filter(
        role='student'
    ).select_related(
        'classroom'
    ).annotate(
        admin_grade_average=Avg('grades__score')
    ).order_by(
        'first_name',
        'last_name',
        'username'
    )

    for student in students:

        study_minutes = StudySession.objects.filter(
            student=student
        ).aggregate(
            total=Sum('duration_minutes')
        )['total'] or 0

        grade_average = student.admin_grade_average or 0
        attempts = QuizAttempt.objects.filter(student=student)

        student.admin_study_hours = round(study_minutes / 60, 1)
        student.admin_grade_average = round(float(grade_average), 2)
        student.admin_quiz_count = attempts.count()
        student.admin_completed_quiz_count = attempts.filter(
            is_completed=True
        ).count()

    context = admin_base_context(request)

    context.update({
        'students': students,
        'student_count': students.count(),
    })

    return render(request, 'kamal/admin_students.html', context)


# ==========================================
# فهرست درس‌ها
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_subjects(request):

    subjects = Subject.objects.prefetch_related(
        'sections',
        'class_assignments__teacher',
        'class_assignments__classroom',
        'assigned_teachers'
    ).order_by('name')

    context = admin_base_context(request)

    context.update({
        'subjects': subjects,
        'subject_count': subjects.count(),
    })

    return render(request, 'kamal/admin_subjects.html', context)


# ==========================================
# ایجاد استاد
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_create_teacher(request):

    if request.method == 'POST':
        return create_user_account(request, role='teacher')

    context = admin_base_context(request)
    context['subjects'] = Subject.objects.all().order_by('name')

    return render(request, 'kamal/admin_create_teacher.html', context)


# ==========================================
# ایجاد دانش‌آموز
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_create_student(request):

    if request.method == 'POST':
        return create_user_account(request, role='student')

    context = admin_base_context(request)

    context['classrooms'] = ClassRoom.objects.filter(
        is_active=True
    ).order_by('grade', 'name')

    return render(request, 'kamal/admin_create_student.html', context)


# ==========================================
# تابع مشترک ساخت حساب کاربری
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def create_user_account(request, role):

    if request.method != 'POST':
        return admin_user_redirect(role)

    if role not in ['teacher', 'student']:
        messages.error(request, 'نوع حساب کاربری معتبر نیست.')
        return redirect('admin_panel')

    username = request.POST.get('username', '').strip()
    password = request.POST.get('password', '')
    password_confirm = request.POST.get('password_confirm', '')

    first_name = request.POST.get('first_name', '').strip()
    last_name = request.POST.get('last_name', '').strip()
    email = request.POST.get('email', '').strip()

    school = request.POST.get('school', '').strip()
    grade = request.POST.get('grade', '').strip()
    study_field = request.POST.get('study_field', '').strip()
    phone = request.POST.get('phone', '').strip()

    if not username or not password:
        messages.error(request, 'نام کاربری و رمز عبور الزامی هستند.')
        return admin_user_redirect(role)

    if len(username) > 150:
        messages.error(request, 'نام کاربری بیش از حد طولانی است.')
        return admin_user_redirect(role)

    if User.objects.filter(username__iexact=username).exists():
        messages.error(request, 'این نام کاربری قبلاً استفاده شده است.')
        return admin_user_redirect(role)

    if len(password) < 8:
        messages.error(request, 'رمز عبور باید حداقل ۸ کاراکتر باشد.')
        return admin_user_redirect(role)

    if password != password_confirm:
        messages.error(request, 'تکرار رمز عبور مطابقت ندارد.')
        return admin_user_redirect(role)

    selected_classroom = None

    if role == 'student':
        classroom_id = request.POST.get('classroom_id', '').strip()

        if classroom_id:
            selected_classroom = ClassRoom.objects.filter(
                id=classroom_id,
                is_active=True
            ).first()

            if selected_classroom is None:
                messages.error(request, 'کلاس انتخاب‌شده معتبر نیست.')
                return admin_user_redirect(role)

    try:
        with transaction.atomic():

            user = User.objects.create_user(
                username=username,
                password=password,
                first_name=first_name,
                last_name=last_name,
                email=email,
                role=role,
                school=school,
                grade=grade,
                study_field=study_field,
                phone=phone,
                is_active=True,
            )

            if role == 'student' and selected_classroom:
                user.classroom = selected_classroom
                user.save(update_fields=['classroom'])

    except Exception:
        messages.error(request, 'هنگام ایجاد حساب خطایی رخ داد.')
        return admin_user_redirect(role)

    if role == 'teacher':
        messages.success(
            request,
            'استاد جدید با موفقیت ایجاد شد. اکنون می‌توانید درس‌های او را انتخاب کنید.'
        )
    else:
        messages.success(request, 'دانش‌آموز جدید با موفقیت ایجاد شد.')

    return admin_user_redirect(role)


# ==========================================
# ویرایش استاد
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_edit_teacher(request, user_id):

    teacher = get_object_or_404(
        User,
        id=user_id,
        role='teacher'
    )

    if request.method == 'POST':

        username = request.POST.get('username', '').strip()

        if not username:
            messages.error(request, 'نام کاربری الزامی است.')
            return redirect('admin_edit_teacher', user_id=teacher.id)

        if len(username) > 150:
            messages.error(request, 'نام کاربری بیش از حد طولانی است.')
            return redirect('admin_edit_teacher', user_id=teacher.id)

        if User.objects.filter(
            username__iexact=username
        ).exclude(id=teacher.id).exists():
            messages.error(request, 'این نام کاربری قبلاً استفاده شده است.')
            return redirect('admin_edit_teacher', user_id=teacher.id)

        subject_ids = get_teacher_subject_ids(request)

        if any(not subject_id.isdigit() for subject_id in subject_ids):
            messages.error(request, 'یکی از درس‌های انتخاب‌شده معتبر نیست.')
            return redirect('admin_edit_teacher', user_id=teacher.id)

        subject_ids = [int(subject_id) for subject_id in subject_ids]

        valid_subject_ids = set(
            Subject.objects.filter(
                id__in=subject_ids
            ).values_list('id', flat=True)
        )

        if valid_subject_ids != set(subject_ids):
            messages.error(request, 'یکی از درس‌های انتخاب‌شده وجود ندارد.')
            return redirect('admin_edit_teacher', user_id=teacher.id)

        try:
            with transaction.atomic():

                teacher.username = username
                teacher.first_name = request.POST.get('first_name', '').strip()
                teacher.last_name = request.POST.get('last_name', '').strip()
                teacher.email = request.POST.get('email', '').strip()
                teacher.phone = request.POST.get('phone', '').strip()
                teacher.school = request.POST.get('school', '').strip()
                teacher.is_active = request.POST.get('is_active') == 'on'
                teacher.save()

                teacher.subjects.set(subject_ids)

        except Exception:
            messages.error(request, 'هنگام ذخیره اطلاعات استاد خطایی رخ داد.')
            return redirect('admin_edit_teacher', user_id=teacher.id)

        messages.success(request, 'اطلاعات و درس‌های استاد با موفقیت ذخیره شدند.')
        return redirect('admin_teachers')

    context = admin_base_context(request)

    context.update({
        'teacher': teacher,
        'subjects': Subject.objects.all().order_by('name'),
        'selected_subject_ids': list(
            teacher.subjects.values_list('id', flat=True)
        ),
    })

    return render(request, 'kamal/admin_edit_teacher.html', context)


# ==========================================
# ویرایش دانش‌آموز
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_edit_student(request, user_id):

    student = get_object_or_404(
        User.objects.select_related('classroom'),
        id=user_id,
        role='student'
    )

    if request.method == 'POST':

        username = request.POST.get('username', '').strip()

        if not username:
            messages.error(request, 'نام کاربری الزامی است.')
            return redirect('admin_edit_student', user_id=student.id)

        if len(username) > 150:
            messages.error(request, 'نام کاربری بیش از حد طولانی است.')
            return redirect('admin_edit_student', user_id=student.id)

        if User.objects.filter(
            username__iexact=username
        ).exclude(id=student.id).exists():

            messages.error(request, 'این نام کاربری قبلاً استفاده شده است.')
            return redirect('admin_edit_student', user_id=student.id)

        classroom_id = request.POST.get('classroom_id', '').strip()
        selected_classroom = None

        if classroom_id:
            selected_classroom = ClassRoom.objects.filter(
                id=classroom_id,
                is_active=True
            ).first()

            if selected_classroom is None:
                messages.error(request, 'کلاس انتخاب‌شده معتبر نیست.')
                return redirect('admin_edit_student', user_id=student.id)

        student.username = username
        student.first_name = request.POST.get('first_name', '').strip()
        student.last_name = request.POST.get('last_name', '').strip()
        student.email = request.POST.get('email', '').strip()
        student.phone = request.POST.get('phone', '').strip()
        student.school = request.POST.get('school', '').strip()
        student.grade = request.POST.get('grade', '').strip()
        student.study_field = request.POST.get('study_field', '').strip()
        student.classroom = selected_classroom
        student.is_active = request.POST.get('is_active') == 'on'

        student.save()

        messages.success(request, 'اطلاعات دانش‌آموز ویرایش شد.')
        return redirect('admin_students')

    context = admin_base_context(request)

    context.update({
        'student': student,
        'classrooms': ClassRoom.objects.filter(
            is_active=True
        ).order_by('grade', 'name'),
    })

    return render(request, 'kamal/admin_edit_student.html', context)


# ==========================================
# فعال / غیرفعال کردن حساب
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
@require_POST
def admin_toggle_user_status(request, user_id):

    target_user = get_object_or_404(
        User,
        id=user_id,
        role__in=['student', 'teacher']
    )

    target_user.is_active = not target_user.is_active
    target_user.save(update_fields=['is_active'])

    if target_user.is_active:
        messages.success(request, 'حساب کاربری فعال شد.')
    else:
        messages.success(request, 'حساب کاربری غیرفعال شد.')

    return admin_user_redirect(target_user.role)


# ==========================================
# ایجاد درس
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_create_subject(request):

    if request.method == 'POST':

        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        color = request.POST.get('color', '#4F8CFF').strip()
        icon = request.POST.get('icon', '📚').strip()

        if not name:
            messages.error(request, 'نام درس را وارد کنید.')
            return redirect('admin_create_subject')

        if len(name) > 100:
            messages.error(request, 'نام درس نباید بیشتر از ۱۰۰ کاراکتر باشد.')
            return redirect('admin_create_subject')

        if Subject.objects.filter(name__iexact=name).exists():
            messages.error(request, 'این درس قبلاً ثبت شده است.')
            return redirect('admin_create_subject')

        if not re.fullmatch(r'#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?', color):
            messages.error(request, 'کد رنگ معتبر نیست.')
            return redirect('admin_create_subject')

        Subject.objects.create(
            name=name,
            description=description,
            teacher=None,
            color=color,
            icon=icon or '📚',
        )

        messages.success(
            request,
            'درس جدید با موفقیت ایجاد شد.'
        )
        return redirect('admin_subjects')

    context = admin_base_context(request)

    context['teachers'] = User.objects.filter(
        role='teacher',
        is_active=True
    ).order_by('first_name', 'username')

    return render(request, 'kamal/admin_create_subject.html', context)


# ==========================================
# ویرایش درس
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_edit_subject(request, subject_id):

    subject = get_object_or_404(Subject, id=subject_id)

    if request.method == 'POST':

        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        color = request.POST.get('color', '#4F8CFF').strip()
        icon = request.POST.get('icon', '📚').strip()

        if not name:
            messages.error(request, 'نام درس الزامی است.')
            return redirect('admin_edit_subject', subject_id=subject.id)

        if Subject.objects.filter(
            name__iexact=name
        ).exclude(id=subject.id).exists():

            messages.error(request, 'درس دیگری با این نام وجود دارد.')
            return redirect('admin_edit_subject', subject_id=subject.id)

        if not re.fullmatch(r'#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?', color):
            messages.error(request, 'کد رنگ معتبر نیست.')
            return redirect('admin_edit_subject', subject_id=subject.id)

        subject.name = name
        subject.description = description
        subject.color = color
        subject.icon = icon or '📚'
        subject.teacher = None
        subject.save()

        messages.success(request, 'اطلاعات درس با موفقیت ویرایش شد.')
        return redirect('admin_subjects')

    context = admin_base_context(request)

    context.update({
        'subject': subject,
        'teachers': User.objects.filter(
            role='teacher'
        ).order_by('first_name', 'username'),
    })

    return render(request, 'kamal/admin_edit_subject.html', context)


# ==========================================
# حذف درس
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
@require_POST
def admin_delete_subject(request, subject_id):

    subject = get_object_or_404(Subject, id=subject_id)

    if request.POST.get('confirmation') != 'DELETE':
        messages.error(request, 'تأیید حذف معتبر نیست.')
        return redirect('admin_subjects')

    name = subject.name
    subject.delete()

    messages.success(request, f'درس «{name}» حذف شد.')

    return redirect('admin_subjects')


# ==========================================
# تغییر رمز عبور استاد یا دانش‌آموز
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
@require_POST
def admin_change_password(request, user_id):

    target_user = get_object_or_404(
        User,
        id=user_id,
        role__in=['student', 'teacher']
    )

    new_password = request.POST.get('new_password', '')
    confirm_password = request.POST.get('confirm_password', '')

    if len(new_password) < 8:
        messages.error(request, 'رمز جدید باید حداقل ۸ کاراکتر داشته باشد.')

    elif new_password != confirm_password:
        messages.error(request, 'تکرار رمز عبور با رمز جدید مطابقت ندارد.')

    else:
        target_user.set_password(new_password)
        target_user.save(update_fields=['password'])

        messages.success(
            request,
            f'رمز عبور {target_user.username} با موفقیت تغییر کرد.'
        )

    return admin_user_redirect(target_user.role)


# ==========================================
# حذف استاد یا دانش‌آموز
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
@require_POST
def admin_delete_user(request, user_id):

    target_user = get_object_or_404(
        User,
        id=user_id,
        role__in=['student', 'teacher']
    )

    if request.POST.get('confirmation') != 'DELETE':
        messages.error(request, 'تأیید حذف معتبر نیست.')
        return admin_user_redirect(target_user.role)

    username = target_user.username
    role = target_user.role

    target_user.delete()

    messages.success(request, f'حساب کاربری {username} حذف شد.')

    return admin_user_redirect(role)


# ==========================================
# آپلود جزوه توسط مدیر
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
@require_POST
def admin_upload_note(request):

    title = request.POST.get('title', '').strip()
    section_id = request.POST.get('section_id', '')
    uploaded_file = request.FILES.get('file')

    if not title or not section_id or not uploaded_file:
        messages.error(
            request,
            'عنوان، بخش آموزشی و فایل جزوه را کامل انتخاب کنید.'
        )
        return redirect('admin_panel')

    if len(title) > 150:
        messages.error(request, 'عنوان جزوه بیش از حد طولانی است.')
        return redirect('admin_panel')

    if uploaded_file.size > 20 * 1024 * 1024:
        messages.error(request, 'حجم فایل نباید بیشتر از ۲۰ مگابایت باشد.')
        return redirect('admin_panel')

    allowed_extensions = [
        '.pdf', '.doc', '.docx', '.jpg', '.jpeg', '.png'
    ]

    extension = os.path.splitext(uploaded_file.name)[1].lower()

    if extension not in allowed_extensions:
        messages.error(request, 'فرمت فایل مجاز نیست.')
        return redirect('admin_panel')

    section = Section.objects.filter(id=section_id).first()

    if section is None:
        messages.error(request, 'بخش آموزشی انتخاب‌شده معتبر نیست.')
        return redirect('admin_panel')

    LessonNote.objects.create(
        section=section,
        title=title,
        file=uploaded_file,
        uploaded_by=request.user,
    )

    messages.success(request, 'جزوه با موفقیت بارگذاری شد.')
    return redirect('admin_panel')


# ==========================================
# حذف جزوه توسط مدیر
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
@require_POST
def admin_delete_note(request, note_id):

    note = get_object_or_404(LessonNote, id=note_id)
    title = note.title

    if note.file:
        note.file.delete(save=False)

    note.delete()

    messages.success(request, f'جزوه «{title}» با موفقیت حذف شد.')

    return redirect('admin_panel')


# ==========================================
# فهرست آزمون‌ها در پنل مدیریت
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_quizzes(request):

    quizzes = Quiz.objects.select_related(
        'subject',
        'created_by',
        'classroom'
    ).prefetch_related(
        'questions',
        'attempts'
    ).order_by('-created_at')

    search_query = request.GET.get('q', '').strip()

    if search_query:
        quizzes = quizzes.filter(
            models.Q(title__icontains=search_query) |
            models.Q(subject__name__icontains=search_query)
        )

    for quiz in quizzes:

        attempts = quiz.attempts.all()

        quiz.admin_question_count = quiz.questions.count()
        quiz.admin_attempt_count = attempts.count()
        quiz.admin_completed_count = attempts.filter(
            is_completed=True
        ).count()
        quiz.admin_in_progress_count = attempts.filter(
            is_completed=False
        ).count()
        quiz.admin_has_participants = quiz.admin_attempt_count > 0

    total_quizzes = Quiz.objects.count()

    held_quizzes = Quiz.objects.filter(
        attempts__isnull=False
    ).distinct().count()

    total_participants = QuizAttempt.objects.values(
        'student_id'
    ).distinct().count()

    completed_attempts = QuizAttempt.objects.filter(
        is_completed=True
    ).count()

    active_quizzes = Quiz.objects.filter(is_active=True).count()
    inactive_quizzes = Quiz.objects.filter(is_active=False).count()

    context = admin_base_context(request)

    context.update({
        'quizzes': quizzes,
        'quiz_count': total_quizzes,
        'held_quiz_count': held_quizzes,
        'total_participants': total_participants,
        'completed_attempts': completed_attempts,
        'active_quiz_count': active_quizzes,
        'inactive_quiz_count': inactive_quizzes,
        'search_query': search_query,
    })

    return render(request, 'kamal/admin_quizzes.html', context)


# ==========================================
# جزئیات آزمون در پنل مدیریت
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_quiz_detail(request, quiz_id):

    quiz = get_object_or_404(
        Quiz.objects.select_related(
            'subject',
            'created_by',
            'classroom'
        ).prefetch_related(
            'questions__choices',
            'attempts__student'
        ),
        id=quiz_id
    )

    questions = quiz.questions.all().order_by('order', 'id')
    attempts = quiz.attempts.all().order_by('-started_at')

    context = admin_base_context(request)

    context.update({
        'quiz': quiz,
        'questions': questions,
        'attempts': attempts,
        'question_count': questions.count(),
        'attempt_count': attempts.count(),
        'completed_count': attempts.filter(
            is_completed=True
        ).count(),
    })

    return render(request, 'kamal/admin_quiz_detail.html', context)


# ==========================================
# مدیریت حضور و غیاب توسط مدیر
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_attendance(request):

    subjects = Subject.objects.all().order_by('name')

    students = User.objects.filter(
        role='student',
        is_active=True
    ).select_related(
        'classroom'
    ).order_by(
        'first_name',
        'last_name',
        'username'
    )

    selected_subject_id = request.GET.get(
        'subject',
        request.POST.get('subject_id', '')
    ).strip()

    selected_subject = None

    if selected_subject_id:
        selected_subject = subjects.filter(
            id=selected_subject_id
        ).first()

    if request.method == 'POST':

        if selected_subject is None:
            messages.error(request, 'لطفاً یک درس معتبر انتخاب کنید.')
            return redirect('admin_attendance')

        session_title = request.POST.get('session_title', '').strip()
        date_value = request.POST.get('date', '').strip()
        time_value = request.POST.get('time', '').strip()
        description = request.POST.get('description', '').strip()

        if not date_value:
            messages.error(request, 'تاریخ جلسه را وارد کنید.')
            return redirect('admin_attendance')

        if len(session_title) > 120:
            messages.error(request, 'عنوان جلسه نباید بیشتر از ۱۲۰ کاراکتر باشد.')
            return redirect('admin_attendance')

        if len(description) > 5000:
            messages.error(request, 'توضیحات بیش از حد طولانی است.')
            return redirect('admin_attendance')

        try:
            session_date = datetime.strptime(
                date_value,
                '%Y-%m-%d'
            ).date()
        except ValueError:
            messages.error(request, 'فرمت تاریخ معتبر نیست.')
            return redirect('admin_attendance')

        session_time = None

        if time_value:
            try:
                session_time = datetime.strptime(
                    time_value,
                    '%H:%M'
                ).time()
            except ValueError:
                messages.error(request, 'فرمت ساعت معتبر نیست.')
                return redirect('admin_attendance')

        valid_statuses = {'present', 'absent', 'late'}
        attendance_records = []

        for student in students:

            status = request.POST.get(
                f'status_{student.id}',
                ''
            ).strip()

            if not status:
                continue

            if status not in valid_statuses:
                messages.error(
                    request,
                    f'وضعیت حضور {student.get_full_name() or student.username} معتبر نیست.'
                )
                return redirect('admin_attendance')

            attendance_records.append(
                Attendance(
                    student=student,
                    subject=selected_subject,
                    teacher=None,
                    classroom=student.classroom,
                    recorded_by=request.user,
                    session_title=session_title,
                    date=session_date,
                    time=session_time,
                    status=status,
                    description=description,
                )
            )

        if not attendance_records:
            messages.error(
                request,
                'برای ثبت جلسه باید وضعیت حداقل یک دانش‌آموز را انتخاب کنید.'
            )
            return redirect('admin_attendance')

        with transaction.atomic():
            Attendance.objects.bulk_create(attendance_records)

        messages.success(
            request,
            f'حضور و غیاب {len(attendance_records)} دانش‌آموز با موفقیت ثبت شد.'
        )

        return redirect('admin_attendance')

    attendances = Attendance.objects.select_related(
        'student',
        'subject',
        'teacher',
        'recorded_by',
        'classroom'
    ).order_by(
        '-date',
        '-time',
        '-created_at'
    )

    filter_subject = request.GET.get('subject', '').strip()
    filter_date = request.GET.get('date', '').strip()
    filter_status = request.GET.get('status', '').strip()
    search_query = request.GET.get('q', '').strip()

    if filter_subject:
        attendances = attendances.filter(subject_id=filter_subject)

    if filter_date:
        try:
            parsed_filter_date = datetime.strptime(
                filter_date,
                '%Y-%m-%d'
            ).date()
            attendances = attendances.filter(date=parsed_filter_date)
        except ValueError:
            filter_date = ''

    if filter_status in ['present', 'absent', 'late']:
        attendances = attendances.filter(status=filter_status)
    else:
        filter_status = ''

    if search_query:
        attendances = attendances.filter(
            models.Q(student__first_name__icontains=search_query) |
            models.Q(student__last_name__icontains=search_query) |
            models.Q(student__username__icontains=search_query) |
            models.Q(subject__name__icontains=search_query)
        )

    attendance_stats = attendances.aggregate(
        total=Count('id'),
        present=Count('id', filter=models.Q(status='present')),
        absent=Count('id', filter=models.Q(status='absent')),
        late=Count('id', filter=models.Q(status='late')),
    )

    context = admin_base_context(request)

    context.update({
        'subjects': subjects,
        'students': students,
        'selected_subject': selected_subject,
        'selected_subject_id': selected_subject_id,
        'attendances': attendances[:200],
        'total_count': attendance_stats['total'] or 0,
        'present_count': attendance_stats['present'] or 0,
        'absent_count': attendance_stats['absent'] or 0,
        'late_count': attendance_stats['late'] or 0,
        'filter_subject': filter_subject,
        'filter_date': filter_date,
        'filter_status': filter_status,
        'search_query': search_query,
    })

    return render(request, 'kamal/admin_attendance.html', context)


# ==========================================
# حذف رکورد حضور و غیاب توسط مدیر
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
@require_POST
def admin_delete_attendance(request, attendance_id):

    attendance = get_object_or_404(
        Attendance.objects.select_related('student', 'subject'),
        id=attendance_id
    )

    student_name = (
        attendance.student.get_full_name()
        or attendance.student.username
    )
    subject_name = attendance.subject.name

    attendance.delete()

    messages.success(
        request,
        f'رکورد حضور و غیاب {student_name} در درس {subject_name} حذف شد.'
    )

    return redirect('admin_attendance')


# ==========================================
# ابزارهای مدیریت کلاس‌ها
# ==========================================

def get_classroom_assignment_data(classroom=None):

    teachers = User.objects.filter(
        role='teacher',
        is_active=True
    ).prefetch_related(
        'subjects'
    ).order_by(
        'first_name',
        'last_name',
        'username'
    )

    subjects = Subject.objects.all().order_by('name')

    students = User.objects.filter(
        role='student',
        is_active=True
    ).select_related(
        'classroom'
    ).order_by(
        'first_name',
        'last_name',
        'username'
    )

    # برای هر درس، فقط استادانی که آن درس را در پروفایلشان دارند.
    # این فهرست در قالب با subject.eligible_teachers استفاده می‌شود.
    for subject in subjects:
        subject.eligible_teachers = teachers.filter(
            subjects=subject
        )

    assigned_students = []
    assigned_pairs = []

    if classroom:
        assigned_students = list(
            classroom.students.values_list('id', flat=True)
        )

        assigned_pairs = list(
            ClassTeacher.objects.filter(
                classroom=classroom
            ).values_list('teacher_id', 'subject_id')
        )

    return {
        'teachers': teachers,
        'subjects': subjects,
        'students': students,
        'assigned_students': assigned_students,
        'assigned_pairs': assigned_pairs,
        'classrooms': ClassRoom.objects.all().order_by('grade', 'name'),
    }


def parse_classroom_assignments(request):
    """
    مقدار هر انتخاب: teacher_id:subject_id
    گزینه خالی نادیده گرفته می‌شود.
    """

    raw_assignments = request.POST.getlist('teacher_subjects')

    assignments = []
    seen = set()

    for item in raw_assignments:

        item = item.strip()

        if not item:
            continue

        try:
            teacher_id, subject_id = item.split(':', 1)
            teacher_id = int(teacher_id)
            subject_id = int(subject_id)

            if teacher_id <= 0 or subject_id <= 0:
                raise ValueError

        except (ValueError, TypeError):
            raise ValueError(
                'اطلاعات یکی از تخصیص‌های استاد و درس معتبر نیست.'
            )

        pair = (teacher_id, subject_id)

        if pair not in seen:
            seen.add(pair)
            assignments.append(pair)

    return assignments


def validate_classroom_assignments(assignments):

    teacher_ids = {
        teacher_id
        for teacher_id, subject_id in assignments
    }

    subject_ids = {
        subject_id
        for teacher_id, subject_id in assignments
    }

    teachers = User.objects.filter(
        id__in=teacher_ids,
        role='teacher',
        is_active=True
    )

    subjects = Subject.objects.filter(
        id__in=subject_ids
    )

    if teachers.count() != len(teacher_ids):
        raise ValueError('یکی از استادهای انتخاب‌شده معتبر یا فعال نیست.')

    if subjects.count() != len(subject_ids):
        raise ValueError('یکی از درس‌های انتخاب‌شده وجود ندارد.')

    assigned_subject_ids = [
        subject_id
        for teacher_id, subject_id in assignments
    ]

    if len(assigned_subject_ids) != len(set(assigned_subject_ids)):
        raise ValueError(
            'برای هر درس در یک کلاس فقط یک استاد می‌توان انتخاب کرد.'
        )

    # بررسی واقعی رابطه استاد و درس در دیتابیس
    for teacher_id, subject_id in assignments:

        teacher = teachers.filter(
            id=teacher_id
        ).first()

        if teacher is None:
            raise ValueError('استاد انتخاب‌شده معتبر نیست.')

        if not teacher.subjects.filter(id=subject_id).exists():
            subject = subjects.get(id=subject_id)

            raise ValueError(
                f'استاد انتخاب‌شده برای درس «{subject.name}» ثبت نشده است.'
            )

    return True


def validate_classroom_students(student_ids, classroom=None):

    student_ids = list(dict.fromkeys(student_ids))

    if not student_ids:
        return []

    students = list(
        User.objects.filter(
            id__in=student_ids,
            role='student',
            is_active=True
        )
    )

    if len(students) != len(student_ids):
        raise ValueError('یکی از دانش‌آموزان انتخاب‌شده معتبر یا فعال نیست.')

    for student in students:

        if student.classroom_id and (
            classroom is None or student.classroom_id != classroom.id
        ):
            raise ValueError(
                f'دانش‌آموز {student.get_full_name() or student.username} در کلاس دیگری عضو است.'
            )

    return students


def sync_classroom_assignments(classroom, assignments):
    """
    تخصیص‌های موجود حفظ می‌شوند.
    فقط استاد تغییرکرده به‌روزرسانی می‌شود،
    تخصیص جدید ساخته و تخصیص حذف‌شده پاک می‌شود.
    """

    incoming = {
        subject_id: teacher_id
        for teacher_id, subject_id in assignments
    }

    existing = {
        assignment.subject_id: assignment
        for assignment in ClassTeacher.objects.select_for_update().filter(
            classroom=classroom
        )
    }

    for subject_id, teacher_id in incoming.items():

        current = existing.get(subject_id)

        if current:
            if current.teacher_id != teacher_id:
                current.teacher_id = teacher_id
                current.save(update_fields=['teacher'])
        else:
            ClassTeacher.objects.create(
                classroom=classroom,
                subject_id=subject_id,
                teacher_id=teacher_id
            )

    removed_subject_ids = set(existing) - set(incoming)

    if removed_subject_ids:
        ClassTeacher.objects.filter(
            classroom=classroom,
            subject_id__in=removed_subject_ids
        ).delete()


# ==========================================
# فهرست کلاس‌های درس
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_classrooms(request):

    classrooms = ClassRoom.objects.prefetch_related(
        'students',
        'class_teachers__teacher',
        'class_teachers__subject'
    ).order_by('grade', 'name')

    context = admin_base_context(request)

    context.update({
        'classrooms': classrooms,
        'classroom_count': classrooms.count(),
        'student_count': User.objects.filter(
            role='student',
            classroom__isnull=False
        ).count(),
    })

    return render(request, 'kamal/admin_classrooms.html', context)


# ==========================================
# ایجاد کلاس درس
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_create_classroom(request):

    if request.method == 'POST':

        name = request.POST.get('name', '').strip()
        grade = request.POST.get('grade', '').strip()

        if not name:
            messages.error(request, 'نام کلاس را وارد کنید.')
            return redirect('admin_create_classroom')

        if len(name) > 100:
            messages.error(request, 'نام کلاس نباید بیشتر از ۱۰۰ کاراکتر باشد.')
            return redirect('admin_create_classroom')

        if grade not in ['10', '11', '12']:
            messages.error(request, 'پایه تحصیلی انتخاب‌شده معتبر نیست.')
            return redirect('admin_create_classroom')

        if ClassRoom.objects.filter(
            name__iexact=name,
            grade=grade
        ).exists():
            messages.error(request, 'کلاسی با این نام و پایه قبلاً ایجاد شده است.')
            return redirect('admin_create_classroom')

        try:
            assignments = parse_classroom_assignments(request)
            validate_classroom_assignments(assignments)

            student_ids = request.POST.getlist('student_ids')
            selected_students = validate_classroom_students(student_ids)

            with transaction.atomic():

                classroom = ClassRoom.objects.create(
                    name=name,
                    grade=grade,
                    is_active=True
                )

                sync_classroom_assignments(classroom, assignments)

                if selected_students:
                    User.objects.filter(
                        id__in=[student.id for student in selected_students]
                    ).update(classroom=classroom)

        except ValueError as error:
            messages.error(request, str(error))
            return redirect('admin_create_classroom')

        except Exception:
            messages.error(request, 'هنگام ایجاد کلاس خطایی رخ داد.')
            return redirect('admin_create_classroom')

        messages.success(request, 'کلاس جدید با موفقیت ایجاد شد.')
        return redirect('admin_classrooms')

    context = admin_base_context(request)
    context.update(get_classroom_assignment_data())

    return render(
        request,
        'kamal/admin_create_classroom.html',
        context
    )


# ==========================================
# ویرایش کلاس درس
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_edit_classroom(request, classroom_id):

    classroom = get_object_or_404(
        ClassRoom,
        id=classroom_id
    )

    if request.method == 'POST':

        name = request.POST.get('name', '').strip()
        grade = request.POST.get('grade', '').strip()
        is_active = request.POST.get('is_active') == 'on'

        if not name:
            messages.error(request, 'نام کلاس را وارد کنید.')
            return redirect(
                'admin_edit_classroom',
                classroom_id=classroom.id
            )

        if len(name) > 100:
            messages.error(request, 'نام کلاس نباید بیشتر از ۱۰۰ کاراکتر باشد.')
            return redirect(
                'admin_edit_classroom',
                classroom_id=classroom.id
            )

        if grade not in ['10', '11', '12']:
            messages.error(request, 'پایه تحصیلی انتخاب‌شده معتبر نیست.')
            return redirect(
                'admin_edit_classroom',
                classroom_id=classroom.id
            )

        if ClassRoom.objects.filter(
            name__iexact=name,
            grade=grade
        ).exclude(id=classroom.id).exists():
            messages.error(request, 'کلاس دیگری با این نام و پایه وجود دارد.')
            return redirect(
                'admin_edit_classroom',
                classroom_id=classroom.id
            )

        try:
            assignments = parse_classroom_assignments(request)
            validate_classroom_assignments(assignments)

            student_ids = request.POST.getlist('student_ids')

            selected_students = validate_classroom_students(
                student_ids,
                classroom=classroom
            )

            with transaction.atomic():

                classroom.name = name
                classroom.grade = grade
                classroom.is_active = is_active
                classroom.save()

                sync_classroom_assignments(classroom, assignments)

                selected_student_ids = [
                    student.id for student in selected_students
                ]

                User.objects.filter(
                    role='student',
                    classroom=classroom
                ).exclude(
                    id__in=selected_student_ids
                ).update(classroom=None)

                if selected_student_ids:
                    User.objects.filter(
                        id__in=selected_student_ids,
                        role='student'
                    ).update(classroom=classroom)

        except ValueError as error:
            messages.error(request, str(error))
            return redirect(
                'admin_edit_classroom',
                classroom_id=classroom.id
            )

        except Exception:
            messages.error(request, 'هنگام ویرایش کلاس خطایی رخ داد.')
            return redirect(
                'admin_edit_classroom',
                classroom_id=classroom.id
            )

        messages.success(request, 'اطلاعات کلاس با موفقیت ویرایش شد.')
        return redirect('admin_classrooms')

    context = admin_base_context(request)
    context.update(get_classroom_assignment_data(classroom))
    context['classroom'] = classroom

    return render(
        request,
        'kamal/admin_edit_classroom.html',
        context
    )


# ==========================================
# حذف کلاس درس
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
@require_POST
def admin_delete_classroom(request, classroom_id):

    classroom = get_object_or_404(
        ClassRoom,
        id=classroom_id
    )

    if request.POST.get('confirmation') != 'DELETE':
        messages.error(request, 'تأیید حذف معتبر نیست.')
        return redirect('admin_classrooms')

    classroom_name = classroom.name

    with transaction.atomic():

        User.objects.filter(
            role='student',
            classroom=classroom
        ).update(classroom=None)

        ClassTeacher.objects.filter(
            classroom=classroom
        ).delete()

        classroom.delete()

    messages.success(
        request,
        f'کلاس «{classroom_name}» با موفقیت حذف شد.'
    )

    return redirect('admin_classrooms')
