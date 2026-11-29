from django.contrib import admin
from django.urls import include as external_portal_include
from django.contrib.auth import views as auth_views
from django.urls import path
from django.views.generic import RedirectView
from accounts import views as account_views
from academics import views as academic_views
from academics import lecturers as lecturer_admin_views
from academics import student_portal as student_portal_views
from academics import staff_students as staff_student_views
from academics import reports as report_views
from config import pwa as pwa_views
from attendance import views as attendance_views
from fines import views as fine_views

urlpatterns = [
    path('manifest.webmanifest', pwa_views.manifest, name='pwa_manifest'),
    path('service-worker.js', pwa_views.service_worker, name='pwa_service_worker'),
    path('offline/', pwa_views.offline_page, name='pwa_offline'),
    path('', RedirectView.as_view(pattern_name='dashboard', permanent=False), name='home'),
    path('login/', auth_views.LoginView.as_view(template_name='accounts/login.html', redirect_authenticated_user=True), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('dashboard/', account_views.dashboard, name='dashboard'),
    path('password/change/', account_views.change_password, name='password_change'),
    path('setup/', academic_views.academic_setup, name='academic_setup'),
    path('structure/', academic_views.academic_structure, name='academic_structure'),
    path('students/', academic_views.students_list, name='students_list'),
    path('students/add/', academic_views.student_add, name='student_add'),
    path('students/profiles/', staff_student_views.student_profiles, name='student_profiles'),
    path('students/profiles/<int:student_id>/', staff_student_views.student_profile_detail, name='student_profile_detail'),
    path('students/<int:student_id>/reset-password/', staff_student_views.student_reset_password, name='student_reset_password'),
    path('students/<int:student_id>/edit/', academic_views.student_edit, name='student_edit'),
    path('students/<int:student_id>/delete/', academic_views.student_delete, name='student_delete'),
    path('students/attendance/', academic_views.student_attendance, name='student_attendance'),
    path('student/attendance/', student_portal_views.my_attendance, name='student_my_attendance'),
    path('student/schedule/', student_portal_views.my_schedule, name='student_schedule'),
    path('student/fines/', student_portal_views.my_fines, name='student_fines'),
    path('student/profile/complete/', student_portal_views.complete_profile, name='student_complete_profile'),
    path('student/profile/whatsapp/', student_portal_views.update_whatsapp, name='student_update_whatsapp'),
    path('student/profile/', student_portal_views.profile, name='student_profile'),
    path('academic/programmes/', academic_views.programmes_manage, name='programmes_manage'),
    path('academic/terms/', academic_views.terms_manage, name='terms_manage'),
    path('academic/classes/', academic_views.classes_manage, name='classes_manage'),
    path('academic/subjects/', academic_views.subjects_manage, name='subjects_manage'),
    path('lecturers/', lecturer_admin_views.lecturers_manage, name='lecturers_manage'),
    path('academic/teacher-assignments/', academic_views.teacher_assignments, name='teacher_assignments'),
    path('academic/lecture-schedule/', academic_views.lecture_schedule_manage, name='lecture_schedule_manage'),
    path('settings/attendance/', academic_views.attendance_settings_manage, name='attendance_settings_manage'),
    path('settings/fines/', academic_views.fine_settings_manage, name='fine_settings_manage'),
    path('settings/branding/', academic_views.branding_settings_manage, name='branding_settings_manage'),
    path('imports/<str:kind>/', academic_views.bulk_import, name='bulk_import'),
    path('lectures/', attendance_views.lecturer_dashboard, name='lecturer_dashboard'),
    path('lecturer/profile/', attendance_views.lecturer_profile, name='lecturer_profile'),
    path('lectures/history/', attendance_views.lecturer_history, name='lecturer_history'),
    path('attendance/schedule/<int:pk>/', attendance_views.mark_schedule, name='mark_schedule'),
    path('attendance/makeup/<int:pk>/', attendance_views.mark_makeup, name='mark_makeup'),
    path('attendance/cancel/', attendance_views.cancel_occurrence, name='cancel_occurrence'),
    path('attendance/session/<int:pk>/', attendance_views.session_detail, name='session_detail'),
    path('attendance/session/<int:pk>/delete/', attendance_views.delete_session, name='delete_session'),
    path('attendance/manage/', attendance_views.admin_sessions, name='admin_sessions'),
    path('attendance/make-up/', attendance_views.makeup_classes, name='makeup_classes'),
    path('attendance/manage/new/', attendance_views.admin_new_session, name='admin_new_session'),
    path('attendance/log/', attendance_views.audit_log, name='audit_log'),
    path('fines/', fine_views.fines_dashboard, name='fines_dashboard'),
    path('fines/student/<int:student_id>/', fine_views.fine_student_detail, name='fine_student_detail'),
    path('fines/challan/<int:student_id>/', fine_views.fine_challan, name='fine_challan'),
    path('reports/', report_views.reports, name='reports'),
    path('external-portal/', external_portal_include('external_portal.urls')),
    path('admin/', admin.site.urls),
]
