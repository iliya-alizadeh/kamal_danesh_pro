from django.contrib.auth.decorators import login_required
from django.shortcuts import render, get_object_or_404, redirect

from .models import Subject, Quiz, QuizAttempt


@login_required
def student_quizzes(request):
    if request.user.role != 'student':
        return redirect('dashboard')

    subjects = (
        Subject.objects
        .filter(quizzes__is_active=True)
        .distinct()
        .order_by('name')
    )

    for subject in subjects:
        subject.active_quiz_count = subject.quizzes.filter(
            is_active=True
        ).count()

    return render(request, 'kamal/quizzes.html', {
        'subjects': subjects,
    })


@login_required
def quiz_subject_detail(request, subject_id):
    if request.user.role != 'student':
        return redirect('dashboard')

    subject = get_object_or_404(Subject, id=subject_id)

    quizzes = list(
        subject.quizzes
        .filter(is_active=True)
        .select_related('created_by')
        .prefetch_related('questions')
    )

    attempts = {
        attempt.quiz_id: attempt
        for attempt in QuizAttempt.objects.filter(
            student=request.user,
            quiz__in=quizzes
        )
    }

    for quiz in quizzes:
        quiz.student_attempt = attempts.get(quiz.id)

    return render(request, 'kamal/quiz_subject_detail.html', {
        'subject': subject,
        'quizzes': quizzes,
    })