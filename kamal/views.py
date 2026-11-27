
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
)


# ==========================================
# هدایت کاربران بر اساس نقش
# ==========================================

def redirect_by_role(user):

    if user.role == 'teacher':
        return redirect('teacher_panel')

    if user.role == 'admin':
        return redirect('admin_panel')

    return redirect('dashboard')


# ==========================================
# ورود و ثبت نام
# ==========================================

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

    context = {
        'register_form': register_form,
        'login_form': login_form,
    }

    return render(request, 'kamal/auth.html', context)


# ==========================================
# محاسبه روزهای متوالی مطالعه
# ==========================================

def calculate_streak(study_sessions):

    study_dates = set(
        study_sessions.values_list(
            'date',
            flat=True
        ).distinct()
    )

    today = timezone.localdate()

    if today not in study_dates:
        current_day = today - timedelta(days=1)
    else:
        current_day = today

    streak = 0

    while current_day in study_dates:
        streak += 1
        current_day -= timedelta(days=1)

    return streak


# ==========================================
# محاسبه سطح دانش آموز
# ==========================================

def calculate_student_level(xp):

    if xp >= 1000:
        return 'استاد'

    elif xp >= 500:
        return 'حرفه‌ای'

    elif xp >= 200:
        return 'پیشرفته'

    return 'تازه‌کار'


# ==========================================
# داشبورد دانش آموز
# ==========================================

@login_required
def dashboard(request):

    user = request.user

    if user.role == 'teacher':
        return redirect('teacher_panel')

    if user.role == 'admin':
        return redirect('admin_panel')

    subjects = Subject.objects.all().order_by('name')

    grades = GradeRecord.objects.filter(
        student=user
    ).select_related(
        'subject'
    ).order_by(
        '-date'
    )

    challenges = StudentChallenge.objects.filter(
        student=user
    ).select_related(
        'challenge',
        'challenge__subject'
    )

    study_sessions = StudySession.objects.filter(
        student=user
    ).select_related(
        'subject',
        'student'
    ).order_by(
        '-date',
        '-id'
    )

    # ======================================
    # آزمون‌های تکمیل‌شده دانش‌آموز
    # ======================================

    quiz_attempts = list(
        QuizAttempt.objects.filter(
            student=user,
            is_completed=True
        ).select_related(
            'quiz',
            'quiz__subject',
            'quiz__created_by',
            'quiz__subject__teacher'
        ).prefetch_related(
            'quiz__questions'
        ).order_by(
            '-completed_at',
            '-id'
        )
    )

    # محاسبه مجموع امتیاز، درصد و نمره از ۲۰
    for attempt in quiz_attempts:

        total_points = sum(
            question.points
            for question in attempt.quiz.questions.all()
        )

        attempt.total_points = total_points

        if total_points > 0:

            attempt.percentage = round(
                float(attempt.score) / total_points * 100,
                2
            )

            attempt.normalized_score = round(
                float(attempt.score) / total_points * 20,
                2
            )

        else:

            attempt.percentage = 0
            attempt.normalized_score = 0

    # ======================================
    # آزمون‌های فعال و قابل شرکت
    # ======================================

    available_quizzes = Quiz.objects.filter(
        is_active=True
    ).annotate(

        # تعداد سؤال‌های هر آزمون
        question_count=Count(
            'questions',
            distinct=True
        ),

        # مجموع امتیاز سؤال‌های آزمون
        total_points=Coalesce(
            Sum('questions__points'),
            Value(0),
            output_field=IntegerField()
        ),

        # آیا دانش‌آموز این آزمون را تکمیل کرده؟
        has_completed_attempt=Exists(
            QuizAttempt.objects.filter(
                quiz=OuterRef('pk'),
                student=user,
                is_completed=True
            )
        ),

        # آیا دانش‌آموز قبلاً آزمون را شروع کرده؟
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
        'created_by',
        'subject__teacher'
    ).order_by(
        '-created_at'
    )

    # ======================================
    # آمار حضور و غیاب دانش آموز
    # ======================================

    student_attendances = Attendance.objects.filter(
        student=user
    )

    attendance_count = student_attendances.count()

    present_count = student_attendances.filter(
        status='present'
    ).count()

    absent_count = student_attendances.filter(
        status='absent'
    ).count()

    late_count = student_attendances.filter(
        status='late'
    ).count()

    # ======================================
    # آمار پیام ها، استادها و آزمون ها
    # ======================================

    unread_messages_count = DirectMessage.objects.filter(
        receiver=user,
        is_read=False
    ).count()

    teachers_count = subjects.filter(
        teacher__isnull=False
    ).values(
        'teacher'
    ).distinct().count()

    quizzes_count = available_quizzes.count()

    # ======================================
    # آمار مطالعه و پیشرفت
    # ======================================

    total_study_minutes = study_sessions.aggregate(
        total=Sum('duration_minutes')
    )['total'] or 0

    total_study_hours = round(
        total_study_minutes / 60,
        1
    )

    average_grade = grades.aggregate(
        average=Avg('score')
    )['average'] or 0

    average_grade = round(float(average_grade), 2)

    exam_count = len(quiz_attempts)

    completed_challenges = challenges.filter(
        is_completed=True
    ).count()

    pending_challenges = challenges.filter(
        is_completed=False
    ).count()

    progress_percent = challenges.aggregate(
        average=Avg('progress_percent')
    )['average'] or 0

    progress_percent = round(float(progress_percent))

    xp = challenges.filter(
        is_completed=True
    ).aggregate(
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

        # آمار حضور و غیاب
        'attendance_count': attendance_count,
        'present_count': present_count,
        'absent_count': absent_count,
        'late_count': late_count,

        # آمار داشبورد
        'unread_messages_count': unread_messages_count,
        'teachers_count': teachers_count,
        'quizzes_count': quizzes_count,
    }

    return render(
        request,
        'kamal/dashboard.html',
        context
    )


# ==========================================
# خروج از حساب
# ==========================================

@login_required
def logout_view(request):

    logout(request)

    return redirect('login')


# ==========================================
# بررسی نقش کاربران
# ==========================================

def is_teacher(user):
    return user.is_authenticated and user.role == 'teacher'


def is_site_admin(user):
    return user.is_authenticated and user.role == 'admin'


def is_student(user):
    return user.is_authenticated and user.role == 'student'


# ==========================================
# نمایش درس ها
# ==========================================

@login_required
def subjects(request):

    all_subjects = Subject.objects.all()

    context = {
        'subjects': all_subjects,
        'sidebar_subjects': all_subjects,
    }

    return render(request, 'kamal/subjects.html', context)


# ==========================================
# جزئیات یک درس
# ==========================================

@login_required
def subject_detail(request, subject_id):

    subject = get_object_or_404(
        Subject,
        id=subject_id
    )

    sections = subject.sections.all()

    quizzes = subject.quizzes.filter(
        is_active=True
    ).order_by('-created_at')

    all_subjects = Subject.objects.all()

    context = {
        'subject': subject,
        'sections': sections,
        'quizzes': quizzes,
        'sidebar_subjects': all_subjects,
    }

    return render(request, 'kamal/subject_detail.html', context)


# ==========================================
# نمایش یک بخش آموزشی
# ==========================================

@login_required
def section_detail(request, section_id):

    section = get_object_or_404(
        Section.objects.select_related('subject'),
        id=section_id
    )

    all_subjects = Subject.objects.all()

    notes = section.notes.all().order_by('-uploaded_at')

    context = {
        'section': section,
        'notes': notes,
        'sidebar_subjects': all_subjects,
    }

    return render(request, 'kamal/section.html', context)


# ==========================================
# صفحه اساتید
# ==========================================

@login_required
def teachers(request):

    all_teachers = User.objects.filter(
        role='teacher'
    ).prefetch_related('teaching_subjects')

    context = {
        'teachers': all_teachers,
        'sidebar_subjects': Subject.objects.all(),
    }

    return render(request, 'kamal/teachers.html', context)


# ==========================================
# چالش های دانش آموز
# ==========================================

@login_required
def challenges(request):

    if request.user.role != 'student':
        return redirect_by_role(request.user)

    active_challenges = Challenge.objects.filter(
        is_active=True
    )

    for challenge in active_challenges:
        StudentChallenge.objects.get_or_create(
            student=request.user,
            challenge=challenge
        )

    student_challenges = StudentChallenge.objects.filter(
        student=request.user,
        challenge__is_active=True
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

    context = {
        'challenges': student_challenges,
        'xp': xp,
        'completed_count': completed_count,
        'sidebar_subjects': Subject.objects.all(),
    }

    return render(request, 'kamal/challenges.html', context)


# ==========================================
# کارنامه تحصیلی
# ==========================================

@login_required
def reports(request):

    if request.user.role != 'student':
        return redirect_by_role(request.user)

    # ======================================
    # نمرات ثبت‌شده توسط استاد
    # ======================================

    grades = GradeRecord.objects.filter(
        student=request.user
    ).select_related(
        'subject'
    ).order_by(
        '-date',
        '-id'
    )

    average_grade = grades.aggregate(
        average=Avg('score')
    )['average'] or 0

    best_score = grades.aggregate(
        best=Max('score')
    )['best'] or 0

    # ======================================
    # نتایج آزمون‌های آنلاین
    # ======================================

    quiz_attempts = list(
        QuizAttempt.objects.filter(
            student=request.user,
            is_completed=True
        ).select_related(
            'quiz',
            'quiz__subject',
            'quiz__created_by',
            'quiz__subject__teacher'
        ).prefetch_related(
            'quiz__questions'
        ).order_by(
            '-completed_at',
            '-started_at',
            '-id'
        )
    )

    online_scores = []

    for attempt in quiz_attempts:

        total_points = sum(
            question.points
            for question in attempt.quiz.questions.all()
        )

        attempt.total_points = total_points

        if total_points > 0:

            attempt.percentage = round(
                float(attempt.score) / total_points * 100,
                2
            )

            attempt.normalized_score = round(
                float(attempt.score) / total_points * 20,
                2
            )

        else:

            attempt.percentage = 0
            attempt.normalized_score = 0

        online_scores.append(
            attempt.normalized_score
        )

    # ======================================
    # میانگین و بهترین نمره آزمون آنلاین
    # ======================================

    if online_scores:

        online_average_grade = round(
            sum(online_scores) / len(online_scores),
            2
        )

        online_best_score = max(online_scores)

    else:

        online_average_grade = 0
        online_best_score = 0

    # ======================================
    # آمار مطالعه
    # ======================================

    study_minutes = StudySession.objects.filter(
        student=request.user
    ).aggregate(
        total=Sum('duration_minutes')
    )['total'] or 0

    study_hours = round(
        study_minutes / 60,
        1
    )

    context = {
        # نمرات ثبت‌شده توسط استاد
        'grades': grades,
        'average_grade': round(float(average_grade), 2),
        'average_score': round(float(average_grade), 2),
        'best_score': best_score,
        'exam_count': grades.count(),

        # نتایج آزمون آنلاین
        'quiz_attempts': quiz_attempts,
        'online_average_grade': online_average_grade,
        'online_best_score': online_best_score,
        'online_exam_count': len(quiz_attempts),

        # آمار مطالعه
        'study_hours': study_hours,

        'sidebar_subjects': Subject.objects.all(),
    }

    return render(
        request,
        'kamal/reports.html',
        context
    )


# ==========================================
# رتبه بندی دانش آموزان
# ==========================================

@login_required
def ranking(request):

    students = User.objects.filter(
        role='student'
    ).annotate(
        total_xp=Coalesce(
            Sum(
                'student_challenges__challenge__xp_reward',
                filter=Q(
                    student_challenges__is_completed=True
                )
            ),
            Value(0),
            output_field=IntegerField()
        )
    ).order_by(
        '-total_xp',
        'username'
    )

    context = {
        'ranking': students,
        'sidebar_subjects': Subject.objects.all(),
    }

    return render(request, 'kamal/ranking.html', context)


# ==========================================
# تیم سازنده
# ==========================================

@login_required
def credits(request):

    context = {
        'team_members': [],
        'sidebar_subjects': Subject.objects.all(),
    }

    return render(request, 'kamal/credits.html', context)


# ==========================================
# تایمر مطالعه
# ==========================================

@login_required
def timer(request):

    if request.user.role != 'student':
        return redirect_by_role(request.user)

    study_sessions = StudySession.objects.filter(
        student=request.user
    ).select_related(
        'subject'
    ).order_by(
        '-date',
        '-id'
    )

    total_study_minutes = study_sessions.aggregate(
        total=Sum('duration_minutes')
    )['total'] or 0

    context = {
        'subjects': Subject.objects.all(),
        'sidebar_subjects': Subject.objects.all(),
        'study_sessions': study_sessions,
        'total_study_minutes': total_study_minutes,
        'total_study_hours': round(total_study_minutes / 60, 1),
    }

    return render(request, 'kamal/timer.html', context)


# ==========================================
# ذخیره زمان مطالعه
# ==========================================

@login_required
@require_POST
def save_study_session(request):

    if request.user.role != 'student':
        return JsonResponse(
            {
                'success': False,
                'message': 'فقط دانش‌آموزان می‌توانند زمان مطالعه ثبت کنند.'
            },
            status=403
        )

    duration = request.POST.get('duration_minutes')
    subject_id = request.POST.get('subject')
    topic = request.POST.get('topic', '').strip()
    test_count = request.POST.get('test_count', '0')

    try:
        duration = int(duration)
    except (TypeError, ValueError):
        return JsonResponse(
            {
                'success': False,
                'message': 'مدت مطالعه معتبر نیست.'
            },
            status=400
        )

    if duration < 1 or duration > 1440:
        return JsonResponse(
            {
                'success': False,
                'message': 'مدت مطالعه باید بین ۱ تا ۱۴۴۰ دقیقه باشد.'
            },
            status=400
        )

    try:
        test_count = int(test_count)
    except (TypeError, ValueError):
        return JsonResponse(
            {
                'success': False,
                'message': 'تعداد تست معتبر نیست.'
            },
            status=400
        )

    if test_count < 0 or test_count > 10000:
        return JsonResponse(
            {
                'success': False,
                'message': 'تعداد تست باید بین صفر تا ۱۰۰۰۰ باشد.'
            },
            status=400
        )

    subject = None

    if subject_id:
        try:
            subject = Subject.objects.get(id=subject_id)
        except (Subject.DoesNotExist, ValueError):
            return JsonResponse(
                {
                    'success': False,
                    'message': 'درس انتخاب‌شده معتبر نیست.'
                },
                status=400
            )

    session = StudySession.objects.create(
        student=request.user,
        subject=subject,
        duration_minutes=duration,
        test_count=test_count,
        description=topic[:200]
    )

    return JsonResponse(
        {
            'success': True,
            'message': 'زمان مطالعه با موفقیت ثبت شد.',
            'session_id': session.id,
            'duration_minutes': session.duration_minutes,
            'test_count': session.test_count,
        }
    )


# ==========================================
# صفحه شروع آزمون برای دانش آموز
# ==========================================

@login_required
def student_quiz_start(request, quiz_id):

    if request.user.role != 'student':
        return redirect_by_role(request.user)

    quiz = get_object_or_404(
        Quiz.objects.select_related('subject', 'created_by'),
        id=quiz_id,
        is_active=True
    )

    question_count = quiz.questions.count()

    if question_count == 0:
        messages.error(
            request,
            'این آزمون هنوز سؤال ندارد.'
        )
        return redirect(
            'subject_detail',
            subject_id=quiz.subject_id
        )

    attempt = QuizAttempt.objects.filter(
        quiz=quiz,
        student=request.user
    ).first()

    context = {
        'quiz': quiz,
        'question_count': question_count,
        'attempt': attempt,
        'sidebar_subjects': Subject.objects.all(),
    }

    return render(
        request,
        'kamal/student_quiz_start.html',
        context
    )


# ==========================================
# شروع آزمون
# ==========================================

@login_required
@require_POST
def start_quiz(request, quiz_id):

    if request.user.role != 'student':
        return redirect_by_role(request.user)

    quiz = get_object_or_404(
        Quiz,
        id=quiz_id,
        is_active=True
    )

    question_count = quiz.questions.count()

    if question_count == 0:
        messages.error(
            request,
            'این آزمون هنوز سؤال ندارد.'
        )
        return redirect(
            'subject_detail',
            subject_id=quiz.subject_id
        )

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
        messages.info(
            request,
            'شما قبلاً در این آزمون شرکت کرده‌اید.'
        )
        return redirect(
            'quiz_result',
            quiz_id=quiz.id
        )

    if not created:
        messages.info(
            request,
            'آزمون قبلی شما ادامه پیدا می‌کند.'
        )

    if attempt.total_questions != question_count:
        attempt.total_questions = question_count
        attempt.save(update_fields=['total_questions'])

    return redirect(
        'take_quiz',
        quiz_id=quiz.id,
        question_index=0
    )


# ==========================================
# پاسخ دادن به سؤال‌های آزمون
# ==========================================

@login_required
def take_quiz(request, quiz_id, question_index):

    if request.user.role != 'student':
        return redirect_by_role(request.user)

    quiz = get_object_or_404(
        Quiz,
        id=quiz_id
    )

    attempt = get_object_or_404(
        QuizAttempt,
        quiz=quiz,
        student=request.user
    )

    if attempt.is_completed:
        return redirect(
            'quiz_result',
            quiz_id=quiz.id
        )

    questions = list(
        quiz.questions.prefetch_related('choices').all()
    )

    total_questions = len(questions)

    if total_questions == 0:
        messages.error(
            request,
            'این آزمون سؤال ندارد.'
        )
        return redirect(
            'subject_detail',
            subject_id=quiz.subject_id
        )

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

        attempt.save(
            update_fields=[
                'is_completed',
                'completed_at'
            ]
        )

        return redirect(
            'quiz_result',
            quiz_id=quiz.id
        )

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
                return redirect(
                    'quiz_result',
                    quiz_id=quiz.id
                )

            existing_answer = StudentAnswer.objects.filter(
                attempt=locked_attempt,
                question=question
            ).first()

            if existing_answer:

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

            is_last_question = (
                answered_count >= total_questions
            )

            if is_last_question:

                locked_attempt.is_completed = True
                locked_attempt.completed_at = timezone.now()

            locked_attempt.save(
                update_fields=[
                    'score',
                    'is_completed',
                    'completed_at'
                ]
            )

            current_score = locked_attempt.score

        correct_choice = question.choices.filter(
            is_correct=True
        ).first()

        context = {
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

            'sidebar_subjects': Subject.objects.all(),
        }

        return render(
            request,
            'kamal/quiz_feedback.html',
            context
        )

    answered_count = attempt.answers.count()

    context = {
        'quiz': quiz,
        'attempt': attempt,
        'question': question,
        'choices': choices,

        'question_index': question_index,
        'question_number': question_index + 1,
        'total_questions': total_questions,

        'answered_count': answered_count,

        'progress_percent': round(
            answered_count / total_questions * 100
        ),

        'is_last_question': (
            question_index == total_questions - 1
        ),

        'sidebar_subjects': Subject.objects.all(),
    }

    return render(
        request,
        'kamal/take_quiz.html',
        context
    )


# ==========================================
# نتیجه آزمون دانش آموز
# ==========================================

@login_required
def quiz_result(request, quiz_id):

    if request.user.role != 'student':
        return redirect_by_role(request.user)

    quiz = get_object_or_404(
        Quiz.objects.select_related('subject'),
        id=quiz_id
    )

    attempt = get_object_or_404(
        QuizAttempt,
        quiz=quiz,
        student=request.user
    )

    if not attempt.is_completed:

        questions = list(
            quiz.questions.all()
        )

        first_unanswered = None

        for index, question in enumerate(questions):

            if not attempt.answers.filter(
                question=question
            ).exists():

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

        attempt.save(
            update_fields=[
                'is_completed',
                'completed_at'
            ]
        )

    total_points = quiz.questions.aggregate(
        total=Sum('points')
    )['total'] or 0

    correct_count = attempt.answers.filter(
        is_correct=True
    ).count()

    wrong_count = attempt.answers.filter(
        is_correct=False
    ).count()

    if total_points > 0:

        percentage = round(
            attempt.score / total_points * 100
        )

    else:
        percentage = 0

    answers = attempt.answers.select_related(
        'question',
        'selected_choice'
    ).order_by(
        'question__order',
        'question__id'
    )

    context = {
        'quiz': quiz,
        'attempt': attempt,
        'answers': answers,

        'total_points': total_points,
        'correct_count': correct_count,
        'wrong_count': wrong_count,
        'percentage': percentage,

        'sidebar_subjects': Subject.objects.all(),
    }

    return render(
        request,
        'kamal/quiz_result.html',
        context
    )


# ==========================================
# پنل استاد
# ==========================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_panel(request):

    subjects = Subject.objects.filter(
        teacher=request.user
    ).order_by('name')

    students = User.objects.filter(
        role='student'
    ).order_by(
        'first_name',
        'last_name'
    )

    teacher_sections = Section.objects.filter(
        subject__teacher=request.user
    ).select_related(
        'subject'
    ).order_by(
        'subject__name',
        'order'
    )

    notes = LessonNote.objects.filter(
        uploaded_by=request.user,
        section__subject__teacher=request.user
    ).select_related(
        'section',
        'section__subject'
    ).order_by(
        '-uploaded_at'
    )

    teacher_quizzes = Quiz.objects.filter(
        created_by=request.user,
        subject__teacher=request.user
    ).select_related(
        'subject'
    ).annotate(
        participant_count=Count(
            'attempts__student',
            distinct=True
        )
    ).order_by(
        '-created_at'
    )

    teacher_quiz_ids = teacher_quizzes.values_list(
        'id',
        flat=True
    )

    ranking_students = User.objects.filter(
        role='student',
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
    ).order_by(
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

    # تعداد نمرات ثبت‌شده برای درس‌های همین استاد
    teacher_grades_count = GradeRecord.objects.filter(
        subject__teacher=request.user
    ).count()

    context = {
        'teacher': request.user,
        'subjects': subjects,
        'sidebar_subjects': subjects,
        'teacher_sections': teacher_sections,
        'students': students,
        'notes': notes,
        'teacher_quizzes': teacher_quizzes,
        'teacher_rankings': teacher_rankings,

        # آمار مدیریت نمرات
        'teacher_grades_count': teacher_grades_count,
    }

    return render(
        request,
        'kamal/teacher_panel.html',
        context
    )


# ==========================================
# مدیریت نمرات دانش‌آموزان توسط استاد
# ==========================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_grades(request):

    teacher_subjects = Subject.objects.filter(
        teacher=request.user
    ).order_by('name')

    students = User.objects.filter(
        role='student',
        is_active=True
    ).order_by(
        'first_name',
        'last_name',
        'username'
    )

    # فقط نمرات مربوط به درس‌های استاد جاری
    grades = GradeRecord.objects.filter(
        subject__teacher=request.user
    ).select_related(
        'student',
        'subject'
    ).order_by('-date', '-id')

    # ======================================
    # ثبت نمره جدید
    # ======================================

    if request.method == 'POST':

        student_id = request.POST.get('student_id')
        subject_id = request.POST.get('subject_id')
        title = request.POST.get('title', '').strip()
        score_value = request.POST.get('score', '').strip()

        student = students.filter(
            id=student_id
        ).first()

        subject = teacher_subjects.filter(
            id=subject_id
        ).first()

        if student is None:

            messages.error(
                request,
                'دانش‌آموز انتخاب‌شده معتبر نیست.'
            )

        elif subject is None:

            messages.error(
                request,
                'درس انتخاب‌شده معتبر نیست یا متعلق به شما نیست.'
            )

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
                    title=title,
                    score=score
                )

                try:

                    grade.full_clean(
                        exclude=['date']
                    )

                    grade.save()

                    messages.success(
                        request,
                        'نمره با موفقیت ثبت شد.'
                    )

                    return redirect('teacher_grades')

                except ValidationError as error:

                    messages.error(
                        request,
                        f'اطلاعات نمره معتبر نیست: {error}'
                    )

    # ======================================
    # فیلتر نمرات
    # ======================================

    selected_subject = request.GET.get('subject', '')
    search_query = request.GET.get('q', '').strip()

    if selected_subject:
        grades = grades.filter(
            subject_id=selected_subject
        )

    if search_query:
        grades = grades.filter(
            Q(student__first_name__icontains=search_query)
            | Q(student__last_name__icontains=search_query)
            | Q(student__username__icontains=search_query)
            | Q(title__icontains=search_query)
        )

    context = {
        'teacher': request.user,
        'subjects': teacher_subjects,
        'students': students,
        'grades': grades,
        'editing_grade': None,
        'selected_subject': selected_subject,
        'search_query': search_query,
        'sidebar_subjects': teacher_subjects,
    }

    return render(
        request,
        'kamal/teacher_grades.html',
        context
    )


# ==========================================
# ویرایش نمره توسط استاد
# ==========================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_edit_grade(request, grade_id):

    grade = get_object_or_404(
        GradeRecord.objects.select_related(
            'student',
            'subject'
        ),
        id=grade_id,
        subject__teacher=request.user
    )

    teacher_subjects = Subject.objects.filter(
        teacher=request.user
    ).order_by('name')

    students = User.objects.filter(
        role='student',
        is_active=True
    ).order_by(
        'first_name',
        'last_name',
        'username'
    )

    if request.method == 'POST':

        student_id = request.POST.get('student_id')
        subject_id = request.POST.get('subject_id')
        title = request.POST.get('title', '').strip()
        score_value = request.POST.get('score', '').strip()

        student = students.filter(
            id=student_id
        ).first()

        subject = teacher_subjects.filter(
            id=subject_id
        ).first()

        if student is None:

            messages.error(
                request,
                'دانش‌آموز انتخاب‌شده معتبر نیست.'
            )

        elif subject is None:

            messages.error(
                request,
                'درس انتخاب‌شده معتبر نیست یا متعلق به شما نیست.'
            )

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

                grade.student = student
                grade.subject = subject
                grade.title = title
                grade.score = score

                try:

                    grade.full_clean(
                        exclude=['date']
                    )

                    grade.save()

                    messages.success(
                        request,
                        'نمره با موفقیت ویرایش شد.'
                    )

                    return redirect('teacher_grades')

                except ValidationError as error:

                    messages.error(
                        request,
                        f'اطلاعات نمره معتبر نیست: {error}'
                    )

    grades = GradeRecord.objects.filter(
        subject__teacher=request.user
    ).select_related(
        'student',
        'subject'
    ).order_by('-date', '-id')

    context = {
        'teacher': request.user,
        'subjects': teacher_subjects,
        'students': students,
        'grades': grades,
        'editing_grade': grade,
        'selected_subject': '',
        'search_query': '',
        'sidebar_subjects': teacher_subjects,
    }

    return render(
        request,
        'kamal/teacher_grades.html',
        context
    )


# ==========================================
# حذف نمره توسط استاد
# ==========================================

@login_required
@user_passes_test(is_teacher, login_url='login')
@require_POST
def teacher_delete_grade(request, grade_id):

    grade = get_object_or_404(
        GradeRecord,
        id=grade_id,
        subject__teacher=request.user
    )

    grade.delete()

    messages.success(
        request,
        'نمره با موفقیت حذف شد.'
    )

    return redirect('teacher_grades')


# ==========================================
# حضور و غیاب استاد
# ==========================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_attendance(request):

    teacher_subjects = Subject.objects.filter(
        teacher=request.user
    ).order_by('name')

    students = User.objects.filter(
        role='student',
        is_active=True
    ).order_by(
        'first_name',
        'last_name',
        'username'
    )

    selected_subject = None

    if request.method == 'POST':

        subject_id = request.POST.get('subject_id')

        selected_subject = teacher_subjects.filter(
            id=subject_id
        ).first()

        if selected_subject is None:

            messages.error(
                request,
                'درس انتخاب‌شده معتبر نیست یا متعلق به شما نیست.'
            )

            return redirect('teacher_attendance')

        session_title = request.POST.get(
            'session_title',
            ''
        ).strip()

        date_value = parse_date(
            request.POST.get('date', '')
        )

        time_value = parse_time(
            request.POST.get('time', '')
        ) if request.POST.get('time') else None

        description = request.POST.get(
            'description',
            ''
        ).strip()

        if not session_title or len(session_title) > 120:

            messages.error(
                request,
                'عنوان جلسه الزامی است و نباید بیشتر از ۱۲۰ کاراکتر باشد.'
            )

            return redirect('teacher_attendance')

        if date_value is None:

            messages.error(
                request,
                'تاریخ جلسه معتبر نیست.'
            )

            return redirect('teacher_attendance')

        attendance_records = []

        for student in students:

            status = request.POST.get(
                f'status_{student.id}'
            )

            if status not in ['present', 'absent', 'late']:

                messages.error(
                    request,
                    f'وضعیت حضور {student.get_full_name() or student.username} مشخص نشده است.'
                )

                return redirect('teacher_attendance')

            attendance_records.append(
                Attendance(
                    student=student,
                    subject=selected_subject,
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

            Attendance.objects.bulk_create(
                attendance_records
            )

        messages.success(
            request,
            'حضور و غیاب دانش‌آموزان با موفقیت ثبت شد.'
        )

        return redirect('teacher_attendance')

    attendances = Attendance.objects.filter(
        teacher=request.user,
        subject__teacher=request.user
    ).select_related(
        'student',
        'subject',
        'teacher',
        'recorded_by'
    )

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
            attendances = attendances.filter(
                date=parsed_filter_date
            )

    if filter_status in ['present', 'absent', 'late']:
        attendances = attendances.filter(
            status=filter_status
        )

    if search_query:
        attendances = attendances.filter(
            Q(student__first_name__icontains=search_query)
            | Q(student__last_name__icontains=search_query)
            | Q(student__username__icontains=search_query)
        )

    total_count = attendances.count()

    present_count = attendances.filter(
        status='present'
    ).count()

    absent_count = attendances.filter(
        status='absent'
    ).count()

    late_count = attendances.filter(
        status='late'
    ).count()

    context = {
        'teacher': request.user,
        'subjects': teacher_subjects,
        'students': students,
        'selected_subject': selected_subject,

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

        'sidebar_subjects': teacher_subjects,
    }

    return render(
        request,
        'kamal/teacher_attendance.html',
        context
    )


# ==========================================
# حذف رکورد حضور و غیاب توسط استاد
# ==========================================

@login_required
@user_passes_test(is_teacher, login_url='login')
@require_POST
def teacher_delete_attendance(request, attendance_id):

    attendance = get_object_or_404(
        Attendance,
        id=attendance_id,
        teacher=request.user,
        subject__teacher=request.user
    )

    attendance.delete()

    messages.success(
        request,
        'رکورد حضور و غیاب با موفقیت حذف شد.'
    )

    return redirect('teacher_attendance')


# ==========================================
# حضور و غیاب دانش آموز
# ==========================================

@login_required
@user_passes_test(is_student, login_url='login')
def student_attendance(request):

    # فقط سوابق مربوط به دانش آموز واردشده
    all_attendances = Attendance.objects.filter(
        student=request.user
    ).select_related(
        'subject',
        'teacher',
        'recorded_by'
    )

    # فیلترهای صفحه
    filter_subject = request.GET.get('subject', '')
    filter_date = request.GET.get('date', '')
    filter_status = request.GET.get('status', '')

    attendances = all_attendances

    if filter_subject:
        attendances = attendances.filter(
            subject_id=filter_subject
        )

    if filter_date:
        parsed_filter_date = parse_date(filter_date)

        if parsed_filter_date:
            attendances = attendances.filter(
                date=parsed_filter_date
            )

    if filter_status in ['present', 'absent', 'late']:
        attendances = attendances.filter(
            status=filter_status
        )

    # آمار کلی؛ مستقل از فیلترهای انتخابی
    total_count = all_attendances.count()

    present_count = all_attendances.filter(
        status='present'
    ).count()

    absent_count = all_attendances.filter(
        status='absent'
    ).count()

    late_count = all_attendances.filter(
        status='late'
    ).count()

    if total_count > 0:
        attendance_percentage = round(
            (present_count / total_count) * 100
        )
    else:
        attendance_percentage = 0

    # فقط درس‌هایی که برای این دانش‌آموز سابقه حضور و غیاب دارند
    subject_ids = all_attendances.values_list(
        'subject_id',
        flat=True
    ).distinct()

    attendance_subjects = Subject.objects.filter(
        id__in=subject_ids
    ).order_by('name')

    context = {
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

        'sidebar_subjects': Subject.objects.all(),
    }

    return render(
        request,
        'kamal/student_attendance.html',
        context
    )


# ==========================================
# تغییر رمز عبور استاد
# ==========================================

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

            update_session_auth_hash(
                request,
                user
            )

            messages.success(
                request,
                'رمز عبور شما با موفقیت تغییر کرد.'
            )

            return redirect('teacher_panel')

        messages.error(
            request,
            'لطفاً خطاهای فرم را بررسی کنید.'
        )

    else:

        form = PasswordChangeForm(
            user=request.user
        )

    context = {
        'form': form,
        'teacher': request.user,
        'sidebar_subjects': Subject.objects.filter(
            teacher=request.user
        ),
    }

    return render(
        request,
        'kamal/teacher_change_password.html',
        context
    )


# ==========================================
# آپلود جزوه توسط معلم
# ==========================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def upload_note(request):

    if request.method != 'POST':
        return redirect('teacher_panel')

    title = request.POST.get('title', '').strip()
    section_id = request.POST.get('section_id')
    uploaded_file = request.FILES.get('file')

    if not title or not section_id or not uploaded_file:

        messages.error(
            request,
            'لطفاً عنوان، بخش آموزشی و فایل را کامل انتخاب کنید.'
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

    section = Section.objects.filter(
        id=section_id,
        subject__teacher=request.user
    ).first()

    if section is None:

        messages.error(
            request,
            'بخش آموزشی انتخاب‌شده معتبر نیست یا متعلق به شما نیست.'
        )

        return redirect('teacher_panel')

    note = LessonNote(
        section=section,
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

    messages.success(
        request,
        'جزوه با موفقیت آپلود شد.'
    )

    return redirect('teacher_panel')


# ==========================================
# حذف جزوه توسط معلم
# ==========================================

@login_required
@user_passes_test(is_teacher, login_url='login')
@require_POST
def delete_note(request, note_id):

    note = get_object_or_404(
        LessonNote,
        id=note_id,
        uploaded_by=request.user,
        section__subject__teacher=request.user
    )

    if note.file:
        note.file.delete(save=False)

    note.delete()

    messages.success(
        request,
        'جزوه با موفقیت حذف شد.'
    )

    return redirect('teacher_panel')


# ==========================================
# ایجاد آزمون توسط معلم
# ==========================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def create_quiz(request):

    teacher_subjects = Subject.objects.filter(
        teacher=request.user
    )

    if request.method == 'POST':

        title = request.POST.get('title', '').strip()
        description = request.POST.get('description', '').strip()
        subject_id = request.POST.get('subject_id')

        if not title or not subject_id:

            messages.error(
                request,
                'عنوان آزمون و درس را وارد کنید.'
            )

            return redirect('create_quiz')

        if len(title) > 150:

            messages.error(
                request,
                'عنوان آزمون نباید بیشتر از ۱۵۰ کاراکتر باشد.'
            )

            return redirect('create_quiz')

        subject = teacher_subjects.filter(
            id=subject_id
        ).first()

        if subject is None:

            messages.error(
                request,
                'درس انتخاب‌شده معتبر نیست یا متعلق به شما نیست.'
            )

            return redirect('create_quiz')

        quiz = Quiz.objects.create(
            subject=subject,
            created_by=request.user,
            title=title,
            description=description,
            is_active=False
        )

        messages.success(
            request,
            'آزمون ساخته شد. حالا می‌توانید سؤال‌های آن را اضافه کنید.'
        )

        return redirect(
            'teacher_quiz_manage',
            quiz_id=quiz.id
        )

    context = {
        'subjects': teacher_subjects,
        'sidebar_subjects': teacher_subjects,
    }

    return render(
        request,
        'kamal/quiz_create.html',
        context
    )


# ==========================================
# مدیریت سؤال‌های آزمون
# ==========================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_quiz_manage(request, quiz_id):

    quiz = get_object_or_404(
        Quiz.objects.select_related('subject'),
        id=quiz_id,
        created_by=request.user,
        subject__teacher=request.user
    )

    if request.method == 'POST':

        action = request.POST.get('action')

        if action == 'add_question':

            if quiz.is_active:

                messages.error(
                    request,
                    'برای تغییر سؤال‌ها ابتدا آزمون را از حالت انتشار خارج کنید.'
                )

                return redirect(
                    'teacher_quiz_manage',
                    quiz_id=quiz.id
                )

            question_text = request.POST.get(
                'question_text',
                ''
            ).strip()

            try:
                option_count = int(
                    request.POST.get('option_count', 4)
                )
            except (TypeError, ValueError):
                option_count = 0

            if option_count < 2 or option_count > 6:

                messages.error(
                    request,
                    'تعداد گزینه‌ها باید بین ۲ تا ۶ باشد.'
                )

                return redirect(
                    'teacher_quiz_manage',
                    quiz_id=quiz.id
                )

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

                messages.error(
                    request,
                    'متن سؤال را وارد کنید.'
                )

                return redirect(
                    'teacher_quiz_manage',
                    quiz_id=quiz.id
                )

            if not all(options):

                messages.error(
                    request,
                    'لطفاً تمام گزینه‌های انتخاب‌شده را تکمیل کنید.'
                )

                return redirect(
                    'teacher_quiz_manage',
                    quiz_id=quiz.id
                )

            if correct_option not in [
                str(index)
                for index in range(1, option_count + 1)
            ]:

                messages.error(
                    request,
                    'لطفاً پاسخ صحیح را مشخص کنید.'
                )

                return redirect(
                    'teacher_quiz_manage',
                    quiz_id=quiz.id
                )

            if points < 1 or points > 1000:

                messages.error(
                    request,
                    'امتیاز سؤال باید بین ۱ تا ۱۰۰۰ باشد.'
                )

                return redirect(
                    'teacher_quiz_manage',
                    quiz_id=quiz.id
                )

            question_image = request.FILES.get('question_image')

            if question_image:

                if question_image.size > 5 * 1024 * 1024:

                    messages.error(
                        request,
                        'حجم تصویر سؤال نباید بیشتر از ۵ مگابایت باشد.'
                    )

                    return redirect(
                        'teacher_quiz_manage',
                        quiz_id=quiz.id
                    )

                allowed_extensions = [
                    '.jpg',
                    '.jpeg',
                    '.png',
                    '.webp'
                ]

                extension = os.path.splitext(
                    question_image.name
                )[1].lower()

                if extension not in allowed_extensions:

                    messages.error(
                        request,
                        'فرمت تصویر باید JPG، JPEG، PNG یا WEBP باشد.'
                    )

                    return redirect(
                        'teacher_quiz_manage',
                        quiz_id=quiz.id
                    )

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

                    for index, option_text in enumerate(
                        options,
                        start=1
                    ):

                        Choice.objects.create(
                            question=question,
                            text=option_text,
                            is_correct=(
                                str(index) == correct_option
                            )
                        )

            except ValidationError as error:

                messages.error(
                    request,
                    f'اطلاعات سؤال یا تصویر معتبر نیست: {error}'
                )

                return redirect(
                    'teacher_quiz_manage',
                    quiz_id=quiz.id
                )

            messages.success(
                request,
                'سؤال و گزینه‌های آن با موفقیت ثبت شدند.'
            )

            return redirect(
                'teacher_quiz_manage',
                quiz_id=quiz.id
            )

        elif action in [
            'publish',
            'toggle_active',
            'unpublish'
        ]:

            if action == 'toggle_active':

                action = (
                    'unpublish'
                    if quiz.is_active
                    else 'publish'
                )

            if action == 'publish':

                questions = quiz.questions.prefetch_related(
                    'choices'
                ).all()

                if not questions.exists():

                    messages.error(
                        request,
                        'برای انتشار آزمون ابتدا حداقل یک سؤال ثبت کنید.'
                    )

                    return redirect(
                        'teacher_quiz_manage',
                        quiz_id=quiz.id
                    )

                invalid_questions = []

                for question in questions:

                    choices = list(
                        question.choices.all()
                    )

                    correct_count = sum(
                        1
                        for choice in choices
                        if choice.is_correct
                    )

                    if (
                        len(choices) < 2
                        or len(choices) > 6
                        or correct_count != 1
                    ):

                        invalid_questions.append(
                            question.order
                        )

                if invalid_questions:

                    messages.error(
                        request,
                        'سؤال‌های شماره '
                        + '، '.join(
                            map(str, invalid_questions)
                        )
                        + ' گزینه‌های معتبر یا دقیقاً یک پاسخ صحیح ندارند.'
                    )

                    return redirect(
                        'teacher_quiz_manage',
                        quiz_id=quiz.id
                    )

                quiz.is_active = True

                quiz.save(
                    update_fields=['is_active']
                )

                messages.success(
                    request,
                    'آزمون با موفقیت منتشر شد و برای دانش‌آموزان قابل مشاهده است.'
                )

                return redirect(
                    'teacher_quiz_manage',
                    quiz_id=quiz.id
                )

            elif action == 'unpublish':

                quiz.is_active = False

                quiz.save(
                    update_fields=['is_active']
                )

                messages.success(
                    request,
                    'آزمون از حالت انتشار خارج شد.'
                )

                return redirect(
                    'teacher_quiz_manage',
                    quiz_id=quiz.id
                )

    questions = quiz.questions.prefetch_related(
        'choices'
    ).all()

    context = {
        'quiz': quiz,
        'questions': questions,
        'sidebar_subjects': Subject.objects.filter(
            teacher=request.user
        ),
    }

    return render(
        request,
        'kamal/quiz_manage.html',
        context
    )


# ==========================================
# حذف آزمون توسط معلم
# ==========================================

@login_required
@user_passes_test(is_teacher, login_url='login')
@require_POST
def delete_quiz(request, quiz_id):

    quiz = get_object_or_404(
        Quiz,
        id=quiz_id,
        created_by=request.user,
        subject__teacher=request.user
    )

    quiz.delete()

    messages.success(
        request,
        'آزمون با موفقیت حذف شد.'
    )

    return redirect('create_quiz')


# ==========================================
# پنل مدیر
# ==========================================

@login_required
@user_passes_test(is_site_admin, login_url='login')
def admin_panel(request):

    students = User.objects.filter(
        role='student'
    )

    teachers = User.objects.filter(
        role='teacher'
    )

    subjects = Subject.objects.all()

    context = {
        'admin_user': request.user,
        'students': students,
        'teachers': teachers,
        'subjects': subjects,
        'sidebar_subjects': subjects,

        'student_count': students.count(),
        'teacher_count': teachers.count(),
        'subject_count': subjects.count(),
        'challenge_count': Challenge.objects.count(),
    }

    return render(request, 'kamal/admin_panel.html', context)


# ==========================================
# پیام‌رسانی خصوصی استاد و دانش‌آموز
# ==========================================

@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_messages(request):

    students = User.objects.filter(
        role='student'
    ).order_by(
        'first_name',
        'last_name',
        'username'
    )

    student_items = []

    for student in students:

        conversation = DirectMessage.objects.filter(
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

    context = {
        'students': students,
        'student_items': student_items,
        'sidebar_subjects': Subject.objects.filter(
            teacher=request.user
        ).order_by('name'),
    }

    return render(
        request,
        'kamal/teacher_messages.html',
        context
    )


@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_chat(request, student_id):

    student = get_object_or_404(
        User,
        id=student_id,
        role='student'
    )

    if request.method == 'POST':

        body = request.POST.get('body', '').strip()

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
                receiver=student,
                body=body
            )

            return redirect(
                'teacher_chat',
                student_id=student.id
            )

    conversation = DirectMessage.objects.filter(
        Q(sender=request.user, receiver=student)
        | Q(sender=student, receiver=request.user)
    ).select_related(
        'sender',
        'receiver'
    ).order_by('created_at')

    DirectMessage.objects.filter(
        sender=student,
        receiver=request.user,
        is_read=False
    ).update(is_read=True)

    students = User.objects.filter(
        role='student'
    ).order_by(
        'first_name',
        'last_name',
        'username'
    )

    student_items = []

    for item in students:

        last_message = DirectMessage.objects.filter(
            Q(sender=request.user, receiver=item)
            | Q(sender=item, receiver=request.user)
        ).order_by('-created_at').first()

        unread_count = DirectMessage.objects.filter(
            sender=item,
            receiver=request.user,
            is_read=False
        ).count()

        student_items.append({
            'student': item,
            'last_message': last_message,
            'unread_count': unread_count,
        })

    context = {
        'student': student,
        'students': students,
        'student_items': student_items,
        'conversation': conversation,
        'sidebar_subjects': Subject.objects.filter(
            teacher=request.user
        ).order_by('name'),
    }

    return render(
        request,
        'kamal/teacher_chat.html',
        context
    )


# ==========================================
# فهرست آزمون‌های دانش‌آموز
# ==========================================


# ==========================================
# فهرست آزمون‌های دانش‌آموز
# ==========================================

@login_required
def student_quizzes(request):

    if request.user.role != 'student':
        return redirect_by_role(request.user)

    subjects = Subject.objects.select_related(
        'teacher'
    ).annotate(
        active_quiz_count=Count(
            'quizzes',
            filter=Q(quizzes__is_active=True),
            distinct=True
        )
    ).order_by('name')

    return render(
        request,
        'kamal/quizzes.html',
        {
            'subjects': subjects,
            'sidebar_subjects': subjects,
        }
    )


# ==========================================
# آزمون‌های یک درس برای دانش‌آموز
# ==========================================

@login_required
def quiz_subject_detail(request, subject_id):

    if request.user.role != 'student':
        return redirect_by_role(request.user)

    subject = get_object_or_404(
        Subject.objects.select_related('teacher'),
        id=subject_id
    )

    # دریافت آزمون‌های منتشرشده همراه با سؤال‌ها
    quizzes = list(
        Quiz.objects.filter(
            subject=subject,
            is_active=True
        ).select_related(
            'subject',
            'created_by'
        ).prefetch_related(
            'questions'
        ).order_by(
            '-created_at'
        )
    )

    # دریافت تلاش‌های همین دانش‌آموز برای آزمون‌های این درس
    attempts = QuizAttempt.objects.filter(
        student=request.user,
        quiz__subject=subject
    ).select_related(
        'quiz'
    )

    # اتصال تلاش هر دانش‌آموز به آزمون مربوطه
    attempts_by_quiz = {
        attempt.quiz_id: attempt
        for attempt in attempts
    }

    # محاسبه تعداد سؤال‌ها، مجموع امتیاز و نمره از ۲۰
    for quiz in quizzes:

        attempt = attempts_by_quiz.get(quiz.id)

        quiz.student_attempt = attempt

        questions = quiz.questions.all()

        quiz.question_count = len(questions)

        quiz.total_points = sum(
            question.points or 0
            for question in questions
        )

        quiz.normalized_score = 0
        quiz.percentage = 0

        if attempt and attempt.is_completed:

            if quiz.total_points > 0:

                quiz.normalized_score = round(
                    float(attempt.score) / quiz.total_points * 20,
                    2
                )

                quiz.percentage = round(
                    float(attempt.score) / quiz.total_points * 100,
                    2
                )

    return render(
        request,
        'kamal/quiz_subject_detail.html',
        {
            'subject': subject,
            'quizzes': quizzes,
            'sidebar_subjects': Subject.objects.all(),
        }
    )


@login_required
def quiz_subject_detail(request, subject_id):

    if request.user.role != 'student':
        return redirect_by_role(request.user)

    subject = get_object_or_404(
        Subject.objects.select_related('teacher'),
        id=subject_id
    )

    quizzes = list(
        Quiz.objects.filter(
            subject=subject,
            is_active=True
        ).prefetch_related(
            'questions'
        ).order_by('-created_at')
    )

    # دریافت تلاش‌های دانش‌آموز برای آزمون‌های این درس
    attempts = QuizAttempt.objects.filter(
        student=request.user,
        quiz__subject=subject
    ).select_related('quiz')

    attempts_by_quiz = {
        attempt.quiz_id: attempt
        for attempt in attempts
    }

    # اتصال وضعیت و نمره به هر آزمون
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

        if attempt and attempt.is_completed:

            if quiz.total_points > 0:

                quiz.normalized_score = round(
                    (float(attempt.score) / quiz.total_points) * 20,
                    2
                )

    return render(
        request,
        'kamal/quiz_subject_detail.html',
        {
            'subject': subject,
            'quizzes': quizzes,
            'sidebar_subjects': Subject.objects.all(),
        }
    )