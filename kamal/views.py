
from datetime import timedelta
import os
from decimal import Decimal, InvalidOperation

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import (
    Sum, Avg, Max, Q, Value, IntegerField, Count,
    Exists, OuterRef
)
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_time

from .forms import RegisterForm, LoginForm

from .models import (
    User,
    ClassRoom,
    ClassTeacher,
    Subject,
    Section,
    GradeRecord,
    StudentChallenge,
    StudySession,
    Challenge,
    LessonNote,
    Quiz,
    Question,
    Choice,
    QuizAttempt,
    StudentAnswer,
    DirectMessage,
    Attendance,
    AnnouncementRead,
    AnnouncementDismissal,
)
from .announcement_views import get_user_announcements

# ==================================================
# ابزارهای مشترک کلاس‌ها و دسترسی‌ها
# ==================================================

def get_student_subjects(user):
    """درس‌های اختصاص‌یافته به کلاس دانش‌آموز."""

    if (
        user.role != 'student'
        or not user.classroom_id
        or not user.classroom.is_active
    ):
        return Subject.objects.none()

    return Subject.objects.filter(
        class_assignments__classroom_id=user.classroom_id,
        class_assignments__classroom__is_active=True
    ).distinct().order_by('name')


def get_teacher_classrooms(user):
    """کلاس‌هایی که استاد در آن‌ها تخصیص دارد."""

    return ClassRoom.objects.filter(
        class_teachers__teacher=user,
        is_active=True
    ).distinct().order_by('grade', 'name')


def get_teacher_assignments(user, classroom=None):
    assignments = ClassTeacher.objects.filter(
        teacher=user,
        classroom__is_active=True
    ).select_related(
        'classroom',
        'subject',
        'teacher'
    )

    if classroom is not None:
        assignments = assignments.filter(classroom=classroom)

    return assignments


def get_teacher_subjects(user):
    return Subject.objects.filter(
        class_assignments__teacher=user,
        class_assignments__classroom__is_active=True
    ).distinct().order_by('name')


def get_teacher_classroom(classroom_id, user):
    return get_object_or_404(
        get_teacher_classrooms(user),
        id=classroom_id
    )


def get_teacher_classroom_subjects(user, classroom):
    return Subject.objects.filter(
        class_assignments__teacher=user,
        class_assignments__classroom=classroom,
        class_assignments__classroom__is_active=True
    ).distinct().order_by('name')


def get_teacher_students(user, classroom=None):
    classrooms = get_teacher_classrooms(user)

    if classroom is not None:
        classrooms = classrooms.filter(id=classroom.id)

    return User.objects.filter(
        role='student',
        is_active=True,
        classroom__in=classrooms
    ).select_related('classroom').distinct().order_by(
        'first_name',
        'last_name',
        'username'
    )


def get_student_quizzes(user):
    if (
        user.role != 'student'
        or not user.classroom_id
        or not user.classroom.is_active
    ):
        return Quiz.objects.none()

    return Quiz.objects.filter(
        classroom_id=user.classroom_id,
        classroom__is_active=True,
        subject__class_assignments__classroom_id=user.classroom_id,
        is_active=True
    ).distinct()


def get_sidebar_subjects(user):
    if user.role == 'student':
        return get_student_subjects(user)

    if user.role == 'teacher':
        return get_teacher_subjects(user)

    return Subject.objects.all().order_by('name')


def get_teacher_quizzes(user):
    return Quiz.objects.filter(
        created_by=user,
        classroom__in=get_teacher_classrooms(user),
        subject__class_assignments__teacher=user
    ).distinct()


def get_teacher_notes(user):
    return LessonNote.objects.filter(
        uploaded_by=user,
        classroom__in=get_teacher_classrooms(user),
        section__subject__class_assignments__teacher=user
    ).distinct()


# ==================================================
# هدایت کاربران بر اساس نقش
# ==================================================

def redirect_by_role(user):
    if user.role == 'teacher':
        return redirect('teacher_panel')

    if user.role == 'admin':
        return redirect('admin_panel')

    return redirect('dashboard')


# ==================================================
# ورود و ثبت نام
# ==================================================

def auth_view(request):
    if request.user.is_authenticated:
        return redirect_by_role(request.user)

    register_form = RegisterForm()
    login_form = LoginForm(request=request)

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'register':
            register_form = RegisterForm(request.POST)

            if register_form.is_valid():
                user = register_form.save()
                login(request, user)
                return redirect_by_role(user)

        elif action == 'login':
            login_form = LoginForm(
                request=request,
                data=request.POST
            )

            if login_form.is_valid():
                user = login_form.get_user()
                login(request, user)
                return redirect_by_role(user)

    return render(request, 'kamal/auth.html', {
        'register_form': register_form,
        'login_form': login_form,
    })


# ==================================================
# محاسبه روزهای متوالی مطالعه
# ==================================================

def calculate_streak(study_sessions):
    study_dates = set(
        study_sessions.values_list('date', flat=True).distinct()
    )

    today = timezone.localdate()
    current_day = today if today in study_dates else today - timedelta(days=1)

    streak = 0

    while current_day in study_dates:
        streak += 1
        current_day -= timedelta(days=1)

    return streak


# ==================================================
# محاسبه سطح دانش‌آموز
# ==================================================

def calculate_student_level(xp):
    if xp >= 1000:
        return 'استاد'
    if xp >= 500:
        return 'حرفه‌ای'
    if xp >= 200:
        return 'پیشرفته'
    return 'تازه‌کار'


# ==================================================
# داشبورد دانش‌آموز
# ==================================================

@login_required
def dashboard(request):
    user = request.user

    if user.role == 'teacher':
        return redirect('teacher_panel')

    if user.role == 'admin':
        return redirect('admin_panel')

    subjects = get_student_subjects(user)

    grades = GradeRecord.objects.filter(
        student=user,
        classroom=user.classroom
    ).select_related('subject').order_by('-date', '-id')

    challenges = StudentChallenge.objects.filter(
        student=user
    ).select_related('challenge', 'challenge__subject')

    if user.classroom_id:
        challenges = challenges.filter(
            Q(challenge__subject__isnull=True)
            | Q(challenge__subject__in=subjects)
        )
    else:
        challenges = challenges.filter(
            challenge__subject__isnull=True
        )

    study_sessions = StudySession.objects.filter(
        student=user,
        subject__in=subjects
    ).select_related('subject', 'student').order_by('-date', '-id')

    quiz_attempts = list(
        QuizAttempt.objects.filter(
            student=user,
            is_completed=True,
            quiz__in=get_student_quizzes(user)
        ).select_related(
            'quiz',
            'quiz__subject',
            'quiz__created_by'
        ).prefetch_related(
            'quiz__questions'
        ).order_by('-completed_at', '-id')
    )

    for attempt in quiz_attempts:
        total_points = sum(
            question.points for question in attempt.quiz.questions.all()
        )

        attempt.total_points = total_points

        if total_points > 0:
            attempt.percentage = round(
                float(attempt.score) / total_points * 100, 2
            )
            attempt.normalized_score = round(
                float(attempt.score) / total_points * 20, 2
            )
        else:
            attempt.percentage = 0
            attempt.normalized_score = 0

    available_quizzes = get_student_quizzes(user).annotate(
        question_count=Count('questions', distinct=True),
        total_points=Coalesce(
            Sum('questions__points'),
            Value(0),
            output_field=IntegerField()
        ),
        has_completed_attempt=Exists(
            QuizAttempt.objects.filter(
                quiz=OuterRef('pk'),
                student=user,
                is_completed=True
            )
        ),
        has_attempt=Exists(
            QuizAttempt.objects.filter(
                quiz=OuterRef('pk'),
                student=user
            )
        )
    ).filter(
        question_count__gt=0
    ).select_related(
        'subject',
        'created_by'
    ).order_by('-created_at')

    student_attendances = Attendance.objects.filter(
        student=user,
        classroom=user.classroom
    )

    attendance_count = student_attendances.count()
    present_count = student_attendances.filter(status='present').count()
    absent_count = student_attendances.filter(status='absent').count()
    late_count = student_attendances.filter(status='late').count()

    unread_messages_count = DirectMessage.objects.filter(
        receiver=user,
        is_read=False,
        classroom=user.classroom
    ).count()

    teachers_count = User.objects.filter(
        role='teacher',
        class_assignments__classroom=user.classroom,
        class_assignments__classroom__is_active=True
    ).distinct().count()

    quizzes_count = available_quizzes.count()

    total_study_minutes = study_sessions.aggregate(
        total=Sum('duration_minutes')
    )['total'] or 0

    total_study_hours = round(total_study_minutes / 60, 1)

    average_grade = grades.aggregate(
        average=Avg('score')
    )['average'] or 0

    average_grade = round(float(average_grade), 2)

    exam_count = len(quiz_attempts)

    completed_challenges = challenges.filter(is_completed=True).count()
    pending_challenges = challenges.filter(is_completed=False).count()

    progress_percent = challenges.aggregate(
        average=Avg('progress_percent')
    )['average'] or 0

    progress_percent = round(float(progress_percent))

    xp = challenges.filter(is_completed=True).aggregate(
        total=Sum('challenge__xp_reward')
    )['total'] or 0

    student_level = calculate_student_level(xp)
    streak = calculate_streak(study_sessions)

    current_hour = timezone.localtime().hour

    if 5 <= current_hour < 12:
        greeting = 'صبح بخیر'
    elif 12 <= current_hour < 17:
        greeting = 'ظهر بخیر'
    elif 17 <= current_hour < 21:
        greeting = 'عصر بخیر'
    else:
        greeting = 'شب بخیر'

    context = {
        'student': user,
        'greeting': greeting,
        'today': timezone.localdate(),
        'subjects': subjects,
        'sidebar_subjects': subjects,
        'grades': grades,
        'average_grade': average_grade,
        'exam_count': exam_count,
        'quiz_attempts': quiz_attempts,
        'available_quizzes': available_quizzes,
        'challenges': challenges,
        'completed_challenges': completed_challenges,
        'pending_challenges': pending_challenges,
        'progress_percent': progress_percent,
        'study_sessions': study_sessions,
        'total_study_minutes': total_study_minutes,
        'total_study_hours': total_study_hours,
        'study_hours': total_study_hours,
        'streak': streak,
        'xp': xp,
        'student_level': student_level,
        'attendance_count': attendance_count,
        'present_count': present_count,
        'absent_count': absent_count,
        'late_count': late_count,
        'unread_messages_count': unread_messages_count,
        'teachers_count': teachers_count,
        'quizzes_count': quizzes_count,
    }

    return render(request, 'kamal/dashboard.html', context)


# ==================================================
# خروج از حساب
# ==================================================

@login_required
def logout_view(request):
    logout(request)
    return redirect('login')


# ==================================================
# بررسی نقش کاربران
# ==================================================

def is_teacher(user):
    return user.is_authenticated and user.role == 'teacher'


def is_site_admin(user):
    return user.is_authenticated and user.role == 'admin'


def is_student(user):
    return user.is_authenticated and user.role == 'student'


# ==================================================
# نمایش درس‌ها
# ==================================================

@login_required
def subjects(request):
    all_subjects = get_sidebar_subjects(request.user)

    return render(request, 'kamal/subjects.html', {
        'subjects': all_subjects,
        'sidebar_subjects': all_subjects,
    })


# ==================================================
# جزئیات یک درس
# ==================================================


@login_required
def subject_detail(request, subject_id):
    allowed_subjects = get_sidebar_subjects(request.user)

    subject = get_object_or_404(
        allowed_subjects,
        id=subject_id
    )

    sections = subject.sections.all()

    quizzes = subject.quizzes.filter(
        is_active=True
    )

    teacher = None

    if request.user.role == 'student':
        quizzes = quizzes.filter(
            classroom=request.user.classroom
        )

        if request.user.classroom:
            teacher_assignment = ClassTeacher.objects.filter(
                classroom=request.user.classroom,
                subject=subject,
                classroom__is_active=True,
                teacher__is_active=True
            ).select_related('teacher').first()

            if teacher_assignment:
                teacher = teacher_assignment.teacher

    elif request.user.role == 'teacher':
        quizzes = quizzes.filter(
            created_by=request.user,
            classroom__in=get_teacher_classrooms(request.user)
        )

    quizzes = quizzes.order_by('-created_at')

    if request.user.role == 'student':
        quiz_list = list(
            quizzes.prefetch_related('questions')
        )

        quiz_ids = [quiz.id for quiz in quiz_list]

        attempts = QuizAttempt.objects.filter(
            student=request.user,
            quiz_id__in=quiz_ids
        ).order_by(
            '-is_completed',
            '-completed_at',
            '-started_at',
            '-id'
        )

        attempts_by_quiz = {}

        for attempt in attempts:
            if attempt.quiz_id not in attempts_by_quiz:
                attempts_by_quiz[attempt.quiz_id] = attempt

        for quiz in quiz_list:
            quiz.student_attempt = attempts_by_quiz.get(quiz.id)

            questions = list(quiz.questions.all())

            quiz.question_count = len(questions)

            quiz.total_points = sum(
                float(question.points or 0)
                for question in questions
            )

            quiz.normalized_score = None

            if (
                quiz.student_attempt
                and quiz.student_attempt.is_completed
                and quiz.total_points > 0
                and quiz.student_attempt.score is not None
            ):
                quiz.normalized_score = round(
                    float(quiz.student_attempt.score)
                    / quiz.total_points * 20,
                    2
                )

        quizzes = quiz_list

    return render(request, 'kamal/subject_detail.html', {
        'subject': subject,
        'sections': sections,
        'quizzes': quizzes,
        'teacher': teacher,
        'sidebar_subjects': allowed_subjects,
    })

# ==================================================
# نمایش یک بخش آموزشی
# ==================================================

@login_required
def section_detail(request, section_id):
    section = get_object_or_404(
        Section.objects.select_related('subject'),
        id=section_id
    )

    if request.user.role == 'student':
        if not get_student_subjects(request.user).filter(
            id=section.subject_id
        ).exists():
            return redirect('subjects')

        notes = section.notes.filter(
            classroom=request.user.classroom
        )

    elif request.user.role == 'teacher':
        if not get_teacher_subjects(request.user).filter(
            id=section.subject_id
        ).exists():
            return redirect('teacher_panel')

        notes = section.notes.filter(
            uploaded_by=request.user,
            classroom__in=get_teacher_classrooms(request.user)
        )

    else:
        notes = section.notes.all()

    return render(request, 'kamal/section.html', {
        'section': section,
        'notes': notes.order_by('-uploaded_at'),
        'sidebar_subjects': get_sidebar_subjects(request.user),
    })


# ==================================================
# صفحه اساتید
# ==================================================

@login_required
def teachers(request):
    if request.user.role == 'student':
        teachers_list = User.objects.filter(
            role='teacher',
            class_assignments__classroom=request.user.classroom,
            class_assignments__classroom__is_active=True
        ).distinct()
    elif request.user.role == 'teacher':
        teachers_list = User.objects.filter(
            id=request.user.id
        )
    else:
        teachers_list = User.objects.filter(role='teacher')

    teachers_list = teachers_list.prefetch_related(
        'teaching_subjects'
    )

    return render(request, 'kamal/teachers.html', {
        'teachers': teachers_list,
        'sidebar_subjects': get_sidebar_subjects(request.user),
    })


# ==================================================
# چالش‌های دانش‌آموز
# ==================================================

@login_required
def challenges(request):
    if request.user.role != 'student':
        return redirect_by_role(request.user)

    allowed_subjects = get_student_subjects(request.user)

    active_challenges = Challenge.objects.filter(
        is_active=True
    ).filter(
        Q(subject__isnull=True) | Q(subject__in=allowed_subjects)
    )

    for challenge in active_challenges:
        StudentChallenge.objects.get_or_create(
            student=request.user,
            challenge=challenge
        )

    student_challenges = StudentChallenge.objects.filter(
        student=request.user,
        challenge__is_active=True
    ).filter(
        Q(challenge__subject__isnull=True)
        | Q(challenge__subject__in=allowed_subjects)
    ).select_related(
        'challenge',
        'challenge__subject'
    )

    xp = student_challenges.filter(
        is_completed=True
    ).aggregate(
        total=Sum('challenge__xp_reward')
    )['total'] or 0

    completed_count = student_challenges.filter(
        is_completed=True
    ).count()

    return render(request, 'kamal/challenges.html', {
        'challenges': student_challenges,
        'xp': xp,
        'completed_count': completed_count,
        'sidebar_subjects': allowed_subjects,
    })


# ==================================================
# کارنامه تحصیلی
# ==================================================

@login_required
def reports(request):
    if request.user.role != 'student':
        return redirect_by_role(request.user)

    grades = GradeRecord.objects.filter(
        student=request.user,
        classroom=request.user.classroom
    ).select_related('subject').order_by('-date', '-id')

    average_grade = grades.aggregate(
        average=Avg('score')
    )['average'] or 0

    best_score = grades.aggregate(
        best=Max('score')
    )['best'] or 0

    quiz_attempts = list(
        QuizAttempt.objects.filter(
            student=request.user,
            is_completed=True,
            quiz__in=get_student_quizzes(request.user)
        ).select_related(
            'quiz',
            'quiz__subject',
            'quiz__created_by'
        ).prefetch_related(
            'quiz__questions'
        ).order_by('-completed_at', '-started_at', '-id')
    )

    online_scores = []

    for attempt in quiz_attempts:
        total_points = sum(
            question.points for question in attempt.quiz.questions.all()
        )

        attempt.total_points = total_points

        if total_points > 0:
            attempt.percentage = round(
                float(attempt.score) / total_points * 100, 2
            )
            attempt.normalized_score = round(
                float(attempt.score) / total_points * 20, 2
            )
        else:
            attempt.percentage = 0
            attempt.normalized_score = 0

        online_scores.append(attempt.normalized_score)

    if online_scores:
        online_average_grade = round(
            sum(online_scores) / len(online_scores), 2
        )
        online_best_score = max(online_scores)
    else:
        online_average_grade = 0
        online_best_score = 0

    study_minutes = StudySession.objects.filter(
        student=request.user,
        subject__in=get_student_subjects(request.user)
    ).aggregate(
        total=Sum('duration_minutes')
    )['total'] or 0

    study_hours = round(study_minutes / 60, 1)

    return render(request, 'kamal/reports.html', {
        'grades': grades,
        'average_grade': round(float(average_grade), 2),
        'average_score': round(float(average_grade), 2),
        'best_score': best_score,
        'exam_count': grades.count(),
        'quiz_attempts': quiz_attempts,
        'online_average_grade': online_average_grade,
        'online_best_score': online_best_score,
        'online_exam_count': len(quiz_attempts),
        'study_hours': study_hours,
        'sidebar_subjects': get_student_subjects(request.user),
    })


# ==================================================
# رتبه‌بندی دانش‌آموزان
# ==================================================

@login_required
def ranking(request):
    students = User.objects.filter(
        role='student'
    )

    if request.user.role == 'student':
        students = students.filter(
            classroom=request.user.classroom
        )
    elif request.user.role == 'teacher':
        students = get_teacher_students(request.user)

    students = students.annotate(
        total_xp=Coalesce(
            Sum(
                'student_challenges__challenge__xp_reward',
                filter=Q(student_challenges__is_completed=True)
            ),
            Value(0),
            output_field=IntegerField()
        )
    ).order_by('-total_xp', 'username')

    return render(request, 'kamal/ranking.html', {
        'ranking': students,
        'sidebar_subjects': get_sidebar_subjects(request.user),
    })


# ==================================================
# تیم سازنده
# ==================================================

@login_required
def credits(request):
    return render(request, 'kamal/credits.html', {
        'team_members': [],
        'sidebar_subjects': get_sidebar_subjects(request.user),
    })


# ==================================================
# تایمر مطالعه
# ==================================================

@login_required
def timer(request):
    if request.user.role != 'student':
        return redirect_by_role(request.user)

    subjects_list = get_student_subjects(request.user)

    study_sessions = StudySession.objects.filter(
        student=request.user,
        subject__in=subjects_list
    ).select_related('subject').order_by('-date', '-id')

    total_study_minutes = study_sessions.aggregate(
        total=Sum('duration_minutes')
    )['total'] or 0

    return render(request, 'kamal/timer.html', {
        'subjects': subjects_list,
        'sidebar_subjects': subjects_list,
        'study_sessions': study_sessions,
        'total_study_minutes': total_study_minutes,
        'total_study_hours': round(total_study_minutes / 60, 1),
    })


# ==================================================
# ذخیره زمان مطالعه
# ==================================================

@login_required
@require_POST
def save_study_session(request):
    if request.user.role != 'student':
        return JsonResponse({
            'success': False,
            'message': 'فقط دانش‌آموزان می‌توانند زمان مطالعه ثبت کنند.'
        }, status=403)

    duration = request.POST.get('duration_minutes')
    subject_id = request.POST.get('subject')
    topic = request.POST.get('topic', '').strip()
    test_count = request.POST.get('test_count', '0')

    try:
        duration = int(duration)
    except (TypeError, ValueError):
        return JsonResponse({
            'success': False,
            'message': 'مدت مطالعه معتبر نیست.'
        }, status=400)

    if duration < 1 or duration > 1440:
        return JsonResponse({
            'success': False,
            'message': 'مدت مطالعه باید بین ۱ تا ۱۴۴۰ دقیقه باشد.'
        }, status=400)

    try:
        test_count = int(test_count)
    except (TypeError, ValueError):
        return JsonResponse({
            'success': False,
            'message': 'تعداد تست معتبر نیست.'
        }, status=400)

    if test_count < 0 or test_count > 10000:
        return JsonResponse({
            'success': False,
            'message': 'تعداد تست باید بین صفر تا ۱۰۰۰۰ باشد.'
        }, status=400)

    subject = None

    if subject_id:
        subject = get_student_subjects(request.user).filter(
            id=subject_id
        ).first()

        if subject is None:
            return JsonResponse({
                'success': False,
                'message': 'درس انتخاب‌شده متعلق به کلاس شما نیست.'
            }, status=403)

    session = StudySession.objects.create(
        student=request.user,
        subject=subject,
        duration_minutes=duration,
        test_count=test_count,
        description=topic[:200]
    )

    return JsonResponse({
        'success': True,
        'message': 'زمان مطالعه با موفقیت ثبت شد.',
        'session_id': session.id,
        'duration_minutes': session.duration_minutes,
        'test_count': session.test_count,
    })


# ==================================================
# ابزار دسترسی آزمون دانش‌آموز
# ==================================================

def get_accessible_student_quiz(user, quiz_id):
    return get_object_or_404(
        get_student_quizzes(user).select_related(
            'subject',
            'created_by'
        ),
        id=quiz_id
    )


# ==================================================
# صفحه شروع آزمون
# ==================================================

@login_required
def student_quiz_start(request, quiz_id):
    if request.user.role != 'student':
        return redirect_by_role(request.user)

    quiz = get_accessible_student_quiz(request.user, quiz_id)
    question_count = quiz.questions.count()

    if question_count == 0:
        messages.error(request, 'این آزمون هنوز سؤال ندارد.')
        return redirect('subject_detail', subject_id=quiz.subject_id)

    attempt = QuizAttempt.objects.filter(
        quiz=quiz,
        student=request.user
    ).first()

    return render(request, 'kamal/student_quiz_start.html', {
        'quiz': quiz,
        'question_count': question_count,
        'attempt': attempt,
        'sidebar_subjects': get_student_subjects(request.user),
    })


# ==================================================
# شروع آزمون
# ==================================================

@login_required
@require_POST
def start_quiz(request, quiz_id):
    if request.user.role != 'student':
        return redirect_by_role(request.user)

    quiz = get_accessible_student_quiz(request.user, quiz_id)
    question_count = quiz.questions.count()

    if question_count == 0:
        messages.error(request, 'این آزمون هنوز سؤال ندارد.')
        return redirect('subject_detail', subject_id=quiz.subject_id)

    attempt, created = QuizAttempt.objects.get_or_create(
        quiz=quiz,
        student=request.user,
        defaults={
            'total_questions': question_count,
            'score': 0,
            'is_completed': False,
        }
    )

    if attempt.is_completed:
        messages.info(request, 'شما قبلاً در این آزمون شرکت کرده‌اید.')
        return redirect('quiz_result', quiz_id=quiz.id)

    if not created:
        messages.info(request, 'آزمون قبلی شما ادامه پیدا می‌کند.')

    if attempt.total_questions != question_count:
        attempt.total_questions = question_count
        attempt.save(update_fields=['total_questions'])

    return redirect('take_quiz', quiz_id=quiz.id, question_index=0)


# ==================================================
# پاسخ دادن به سؤال‌های آزمون
# ==================================================

@login_required
def take_quiz(request, quiz_id, question_index):
    if request.user.role != 'student':
        return redirect_by_role(request.user)

    quiz = get_accessible_student_quiz(request.user, quiz_id)

    attempt = get_object_or_404(
        QuizAttempt,
        quiz=quiz,
        student=request.user
    )

    if attempt.is_completed:
        return redirect('quiz_result', quiz_id=quiz.id)

    questions = list(
        quiz.questions.prefetch_related('choices').all()
    )

    total_questions = len(questions)

    if total_questions == 0:
        messages.error(request, 'این آزمون سؤال ندارد.')
        return redirect('subject_detail', subject_id=quiz.subject_id)

    first_unanswered = None

    for index, current_question in enumerate(questions):
        if not StudentAnswer.objects.filter(
            attempt=attempt,
            question=current_question
        ).exists():
            first_unanswered = index
            break

    if first_unanswered is None:
        attempt.is_completed = True
        attempt.completed_at = timezone.now()
        attempt.save(update_fields=['is_completed', 'completed_at'])
        return redirect('quiz_result', quiz_id=quiz.id)

    if question_index != first_unanswered:
        return redirect(
            'take_quiz',
            quiz_id=quiz.id,
            question_index=first_unanswered
        )

    question = questions[question_index]
    choices = question.choices.all()

    if request.method == 'POST':
        choice_id = request.POST.get('choice')

        try:
            selected_choice = Choice.objects.get(
                id=choice_id,
                question=question
            )
        except (Choice.DoesNotExist, ValueError, TypeError):
            messages.error(
                request,
                'لطفاً یکی از گزینه‌های معتبر این سؤال را انتخاب کنید.'
            )
            return redirect(
                'take_quiz',
                quiz_id=quiz.id,
                question_index=question_index
            )

        with transaction.atomic():
            locked_attempt = QuizAttempt.objects.select_for_update().get(
                id=attempt.id
            )

            if locked_attempt.is_completed:
                return redirect('quiz_result', quiz_id=quiz.id)

            if StudentAnswer.objects.filter(
                attempt=locked_attempt,
                question=question
            ).exists():
                return redirect(
                    'take_quiz',
                    quiz_id=quiz.id,
                    question_index=question_index
                )

            is_correct = selected_choice.is_correct

            StudentAnswer.objects.create(
                attempt=locked_attempt,
                question=question,
                selected_choice=selected_choice,
                is_correct=is_correct
            )

            earned_points = question.points if is_correct else 0
            locked_attempt.score += earned_points

            answered_count = locked_attempt.answers.count()
            is_last_question = answered_count >= total_questions

            if is_last_question:
                locked_attempt.is_completed = True
                locked_attempt.completed_at = timezone.now()

            locked_attempt.save(update_fields=[
                'score',
                'is_completed',
                'completed_at'
            ])

            current_score = locked_attempt.score

        correct_choice = question.choices.filter(
            is_correct=True
        ).first()

        return render(request, 'kamal/quiz_feedback.html', {
            'quiz': quiz,
            'attempt': locked_attempt,
            'question': question,
            'selected_choice': selected_choice,
            'correct_choice': correct_choice,
            'is_correct': is_correct,
            'earned_points': earned_points,
            'current_score': current_score,
            'question_index': question_index,
            'next_question_index': question_index + 1,
            'is_last_question': is_last_question,
            'sidebar_subjects': get_student_subjects(request.user),
        })

    answered_count = attempt.answers.count()

    return render(request, 'kamal/take_quiz.html', {
        'quiz': quiz,
        'attempt': attempt,
        'question': question,
        'choices': choices,
        'question_index': question_index,
        'question_number': question_index + 1,
        'total_questions': total_questions,
        'answered_count': answered_count,
        'progress_percent': round(answered_count / total_questions * 100),
        'is_last_question': question_index == total_questions - 1,
        'sidebar_subjects': get_student_subjects(request.user),
    })


# ==================================================
# نتیجه آزمون دانش‌آموز
# ==================================================

@login_required
def quiz_result(request, quiz_id):
    if request.user.role != 'student':
        return redirect_by_role(request.user)

    quiz = get_accessible_student_quiz(request.user, quiz_id)

    attempt = get_object_or_404(
        QuizAttempt,
        quiz=quiz,
        student=request.user
    )

    if not attempt.is_completed:
        questions = list(quiz.questions.all())
        first_unanswered = None

        for index, question in enumerate(questions):
            if not attempt.answers.filter(question=question).exists():
                first_unanswered = index
                break

        if first_unanswered is not None:
            return redirect(
                'take_quiz',
                quiz_id=quiz.id,
                question_index=first_unanswered
            )

        attempt.is_completed = True
        attempt.completed_at = timezone.now()
        attempt.save(update_fields=['is_completed', 'completed_at'])

    total_points = quiz.questions.aggregate(
        total=Sum('points')
    )['total'] or 0

    correct_count = attempt.answers.filter(is_correct=True).count()
    wrong_count = attempt.answers.filter(is_correct=False).count()

    percentage = (
        round(attempt.score / total_points * 100)
        if total_points > 0 else 0
    )

    answers = attempt.answers.select_related(
        'question',
        'selected_choice'
    ).order_by('question__order', 'question__id')

    return render(request, 'kamal/quiz_result.html', {
        'quiz': quiz,
        'attempt': attempt,
        'answers': answers,
        'total_points': total_points,
        'correct_count': correct_count,
        'wrong_count': wrong_count,
        'percentage': percentage,
        'sidebar_subjects': get_student_subjects(request.user),
    })


# ==================================================
# پنل استاد
# ==================================================

# ==================================================
# پنل استاد
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_panel(request):
    user = request.user

    classrooms = get_teacher_classrooms(user)
    assignments = get_teacher_assignments(user)

    subjects_list = get_teacher_subjects(user)
    students = get_teacher_students(user)

    teacher_sections = Section.objects.filter(
        subject__in=subjects_list
    ).select_related('subject').distinct().order_by(
        'subject__name',
        'order'
    )

    notes = get_teacher_notes(user).select_related(
        'section',
        'section__subject',
        'classroom'
    ).order_by('-uploaded_at')

    teacher_quizzes = get_teacher_quizzes(user).select_related(
        'subject',
        'classroom'
    ).annotate(
        participant_count=Count('attempts__student', distinct=True)
    ).order_by('-created_at')

    teacher_quiz_ids = teacher_quizzes.values_list('id', flat=True)

    ranking_students = User.objects.filter(
        role='student',
        classroom__in=classrooms,
        quiz_attempts__quiz__in=teacher_quiz_ids,
        quiz_attempts__is_completed=True
    ).annotate(
        total_quiz_score=Coalesce(
            Sum(
                'quiz_attempts__score',
                filter=Q(
                    quiz_attempts__quiz__in=teacher_quiz_ids,
                    quiz_attempts__is_completed=True
                )
            ),
            Value(0),
            output_field=IntegerField()
        ),
        completed_quiz_count=Count(
            'quiz_attempts',
            filter=Q(
                quiz_attempts__quiz__in=teacher_quiz_ids,
                quiz_attempts__is_completed=True
            ),
            distinct=True
        )
    ).distinct().order_by(
        '-total_quiz_score',
        'first_name',
        'last_name'
    )

    teacher_rankings = [
        {
            'student': student,
            'completed_quiz_count': student.completed_quiz_count,
            'total_quiz_score': student.total_quiz_score,
        }
        for student in ranking_students
    ]

    teacher_grades_count = GradeRecord.objects.filter(
        teacher=user,
        classroom__in=classrooms
    ).count()

    # ==================================================
    # اطلاعیه‌های خوانده‌نشده استاد
    # ==================================================

    all_announcements = get_user_announcements(user)

    read_announcement_ids = AnnouncementRead.objects.filter(
        user=user
    ).values_list(
        'announcement_id',
        flat=True
    )

    unread_announcements = all_announcements.exclude(
        id__in=read_announcement_ids
    )

    dismissed_announcement_ids = AnnouncementDismissal.objects.filter(
        user=user
    ).values_list(
        'announcement_id',
        flat=True
    )

    announcement_popup = unread_announcements.exclude(
        id__in=dismissed_announcement_ids
    ).first()

    return render(request, 'kamal/teacher_panel.html', {
        'teacher': user,
        'classrooms': classrooms,
        'assignments': assignments,
        'subjects': subjects_list,
        'sidebar_subjects': subjects_list,
        'teacher_sections': teacher_sections,
        'students': students,
        'notes': notes,
        'teacher_quizzes': teacher_quizzes,
        'teacher_rankings': teacher_rankings,
        'teacher_grades_count': teacher_grades_count,

        # اطلاعیه
        'announcement_popup': announcement_popup,
    })

# ==================================================
# مدیریت نمرات دانش‌آموزان توسط استاد
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_grades(request):
    classrooms = get_teacher_classrooms(request.user)

    selected_classroom_id = request.GET.get(
        'classroom'
    ) or request.POST.get('classroom_id')

    selected_classroom = None

    if selected_classroom_id:
        selected_classroom = classrooms.filter(
            id=selected_classroom_id
        ).first()

    if selected_classroom is None:
        selected_classroom = classrooms.first()

    if selected_classroom:
        teacher_subjects = get_teacher_classroom_subjects(
            request.user,
            selected_classroom
        )
        students = get_teacher_students(
            request.user,
            selected_classroom
        )
    else:
        teacher_subjects = Subject.objects.none()
        students = User.objects.none()

    grades = GradeRecord.objects.filter(
        teacher=request.user,
        classroom__in=classrooms
    ).select_related(
        'student',
        'subject',
        'classroom'
    ).order_by('-date', '-id')

    if selected_classroom:
        grades = grades.filter(classroom=selected_classroom)
    else:
        grades = grades.none()

    if request.method == 'POST':
        student = students.filter(
            id=request.POST.get('student_id')
        ).first()

        subject = teacher_subjects.filter(
            id=request.POST.get('subject_id')
        ).first()

        title = request.POST.get('title', '').strip()
        score_value = request.POST.get('score', '').strip()

        if student is None:
            messages.error(request, 'دانش‌آموز انتخاب‌شده معتبر نیست.')
        elif subject is None:
            messages.error(request, 'درس انتخاب‌شده برای این کلاس معتبر نیست.')
        elif not title or len(title) > 150:
            messages.error(
                request,
                'عنوان نمره الزامی است و نباید بیشتر از ۱۵۰ کاراکتر باشد.'
            )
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
                    messages.success(request, 'نمره با موفقیت ثبت شد.')
                    return redirect(
                        f"{request.path}?classroom={selected_classroom.id}"
                    )
                except ValidationError as error:
                    messages.error(
                        request,
                        f'اطلاعات نمره معتبر نیست: {error}'
                    )

    selected_subject = request.GET.get('subject', '')
    search_query = request.GET.get('q', '').strip()

    if selected_subject:
        grades = grades.filter(subject_id=selected_subject)

    if search_query:
        grades = grades.filter(
            Q(student__first_name__icontains=search_query)
            | Q(student__last_name__icontains=search_query)
            | Q(student__username__icontains=search_query)
            | Q(title__icontains=search_query)
        )

    return render(request, 'kamal/teacher_grades.html', {
        'teacher': request.user,
        'classrooms': classrooms,
        'selected_classroom': selected_classroom,
        'selected_classroom_id': (
            selected_classroom.id if selected_classroom else ''
        ),
        'subjects': teacher_subjects,
        'students': students,
        'grades': grades,
        'editing_grade': None,
        'selected_subject': selected_subject,
        'search_query': search_query,
        'sidebar_subjects': get_teacher_subjects(request.user),
    })


# ==================================================
# ویرایش نمره توسط استاد
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_edit_grade(request, grade_id):
    classrooms = get_teacher_classrooms(request.user)

    grade = get_object_or_404(
        GradeRecord.objects.select_related(
            'student',
            'subject',
            'classroom'
        ),
        id=grade_id,
        teacher=request.user,
        classroom__in=classrooms
    )

    selected_classroom = grade.classroom

    if not selected_classroom:
        messages.error(request, 'این نمره به کلاس مشخصی متصل نیست.')
        return redirect('teacher_grades')

    teacher_subjects = get_teacher_classroom_subjects(
        request.user,
        selected_classroom
    )

    students = get_teacher_students(
        request.user,
        selected_classroom
    )

    if request.method == 'POST':
        student = students.filter(
            id=request.POST.get('student_id')
        ).first()

        subject = teacher_subjects.filter(
            id=request.POST.get('subject_id')
        ).first()

        title = request.POST.get('title', '').strip()
        score_value = request.POST.get('score', '').strip()

        if student is None:
            messages.error(request, 'دانش‌آموز انتخاب‌شده معتبر نیست.')
        elif subject is None:
            messages.error(request, 'درس انتخاب‌شده برای این کلاس معتبر نیست.')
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
                grade.student = student
                grade.subject = subject
                grade.title = title
                grade.score = score

                try:
                    grade.full_clean(exclude=['date'])
                    grade.save()
                    messages.success(request, 'نمره با موفقیت ویرایش شد.')
                    return redirect(
                        f"/teacher-panel/grades/?classroom={selected_classroom.id}"
                    )
                except ValidationError as error:
                    messages.error(
                        request,
                        f'اطلاعات نمره معتبر نیست: {error}'
                    )

    grades = GradeRecord.objects.filter(
        teacher=request.user,
        classroom=selected_classroom
    ).select_related('student', 'subject', 'classroom').order_by(
        '-date',
        '-id'
    )

    return render(request, 'kamal/teacher_grades.html', {
        'teacher': request.user,
        'classrooms': classrooms,
        'selected_classroom': selected_classroom,
        'selected_classroom_id': selected_classroom.id,
        'subjects': teacher_subjects,
        'students': students,
        'grades': grades,
        'editing_grade': grade,
        'selected_subject': '',
        'search_query': '',
        'sidebar_subjects': get_teacher_subjects(request.user),
    })


# ==================================================
# حذف نمره توسط استاد
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
@require_POST
def teacher_delete_grade(request, grade_id):
    grade = get_object_or_404(
        GradeRecord,
        id=grade_id,
        teacher=request.user,
        classroom__in=get_teacher_classrooms(request.user)
    )

    grade.delete()
    messages.success(request, 'نمره با موفقیت حذف شد.')
    return redirect('teacher_grades')


# ==================================================
# حضور و غیاب استاد
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_attendance(request):
    classrooms = get_teacher_classrooms(request.user)

    selected_classroom_id = (
        request.GET.get('classroom')
        or request.POST.get('classroom_id')
    )

    selected_classroom = None

    if selected_classroom_id:
        selected_classroom = classrooms.filter(
            id=selected_classroom_id
        ).first()

    if selected_classroom is None:
        selected_classroom = classrooms.first()

    if selected_classroom:
        teacher_subjects = get_teacher_classroom_subjects(
            request.user,
            selected_classroom
        )
        students = get_teacher_students(
            request.user,
            selected_classroom
        )
    else:
        teacher_subjects = Subject.objects.none()
        students = User.objects.none()

    if request.method == 'POST':
        selected_subject = teacher_subjects.filter(
            id=request.POST.get('subject_id')
        ).first()

        if selected_subject is None:
            messages.error(
                request,
                'درس انتخاب‌شده متعلق به این کلاس نیست.'
            )
            return redirect('teacher_attendance')

        session_title = request.POST.get(
            'session_title', ''
        ).strip()

        date_value = parse_date(request.POST.get('date', ''))

        time_raw = request.POST.get('time', '')
        time_value = parse_time(time_raw) if time_raw else None

        description = request.POST.get(
            'description', ''
        ).strip()

        if not session_title or len(session_title) > 120:
            messages.error(
                request,
                'عنوان جلسه الزامی است و نباید بیشتر از ۱۲۰ کاراکتر باشد.'
            )
            return redirect(
                f"{request.path}?classroom={selected_classroom.id}"
            )

        if date_value is None:
            messages.error(request, 'تاریخ جلسه معتبر نیست.')
            return redirect(
                f"{request.path}?classroom={selected_classroom.id}"
            )

        attendance_records = []

        for student in students:
            status = request.POST.get(f'status_{student.id}')

            if status not in ['present', 'absent', 'late']:
                messages.error(
                    request,
                    f'وضعیت حضور {student.get_full_name() or student.username} مشخص نشده است.'
                )
                return redirect(
                    f"{request.path}?classroom={selected_classroom.id}"
                )

            attendance_records.append(
                Attendance(
                    student=student,
                    subject=selected_subject,
                    classroom=selected_classroom,
                    teacher=request.user,
                    recorded_by=request.user,
                    session_title=session_title,
                    date=date_value,
                    time=time_value,
                    status=status,
                    description=description
                )
            )

        if not attendance_records:
            messages.error(
                request,
                'دانش‌آموزی برای ثبت حضور و غیاب وجود ندارد.'
            )
            return redirect('teacher_attendance')

        with transaction.atomic():
            Attendance.objects.bulk_create(attendance_records)

        messages.success(
            request,
            'حضور و غیاب دانش‌آموزان با موفقیت ثبت شد.'
        )

        return redirect(
            f"{request.path}?classroom={selected_classroom.id}"
        )

    attendances = Attendance.objects.filter(
        teacher=request.user,
        classroom__in=classrooms
    ).select_related(
        'student',
        'subject',
        'teacher',
        'recorded_by',
        'classroom'
    )

    if selected_classroom:
        attendances = attendances.filter(
            classroom=selected_classroom
        )
    else:
        attendances = attendances.none()

    filter_subject = request.GET.get('subject', '')
    filter_date = request.GET.get('date', '')
    filter_status = request.GET.get('status', '')
    search_query = request.GET.get('q', '').strip()

    if filter_subject:
        attendances = attendances.filter(
            subject_id=filter_subject
        )

    if filter_date:
        parsed_filter_date = parse_date(filter_date)
        if parsed_filter_date:
            attendances = attendances.filter(date=parsed_filter_date)

    if filter_status in ['present', 'absent', 'late']:
        attendances = attendances.filter(status=filter_status)

    if search_query:
        attendances = attendances.filter(
            Q(student__first_name__icontains=search_query)
            | Q(student__last_name__icontains=search_query)
            | Q(student__username__icontains=search_query)
        )

    total_count = attendances.count()
    present_count = attendances.filter(status='present').count()
    absent_count = attendances.filter(status='absent').count()
    late_count = attendances.filter(status='late').count()

    return render(request, 'kamal/teacher_attendance.html', {
        'teacher': request.user,
        'classrooms': classrooms,
        'selected_classroom': selected_classroom,
        'selected_classroom_id': (
            selected_classroom.id if selected_classroom else ''
        ),
        'subjects': teacher_subjects,
        'students': students,
        'selected_subject': None,
        'attendances': attendances.order_by(
            '-date',
            '-time',
            '-created_at'
        )[:200],
        'total_count': total_count,
        'present_count': present_count,
        'absent_count': absent_count,
        'late_count': late_count,
        'filter_subject': filter_subject,
        'filter_date': filter_date,
        'filter_status': filter_status,
        'search_query': search_query,
        'sidebar_subjects': get_teacher_subjects(request.user),
    })


# ==================================================
# حذف رکورد حضور و غیاب استاد
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
@require_POST
def teacher_delete_attendance(request, attendance_id):
    attendance = get_object_or_404(
        Attendance,
        id=attendance_id,
        teacher=request.user,
        classroom__in=get_teacher_classrooms(request.user)
    )

    attendance.delete()
    messages.success(
        request,
        'رکورد حضور و غیاب با موفقیت حذف شد.'
    )
    return redirect('teacher_attendance')


# ==================================================
# حضور و غیاب دانش‌آموز
# ==================================================

@login_required
@user_passes_test(is_student, login_url='login')
def student_attendance(request):
    all_attendances = Attendance.objects.filter(
        student=request.user,
        classroom=request.user.classroom
    ).select_related(
        'subject',
        'teacher',
        'recorded_by',
        'classroom'
    )

    filter_subject = request.GET.get('subject', '')
    filter_date = request.GET.get('date', '')
    filter_status = request.GET.get('status', '')

    attendances = all_attendances

    if filter_subject:
        attendances = attendances.filter(subject_id=filter_subject)

    if filter_date:
        parsed_filter_date = parse_date(filter_date)
        if parsed_filter_date:
            attendances = attendances.filter(date=parsed_filter_date)

    if filter_status in ['present', 'absent', 'late']:
        attendances = attendances.filter(status=filter_status)

    total_count = all_attendances.count()
    present_count = all_attendances.filter(status='present').count()
    absent_count = all_attendances.filter(status='absent').count()
    late_count = all_attendances.filter(status='late').count()

    attendance_percentage = (
        round((present_count / total_count) * 100)
        if total_count else 0
    )

    attendance_subjects = get_student_subjects(request.user)

    return render(request, 'kamal/student_attendance.html', {
        'student': request.user,
        'attendances': attendances.order_by(
            '-date',
            '-time',
            '-created_at'
        )[:200],
        'subjects': attendance_subjects,
        'total_count': total_count,
        'present_count': present_count,
        'absent_count': absent_count,
        'late_count': late_count,
        'attendance_percentage': attendance_percentage,
        'filter_subject': filter_subject,
        'filter_date': filter_date,
        'filter_status': filter_status,
        'sidebar_subjects': attendance_subjects,
    })


# ==================================================
# تغییر رمز عبور استاد
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_change_password(request):
    if request.method == 'POST':
        form = PasswordChangeForm(
            user=request.user,
            data=request.POST
        )

        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)
            messages.success(
                request,
                'رمز عبور شما با موفقیت تغییر کرد.'
            )
            return redirect('teacher_panel')

        messages.error(request, 'لطفاً خطاهای فرم را بررسی کنید.')
    else:
        form = PasswordChangeForm(user=request.user)

    return render(request, 'kamal/teacher_change_password.html', {
        'form': form,
        'teacher': request.user,
        'sidebar_subjects': get_teacher_subjects(request.user),
    })


# ==================================================
# آپلود جزوه توسط استاد
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def upload_note(request):
    if request.method != 'POST':
        return redirect('teacher_panel')

    title = request.POST.get('title', '').strip()
    section_id = request.POST.get('section_id')
    classroom_id = request.POST.get('classroom_id')
    uploaded_file = request.FILES.get('file')

    if not title or not section_id or not classroom_id or not uploaded_file:
        messages.error(
            request,
            'لطفاً کلاس، عنوان، بخش آموزشی و فایل را کامل انتخاب کنید.'
        )
        return redirect('teacher_panel')

    if len(title) > 150:
        messages.error(
            request,
            'عنوان جزوه نباید بیشتر از ۱۵۰ کاراکتر باشد.'
        )
        return redirect('teacher_panel')

    if uploaded_file.size > 10 * 1024 * 1024:
        messages.error(
            request,
            'حجم فایل نباید بیشتر از ۱۰ مگابایت باشد.'
        )
        return redirect('teacher_panel')

    classroom = get_teacher_classrooms(request.user).filter(
        id=classroom_id
    ).first()

    if classroom is None:
        messages.error(request, 'کلاس انتخاب‌شده متعلق به شما نیست.')
        return redirect('teacher_panel')

    section = Section.objects.filter(
        id=section_id,
        subject__in=get_teacher_classroom_subjects(
            request.user,
            classroom
        )
    ).first()

    if section is None:
        messages.error(
            request,
            'بخش آموزشی انتخاب‌شده برای این کلاس معتبر نیست.'
        )
        return redirect('teacher_panel')

    note = LessonNote(
        section=section,
        classroom=classroom,
        title=title,
        file=uploaded_file,
        uploaded_by=request.user
    )

    try:
        note.full_clean()
        note.save()
    except ValidationError as error:
        messages.error(
            request,
            f'فایل یا اطلاعات واردشده معتبر نیست: {error}'
        )
        return redirect('teacher_panel')

    messages.success(request, 'جزوه با موفقیت آپلود شد.')
    return redirect('teacher_panel')


# ==================================================
# حذف جزوه توسط استاد
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
@require_POST
def delete_note(request, note_id):
    note = get_object_or_404(
        get_teacher_notes(request.user),
        id=note_id
    )

    if note.file:
        note.file.delete(save=False)

    note.delete()

    messages.success(request, 'جزوه با موفقیت حذف شد.')
    return redirect('teacher_panel')


# ==================================================
# ایجاد آزمون توسط استاد
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def create_quiz(request):
    classrooms = get_teacher_classrooms(request.user)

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
        teacher_subjects = get_teacher_classroom_subjects(
            request.user,
            selected_classroom
        )
    else:
        teacher_subjects = Subject.objects.none()

    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        description = request.POST.get('description', '').strip()

        classroom = classrooms.filter(
            id=request.POST.get('classroom_id')
        ).first()

        subject = None

        if classroom:
            subject = get_teacher_classroom_subjects(
                request.user,
                classroom
            ).filter(
                id=request.POST.get('subject_id')
            ).first()

        if not title or not classroom or not subject:
            messages.error(
                request,
                'عنوان آزمون، کلاس و درس معتبر را انتخاب کنید.'
            )
        elif len(title) > 150:
            messages.error(
                request,
                'عنوان آزمون نباید بیشتر از ۱۵۰ کاراکتر باشد.'
            )
        else:
            quiz = Quiz.objects.create(
                subject=subject,
                classroom=classroom,
                created_by=request.user,
                title=title,
                description=description,
                is_active=False
            )

            messages.success(
                request,
                'آزمون ساخته شد. حالا می‌توانید سؤال‌های آن را اضافه کنید.'
            )

            return redirect('teacher_quiz_manage', quiz_id=quiz.id)

    return render(request, 'kamal/quiz_create.html', {
        'classrooms': classrooms,
        'selected_classroom': selected_classroom,
        'selected_classroom_id': (
            selected_classroom.id if selected_classroom else ''
        ),
        'subjects': teacher_subjects,
        'sidebar_subjects': get_teacher_subjects(request.user),
    })


# ==================================================
# مدیریت سؤال‌های آزمون
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_quiz_manage(request, quiz_id):
    quiz = get_object_or_404(
        get_teacher_quizzes(request.user).select_related(
            'subject',
            'classroom'
        ),
        id=quiz_id
    )

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'add_question':
            if quiz.is_active:
                messages.error(
                    request,
                    'برای تغییر سؤال‌ها ابتدا آزمون را از حالت انتشار خارج کنید.'
                )
                return redirect('teacher_quiz_manage', quiz_id=quiz.id)

            question_text = request.POST.get(
                'question_text', ''
            ).strip()

            try:
                option_count = int(request.POST.get('option_count', 4))
            except (TypeError, ValueError):
                option_count = 0

            if option_count < 2 or option_count > 6:
                messages.error(
                    request,
                    'تعداد گزینه‌ها باید بین ۲ تا ۶ باشد.'
                )
                return redirect('teacher_quiz_manage', quiz_id=quiz.id)

            options = []

            for index in range(1, option_count + 1):
                option_text = (
                    request.POST.get(f'choice_{index}')
                    or request.POST.get(f'option_{index}')
                    or request.POST.get(f'option{index}')
                    or ''
                ).strip()
                options.append(option_text)

            correct_option = request.POST.get('correct_option')

            try:
                points = int(request.POST.get('points', 1))
            except (TypeError, ValueError):
                points = 0

            if not question_text:
                messages.error(request, 'متن سؤال را وارد کنید.')
                return redirect('teacher_quiz_manage', quiz_id=quiz.id)

            if not all(options):
                messages.error(
                    request,
                    'لطفاً تمام گزینه‌های انتخاب‌شده را تکمیل کنید.'
                )
                return redirect('teacher_quiz_manage', quiz_id=quiz.id)

            if correct_option not in [
                str(index) for index in range(1, option_count + 1)
            ]:
                messages.error(request, 'لطفاً پاسخ صحیح را مشخص کنید.')
                return redirect('teacher_quiz_manage', quiz_id=quiz.id)

            if points < 1 or points > 1000:
                messages.error(
                    request,
                    'امتیاز سؤال باید بین ۱ تا ۱۰۰۰ باشد.'
                )
                return redirect('teacher_quiz_manage', quiz_id=quiz.id)

            question_image = request.FILES.get('question_image')

            if question_image:
                if question_image.size > 5 * 1024 * 1024:
                    messages.error(
                        request,
                        'حجم تصویر سؤال نباید بیشتر از ۵ مگابایت باشد.'
                    )
                    return redirect('teacher_quiz_manage', quiz_id=quiz.id)

                allowed_extensions = ['.jpg', '.jpeg', '.png', '.webp']
                extension = os.path.splitext(
                    question_image.name
                )[1].lower()

                if extension not in allowed_extensions:
                    messages.error(
                        request,
                        'فرمت تصویر باید JPG، JPEG، PNG یا WEBP باشد.'
                    )
                    return redirect('teacher_quiz_manage', quiz_id=quiz.id)

            try:
                with transaction.atomic():
                    question = Question(
                        quiz=quiz,
                        text=question_text,
                        image=question_image,
                        order=quiz.questions.count() + 1,
                        points=points
                    )

                    question.full_clean()
                    question.save()

                    for index, option_text in enumerate(options, start=1):
                        Choice.objects.create(
                            question=question,
                            text=option_text,
                            is_correct=(str(index) == correct_option)
                        )

            except ValidationError as error:
                messages.error(
                    request,
                    f'اطلاعات سؤال یا تصویر معتبر نیست: {error}'
                )
                return redirect('teacher_quiz_manage', quiz_id=quiz.id)

            messages.success(
                request,
                'سؤال و گزینه‌های آن با موفقیت ثبت شدند.'
            )
            return redirect('teacher_quiz_manage', quiz_id=quiz.id)

        elif action in ['publish', 'toggle_active', 'unpublish']:
            if action == 'toggle_active':
                action = 'unpublish' if quiz.is_active else 'publish'

            if action == 'publish':
                questions = quiz.questions.prefetch_related('choices').all()

                if not questions.exists():
                    messages.error(
                        request,
                        'برای انتشار آزمون ابتدا حداقل یک سؤال ثبت کنید.'
                    )
                    return redirect('teacher_quiz_manage', quiz_id=quiz.id)

                invalid_questions = []

                for question in questions:
                    choices = list(question.choices.all())
                    correct_count = sum(
                        1 for choice in choices if choice.is_correct
                    )

                    if (
                        len(choices) < 2
                        or len(choices) > 6
                        or correct_count != 1
                    ):
                        invalid_questions.append(question.order)

                if invalid_questions:
                    messages.error(
                        request,
                        'سؤال‌های شماره '
                        + '، '.join(map(str, invalid_questions))
                        + ' گزینه‌های معتبر یا دقیقاً یک پاسخ صحیح ندارند.'
                    )
                    return redirect('teacher_quiz_manage', quiz_id=quiz.id)

                quiz.is_active = True
                quiz.save(update_fields=['is_active'])

                messages.success(
                    request,
                    'آزمون با موفقیت منتشر شد و برای دانش‌آموزان کلاس قابل مشاهده است.'
                )
                return redirect('teacher_quiz_manage', quiz_id=quiz.id)

            if action == 'unpublish':
                quiz.is_active = False
                quiz.save(update_fields=['is_active'])
                messages.success(request, 'آزمون از حالت انتشار خارج شد.')
                return redirect('teacher_quiz_manage', quiz_id=quiz.id)

    questions = quiz.questions.prefetch_related('choices').all()

    return render(request, 'kamal/quiz_manage.html', {
        'quiz': quiz,
        'questions': questions,
        'sidebar_subjects': get_teacher_subjects(request.user),
    })


# ==================================================
# حذف آزمون توسط استاد
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
@require_POST
def delete_quiz(request, quiz_id):
    quiz = get_object_or_404(
        get_teacher_quizzes(request.user),
        id=quiz_id
    )

    quiz.delete()
    messages.success(request, 'آزمون با موفقیت حذف شد.')
    return redirect('create_quiz')


# ==================================================
# پنل مدیر
# ==================================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_panel(request):
    students = User.objects.filter(role='student')
    teachers = User.objects.filter(role='teacher')
    subjects_list = Subject.objects.all()

    return render(request, 'kamal/admin_panel.html', {
        'admin_user': request.user,
        'students': students,
        'teachers': teachers,
        'subjects': subjects_list,
        'sidebar_subjects': subjects_list,
        'student_count': students.count(),
        'teacher_count': teachers.count(),
        'subject_count': subjects_list.count(),
        'challenge_count': Challenge.objects.count(),
        'classroom_count': ClassRoom.objects.count(),
    })


# ==================================================
# پیام‌رسانی خصوصی استاد و دانش‌آموز
# ==================================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_messages(request):
    students = get_teacher_students(request.user)
    student_items = []

    for student in students:
        conversation = DirectMessage.objects.filter(
            classroom=student.classroom
        ).filter(
            Q(sender=request.user, receiver=student)
            | Q(sender=student, receiver=request.user)
        ).order_by('-created_at')

        last_message = conversation.first()

        unread_count = conversation.filter(
            sender=student,
            receiver=request.user,
            is_read=False
        ).count()

        student_items.append({
            'student': student,
            'last_message': last_message,
            'unread_count': unread_count,
        })

    return render(request, 'kamal/teacher_messages.html', {
        'students': students,
        'student_items': student_items,
        'sidebar_subjects': get_teacher_subjects(request.user),
    })


@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_chat(request, student_id):
    student = get_object_or_404(
        get_teacher_students(request.user),
        id=student_id
    )

    classroom = student.classroom

    teacher_subjects = get_teacher_classroom_subjects(
        request.user,
        classroom
    )

    if request.method == 'POST':
        body = request.POST.get('body', '').strip()
        subject_id = request.POST.get('subject_id')

        subject = teacher_subjects.filter(
            id=subject_id
        ).first() if subject_id else None

        if not body:
            messages.error(request, 'متن پیام نمی‌تواند خالی باشد.')
        elif len(body) > 10000:
            messages.error(request, 'متن پیام نباید بیشتر از ۱۰ هزار کاراکتر باشد.')
        elif not subject:
            messages.error(
                request,
                'برای ارسال پیام، درس مربوط به این کلاس را انتخاب کنید.'
            )
        else:
            DirectMessage.objects.create(
                sender=request.user,
                receiver=student,
                classroom=classroom,
                subject=subject,
                body=body
            )

            return redirect('teacher_chat', student_id=student.id)

    conversation = DirectMessage.objects.filter(
        classroom=classroom
    ).filter(
        Q(sender=request.user, receiver=student)
        | Q(sender=student, receiver=request.user)
    ).select_related(
        'sender',
        'receiver',
        'subject'
    ).order_by('created_at')

    DirectMessage.objects.filter(
        classroom=classroom,
        sender=student,
        receiver=request.user,
        is_read=False
    ).update(is_read=True)

    students = get_teacher_students(request.user)
    student_items = []

    for item in students:
        last_message = DirectMessage.objects.filter(
            classroom=item.classroom
        ).filter(
            Q(sender=request.user, receiver=item)
            | Q(sender=item, receiver=request.user)
        ).order_by('-created_at').first()

        unread_count = DirectMessage.objects.filter(
            classroom=item.classroom,
            sender=item,
            receiver=request.user,
            is_read=False
        ).count()

        student_items.append({
            'student': item,
            'last_message': last_message,
            'unread_count': unread_count,
        })

    return render(request, 'kamal/teacher_chat.html', {
        'student': student,
        'students': students,
        'student_items': student_items,
        'conversation': conversation,
        'subjects': teacher_subjects,
        'sidebar_subjects': get_teacher_subjects(request.user),
    })


# ==================================================
# فهرست آزمون‌های دانش‌آموز
# ==================================================

@login_required
def student_quizzes(request):
    if request.user.role != 'student':
        return redirect_by_role(request.user)

    subjects_list = get_student_subjects(request.user).annotate(
        active_quiz_count=Count(
            'quizzes',
            filter=Q(
                quizzes__is_active=True,
                quizzes__classroom=request.user.classroom
            ),
            distinct=True
        )
    ).order_by('name')

    return render(request, 'kamal/quizzes.html', {
        'subjects': subjects_list,
        'sidebar_subjects': subjects_list,
    })


# ==================================================
# آزمون‌های یک درس برای دانش‌آموز
# ==================================================


@login_required
def quiz_subject_detail(request, subject_id):
    if request.user.role != 'student':
        return redirect_by_role(request.user)

    student = request.user

    subject = get_object_or_404(
        get_student_subjects(student),
        id=subject_id
    )

    # پیدا کردن استاد همین درس در کلاس همین دانش‌آموز
    teacher_assignment = ClassTeacher.objects.filter(
        classroom_id=student.classroom_id,
        classroom__is_active=True,
        subject=subject,
        teacher__is_active=True
    ).select_related(
        'teacher'
    ).first()

    assigned_teacher = (
        teacher_assignment.teacher
        if teacher_assignment
        else None
    )

    # آزمون‌های فعال همین درس و کلاس
    quizzes = list(
        get_student_quizzes(student).filter(
            subject=subject
        ).select_related(
            'subject',
            'created_by'
        ).prefetch_related(
            'questions'
        ).order_by('-created_at')
    )

    quiz_ids = [quiz.id for quiz in quizzes]

    # دریافت تلاش‌های دانش‌آموز
    # تلاش تکمیل‌شده همیشه اولویت دارد
    attempts = QuizAttempt.objects.filter(
        student=student,
        quiz_id__in=quiz_ids
    ).order_by(
        '-is_completed',
        '-completed_at',
        '-started_at',
        '-id'
    )

    attempts_by_quiz = {}

    for attempt in attempts:
        if attempt.quiz_id not in attempts_by_quiz:
            attempts_by_quiz[attempt.quiz_id] = attempt

    # محاسبه تعداد سؤال‌ها و نمره هر آزمون
    for quiz in quizzes:
        attempt = attempts_by_quiz.get(quiz.id)

        quiz.student_attempt = attempt

        questions = list(quiz.questions.all())

        quiz.question_count = len(questions)

        quiz.total_points = sum(
            question.points or 0
            for question in questions
        )

        quiz.normalized_score = 0
        quiz.percentage = 0

        if attempt and attempt.is_completed and quiz.total_points > 0:
            quiz.normalized_score = round(
                float(attempt.score) / quiz.total_points * 20,
                2
            )

            quiz.percentage = round(
                float(attempt.score) / quiz.total_points * 100,
                2
            )

    return render(request, 'kamal/quiz_subject_detail.html', {
        'subject': subject,
        'quizzes': quizzes,
        'teacher': assigned_teacher,
        'sidebar_subjects': get_student_subjects(student),
    })
