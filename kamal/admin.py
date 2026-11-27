
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import (
    User,
    Subject,
    Section,
    GradeRecord,
    Challenge,
    StudentChallenge,
    StudySession,
    LessonNote,
)


@admin.register(User)
class CustomUserAdmin(UserAdmin):

    list_display = (
        'username',
        'first_name',
        'last_name',
        'role',
        'school',
        'grade',
        'phone',
        'is_active',
        'is_staff',
    )

    list_filter = (
        'role',
        'grade',
        'study_field',
        'is_active',
        'is_staff',
    )

    search_fields = (
        'username',
        'first_name',
        'last_name',
        'phone',
        'school',
        'email',
    )

    ordering = ('role', 'username')

    fieldsets = (
        ('اطلاعات ورود', {
            'fields': ('username', 'password')
        }),
        ('اطلاعات شخصی', {
            'fields': ('first_name', 'last_name', 'email')
        }),
        ('اطلاعات کمال دانش', {
            'fields': (
                'role',
                'school',
                'grade',
                'study_field',
                'phone',
            )
        }),
        ('دسترسی‌ها', {
            'fields': (
                'is_active',
                'is_staff',
                'is_superuser',
                'groups',
                'user_permissions',
            )
        }),
        ('تاریخ‌ها', {
            'fields': ('last_login', 'date_joined')
        }),
    )

    add_fieldsets = (
        ('اطلاعات ورود', {
            'classes': ('wide',),
            'fields': ('username', 'password1', 'password2'),
        }),
        ('اطلاعات شخصی', {
            'classes': ('wide',),
            'fields': ('first_name', 'last_name', 'email'),
        }),
        ('اطلاعات کمال دانش', {
            'classes': ('wide',),
            'fields': (
                'role',
                'school',
                'grade',
                'study_field',
                'phone',
            ),
        }),
        ('دسترسی‌ها', {
            'classes': ('wide',),
            'fields': ('is_active', 'is_staff'),
        }),
    )

    actions = ('delete_selected',)


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):

    list_display = ('name', 'teacher', 'color', 'icon')
    list_filter = ('teacher',)

    search_fields = (
        'name',
        'teacher__username',
        'teacher__first_name',
        'teacher__last_name',
    )


@admin.register(Section)
class SectionAdmin(admin.ModelAdmin):

    list_display = ('title', 'subject', 'order', 'created_at')
    list_filter = ('subject',)
    search_fields = ('title', 'subject__name')
    ordering = ('subject', 'order')


@admin.register(LessonNote)
class LessonNoteAdmin(admin.ModelAdmin):

    list_display = (
        'title',
        'section',
        'uploaded_by',
        'uploaded_at',
    )

    list_filter = (
        'section__subject',
        'uploaded_at',
    )

    search_fields = (
        'title',
        'section__title',
        'section__subject__name',
        'uploaded_by__username',
    )

    readonly_fields = ('uploaded_at',)
    ordering = ('-uploaded_at',)


@admin.register(GradeRecord)
class GradeRecordAdmin(admin.ModelAdmin):

    list_display = (
        'student',
        'subject',
        'title',
        'score',
        'date',
    )

    list_filter = ('subject', 'date')

    search_fields = (
        'student__username',
        'student__first_name',
        'student__last_name',
        'title',
    )

    ordering = ('-date',)


@admin.register(Challenge)
class ChallengeAdmin(admin.ModelAdmin):

    list_display = ('title', 'subject', 'xp_reward', 'is_active')
    list_filter = ('is_active', 'subject')
    search_fields = ('title',)


@admin.register(StudentChallenge)
class StudentChallengeAdmin(admin.ModelAdmin):

    list_display = (
        'student',
        'challenge',
        'progress_percent',
        'is_completed',
        'updated_at',
    )

    list_filter = ('is_completed', 'challenge')

    search_fields = (
        'student__username',
        'student__first_name',
        'student__last_name',
        'challenge__title',
    )

    ordering = ('-updated_at',)


@admin.register(StudySession)
class StudySessionAdmin(admin.ModelAdmin):

    list_display = (
        'student',
        'subject',
        'duration_minutes',
        'date',
    )

    list_filter = ('subject', 'date')

    search_fields = (
        'student__username',
        'student__first_name',
        'student__last_name',
    )

    ordering = ('-date',)
