"""
Configuration des URLs de l'application course_app.
Microservice CampusConnect - Lauren (Membre 4)
"""

from django.urls import path
from course_app.views import (
    CourseListCreateView,
    CourseDetailView,
    CourseCapacityView,
    CourseSessionsView,
    CourseSessionDetailView,
    ValidateCourseSessionView,
    CourseStudentRosterView,
    CourseStudentRosterCsvView,
    CourseStudentPerformanceView,
    CourseMyPerformanceView,
    CourseTranscriptPdfView,
    CourseEnrollmentDecisionView,
    CourseMyGradesView,
    CourseGradesView,
    CourseStudentGradeView,
    AssignLecturerView,
    CoursePerformanceCmmView,
    CourseCmmMetricsView,
    CourseMetadataView,
    HealthCheckView,
    ClassroomListView,
    CourseScheduleAvailabilityView,
    LecturerListView,
)
from course_app.swagger import SwaggerUiView, OpenApiJsonView

urlpatterns = [
    # Documentation Swagger & OpenAPI
    path('swagger/', SwaggerUiView.as_view(), name='course-swagger-ui'),
    path('docs/', SwaggerUiView.as_view(), name='course-docs'),
    path('openapi.json', OpenApiJsonView.as_view(), name='course-openapi-json'),

    # Santé & Métadonnées
    path('health/', HealthCheckView.as_view(), name='course-health'),
    path('meta/options/', CourseMetadataView.as_view(), name='course-meta-options'),

    # Salles et disponibilités horaires
    path('classrooms/', ClassroomListView.as_view(), name='course-classrooms'),
    path(
        'schedules/availability/',
        CourseScheduleAvailabilityView.as_view(),
        name='course-schedule-availability',
    ),

    # Enseignants universitaires (course_db)
    path('lecturers/', LecturerListView.as_view(), name='course-lecturers-list'),

    # Étape 3 : Points de terminaison principaux
    path('', CourseListCreateView.as_view(), name='course-list-create'),
    path('results/pv/', CourseTranscriptPdfView.as_view(), name='course-transcript-pdf'),
    path('grades/me/performance/', CourseMyPerformanceView.as_view(), name='course-my-performance'),
    path('students/<str:student_id>/performance/', CourseStudentPerformanceView.as_view(), name='course-student-performance'),

    # Affectation enseignant
    path('<str:signature>/assign-lecturer/<str:lecturer_id>/', AssignLecturerView.as_view(), name='course-assign-lecturer-id'),

    # Capacité et décision de réservation pour Enrollment
    path('<str:signature>/capacity/', CourseCapacityView.as_view(), name='course-capacity'),
    path('<str:signature>/enrollments/', CourseEnrollmentDecisionView.as_view(), name='course-enrollment-decision'),
    path('<str:signature>/enrollments/<str:enrollment_id>/', CourseEnrollmentDecisionView.as_view(), name='course-enrollment-release'),

    # Planification, validation des séances et listes d'étudiants inscrits
    path('<str:signature>/sessions/', CourseSessionsView.as_view(), name='course-sessions'),
    path('<str:signature>/sessions/<int:session_id>/', CourseSessionDetailView.as_view(), name='course-session-detail'),
    path('<str:signature>/sessions/<int:session_id>/validate/', ValidateCourseSessionView.as_view(), name='course-session-validate'),
    path('<str:signature>/students/', CourseStudentRosterView.as_view(), name='course-students'),
    path('<str:signature>/students/export.csv', CourseStudentRosterCsvView.as_view(), name='course-students-csv'),

    # Notes et résultats académiques (Student Service fournit l'identité étudiant)
    path('grades/me/', CourseMyGradesView.as_view(), name='course-my-grades'),
    path('<str:signature>/grades/', CourseGradesView.as_view(), name='course-grades'),
    path('<str:signature>/grades/<str:student_id>/', CourseStudentGradeView.as_view(), name='course-student-grade'),

    # Performance & Métriques
    path('<str:signature>/performance-cmm/', CoursePerformanceCmmView.as_view(), name='course-performance-cmm'),
    path('<str:signature>/cmm-metrics/', CourseCmmMetricsView.as_view(), name='course-cmm-metrics'),

    # Détail d'un cours
    path('<str:signature>/', CourseDetailView.as_view(), name='course-detail'),
]
