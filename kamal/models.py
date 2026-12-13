
from django.db import models

# مدل‌های اطلاعیه
from .announcement_models import (
    Announcement,
    AnnouncementRead,
    AnnouncementDismissal,
)

from django.contrib.auth.models import AbstractUser
from django.conf import settings
from django.core.validators import (
    MinValueValidator,
    MaxValueValidator,
    FileExtensionValidator
)


# ==================================================
# کاربران سایت
# ==================================================

class User(AbstractUser):

    ROLE_CHOICES = [
        ('student', 'دانش‌آموز'),
        ('teacher', 'استاد'),
        ('admin', 'مدیر'),
    ]

    role = models.CharField(
        max_length=10,
        choices=ROLE_CHOICES,
        default='student',
        verbose_name='نقش کاربر'
    )

    school = models.CharField(max_length=150, blank=True, verbose_name='نام مدرسه')
    grade = models.CharField(max_length=30, blank=True, verbose_name='پایه تحصیلی')
    study_field = models.CharField(max_length=100, blank=True, verbose_name='رشته تحصیلی')
    phone = models.CharField(max_length=15, blank=True, verbose_name='شماره تلفن')

    # درس‌های اختصاص‌یافته به استاد
    subjects = models.ManyToManyField(
        'Subject',
        blank=True,
        related_name='assigned_teachers',
        verbose_name='درس‌های استاد'
    )

    classroom = models.ForeignKey(
        'ClassRoom',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='students',
        limit_choices_to={'is_active': True},
        verbose_name='کلاس دانش‌آموز'
    )

    def __str__(self):
        return self.get_full_name() or self.username

    class Meta:
        verbose_name = 'کاربر'
        verbose_name_plural = 'کاربران'


# ==================================================
# کلاس‌های آموزشی
# ==================================================

class ClassRoom(models.Model):

    GRADE_CHOICES = [
        ('10', 'دهم'),
        ('11', 'یازدهم'),
        ('12', 'دوازدهم'),
    ]

    name = models.CharField(
        max_length=100,
        verbose_name='نام کلاس'
    )

    grade = models.CharField(
        max_length=2,
        choices=GRADE_CHOICES,
        verbose_name='پایه تحصیلی'
    )

    is_active = models.BooleanField(
        default=True,
        verbose_name='فعال'
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='تاریخ ایجاد'
    )

    def __str__(self):
        return f'{self.name} - {self.get_grade_display()}'

    class Meta:
        verbose_name = 'کلاس آموزشی'
        verbose_name_plural = 'کلاس‌های آموزشی'
        ordering = ['grade', 'name']
        constraints = [
            models.UniqueConstraint(
                fields=['name', 'grade'],
                name='unique_classroom_name_grade'
            )
        ]


# ==================================================
# درس‌ها
# ==================================================

class Subject(models.Model):

    name = models.CharField(max_length=100, verbose_name='نام درس')

    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='teaching_subjects',
        limit_choices_to={'role': 'teacher'},
        verbose_name='دبیر پیش‌فرض درس'
    )

    description = models.TextField(blank=True, verbose_name='توضیحات')
    color = models.CharField(max_length=20, default='#4F8CFF', verbose_name='رنگ درس')
    icon = models.CharField(max_length=30, default='📚', verbose_name='آیکون درس')

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = 'درس'
        verbose_name_plural = 'درس‌ها'


# ==================================================
# تخصیص استاد و درس به کلاس
# ==================================================

class ClassTeacher(models.Model):

    classroom = models.ForeignKey(
        ClassRoom,
        on_delete=models.CASCADE,
        related_name='class_teachers',
        verbose_name='کلاس'
    )

    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='class_assignments',
        limit_choices_to={'role': 'teacher'},
        verbose_name='استاد'
    )

    subject = models.ForeignKey(
        Subject,
        on_delete=models.CASCADE,
        related_name='class_assignments',
        verbose_name='درس'
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='تاریخ تخصیص'
    )

    def __str__(self):
        return f'{self.classroom} - {self.subject} - {self.teacher}'

    class Meta:
        verbose_name = 'تخصیص استاد به کلاس'
        verbose_name_plural = 'استادهای کلاس‌ها'
        constraints = [
            models.UniqueConstraint(
                fields=['classroom', 'subject'],
                name='unique_subject_teacher_per_class'
            )
        ]


# ==================================================
# بخش‌های آموزشی
# ==================================================

class Section(models.Model):

    subject = models.ForeignKey(
        Subject,
        on_delete=models.CASCADE,
        related_name='sections',
        verbose_name='درس'
    )

    title = models.CharField(max_length=150, verbose_name='عنوان بخش')
    description = models.TextField(blank=True, verbose_name='توضیحات بخش')
    content = models.TextField(blank=True, verbose_name='محتوای آموزشی')
    order = models.PositiveIntegerField(default=0, verbose_name='ترتیب نمایش')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='تاریخ ایجاد')

    def __str__(self):
        return f'{self.subject.name} - {self.title}'

    class Meta:
        verbose_name = 'بخش آموزشی'
        verbose_name_plural = 'بخش‌های آموزشی'
        ordering = ['order', 'id']


# ==================================================
# نمرات دانش‌آموزان
# ==================================================

class GradeRecord(models.Model):

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='grades',
        limit_choices_to={'role': 'student'},
        verbose_name='دانش‌آموز'
    )

    subject = models.ForeignKey(
        Subject,
        on_delete=models.CASCADE,
        related_name='grades',
        verbose_name='درس'
    )

    classroom = models.ForeignKey(
        ClassRoom,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='grades',
        verbose_name='کلاس'
    )

    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='given_grades',
        limit_choices_to={'role': 'teacher'},
        verbose_name='استاد ثبت‌کننده'
    )

    title = models.CharField(max_length=150, verbose_name='عنوان آزمون')

    score = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0), MaxValueValidator(20)],
        verbose_name='نمره'
    )

    date = models.DateField(auto_now_add=True, verbose_name='تاریخ ثبت')

    def __str__(self):
        return f'{self.student} - {self.subject} - {self.score}'

    class Meta:
        verbose_name = 'نمره'
        verbose_name_plural = 'نمرات'
        ordering = ['-date']


# ==================================================
# چالش‌ها
# ==================================================

class Challenge(models.Model):

    title = models.CharField(max_length=150, verbose_name='عنوان چالش')
    description = models.TextField(blank=True, verbose_name='توضیحات')

    subject = models.ForeignKey(
        Subject,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='درس مرتبط'
    )

    xp_reward = models.PositiveIntegerField(default=10, verbose_name='امتیاز دریافتی')
    is_active = models.BooleanField(default=True, verbose_name='فعال')

    def __str__(self):
        return self.title

    class Meta:
        verbose_name = 'چالش'
        verbose_name_plural = 'چالش‌ها'


# ==================================================
# پیشرفت دانش‌آموز در چالش‌ها
# ==================================================

class StudentChallenge(models.Model):

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='student_challenges',
        limit_choices_to={'role': 'student'},
        verbose_name='دانش‌آموز'
    )

    challenge = models.ForeignKey(
        Challenge,
        on_delete=models.CASCADE,
        related_name='participants',
        verbose_name='چالش'
    )

    progress_percent = models.PositiveSmallIntegerField(
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        verbose_name='درصد پیشرفت'
    )

    is_completed = models.BooleanField(default=False, verbose_name='تکمیل شده')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='آخرین به‌روزرسانی')

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['student', 'challenge'],
                name='unique_student_challenge'
            )
        ]

        verbose_name = 'پیشرفت چالش'
        verbose_name_plural = 'پیشرفت چالش‌های دانش‌آموزان'

    def save(self, *args, **kwargs):

        if self.progress_percent >= 100:
            self.progress_percent = 100
            self.is_completed = True
        else:
            self.is_completed = False

        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.student} - {self.challenge}'


# ==================================================
# جلسات مطالعه
# ==================================================

class StudySession(models.Model):

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='study_sessions',
        limit_choices_to={'role': 'student'},
        verbose_name='دانش‌آموز'
    )

    subject = models.ForeignKey(
        Subject,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='درس'
    )

    duration_minutes = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
        verbose_name='مدت مطالعه (دقیقه)'
    )

    test_count = models.PositiveIntegerField(
        default=0,
        verbose_name='تعداد تست'
    )

    teacher_comment = models.TextField(
        blank=True,
        verbose_name='نظر استاد'
    )

    teacher_reviewed_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name='زمان بررسی استاد'
    )

    date = models.DateField(auto_now_add=True, verbose_name='تاریخ مطالعه')
    description = models.CharField(max_length=200, blank=True, verbose_name='توضیحات')

    def __str__(self):
        return f'{self.student} - {self.duration_minutes} دقیقه'

    class Meta:
        verbose_name = 'جلسه مطالعه'
        verbose_name_plural = 'جلسات مطالعه'
        ordering = ['-date']


# ==================================================
# جزوه‌های آموزشی
# ==================================================

class LessonNote(models.Model):

    section = models.ForeignKey(
        Section,
        on_delete=models.CASCADE,
        related_name='notes',
        verbose_name='بخش آموزشی'
    )

    classroom = models.ForeignKey(
        ClassRoom,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='lesson_notes',
        verbose_name='کلاس مقصد'
    )

    title = models.CharField(max_length=150, verbose_name='عنوان جزوه')

    file = models.FileField(
        upload_to='notes/%Y/%m/',
        validators=[
            FileExtensionValidator(
                allowed_extensions=['pdf', 'doc', 'docx', 'jpg', 'jpeg', 'png']
            )
        ],
        verbose_name='فایل جزوه'
    )

    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='uploaded_notes',
        limit_choices_to={'role': 'teacher'},
        verbose_name='آپلودکننده'
    )

    uploaded_at = models.DateTimeField(auto_now_add=True, verbose_name='تاریخ آپلود')

    def __str__(self):
        return f'{self.section} - {self.title}'

    class Meta:
        verbose_name = 'جزوه آموزشی'
        verbose_name_plural = 'جزوه‌های آموزشی'
        ordering = ['-uploaded_at']


# ==================================================
# آزمون‌های آنلاین
# ==================================================

class Quiz(models.Model):

    subject = models.ForeignKey(
        Subject,
        on_delete=models.CASCADE,
        related_name='quizzes',
        verbose_name='درس'
    )

    classroom = models.ForeignKey(
        ClassRoom,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='quizzes',
        verbose_name='کلاس مقصد'
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='created_quizzes',
        limit_choices_to={'role': 'teacher'},
        verbose_name='سازنده آزمون'
    )

    title = models.CharField(max_length=150, verbose_name='عنوان آزمون')
    description = models.TextField(blank=True, verbose_name='توضیحات')

    is_active = models.BooleanField(default=False, verbose_name='منتشر شده')

    created_at = models.DateTimeField(auto_now_add=True, verbose_name='تاریخ ایجاد')

    def __str__(self):
        return self.title

    class Meta:
        verbose_name = 'آزمون آنلاین'
        verbose_name_plural = 'آزمون‌های آنلاین'
        ordering = ['-created_at']


# ==================================================
# سؤال‌های آزمون
# ==================================================

class Question(models.Model):

    quiz = models.ForeignKey(
        Quiz,
        on_delete=models.CASCADE,
        related_name='questions',
        verbose_name='آزمون'
    )

    text = models.TextField(verbose_name='متن سؤال')

    image = models.ImageField(
        upload_to='quiz_questions/%Y/%m/',
        blank=True,
        null=True,
        verbose_name='تصویر سؤال'
    )

    order = models.PositiveIntegerField(default=1, verbose_name='ترتیب سؤال')

    points = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
        verbose_name='امتیاز سؤال'
    )

    def __str__(self):
        return f'{self.quiz.title} - سؤال {self.order}'

    class Meta:
        verbose_name = 'سؤال'
        verbose_name_plural = 'سؤال‌ها'
        ordering = ['order', 'id']


# ==================================================
# گزینه‌های سؤال
# ==================================================

class Choice(models.Model):

    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name='choices',
        verbose_name='سؤال'
    )

    text = models.CharField(max_length=500, verbose_name='متن گزینه')
    is_correct = models.BooleanField(default=False, verbose_name='پاسخ صحیح')

    def __str__(self):
        return self.text

    class Meta:
        verbose_name = 'گزینه'
        verbose_name_plural = 'گزینه‌ها'


# ==================================================
# تلاش دانش‌آموز برای شرکت در آزمون
# ==================================================

class QuizAttempt(models.Model):

    quiz = models.ForeignKey(
        Quiz,
        on_delete=models.CASCADE,
        related_name='attempts',
        verbose_name='آزمون'
    )

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='quiz_attempts',
        limit_choices_to={'role': 'student'},
        verbose_name='دانش‌آموز'
    )

    score = models.PositiveIntegerField(default=0, verbose_name='امتیاز کسب‌شده')
    total_questions = models.PositiveIntegerField(default=0, verbose_name='تعداد سؤال‌ها')

    teacher_comment = models.TextField(
        blank=True,
        verbose_name='نظر استاد'
    )

    teacher_reviewed_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name='زمان بررسی استاد'
    )

    started_at = models.DateTimeField(auto_now_add=True, verbose_name='زمان شروع')
    completed_at = models.DateTimeField(null=True, blank=True, verbose_name='زمان پایان')

    is_completed = models.BooleanField(default=False, verbose_name='تکمیل شده')

    def __str__(self):
        return f'{self.student} - {self.quiz.title}'

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['quiz', 'student'],
                name='unique_quiz_student_attempt'
            )
        ]

        verbose_name = 'شرکت در آزمون'
        verbose_name_plural = 'شرکت‌کنندگان آزمون'


# ==================================================
# پاسخ‌های دانش‌آموز
# ==================================================

class StudentAnswer(models.Model):

    attempt = models.ForeignKey(
        QuizAttempt,
        on_delete=models.CASCADE,
        related_name='answers',
        verbose_name='شرکت در آزمون'
    )

    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name='student_answers',
        verbose_name='سؤال'
    )

    selected_choice = models.ForeignKey(
        Choice,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='student_answers',
        verbose_name='گزینه انتخاب‌شده'
    )

    is_correct = models.BooleanField(default=False, verbose_name='پاسخ صحیح است')
    answered_at = models.DateTimeField(auto_now_add=True, verbose_name='زمان پاسخ')

    def __str__(self):
        return f'{self.attempt.student} - {self.question}'

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['attempt', 'question'],
                name='unique_attempt_question_answer'
            )
        ]

        verbose_name = 'پاسخ دانش‌آموز'
        verbose_name_plural = 'پاسخ‌های دانش‌آموزان'


# ==================================================
# پیام‌های خصوصی استاد و دانش‌آموز
# ==================================================

class DirectMessage(models.Model):

    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='sent_messages',
        verbose_name='فرستنده'
    )

    receiver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='received_messages',
        verbose_name='گیرنده'
    )

    classroom = models.ForeignKey(
        ClassRoom,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='messages',
        verbose_name='کلاس مربوطه'
    )

    subject = models.ForeignKey(
        Subject,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='messages',
        verbose_name='درس مربوطه'
    )

    body = models.TextField(verbose_name='متن پیام')

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='زمان ارسال'
    )

    is_read = models.BooleanField(
        default=False,
        verbose_name='خوانده شده'
    )

    class Meta:
        verbose_name = 'پیام خصوصی'
        verbose_name_plural = 'پیام‌های خصوصی'
        ordering = ['created_at']

    def __str__(self):
        return f'{self.sender} → {self.receiver}'


# ==================================================
# حضور و غیاب دانش‌آموزان
# ==================================================

class Attendance(models.Model):

    STATUS_CHOICES = [
        ('present', 'حاضر'),
        ('absent', 'غایب'),
        ('late', 'تأخیر'),
    ]

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='attendances',
        limit_choices_to={'role': 'student'},
        verbose_name='دانش‌آموز'
    )

    subject = models.ForeignKey(
        Subject,
        on_delete=models.CASCADE,
        related_name='attendances',
        verbose_name='درس'
    )

    classroom = models.ForeignKey(
        ClassRoom,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='attendances',
        verbose_name='کلاس'
    )

    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='managed_attendances',
        limit_choices_to={'role': 'teacher'},
        verbose_name='استاد درس'
    )

    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='recorded_attendances',
        verbose_name='ثبت‌کننده حضور و غیاب'
    )

    session_title = models.CharField(
        max_length=120,
        blank=True,
        verbose_name='عنوان جلسه'
    )

    date = models.DateField(
        verbose_name='تاریخ جلسه'
    )

    time = models.TimeField(
        null=True,
        blank=True,
        verbose_name='ساعت جلسه'
    )

    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default='present',
        verbose_name='وضعیت حضور'
    )

    description = models.TextField(
        blank=True,
        verbose_name='توضیحات'
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='زمان ثبت'
    )

    def __str__(self):
        return f'{self.student} - {self.subject} - {self.get_status_display()}'

    class Meta:
        verbose_name = 'حضور و غیاب'
        verbose_name_plural = 'سوابق حضور و غیاب'
        ordering = ['-date', '-time', '-created_at']