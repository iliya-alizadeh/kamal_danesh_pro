
from django.urls import path, include
from . import (
    views,
    admin_views,
    lab_views,
    student_chat_views,
    teacher_views,
    teacher_quiz_views,
    student_views,
)


urlpatterns = [
    # اطلاعیه‌ها
    path(
        'announcements/',
        include('kamal.announcement_urls')
    ),

    # صفحه اصلی و احراز هویت
    path('', student_views.student_dashboard, name='dashboard'),
    path('login/', views.auth_view, name='login'),
    path('register/', views.auth_view, name='register'),
    path('logout/', views.logout_view, name='logout'),

    # درس‌ها و بخش‌های آموزشی
    path('subjects/', views.subjects, name='subjects'),
    path('subjects/<int:subject_id>/', views.subject_detail, name='subject_detail'),
    path('sections/<int:section_id>/', views.section_detail, name='section_detail'),

    # آزمایشگاه فیزیک و شیمی
    path(
        'subjects/<int:subject_id>/laboratory/physics/',
        lab_views.physics_lab,
        name='physics_lab'
    ),
    path(
        'subjects/<int:subject_id>/laboratory/chemistry/',
        lab_views.chemistry_lab,
        name='chemistry_lab'
    ),

    # دبیران
    path('teachers/', views.teachers, name='teachers'),

    # امکانات دانش‌آموز
    path('my-classroom/', student_views.student_classroom, name='student_classroom'),
    path('my-report/', student_views.student_report, name='student_report'),
    path(
        'my-notes/',
        student_views.student_notes_page,
        name='student_notes'
    ),
    path('challenges/', views.challenges, name='challenges'),
    path('reports/', views.reports, name='reports'),
    path('ranking/', views.ranking, name='ranking'),
    path('credits/', views.credits, name='credits'),

    # حضور و غیاب دانش‌آموز
    path('my-attendance/', views.student_attendance, name='student_attendance'),

    # تایمر مطالعه
    path('timer/', views.timer, name='timer'),
    path('timer/save/', views.save_study_session, name='save_study_session'),

    # فهرست آزمون‌های دانش‌آموز
    path(
        'my-quizzes/',
        student_views.student_quizzes_page,
        name='student_quizzes'
    ),
    path(
        'my-quizzes/subject/<int:subject_id>/',
        views.quiz_subject_detail,
        name='quiz_subject_detail'
    ),

    # چت دانش‌آموز با استاد
    path(
        'student-panel/messages/',
        student_chat_views.student_messages,
        name='student_messages'
    ),
    path(
        'student-panel/messages/<int:teacher_id>/',
        student_chat_views.student_chat,
        name='student_chat'
    ),

    # آزمون‌های آنلاین دانش‌آموز
    path(
        'quizzes/<int:quiz_id>/',
        views.student_quiz_start,
        name='student_quiz_start'
    ),
    path(
        'quizzes/<int:quiz_id>/start/',
        views.start_quiz,
        name='start_quiz'
    ),
    path(
        'quizzes/<int:quiz_id>/question/<int:question_index>/',
        views.take_quiz,
        name='take_quiz'
    ),
    path(
        'quizzes/<int:quiz_id>/result/',
        views.quiz_result,
        name='quiz_result'
    ),

    # ==================================================
    # پنل استاد
    # ==================================================

    path('teacher-panel/', views.teacher_panel, name='teacher_panel'),

    # کلاس‌های استاد
    path(
        'teacher-panel/classes/',
        teacher_views.teacher_classrooms_list,
        name='teacher_classrooms'
    ),
    path(
        'teacher-panel/classes/<int:classroom_id>/',
        teacher_views.teacher_classroom_detail,
        name='teacher_classroom_detail'
    ),

    # جزوه‌های استاد
    path(
        'teacher-panel/notes/',
        teacher_views.teacher_notes,
        name='teacher_notes'
    ),
    path(
        'teacher-panel/notes/upload/',
        views.upload_note,
        name='upload_note'
    ),
    path(
        'teacher-panel/notes/<int:note_id>/delete/',
        views.delete_note,
        name='delete_note'
    ),
    path(
        'teacher-panel/notes/<int:note_id>/remove/',
        teacher_views.teacher_note_delete,
        name='teacher_note_delete'
    ),

    # ثبت مستقل نمره
    path(
        'teacher-panel/grades/add/',
        teacher_views.teacher_grade_entry,
        name='teacher_grade_entry'
    ),

    # مشاهده مستقل نمرات
    path(
        'teacher-panel/grades/list/',
        teacher_views.teacher_grade_list,
        name='teacher_grade_list'
    ),

    # مسیر قبلی مدیریت نمرات برای سازگاری
    path(
        'teacher-panel/grades/',
        views.teacher_grades,
        name='teacher_grades'
    ),
    path(
        'teacher-panel/grades/<int:grade_id>/edit/',
        views.teacher_edit_grade,
        name='teacher_edit_grade'
    ),
    path(
        'teacher-panel/grades/<int:grade_id>/delete/',
        views.teacher_delete_grade,
        name='teacher_delete_grade'
    ),

    # جزئیات پاسخ آزمون و بازخورد استاد
    path(
        'teacher-panel/attempts/<int:attempt_id>/',
        teacher_views.teacher_attempt_detail,
        name='teacher_attempt_detail'
    ),

    # حضور و غیاب استاد
    path(
        'teacher-panel/attendance/',
        views.teacher_attendance,
        name='teacher_attendance'
    ),
    path(
        'teacher-panel/attendance/<int:attendance_id>/delete/',
        views.teacher_delete_attendance,
        name='teacher_delete_attendance'
    ),

    # پیام‌رسانی خصوصی استاد و دانش‌آموز
    path(
        'teacher-panel/messages/',
        views.teacher_messages,
        name='teacher_messages'
    ),
    path(
        'teacher-panel/messages/<int:student_id>/',
        views.teacher_chat,
        name='teacher_chat'
    ),

    # آزمون‌های آنلاین استاد
    path(
        'teacher-panel/quizzes/create/',
        views.create_quiz,
        name='create_quiz'
    ),
    path(
        'teacher-panel/quizzes/<int:quiz_id>/',
        views.teacher_quiz_manage,
        name='teacher_quiz_manage'
    ),
    path(
        'teacher-panel/quizzes/<int:quiz_id>/results/',
        teacher_quiz_views.teacher_quiz_results,
        name='teacher_quiz_results'
    ),
    path(
        'teacher-panel/quizzes/<int:quiz_id>/delete/',
        views.delete_quiz,
        name='delete_quiz'
    ),

    # ==================================================
    # پنل مدیریت
    # ==================================================

    path('admin-panel/', admin_views.admin_panel, name='admin_panel'),
    path('admin-panel/quizzes/', admin_views.admin_quizzes, name='admin_quizzes'),
    path('admin-panel/teachers/', admin_views.admin_teachers, name='admin_teachers'),
    path(
        'admin-panel/teachers/create/',
        admin_views.admin_create_teacher,
        name='admin_create_teacher'
    ),
    path(
        'admin-panel/teachers/<int:user_id>/edit/',
        admin_views.admin_edit_teacher,
        name='admin_edit_teacher'
    ),

    # دانش‌آموزان
    path('admin-panel/students/', admin_views.admin_students, name='admin_students'),
    path(
        'admin-panel/students/create/',
        admin_views.admin_create_student,
        name='admin_create_student'
    ),
    path(
        'admin-panel/students/<int:user_id>/edit/',
        admin_views.admin_edit_student,
        name='admin_edit_student'
    ),

    # درس‌ها
    path('admin-panel/subjects/', admin_views.admin_subjects, name='admin_subjects'),
    path(
        'admin-panel/subjects/create/',
        admin_views.admin_create_subject,
        name='admin_create_subject'
    ),
    path(
        'admin-panel/subjects/<int:subject_id>/edit/',
        admin_views.admin_edit_subject,
        name='admin_edit_subject'
    ),
    path(
        'admin-panel/subjects/<int:subject_id>/delete/',
        admin_views.admin_delete_subject,
        name='admin_delete_subject'
    ),

    # کاربران
    path(
        'admin-panel/users/<int:user_id>/toggle-status/',
        admin_views.admin_toggle_user_status,
        name='admin_toggle_user_status'
    ),
    path(
        'admin-panel/users/<int:user_id>/password/',
        admin_views.admin_change_password,
        name='admin_change_password'
    ),
    path(
        'admin-panel/users/<int:user_id>/delete/',
        admin_views.admin_delete_user,
        name='admin_delete_user'
    ),

    # جزوه‌ها
    path(
        'admin-panel/notes/upload/',
        admin_views.admin_upload_note,
        name='admin_upload_note'
    ),
    path(
        'admin-panel/notes/<int:note_id>/delete/',
        admin_views.admin_delete_note,
        name='admin_delete_note'
    ),

    # جزئیات آزمون
    path(
        'admin-panel/quizzes/<int:quiz_id>/',
        admin_views.admin_quiz_detail,
        name='admin_quiz_detail'
    ),

    # حضور و غیاب مدیر
    path(
        'admin-panel/attendance/',
        admin_views.admin_attendance,
        name='admin_attendance'
    ),
    path(
        'admin-panel/attendance/<int:attendance_id>/delete/',
        admin_views.admin_delete_attendance,
        name='admin_delete_attendance'
    ),

    # مدیریت کلاس‌ها
    path(
        'admin-panel/classrooms/',
        admin_views.admin_classrooms,
        name='admin_classrooms'
    ),
    path(
        'admin-panel/classrooms/create/',
        admin_views.admin_create_classroom,
        name='admin_create_classroom'
    ),
    path(
        'admin-panel/classrooms/<int:classroom_id>/edit/',
        admin_views.admin_edit_classroom,
        name='admin_edit_classroom'
    ),
    path(
        'admin-panel/classrooms/<int:classroom_id>/delete/',
        admin_views.admin_delete_classroom,
        name='admin_delete_classroom'
    ),
]
