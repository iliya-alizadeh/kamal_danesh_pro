
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db.models import Count, Sum, Avg, Q, Exists, OuterRef
from django.shortcuts import render
from django.utils import timezone

from .models import (
    User,
    ClassTeacher,
    Subject,
    GradeRecord,
    LessonNote,
    Quiz,
    QuizAttempt,
    DirectMessage,
    Attendance,
    StudySession,
    AnnouncementRead,
    AnnouncementDismissal,
)

from .announcement_views import get_user_announcements


def is_student(user):
    return user.is_authenticated and user.role == 'student'


def student_subjects(user):
    if not user.classroom_id or not user.classroom.is_active:
        return Subject.objects.none()

    return Subject.objects.filter(
        class_assignments__classroom_id=user.classroom_id,
        class_assignments__classroom__is_active=True,
    ).distinct().order_by('name')


@login_required
@user_passes_test(is_student, login_url='login')
def student_dashboard(request):
    user = request.user
    classroom = user.classroom

    # ==================================================
    # اطلاعیه‌های مرتبط با دانش‌آموز
    # ==================================================

    all_announcements = get_user_announcements(user)

    read_ids = set(
        AnnouncementRead.objects.filter(
            user=user,
            announcement__in=all_announcements,
        ).values_list(
            'announcement_id',
            flat=True,
        )
    )

    unread_announcements = all_announcements.exclude(
        id__in=AnnouncementRead.objects.filter(
            user=user,
        ).values('announcement_id')
    )

    unread_announcements_count = unread_announcements.count()

    announcements = all_announcements[:5]

    # اطلاعیه‌هایی که دانش‌آموز قبلاً Popup آن‌ها را تأیید کرده
    dismissed_ids = AnnouncementDismissal.objects.filter(
        user=user,
    ).values('announcement_id')

    # انتخاب اولین اطلاعیه خوانده‌نشده و تأییدنشده برای Popup
    announcement_popup = unread_announcements.exclude(
        id__in=dismissed_ids
    ).first()

    # ==================================================
    # اطلاعات کلاس و محتوای آموزشی
    # ==================================================

    if classroom and classroom.is_active:
        assignments = ClassTeacher.objects.filter(
            classroom=classroom,
            classroom__is_active=True,
        ).select_related(
            'teacher',
            'subject',
            'classroom',
        ).order_by('subject__name')

        classmates = User.objects.filter(
            classroom=classroom,
            role='student',
            is_active=True,
        ).exclude(
            pk=user.pk
        ).order_by('first_name', 'last_name', 'username')

        subjects = student_subjects(user)

        # بررسی سابقه شرکت دانش‌آموز در هر آزمون
        student_attempts = QuizAttempt.objects.filter(
            quiz_id=OuterRef('pk'),
            student=user,
        )

        completed_attempts = student_attempts.filter(
            is_completed=True
        )

        quizzes = Quiz.objects.filter(
            classroom=classroom,
            classroom__is_active=True,
            subject__in=subjects,
            is_active=True,
        ).select_related(
            'subject',
            'created_by',
        ).annotate(
            question_count=Count('questions', distinct=True),
            total_points=Sum('questions__points'),

            # آیا دانش‌آموز آزمون را کامل کرده؟
            has_completed_attempt=Exists(completed_attempts),

            # آیا دانش‌آموز اصلاً وارد این آزمون شده؟
            has_attempt=Exists(student_attempts),
        ).order_by('-created_at')

        notes = LessonNote.objects.filter(
            classroom=classroom,
            section__subject__in=subjects,
        ).select_related(
            'section',
            'section__subject',
            'uploaded_by',
        ).order_by('-uploaded_at')

        grades = GradeRecord.objects.filter(
            student=user,
            classroom=classroom,
        ).select_related(
            'subject',
            'teacher',
        ).order_by('-date', '-id')

        attempts = QuizAttempt.objects.filter(
            student=user,
            quiz__classroom=classroom,
            quiz__is_active=True,
            is_completed=True,
        ).select_related(
            'quiz',
            'quiz__subject',
            'quiz__created_by',
        ).order_by('-completed_at', '-id')

        attendance = Attendance.objects.filter(
            student=user,
            classroom=classroom,
        )

        unread_messages = DirectMessage.objects.filter(
            receiver=user,
            classroom=classroom,
            is_read=False,
        ).count()

        teacher_count = assignments.values(
            'teacher_id'
        ).distinct().count()

    else:
        assignments = ClassTeacher.objects.none()
        classmates = User.objects.none()
        subjects = Subject.objects.none()
        quizzes = Quiz.objects.none()
        notes = LessonNote.objects.none()
        grades = GradeRecord.objects.none()
        attempts = QuizAttempt.objects.none()
        attendance = Attendance.objects.none()
        unread_messages = 0
        teacher_count = 0

    # ==================================================
    # محاسبه آمار دانش‌آموز
    # ==================================================

    average_grade = grades.aggregate(
        value=Avg('score')
    )['value'] or 0

    study_sessions = StudySession.objects.filter(
        student=user,
        subject__in=subjects,
    )

    total_study_minutes = study_sessions.aggregate(
        value=Sum('duration_minutes')
    )['value'] or 0

    completed_quiz_count = attempts.count()

    # ==================================================
    # پیام خوشامدگویی
    # ==================================================

    current_hour = timezone.localtime().hour

    if 5 <= current_hour < 12:
        greeting = 'صبح بخیر'
    elif 12 <= current_hour < 17:
        greeting = 'ظهر بخیر'
    elif 17 <= current_hour < 21:
        greeting = 'عصر بخیر'
    else:
        greeting = 'شب بخیر'

    # ==================================================
    # اطلاعات ارسالی به قالب داشبورد
    # ==================================================

    context = {
        'student': user,
        'user': user,
        'classroom': classroom,
        'greeting': greeting,
        'today': timezone.localdate(),

        'subjects': subjects,
        'sidebar_subjects': subjects,

        'class_assignments': assignments,
        'classmates': classmates,

        'available_quizzes': quizzes,
        'quizzes': quizzes,
        'quiz_attempts': attempts,

        'notes': notes,
        'grades': grades,

        'average_grade': round(float(average_grade), 2),
        'exam_count': completed_quiz_count,
        'quizzes_count': quizzes.count(),

        'teachers_count': teacher_count,
        'classmates_count': classmates.count(),
        'notes_count': notes.count(),

        'attendance_count': attendance.count(),
        'present_count': attendance.filter(status='present').count(),
        'absent_count': attendance.filter(status='absent').count(),
        'late_count': attendance.filter(status='late').count(),

        'unread_messages_count': unread_messages,

        # اطلاعیه‌های صفحه اصلی دانش‌آموز
        'announcements': announcements,
        'announcement_read_ids': read_ids,
        'unread_announcements_count': unread_announcements_count,

        # اطلاعیه انتخاب‌شده برای نمایش Popup
        'announcement_popup': announcement_popup,

        'study_sessions': study_sessions.order_by('-date', '-id')[:10],
        'total_study_minutes': total_study_minutes,
        'total_study_hours': round(total_study_minutes / 60, 1),
    }

    return render(request, 'kamal/dashboard.html', context)


@login_required
@user_passes_test(is_student, login_url='login')
def student_classroom(request):
    student = request.user
    classroom = student.classroom

    if classroom and classroom.is_active:
        assignments = ClassTeacher.objects.filter(
            classroom=classroom,
            classroom__is_active=True,
            teacher__role='teacher',
            teacher__is_active=True,
        ).select_related(
            'teacher',
            'subject',
            'classroom',
        ).order_by(
            'subject__name',
            'teacher__first_name',
            'teacher__last_name',
        )

        classmates = User.objects.filter(
            classroom=classroom,
            role='student',
            is_active=True,
        ).exclude(
            pk=student.pk
        ).order_by(
            'first_name',
            'last_name',
            'username',
        )

    else:
        classroom = None
        assignments = ClassTeacher.objects.none()
        classmates = User.objects.none()

    context = {
        'student': student,
        'classroom': classroom,
        'assignments': assignments,
        'classmates': classmates,
        'classmates_count': classmates.count(),
        'sidebar_subjects': student_subjects(student),
    }

    return render(
        request,
        'kamal/student_classroom.html',
        context,
    )


@login_required
@user_passes_test(is_student, login_url='login')
def student_report(request):
    student = request.user

    grades = GradeRecord.objects.filter(
        student=student,
    ).select_related(
        'subject',
        'teacher',
        'classroom',
    ).order_by(
        '-date',
        '-id',
    )

    grade_summary = grades.aggregate(
        average=Avg('score'),
    )

    average_grade = grade_summary['average'] or 0

    subjects_count = grades.values(
        'subject_id'
    ).distinct().count()

    context = {
        'student': student,
        'grades': grades,
        'grades_count': grades.count(),
        'average_grade': round(float(average_grade), 2),
        'subjects_count': subjects_count,
        'sidebar_subjects': student_subjects(student),
    }

    return render(
        request,
        'kamal/student_report.html',
        context,
    )


@login_required
@user_passes_test(is_student, login_url='login')
def student_quizzes_page(request):
    student = request.user
    classroom = student.classroom

    quiz_cards = []

    if classroom and classroom.is_active:
        subjects = student_subjects(student)

        quizzes = Quiz.objects.filter(
            classroom=classroom,
            classroom__is_active=True,
            subject__in=subjects,
            is_active=True,
        ).select_related(
            'subject',
            'created_by',
        ).annotate(
            question_count=Count('questions', distinct=True),
            total_points=Sum('questions__points'),
        ).order_by('-created_at')

        for quiz in quizzes:
            attempt = QuizAttempt.objects.filter(
                quiz=quiz,
                student=student,
                is_completed=True,
            ).order_by(
                '-completed_at',
                '-id',
            ).first()

            quiz_cards.append({
                'quiz': quiz,
                'attempt': attempt,
                'question_count': quiz.question_count,
                'total_points': quiz.total_points or 0,
            })

    completed_count = sum(
        1 for item in quiz_cards if item['attempt']
    )

    quizzes_count = len(quiz_cards)
    pending_count = quizzes_count - completed_count

    context = {
        'student': student,
        'classroom': classroom,
        'quiz_cards': quiz_cards,
        'quizzes_count': quizzes_count,
        'completed_count': completed_count,
        'pending_count': pending_count,
        'sidebar_subjects': student_subjects(student),
    }

    return render(
        request,
        'kamal/student_quizzes.html',
        context,
    )


@login_required
@user_passes_test(is_student, login_url='login')
def student_notes_page(request):
    student = request.user
    classroom = student.classroom
    subjects = student_subjects(student)

    if classroom and classroom.is_active:
        notes = LessonNote.objects.filter(
            Q(classroom=classroom) | Q(classroom__isnull=True),
            section__subject__in=subjects,
        ).select_related(
            'section',
            'section__subject',
            'uploaded_by',
        ).order_by(
            '-uploaded_at',
            '-id',
        )

    else:
        notes = LessonNote.objects.none()

    subjects_count = notes.values(
        'section__subject_id'
    ).distinct().count()

    context = {
        'student': student,
        'classroom': classroom,
        'notes': notes,
        'notes_count': notes.count(),
        'subjects_count': subjects_count,
        'sidebar_subjects': subjects,
    }

    return render(
        request,
        'kamal/student_notes.html',
        context,
    )
