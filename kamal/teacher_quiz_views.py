
from django.shortcuts import render, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db.models import Count, Q

from .models import Quiz
from .teacher_views import (
    is_teacher,
    teacher_classrooms,
    teacher_quiz_attempts,
    teacher_sidebar_context,
)


@login_required
@user_passes_test(is_teacher, login_url='login')
def teacher_quiz_results(request, quiz_id):

    # فقط آزمون‌های متعلق به استاد و کلاس‌های مجاز او
    quiz = get_object_or_404(
        Quiz.objects.filter(
            created_by=request.user,
            classroom__in=teacher_classrooms(request.user),
            subject__class_assignments__teacher=request.user,
        ).distinct(),
        id=quiz_id
    )

    # دریافت تلاش‌های دانش‌آموزان برای همین آزمون
    attempts = teacher_quiz_attempts(
        request.user
    ).filter(
        quiz=quiz
    ).annotate(
        answered_count=Count('answers', distinct=True),
        correct_count=Count(
            'answers',
            filter=Q(answers__is_correct=True),
            distinct=True
        )
    ).select_related(
        'student'
    )

    completed_attempts = list(
        attempts.filter(
            is_completed=True
        ).order_by(
            '-score',
            'completed_at',
            'id'
        )
    )

    incomplete_attempts = attempts.filter(
        is_completed=False
    ).order_by(
        '-started_at'
    )

    # تعداد کل سؤال‌های آزمون
    total_questions = quiz.questions.count()

    # محاسبه رتبه شرکت‌کنندگان
    ranked_attempts = []

    previous_score = None
    current_rank = 0

    for index, attempt in enumerate(completed_attempts, start=1):

        if previous_score is None or attempt.score != previous_score:
            current_rank = index

        previous_score = attempt.score

        ranked_attempts.append({
            'attempt': attempt,
            'rank': current_rank,
            'answered_count': attempt.answered_count,
            'correct_count': attempt.correct_count,
            'wrong_count': max(
                attempt.answered_count - attempt.correct_count,
                0
            ),
        })

    context = {
        'quiz': quiz,
        'ranked_attempts': ranked_attempts,
        'incomplete_attempts': incomplete_attempts,
        'total_questions': total_questions,
        'participant_count': attempts.count(),
        'completed_count': len(completed_attempts),
        'incomplete_count': incomplete_attempts.count(),
    }

    context.update(
        teacher_sidebar_context(request.user)
    )

    return render(
        request,
        'kamal/teacher_quiz_results.html',
        context
    )
