
from decimal import Decimal, InvalidOperation

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import (
    User,
    ClassRoom,
    ClassTeacher,
    Subject,
    Section,
    GradeRecord,
    LessonNote,
    QuizAttempt,
    StudentAnswer,
)


# ==================================================
# ابزارهای مشترک
# ==================================================

def is_teacher(user):
    return user.is_authenticated and user.role == 'teacher'


def teacher_classrooms(user):
    return ClassRoom.objects.filter(
        class_teachers__teacher=user,
        is_active=True
    ).distinct().order_by('grade', 'name')


def teacher_assignments(user, classroom=None):
    assignments = ClassTeacher.objects.filter(
        teacher=user,
        classroom__in=teacher_classrooms(user)
    ).select_related(
        'classroom',
        'subject',
        'teacher'
    )

    if classroom:
        assignments = assignments.filter(classroom=classroom)

    return assignments


def teacher_students(user, classroom=None):
    classrooms = teacher_classrooms(user)

    if classroom:
        classrooms = classrooms.filter(id=classroom.id)

    return User.objects.filter(
        role='student',
        is_active=True,
        classroom__in=classrooms
    ).select_related('classroom').order_by(
        'first_name',
        'last_name',
        'username'
    )


def teacher_subjects(user, classroom=None):
    assignments = teacher_assignments(user, classroom)

    return Subject.objects.filter(
        class_assignments__in=assignments
    ).distinct().order_by('name')


def teacher_notes_queryset(user):
    return LessonNote.objects.filter(
        uploaded_by=user,
        classroom__in=teacher_classrooms(user),
        section__subject__class_assignments__teacher=user
    ).select_related(
        'section',
        'section__subject',
        'classroom',
        'uploaded_by'
    ).distinct().order_by('-uploaded_at')


def teacher_quiz_attempts(user):
    return QuizAttempt.objects.filter(
        quiz__created_by=user,
        quiz__classroom__in=teacher_classrooms(user),
        quiz__subject__class_assignments__teacher=user
    ).select_related(
        'student',
        'quiz',
        'quiz__subject',
        'quiz__classroom'
    ).distinct()


def teacher_sidebar_context(user):
    return {
        'sidebar_subjects': teacher_subjects(user),
    }


# ==================================================
# فهرست کلاس‌های استاد
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_classrooms_list(request):
    classrooms = teacher_classrooms(request.user)

    classroom_items = []

    for classroom in classrooms:
        assignments = teacher_assignments(
            request.user,
            classroom
        )

        classroom_items.append({
            'classroom': classroom,
            'student_count': teacher_students(
                request.user,
                classroom
            ).count(),
            'assignments': assignments,
            'subjects': [item.subject for item in assignments],
        })

    context = {
        'classroom_items': classroom_items,
        'classrooms': classrooms,
        'teacher': request.user,
    }
    context.update(teacher_sidebar_context(request.user))

    return render(
        request,
        'kamal/teacher_classrooms.html',
        context
    )


# ==================================================
# جزئیات یک کلاس و فهرست دانش‌آموزان آن
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_classroom_detail(request, classroom_id):
    classroom = get_object_or_404(
        teacher_classrooms(request.user),
        id=classroom_id
    )

    students = teacher_students(request.user, classroom)

    assignments = teacher_assignments(
        request.user,
        classroom
    )

    context = {
        'classroom': classroom,
        'students': students,
        'student_count': students.count(),
        'assignments': assignments,
        'subjects': [item.subject for item in assignments],
    }
    context.update(teacher_sidebar_context(request.user))

    return render(
        request,
        'kamal/teacher_classroom_detail.html',
        context
    )


# ==================================================
# مدیریت مستقل جزوه‌ها
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_notes(request):
    classrooms = teacher_classrooms(request.user)

    selected_classroom_id = (
        request.POST.get('classroom_id')
        if request.method == 'POST'
        else request.GET.get('classroom')
    )

    selected_classroom = None

    if selected_classroom_id:
        selected_classroom = classrooms.filter(
            id=selected_classroom_id
        ).first()

    # فقط در بازدید عادی صفحه، اولین کلاس انتخاب شود.
    # در POST نامعتبر، کلاس دیگری به‌صورت خودکار انتخاب نشود.
    if request.method == 'GET' and not selected_classroom_id:
        selected_classroom = classrooms.first()

    assignments = (
        teacher_assignments(request.user, selected_classroom)
        if selected_classroom
        else ClassTeacher.objects.none()
    )

    subject_ids = assignments.values_list(
        'subject_id',
        flat=True
    )

    subjects = Subject.objects.filter(
        id__in=subject_ids
    ).distinct()

    sections = Section.objects.filter(
        subject__in=subjects
    ).select_related(
        'subject'
    ).order_by(
        'subject__name',
        'order'
    )

    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        section_id = request.POST.get('section_id')
        uploaded_file = request.FILES.get('file')

        if not selected_classroom:
            messages.error(
                request,
                'کلاس انتخاب‌شده معتبر نیست. لطفاً کلاس را دوباره انتخاب کنید.'
            )

        elif not title or len(title) > 150:
            messages.error(
                request,
                'عنوان جزوه الزامی است و نباید بیشتر از ۱۵۰ کاراکتر باشد.'
            )

        elif not section_id or not uploaded_file:
            messages.error(
                request,
                'بخش آموزشی و فایل جزوه را انتخاب کنید.'
            )

        elif uploaded_file.size > 10 * 1024 * 1024:
            messages.error(
                request,
                'حجم فایل نباید بیشتر از ۱۰ مگابایت باشد.'
            )

        else:
            # بخش باید متعلق به یکی از درس‌های اختصاص‌یافته
            # به همین استاد در همین کلاس باشد.
            section = sections.filter(
                id=section_id
            ).first()

            if section is None:
                messages.error(
                    request,
                    'این بخش آموزشی به کلاس انتخاب‌شده اختصاص ندارد.'
                )
            else:
                note = LessonNote(
                    section=section,
                    classroom=selected_classroom,
                    title=title,
                    file=uploaded_file,
                    uploaded_by=request.user
                )

                try:
                    note.full_clean()
                    note.save()

                    messages.success(
                        request,
                        f'جزوه با موفقیت برای کلاس {selected_classroom.name} آپلود شد.'
                    )

                    return redirect(
                        f'{request.path}?classroom={selected_classroom.id}'
                    )

                except ValidationError as error:
                    messages.error(
                        request,
                        f'اطلاعات جزوه معتبر نیست: {error}'
                    )

    notes = teacher_notes_queryset(request.user)

    if selected_classroom:
        notes = notes.filter(
            classroom=selected_classroom
        )
    else:
        notes = notes.none()

    context = {
        'classrooms': classrooms,
        'selected_classroom': selected_classroom,
        'sections': sections,
        'notes': notes,
    }
    context.update(teacher_sidebar_context(request.user))

    return render(
        request,
        'kamal/teacher_notes.html',
        context
    )


# ==================================================
# حذف جزوه از صفحه مستقل
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
@require_POST
def teacher_note_delete(request, note_id):
    note = get_object_or_404(
        teacher_notes_queryset(request.user),
        id=note_id
    )

    classroom_id = note.classroom_id

    if note.file:
        note.file.delete(save=False)

    note.delete()

    messages.success(request, 'جزوه با موفقیت حذف شد.')

    if classroom_id:
        return redirect(
            f'/teacher-panel/notes/?classroom={classroom_id}'
        )

    return redirect('teacher_notes')


# ==================================================
# ثبت مستقل نمره دانش‌آموز
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_grade_entry(request):
    classrooms = teacher_classrooms(request.user)

    selected_classroom_id = (
        request.POST.get('classroom_id')
        or request.GET.get('classroom')
    )

    selected_classroom = None

    if selected_classroom_id:
        selected_classroom = classrooms.filter(
            id=selected_classroom_id
        ).first()

    if selected_classroom is None:
        selected_classroom = classrooms.first()

    if selected_classroom:
        students = teacher_students(
            request.user,
            selected_classroom
        )
        subjects = teacher_subjects(
            request.user,
            selected_classroom
        )
    else:
        students = User.objects.none()
        subjects = Subject.objects.none()

    if request.method == 'POST':
        student = students.filter(
            id=request.POST.get('student_id')
        ).first()

        subject = subjects.filter(
            id=request.POST.get('subject_id')
        ).first()

        title = request.POST.get('title', '').strip()
        score_value = request.POST.get('score', '').strip()

        if not selected_classroom:
            messages.error(request, 'کلاس معتبری انتخاب نشده است.')

        elif student is None:
            messages.error(
                request,
                'دانش‌آموز انتخاب‌شده متعلق به این کلاس نیست.'
            )

        elif subject is None:
            messages.error(
                request,
                'درس انتخاب‌شده به این کلاس اختصاص ندارد.'
            )

        elif not title or len(title) > 150:
            messages.error(request, 'عنوان نمره معتبر نیست.')

        else:
            try:
                score = Decimal(score_value)
            except (InvalidOperation, TypeError, ValueError):
                score = None

            if (
                score is None
                or not score.is_finite()
                or score < 0
                or score > 20
            ):
                messages.error(
                    request,
                    'نمره باید عددی معتبر بین صفر تا ۲۰ باشد.'
                )
            else:
                grade = GradeRecord(
                    student=student,
                    subject=subject,
                    classroom=selected_classroom,
                    teacher=request.user,
                    title=title,
                    score=score
                )

                try:
                    grade.full_clean(exclude=['date'])
                    grade.save()

                    messages.success(
                        request,
                        'نمره دانش‌آموز با موفقیت ثبت شد.'
                    )

                    return redirect(
                        f'{request.path}?classroom={selected_classroom.id}'
                    )

                except ValidationError as error:
                    messages.error(
                        request,
                        f'اطلاعات نمره معتبر نیست: {error}'
                    )

    context = {
        'classrooms': classrooms,
        'selected_classroom': selected_classroom,
        'students': students,
        'subjects': subjects,
    }
    context.update(teacher_sidebar_context(request.user))

    return render(
        request,
        'kamal/teacher_grade_entry.html',
        context
    )


# ==================================================
# مشاهده مستقل نمرات و نتایج آزمون‌ها
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_grade_list(request):
    classrooms = teacher_classrooms(request.user)

    selected_classroom_id = request.GET.get('classroom')

    selected_classroom = None

    if selected_classroom_id:
        selected_classroom = classrooms.filter(
            id=selected_classroom_id
        ).first()

    grades = GradeRecord.objects.filter(
        teacher=request.user,
        classroom__in=classrooms
    ).select_related(
        'student',
        'subject',
        'classroom'
    ).order_by('-date', '-id')

    attempts = teacher_quiz_attempts(request.user).filter(
        is_completed=True
    ).order_by('-completed_at', '-id')

    if selected_classroom:
        grades = grades.filter(classroom=selected_classroom)
        attempts = attempts.filter(
            quiz__classroom=selected_classroom
        )

    elif selected_classroom_id:
        grades = grades.none()
        attempts = attempts.none()

    search_query = request.GET.get('q', '').strip()

    if search_query:
        grades = grades.filter(
            Q(student__first_name__icontains=search_query)
            | Q(student__last_name__icontains=search_query)
            | Q(student__username__icontains=search_query)
            | Q(title__icontains=search_query)
        )

        attempts = attempts.filter(
            Q(student__first_name__icontains=search_query)
            | Q(student__last_name__icontains=search_query)
            | Q(student__username__icontains=search_query)
            | Q(quiz__title__icontains=search_query)
        )

    context = {
        'classrooms': classrooms,
        'selected_classroom': selected_classroom,
        'grades': grades,
        'attempts': attempts,
        'search_query': search_query,
    }
    context.update(teacher_sidebar_context(request.user))

    return render(
        request,
        'kamal/teacher_grade_list.html',
        context
    )


# ==================================================
# جزئیات پاسخ‌های آزمون و ثبت بازخورد استاد
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_attempt_detail(request, attempt_id):
    attempt = get_object_or_404(
        teacher_quiz_attempts(request.user).filter(
            is_completed=True
        ),
        id=attempt_id
    )

    if request.method == 'POST':
        comment = request.POST.get(
            'teacher_comment',
            ''
        ).strip()

        if len(comment) > 10000:
            messages.error(
                request,
                'متن بازخورد نباید بیشتر از ۱۰ هزار کاراکتر باشد.'
            )
        else:
            attempt.teacher_comment = comment
            attempt.teacher_reviewed_at = timezone.now()

            attempt.save(update_fields=[
                'teacher_comment',
                'teacher_reviewed_at'
            ])

            messages.success(
                request,
                'بازخورد شما با موفقیت ثبت شد.'
            )

            return redirect(
                'teacher_attempt_detail',
                attempt_id=attempt.id
            )

    answers = attempt.answers.select_related(
        'question',
        'selected_choice'
    ).prefetch_related(
        'question__choices'
    ).order_by(
        'question__order',
        'question__id'
    )

    answer_details = []

    for answer in answers:
        correct_choice = answer.question.choices.filter(
            is_correct=True
        ).first()

        answer_details.append({
            'answer': answer,
            'question': answer.question,
            'selected_choice': answer.selected_choice,
            'correct_choice': correct_choice,
            'is_correct': answer.is_correct,
            'points': (
                answer.question.points
                if answer.is_correct
                else 0
            ),
        })

    total_points = sum(
        item['question'].points
        for item in answer_details
    )

    context = {
        'attempt': attempt,
        'quiz': attempt.quiz,
        'student': attempt.student,
        'answer_details': answer_details,
        'total_points': total_points,
        'correct_count': sum(
            1 for item in answer_details if item['is_correct']
        ),
        'wrong_count': sum(
            1 for item in answer_details if not item['is_correct']
        ),
    }
    context.update(teacher_sidebar_context(request.user))

    return render(
        request,
        'kamal/teacher_attempt_detail.html',
        context
    )
