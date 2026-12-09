"""
Vues REST API pour le Service des Cours (course-service).
Microservice CampusConnect - Lauren (Membre 4)
Base de données isolée : course_db
"""

import csv
import io
import logging
import re
from decimal import Decimal, ROUND_HALF_UP
from xml.sax.saxutils import escape
import requests
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F, Q, Max
from django.http import HttpResponse
from django.utils.dateparse import parse_date
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.exceptions import NotFound, ValidationError
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from course_app.authentication import CourseDevHeaderAuthentication
from course_app.permissions import CourseActorPermission

from course_app.models import (
    Course,
    CourseSession,
    Classroom,
    CourseSeatReservation,
    CoursePerformanceRecord,
    CmmEvaluationRecord,
    FacultyChoices,
    AcademicLevelChoices,
    SemesterChoices,
    CmmMaturityLevel,
)
from course_app.serializers import (
    CourseSerializer,
    CourseCreateSerializer,
    CourseUpdateSerializer,
    CourseSessionSerializer,
    CourseStudentRosterSerializer,
    CoursePerformanceInputSerializer,
    CoursePerformanceRecordSerializer,
    CourseSeatReservationRequestSerializer,
    AssignLecturerSerializer,
    CmmEvaluationSerializer,
    CoursePerformanceCmmSerializer,
    ClassroomSerializer,
)
from course_app.patterns.events import CourseEventPublisher
from course_app.enrollment_client import EnrollmentServiceClient
from course_app.schedule_availability import CourseScheduleAvailabilityService
from course_app.student_client import StudentServiceClient
from course_app.program_catalog import (
    get_filiere_options,
    get_specialty_options,
)

logger = logging.getLogger(__name__)


def _lecturer_service_headers(request):
    headers = {}
    authorization = request.headers.get('Authorization')
    if authorization:
        headers['Authorization'] = authorization

    actor = request.user
    user_id = getattr(actor, 'user_id', None)
    role = getattr(actor, 'role', None)
    if settings.DEBUG and settings.COURSE_DEV_ROLE_HEADERS:
        user_id = settings.LECTURER_SERVICE_AUTH_USER_ID or user_id
        if user_id:
            headers['authUserId'] = user_id
    if user_id:
        headers['X-User-Id'] = user_id
    if role:
        headers['X-User-Role'] = role
    return headers


def _lecturer_full_name(data, lecturer_id):
    name = data.get('fullName') or data.get('name')
    if not name:
        name = ' '.join(
            part
            for part in (data.get('firstName'), data.get('lastName'))
            if part
        )
    return name or f"Enseignant {lecturer_id}"


class CourseActorAPIView(APIView):
    authentication_classes = [CourseDevHeaderAuthentication]
    permission_classes = [CourseActorPermission]


class CourseListCreateView(CourseActorAPIView):
    """
    Étape 3 :
    - GET /api/courses : Liste filtrée par faculté, niveau, signature ou recherche.
    - POST /api/courses : Création d'un cours avec validation de la signature et Factory/Builder.
    """
    allowed_roles_by_method = {
        'POST': {'ADMIN'},
    }

    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return super().get_permissions()

    def get(self, request):
        faculty = request.query_params.get('faculty') or request.query_params.get('facultyCode')
        level = request.query_params.get('level') or request.query_params.get('academicLevel')
        semester = request.query_params.get('semester')
        filiere = request.query_params.get('filiere')
        signature = request.query_params.get('signature') or request.query_params.get('courseSignature')
        search = request.query_params.get('search') or request.query_params.get('q')
        lecturer_id = request.query_params.get('lecturer_id') or request.query_params.get('lecturerId')

        queryset = Course.objects.filter(is_active=True)
        if (
            getattr(request.user, 'is_authenticated', False)
            and request.user.role == 'LECTURER'
        ):
            lecturer_id = request.user.user_id

        if faculty:
            queryset = queryset.filter(faculty_code__iexact=faculty.strip())
        if level:
            queryset = queryset.filter(academic_level__iexact=level.strip())
        if semester:
            queryset = queryset.filter(semester__iexact=semester.strip())
        if filiere:
            queryset = queryset.filter(filiere__icontains=filiere.strip())
        if signature:
            queryset = queryset.filter(course_signature__icontains=signature.strip())
        if lecturer_id:
            queryset = queryset.filter(assigned_lecturer_id__iexact=lecturer_id.strip())
        if search:
            s = search.strip()
            queryset = queryset.filter(
                Q(title__icontains=s) |
                Q(code__icontains=s) |
                Q(course_signature__icontains=s) |
                Q(description__icontains=s)
            )

        serializer = CourseSerializer(queryset, many=True)
        return Response({
            "count": queryset.count(),
            "results": serializer.data
        }, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = CourseCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        course = serializer.save()
        return Response(
            CourseSerializer(course).data,
            status=status.HTTP_201_CREATED
        )


class CourseDetailView(CourseActorAPIView):
    """
    Étape 3 : GET /api/courses/{signature}
    Récupère le détail complet d'un cours par sa signature.
    """
    allowed_roles_by_method = {
        'GET': {'STUDENT', 'LECTURER', 'ADMIN'},
        'PATCH': {'ADMIN'},
    }
    lecturer_owned_methods = {'GET'}

    def get_object(self, signature: str) -> Course:
        clean_sig = (signature or '').strip().upper()
        try:
            return Course.objects.get(course_signature=clean_sig)
        except Course.DoesNotExist:
            raise NotFound({
                "detail": f"Aucun cours trouvé avec la signature '{clean_sig}'."
            })

    def get(self, request, signature: str):
        course = self.get_object(signature)
        self.check_object_permissions(request, course)
        serializer = CourseSerializer(course)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, signature: str):
        return self._update(request, signature)

    def _update(self, request, signature: str):
        course = self.get_object(signature)
        serializer = CourseUpdateSerializer(
            data=request.data,
            context={'course': course},
        )
        serializer.is_valid(raise_exception=True)
        updates = serializer.validated_data
        if (
            'max_capacity' in updates
            and updates['max_capacity'] < course.current_enrolled_count
        ):
            raise ValidationError({
                'maxCapacity': (
                    "La capacité ne peut pas être inférieure au nombre "
                    "d'étudiants déjà inscrits."
                )
            })
        if (
            'total_sessions' in updates
            and updates['total_sessions'] < course.sessions.count()
        ):
            raise ValidationError({
                'totalSessions': (
                    "Le nombre total de séances ne peut pas être inférieur "
                    "aux séances déjà planifiées."
                )
            })
        for field, value in updates.items():
            setattr(course, field, value)
        course.save()
        return Response(CourseSerializer(course).data, status=status.HTTP_200_OK)


class CourseSessionsView(CourseActorAPIView):
    """List or plan individual teaching sessions for a course."""
    allowed_roles_by_method = {
        'GET': {'LECTURER', 'ADMIN'},
        'POST': {'ADMIN'},
    }
    lecturer_owned_methods = {'GET'}

    def get_course(self, signature):
        clean_sig = (signature or '').strip().upper()
        try:
            return Course.objects.get(course_signature=clean_sig)
        except Course.DoesNotExist:
            raise NotFound({"detail": f"Cours '{clean_sig}' introuvable."})

    def get(self, request, signature):
        course = self.get_course(signature)
        self.check_object_permissions(request, course)
        sessions = course.sessions.all()
        return Response({
            'courseSignature': course.course_signature,
            'count': sessions.count(),
            'results': CourseSessionSerializer(sessions, many=True).data,
        }, status=status.HTTP_200_OK)

    def post(self, request, signature):
        course = self.get_course(signature)
        serializer = CourseSessionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        requested_number = serializer.validated_data.get('session_number')
        try:
            with transaction.atomic():
                course = Course.objects.select_for_update().get(pk=course.pk)
                session_number = requested_number or (
                    (course.sessions.aggregate(max_number=Max('session_number'))['max_number'] or 0) + 1
                )
                session = serializer.save(course=course, session_number=session_number)
                course.total_sessions = max(course.total_sessions, session_number)
                course.save(update_fields=['total_sessions', 'updated_at'])
        except IntegrityError:
            return Response(
                {"detail": f"La séance numéro {session_number} existe déjà pour ce cours."},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(
            CourseSessionSerializer(session).data,
            status=status.HTTP_201_CREATED,
        )


class CourseSessionDetailView(CourseActorAPIView):
    """Retrieve or reschedule a planned session; administrators own edits."""
    allowed_roles_by_method = {
        'GET': {'LECTURER', 'ADMIN'},
        'PATCH': {'ADMIN'},
    }
    lecturer_owned_methods = {'GET'}

    def get_session(self, signature, session_id):
        clean_sig = (signature or '').strip().upper()
        try:
            return CourseSession.objects.select_related('course').get(
                course__course_signature=clean_sig,
                pk=session_id,
            )
        except CourseSession.DoesNotExist:
            raise NotFound({"detail": "Séance introuvable pour ce cours."})

    def get(self, request, signature, session_id):
        session = self.get_session(signature, session_id)
        self.check_object_permissions(request, session.course)
        return Response(CourseSessionSerializer(session).data, status=status.HTTP_200_OK)

    def patch(self, request, signature, session_id):
        return self._update(request, signature, session_id)

    def _update(self, request, signature, session_id):
        session = self.get_session(signature, session_id)
        if session.status == CourseSession.Status.COMPLETED:
            raise ValidationError({"status": "Une séance effectuée ne peut plus être modifiée."})
        serializer = CourseSessionSerializer(
            session,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        session = serializer.save()
        return Response(CourseSessionSerializer(session).data, status=status.HTTP_200_OK)


class ValidateCourseSessionView(CourseActorAPIView):
    """Allow the assigned lecturer to mark a planned session as completed."""
    allowed_roles_by_method = {'POST': {'LECTURER', 'ADMIN'}}
    lecturer_owned_methods = {'POST'}

    def post(self, request, signature, session_id):
        clean_sig = (signature or '').strip().upper()
        try:
            session = CourseSession.objects.select_related('course').get(
                course__course_signature=clean_sig,
                pk=session_id,
            )
        except CourseSession.DoesNotExist:
            raise NotFound({"detail": "Séance introuvable pour ce cours."})
        self.check_object_permissions(request, session.course)
        if session.status != CourseSession.Status.COMPLETED:
            session.status = CourseSession.Status.COMPLETED
            session.validated_by = request.user.user_id
            session.validated_at = timezone.now()
            session.save(update_fields=[
                'status', 'validated_by', 'validated_at', 'updated_at',
            ])
        return Response(CourseSessionSerializer(session).data, status=status.HTTP_200_OK)


def _course_roster(course, request):
    enrollment_students = EnrollmentServiceClient().get_active_students(
        course.course_signature,
        request,
    )
    profiles = []
    student_client = StudentServiceClient()
    for enrollment in enrollment_students:
        profile = student_client.get_by_id(enrollment['student_id'], request)
        student_id = StudentServiceClient.get_student_id(profile)
        full_name = (
            profile.get('fullName')
            or profile.get('full_name')
            or profile.get('name')
            or ' '.join(filter(None, [
                profile.get('firstName') or profile.get('first_name'),
                profile.get('lastName') or profile.get('last_name'),
            ]))
        )
        profiles.append({
            'studentId': student_id,
            'matricule': (
                profile.get('matricule')
                or profile.get('matriculationNumber')
                or profile.get('matriculation_number')
                or ''
            ),
            'fullName': full_name,
            'email': profile.get('email') or None,
            'enrollmentStatus': enrollment['enrollment_status'],
        })
    return profiles


class CourseStudentRosterView(CourseActorAPIView):
    """Return enrolled student profiles for the assigned lecturer or an admin."""
    allowed_roles_by_method = {'GET': {'LECTURER', 'ADMIN'}}
    lecturer_owned_methods = {'GET'}

    def get(self, request, signature):
        clean_sig = (signature or '').strip().upper()
        try:
            course = Course.objects.get(course_signature=clean_sig)
        except Course.DoesNotExist:
            raise NotFound({"detail": f"Cours '{clean_sig}' introuvable."})
        self.check_object_permissions(request, course)
        students = _course_roster(course, request)
        return Response({
            'courseSignature': course.course_signature,
            'count': len(students),
            'results': CourseStudentRosterSerializer(students, many=True).data,
        }, status=status.HTTP_200_OK)


class CourseStudentRosterCsvView(CourseActorAPIView):
    """Download the enrolled student roster as CSV."""
    allowed_roles_by_method = {'GET': {'LECTURER', 'ADMIN'}}
    lecturer_owned_methods = {'GET'}

    def get(self, request, signature):
        clean_sig = (signature or '').strip().upper()
        try:
            course = Course.objects.get(course_signature=clean_sig)
        except Course.DoesNotExist:
            raise NotFound({"detail": f"Cours '{clean_sig}' introuvable."})
        self.check_object_permissions(request, course)
        students = _course_roster(course, request)
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(['studentId', 'matricule', 'fullName', 'email', 'enrollmentStatus'])
        for student in students:
            writer.writerow([
                student['studentId'],
                student['matricule'],
                student['fullName'],
                student['email'] or '',
                student['enrollmentStatus'],
            ])
        response = HttpResponse(output.getvalue(), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = (
            f'attachment; filename="course-{course.course_signature}-students.csv"'
        )
        return response


def _student_performance(student_id, records, semester=None):
    records = list(records)
    total_credits = sum(record.course.credits for record in records)
    weighted_total = sum(
        (
            record.final_grade * Decimal(record.course.credits)
            for record in records
        ),
        Decimal('0'),
    )
    mgp = (
        (weighted_total / Decimal(total_credits)).quantize(
            Decimal('0.01'),
            rounding=ROUND_HALF_UP,
        )
        if total_credits
        else None
    )
    return {
        'studentId': str(student_id),
        'semester': semester,
        'mgp': str(mgp) if mgp is not None else None,
        'totalCredits': total_credits,
        'courseCount': len(records),
        'results': CoursePerformanceRecordSerializer(records, many=True).data,
    }


def _performance_semester(request):
    semester = (request.query_params.get('semester') or '').strip().upper()
    if semester and semester not in SemesterChoices.values:
        raise ValidationError({'semester': "Le semestre doit être S1 ou S2."})
    return semester or None


class CourseStudentPerformanceView(CourseActorAPIView):
    """Calculate an academic weighted average (MGP) from recorded course grades."""
    allowed_roles_by_method = {
        'GET': {'STUDENT', 'LECTURER', 'ADMIN'},
    }
    lecturer_owned_methods = {'GET'}

    def get(self, request, student_id):
        semester = _performance_semester(request)
        canonical_student_id = str(student_id).strip()
        if request.user.role == 'STUDENT':
            student = StudentServiceClient().get_current_student(request)
            canonical_student_id = StudentServiceClient.get_student_id(student)
            if canonical_student_id != str(student_id).strip():
                return Response(
                    {"detail": "Un étudiant ne peut consulter que sa propre performance."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        records = CoursePerformanceRecord.objects.filter(
            student_id=canonical_student_id,
        ).select_related('course')
        if semester:
            records = records.filter(course__semester=semester)
        if request.user.role == 'LECTURER':
            records = records.filter(
                course__assigned_lecturer_id__iexact=request.user.user_id,
            )
        return Response(
            _student_performance(canonical_student_id, records, semester),
            status=status.HTTP_200_OK,
        )


class CourseMyPerformanceView(CourseActorAPIView):
    """Calculate the MGP for the authenticated student."""
    allowed_roles_by_method = {'GET': {'STUDENT'}}

    def get(self, request):
        semester = _performance_semester(request)
        student = StudentServiceClient().get_current_student(request)
        student_id = StudentServiceClient.get_student_id(student)
        records = CoursePerformanceRecord.objects.filter(
            student_id=student_id,
        ).select_related('course')
        if semester:
            records = records.filter(course__semester=semester)
        return Response(
            _student_performance(student_id, records, semester),
            status=status.HTTP_200_OK,
        )


class CourseTranscriptPdfView(CourseActorAPIView):
    """Generate an academic transcript PDF filtered by faculty, level and filière."""
    allowed_roles_by_method = {'GET': {'ADMIN'}}

    def get(self, request):
        faculty = (request.query_params.get('faculty') or '').strip().upper()
        level = (request.query_params.get('level') or '').strip().upper()
        filiere = (request.query_params.get('filiere') or '').strip()
        semester = (request.query_params.get('semester') or '').strip().upper()
        errors = {}
        if faculty not in FacultyChoices.values:
            errors['faculty'] = "Un code de faculté valide est obligatoire."
        if level not in AcademicLevelChoices.values:
            errors['level'] = "Un niveau académique valide est obligatoire."
        if not filiere:
            errors['filiere'] = "La filière est obligatoire."
        if semester and semester not in SemesterChoices.values:
            errors['semester'] = "Le semestre doit être S1 ou S2."
        if errors:
            raise ValidationError(errors)

        courses = Course.objects.filter(
            faculty_code=faculty,
            academic_level=level,
            filiere__iexact=filiere,
        )
        if semester:
            courses = courses.filter(semester=semester)
        records = list(CoursePerformanceRecord.objects.filter(
            course__in=courses,
        ).select_related('course').order_by(
            'course__code',
            'student_id',
        ))
        weighted_totals = {}
        credit_totals = {}
        for record in records:
            student_id = record.student_id
            credits = record.course.credits
            weighted_totals[student_id] = (
                weighted_totals.get(student_id, Decimal('0'))
                + record.final_grade * Decimal(credits)
            )
            credit_totals[student_id] = credit_totals.get(student_id, 0) + credits

        buffer = io.BytesIO()
        document = SimpleDocTemplate(
            buffer,
            pagesize=landscape(A4),
            title=f"PV {faculty} {level} {filiere}",
        )
        styles = getSampleStyleSheet()
        content = [
            Paragraph("Procès-verbal des résultats", styles['Title']),
            Paragraph(
                f"Faculté : {escape(faculty)} | Niveau : {escape(level)} "
                f"| Filière : {escape(filiere)}"
                + (f" | Semestre : {escape(semester)}" if semester else ""),
                styles['Normal'],
            ),
            Spacer(1, 12),
        ]
        rows = [[
            'Cours', 'Étudiant (ID Student)', 'CC /20', 'TP /20',
            'SN /20', 'Note finale /20', 'Lettre', 'Réussite', 'MGP',
        ]]
        for record in records:
            student_credits = credit_totals[record.student_id]
            student_mgp = (
                str(
                    (weighted_totals[record.student_id] / Decimal(student_credits))
                    .quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                )
                if student_credits
                else '-'
            )
            rows.append([
                f"{record.course.code} - {record.course.title}",
                record.student_id,
                str(record.continuous_assessment_score),
                str(record.practical_score) if record.practical_score is not None else '-',
                str(record.exam_score),
                str(record.final_grade),
                record.letter_grade,
                'Oui' if record.pass_status else 'Non',
                student_mgp,
            ])
        if len(rows) == 1:
            rows.append(['Aucun résultat enregistré', '', '', '', '', '', '', '', ''])
        table = Table(rows, repeatRows=1)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1f3a5f')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('GRID', (0, 0), (-1, -1), 0.4, colors.grey),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#edf2f7')]),
        ]))
        content.append(table)
        document.build(content)
        buffer.seek(0)
        safe_filiere = re.sub(r'[^A-Za-z0-9_-]+', '-', filiere).strip('-') or 'filiere'
        response = HttpResponse(buffer.getvalue(), content_type='application/pdf')
        response['Content-Disposition'] = (
            f'attachment; filename="PV-{faculty}-{level}-{safe_filiere}.pdf"'
        )
        return response


class CourseCapacityView(CourseActorAPIView):
    """Expose the current capacity counters for a course."""
    allowed_roles_by_method = {
        'GET': {'STUDENT', 'LECTURER', 'ADMIN', 'ENROLLMENT_SERVICE'},
    }

    def get(self, request, signature: str):
        clean_sig = (signature or '').strip().upper()
        try:
            course = Course.objects.get(course_signature=clean_sig)
        except Course.DoesNotExist:
            raise NotFound({"detail": f"Cours '{clean_sig}' introuvable."})

        return Response({
            "courseSignature": course.course_signature,
            "maxCapacity": course.max_capacity,
            "occupiedPlaces": course.current_enrolled_count,
            "availablePlaces": course.available_places,
            "isFull": course.is_full,
            "isActive": course.is_active,
        }, status=status.HTTP_200_OK)


class CourseEnrollmentDecisionView(CourseActorAPIView):
    """
    Reserve one seat atomically and return the decision for an enrollment request.
    The Enrollment service remains the source of truth for enrollment status.
    """
    allowed_roles_by_method = {
        'POST': {'ENROLLMENT_SERVICE'},
        'DELETE': {'ENROLLMENT_SERVICE'},
    }

    def _decision_response(self, reservation):
        course = reservation.course
        course.refresh_from_db()
        confirmed = reservation.status == CourseSeatReservation.Status.CONFIRMED
        released = reservation.status == CourseSeatReservation.Status.RELEASED
        return Response({
            "id": reservation.id,
            "enrollmentId": reservation.enrollment_id,
            "courseSignature": course.course_signature,
            "enrollmentStatus": reservation.status,
            "failureReason": reservation.failure_reason,
            "createdAt": reservation.created_at,
            "releasedAt": reservation.released_at,
            "confirmed": confirmed,
            "message": (
                "Une place a été réservée pour cette inscription."
                if confirmed
                else "La place réservée a été libérée."
                if released
                else "Aucune place ne peut être réservée pour cette inscription."
            ),
            "reason": reservation.failure_reason or None,
            "maxCapacity": course.max_capacity,
            "occupiedPlaces": course.current_enrolled_count,
            "availablePlaces": course.available_places,
        }, status=status.HTTP_200_OK)

    def post(self, request, signature: str):
        serializer = CourseSeatReservationRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        enrollment_id = serializer.validated_data['clean_enrollment_id']
        clean_sig = (signature or '').strip().upper()
        try:
            course = Course.objects.get(course_signature=clean_sig)
        except Course.DoesNotExist:
            raise NotFound({"detail": f"Cours '{clean_sig}' introuvable."})

        try:
            with transaction.atomic():
                reservation = CourseSeatReservation.objects.select_related(
                    'course'
                ).filter(enrollment_id=enrollment_id).first()
                if reservation:
                    if reservation.course_id != course.course_signature:
                        return Response({
                            "detail": (
                                f"L'inscription '{enrollment_id}' est déjà associée "
                                "à un autre cours."
                            )
                        }, status=status.HTTP_409_CONFLICT)
                    return self._decision_response(reservation)

                failure_reason = ''
                if not course.is_active:
                    failure_reason = 'COURSE_INACTIVE'
                else:
                    reserved = Course.objects.filter(
                        pk=course.pk,
                        is_active=True,
                        current_enrolled_count__lt=F('max_capacity'),
                    ).update(
                        current_enrolled_count=F('current_enrolled_count') + 1,
                    )
                    if not reserved:
                        failure_reason = 'COURSE_FULL'

                course.refresh_from_db()
                reservation = CourseSeatReservation.objects.create(
                    enrollment_id=enrollment_id,
                    course=course,
                    status=(
                        CourseSeatReservation.Status.CONFIRMED
                        if not failure_reason
                        else CourseSeatReservation.Status.FAILED
                    ),
                    failure_reason=failure_reason,
                )
        except IntegrityError:
            # A concurrent retry with the same enrollment ID may have won the
            # unique constraint; return its persisted decision without reserving twice.
            reservation = CourseSeatReservation.objects.select_related(
                'course'
            ).get(enrollment_id=enrollment_id)
            if reservation.course_id != course.course_signature:
                return Response({
                    "detail": (
                        f"L'inscription '{enrollment_id}' est déjà associée "
                        "à un autre cours."
                    )
                }, status=status.HTTP_409_CONFLICT)

        return self._decision_response(reservation)

    def delete(self, request, signature: str, enrollment_id: str):
        id_serializer = CourseSeatReservationRequestSerializer(
            data={'enrollmentId': enrollment_id},
        )
        id_serializer.is_valid(raise_exception=True)
        enrollment_id = id_serializer.validated_data['clean_enrollment_id']
        clean_sig = (signature or '').strip().upper()
        try:
            course = Course.objects.get(course_signature=clean_sig)
        except Course.DoesNotExist:
            raise NotFound({"detail": f"Cours '{clean_sig}' introuvable."})

        with transaction.atomic():
            try:
                reservation = CourseSeatReservation.objects.select_for_update().get(
                    enrollment_id=enrollment_id,
                    course=course,
                )
            except CourseSeatReservation.DoesNotExist:
                raise NotFound({
                    "detail": f"Aucune réservation pour l'inscription '{enrollment_id}'."
                })
            if reservation.status == CourseSeatReservation.Status.FAILED:
                return Response({
                    "detail": "Cette inscription n'a pas de place confirmée à libérer."
                }, status=status.HTTP_409_CONFLICT)
            if reservation.status != CourseSeatReservation.Status.RELEASED:
                updated = Course.objects.filter(
                    pk=course.pk,
                    current_enrolled_count__gt=0,
                ).update(current_enrolled_count=F('current_enrolled_count') - 1)
                if not updated:
                    logger.error(
                        "Course enrollment counter is inconsistent for %s",
                        course.course_signature,
                    )
                    return Response({
                        "detail": "Le compteur d'inscriptions du cours est incohérent."
                    }, status=status.HTTP_409_CONFLICT)
                reservation.status = CourseSeatReservation.Status.RELEASED
                reservation.released_at = timezone.now()
                reservation.save(update_fields=['status', 'released_at'])

        return self._decision_response(reservation)


class CourseMyGradesView(CourseActorAPIView):
    """Return grades for the authenticated student resolved by Student Service."""
    allowed_roles_by_method = {
        'GET': {'STUDENT'},
    }

    def get(self, request):
        student = StudentServiceClient().get_current_student(request)
        student_id = StudentServiceClient.get_student_id(student)
        records = CoursePerformanceRecord.objects.filter(
            student_id=student_id,
        ).select_related('course')
        return Response({
            "studentId": student_id,
            "count": records.count(),
            "results": CoursePerformanceRecordSerializer(records, many=True).data,
        }, status=status.HTTP_200_OK)


class CourseGradesView(CourseActorAPIView):
    """List the grade records for a course; lecturers may only view their courses."""
    allowed_roles_by_method = {
        'GET': {'LECTURER', 'ADMIN'},
    }
    lecturer_owned_methods = {'GET'}

    def get(self, request, signature: str):
        clean_sig = (signature or '').strip().upper()
        try:
            course = Course.objects.get(course_signature=clean_sig)
        except Course.DoesNotExist:
            raise NotFound({"detail": f"Cours '{clean_sig}' introuvable."})
        self.check_object_permissions(request, course)
        records = course.performance_records.select_related('course')
        return Response({
            "courseSignature": course.course_signature,
            "count": records.count(),
            "results": CoursePerformanceRecordSerializer(records, many=True).data,
        }, status=status.HTTP_200_OK)


class CourseStudentGradeView(CourseActorAPIView):
    """Create or update a student's scores for a course."""
    allowed_roles_by_method = {
        'PUT': {'LECTURER', 'ADMIN'},
    }
    lecturer_owned_methods = {'PUT'}

    def put(self, request, signature: str, student_id: str):
        clean_sig = (signature or '').strip().upper()
        try:
            course = Course.objects.get(course_signature=clean_sig)
        except Course.DoesNotExist:
            raise NotFound({"detail": f"Cours '{clean_sig}' introuvable."})
        self.check_object_permissions(request, course)

        serializer = CoursePerformanceInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        scores = serializer.validated_data['normalized_scores']

        practical_score = scores['practical_score']
        if course.has_practical_score and practical_score is None:
            raise ValidationError({
                'practicalScore': "La note de travaux pratiques est obligatoire pour ce cours."
            })
        if not course.has_practical_score and practical_score is not None:
            raise ValidationError({
                'practicalScore': "Ce cours ne comporte pas de note de travaux pratiques."
            })

        student = StudentServiceClient().get_by_id(student_id, request)
        canonical_student_id = StudentServiceClient.get_student_id(student)
        record, created = CoursePerformanceRecord.objects.update_or_create(
            course=course,
            student_id=canonical_student_id,
            defaults=scores,
        )
        return Response(
            CoursePerformanceRecordSerializer(record).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class AssignLecturerView(CourseActorAPIView):
    """
    Étape 3 : PUT /api/courses/{signature}/assign-lecturer/{lecturerId}
    Affectation d'un enseignant en validant son éligibilité auprès du service des enseignants.
    """
    allowed_roles_by_method = {'PUT': {'ADMIN'}}

    def _verify_lecturer_eligibility(self, lecturer_id: str, request) -> dict:
        """
        Vérifie l'éligibilité directement auprès du service Lecturer.
        """
        if not lecturer_id or len(lecturer_id.strip()) < 3:
            return {
                "eligible": False,
                "status_code": status.HTTP_400_BAD_REQUEST,
                "reason": f"Identifiant enseignant '{lecturer_id}' invalide ou trop court."
            }

        lecturer_url = (
            f"{settings.LECTURER_SERVICE_URL.rstrip('/')}/{lecturer_id.strip()}"
        )
        request_headers = _lecturer_service_headers(request)
        try:
            resp = requests.get(
                lecturer_url,
                headers=request_headers,
                timeout=2.5,
            )
            if resp.status_code == 200:
                data = resp.json()
                employment_status = data.get('employmentStatus')
                if employment_status and employment_status.upper() != 'ACTIVE':
                    return {
                        "eligible": False,
                        "status_code": status.HTTP_400_BAD_REQUEST,
                        "reason": (
                            f"L'enseignant '{lecturer_id}' n'est pas actif "
                            f"(statut : {employment_status})."
                        ),
                    }
                return {
                    "eligible": True,
                    "name": _lecturer_full_name(data, lecturer_id),
                }
            elif resp.status_code == 404:
                if settings.DEBUG and settings.COURSE_DEV_ROLE_HEADERS:
                    me_url = f"{settings.LECTURER_SERVICE_URL.rstrip('/')}/me"
                    try:
                        me_response = requests.get(
                            me_url,
                            headers=request_headers,
                            timeout=2.5,
                        )
                    except requests.RequestException as error:
                        logger.warning(
                            "[LECTURER-CHECK] Échec du repli DEBUG via %s: %s",
                            me_url,
                            error,
                        )
                        return {
                            "eligible": False,
                            "status_code": status.HTTP_503_SERVICE_UNAVAILABLE,
                            "reason": "Impossible de vérifier l'enseignant via Lecturer.",
                        }

                    if me_response.status_code == 200:
                        me_data = me_response.json()
                        me_lecturer_id = str(
                            me_data.get('lecturerId') or ''
                        ).strip()
                        if me_lecturer_id.casefold() == lecturer_id.casefold():
                            employment_status = me_data.get('employmentStatus')
                            if employment_status and employment_status.upper() != 'ACTIVE':
                                return {
                                    "eligible": False,
                                    "status_code": status.HTTP_400_BAD_REQUEST,
                                    "reason": (
                                        f"L'enseignant '{lecturer_id}' n'est pas actif "
                                        f"(statut : {employment_status})."
                                    ),
                                }
                            return {
                                "eligible": True,
                                "name": _lecturer_full_name(me_data, lecturer_id),
                            }
                    elif me_response.status_code != 404:
                        return {
                            "eligible": False,
                            "status_code": status.HTTP_502_BAD_GATEWAY,
                            "reason": (
                                "La vérification Lecturer via /me a échoué "
                                f"(HTTP {me_response.status_code})."
                            ),
                        }
                return {
                    "eligible": False,
                    "status_code": status.HTTP_404_NOT_FOUND,
                    "reason": (
                        f"Le service Lecturer n'a pas confirmé le matricule "
                        f"'{lecturer_id}' via sa route directe ou le profil /me."
                    ),
                }
            return {
                "eligible": False,
                "status_code": status.HTTP_502_BAD_GATEWAY,
                "reason": (
                    f"Le service des enseignants a refusé la vérification "
                    f"(HTTP {resp.status_code})."
                )
            }
        except requests.RequestException as e:
            logger.warning(
                "[LECTURER-CHECK] Échec de l'appel direct à %s: %s",
                lecturer_url,
                e,
            )
        return {
            "eligible": False,
            "status_code": status.HTTP_503_SERVICE_UNAVAILABLE,
            "reason": (
                f"Le service Lecturer est inaccessible directement pour vérifier "
                f"l'enseignant '{lecturer_id}'."
            )
        }

    def put(self, request, signature: str, lecturer_id: str):
        clean_sig = (signature or '').strip().upper()
        try:
            course = Course.objects.get(course_signature=clean_sig)
        except Course.DoesNotExist:
            raise NotFound({"detail": f"Cours '{clean_sig}' introuvable."})

        serializer = AssignLecturerSerializer(data={
            "lecturerId": lecturer_id,
        })
        serializer.is_valid(raise_exception=True)
        clean_lid = serializer.validated_data['clean_lecturer_id']

        # Validation de l'éligibilité auprès du service enseignant
        eligibility = self._verify_lecturer_eligibility(clean_lid, request)
        if not eligibility.get('eligible', False):
            return Response({
                "error": "Échec de l'affectation",
                "message": eligibility.get('reason', "L'enseignant n'est pas éligible pour ce cours.")
            }, status=eligibility.get('status_code', status.HTTP_400_BAD_REQUEST))

        assigned_name = eligibility.get('name') or f"Enseignant {clean_lid}"

        with transaction.atomic():
            course.assigned_lecturer_id = clean_lid
            course.assigned_lecturer_name = assigned_name
            course.save()

            CourseEventPublisher.publish_course_assigned_to_lecturer(
                course=course,
                lecturer_id=clean_lid,
                lecturer_name=assigned_name
            )

        return Response({
            "message": f"Enseignant '{assigned_name}' ({clean_lid}) affecté avec succès au cours {course.course_signature}.",
            "course": CourseSerializer(course).data
        }, status=status.HTTP_200_OK)


class CoursePerformanceCmmView(CourseActorAPIView):
    """
    Étape 3 : GET /api/courses/{signature}/performance-cmm
    Retourne le niveau de maturité et les indicateurs CMM du cours.
    """
    allowed_roles_by_method = {
        'GET': {'STUDENT', 'LECTURER', 'ADMIN'},
    }
    lecturer_owned_methods = {'GET'}

    def get(self, request, signature: str):
        clean_sig = (signature or '').strip().upper()
        try:
            course = Course.objects.get(course_signature=clean_sig)
        except Course.DoesNotExist:
            raise NotFound({"detail": f"Cours '{clean_sig}' introuvable."})
        self.check_object_permissions(request, course)

        evaluations = course.cmm_evaluations.all()
        latest = evaluations.first()

        # Valeurs par défaut si aucune évaluation CMM n'a encore été saisie
        maturity_level = latest.maturity_level if latest else 3
        maturity_label = latest.get_maturity_level_display() if latest else "Niveau 3 - Défini"
        global_score = latest.global_cmm_score if latest else 80.0
        kpa_breakdown = {
            "requirementsManagement": latest.kpa_requirements_score if latest else 80.0,
            "softwareArchitecture": latest.kpa_architecture_score if latest else 85.0,
            "codeQualityAndReview": latest.kpa_code_quality_score if latest else 75.0,
            "testingAndCI": latest.kpa_testing_ci_score if latest else 78.0,
        }

        data = {
            "courseSignature": course.course_signature,
            "title": course.title,
            "facultyCode": course.faculty_code,
            "academicLevel": course.academic_level,
            "maxCapacity": course.max_capacity,
            "currentEnrolledCount": course.current_enrolled_count,
            "assignedLecturerId": course.assigned_lecturer_id,
            "assignedLecturerName": course.assigned_lecturer_name,
            "maturityLevel": maturity_level,
            "maturityLevelLabel": maturity_label,
            "globalCmmScore": global_score,
            "kpaBreakdown": kpa_breakdown,
            "evaluationsHistory": CmmEvaluationSerializer(evaluations, many=True).data
        }

        return Response(data, status=status.HTTP_200_OK)


class CourseCmmMetricsView(CourseActorAPIView):
    """
    Étape 3 : POST /api/courses/{signature}/cmm-metrics
    Enregistre le niveau et les indicateurs CMM d'un cours de génie logiciel.
    """
    allowed_roles_by_method = {'POST': {'LECTURER', 'ADMIN'}}
    lecturer_owned_methods = {'POST'}

    def post(self, request, signature: str):
        clean_sig = (signature or '').strip().upper()
        try:
            course = Course.objects.get(course_signature=clean_sig)
        except Course.DoesNotExist:
            raise NotFound({"detail": f"Cours '{clean_sig}' introuvable."})
        self.check_object_permissions(request, course)

        academic_result_fields = (
            'averageGrade',
            'average_grade',
            'passRate',
            'pass_rate',
            'continuousAssessmentScore',
            'continuous_assessment_score',
            'practicalScore',
            'practical_score',
            'examScore',
            'exam_score',
            'finalGrade',
            'final_grade',
            'letterGrade',
            'letter_grade',
            'passStatus',
            'pass_status',
            'studentId',
            'student_id',
        )
        if any(field in request.data for field in academic_result_fields):
            raise ValidationError({
                "detail": (
                    "Les notes académiques ne sont pas des métriques CMM. "
                    f"Utilisez /api/courses/{clean_sig}/grades/{{studentId}}/."
                )
            })

        data = request.data.copy()

        # Support camelCase & snake_case
        mat_lvl = data.get('maturityLevel') or data.get('maturity_level') or 3
        req_score = data.get('kpaRequirementsScore') or data.get('kpa_requirements_score') or 80.0
        arch_score = data.get('kpaArchitectureScore') or data.get('kpa_architecture_score') or 85.0
        code_score = data.get('kpaCodeQualityScore') or data.get('kpa_code_quality_score') or 75.0
        test_score = data.get('kpaTestingCiScore') or data.get('kpa_testing_ci_score') or 78.0
        evaluator = data.get('evaluatorName') or data.get('evaluator_name') or "Commission CMM Génie Logiciel"
        rubric = data.get('rubricMetrics') or data.get('rubric_metrics') or {}

        # Validation de niveau 1 à 5
        try:
            mat_lvl = int(mat_lvl)
            if mat_lvl < 1 or mat_lvl > 5:
                raise ValueError()
        except (ValueError, TypeError):
            raise ValidationError({"maturityLevel": "Le niveau de maturité CMM doit être compris entre 1 et 5."})

        record = CmmEvaluationRecord.objects.create(
            course=course,
            maturity_level=mat_lvl,
            kpa_requirements_score=float(req_score),
            kpa_architecture_score=float(arch_score),
            kpa_code_quality_score=float(code_score),
            kpa_testing_ci_score=float(test_score),
            evaluator_name=evaluator,
            rubric_metrics=rubric if isinstance(rubric, dict) else {}
        )

        return Response(
            CmmEvaluationSerializer(record).data,
            status=status.HTTP_201_CREATED
        )


class CourseMetadataView(APIView):
    """
    Fournit les métadonnées universitaires (facultés, niveaux) pour le frontend React Native.
    """
    def get(self, request):
        faculties = [
            {"code": code, "name": label}
            for code, label in FacultyChoices.choices
        ]
        levels = [
            {"code": code, "name": label}
            for code, label in AcademicLevelChoices.choices
        ]
        semesters = [
            {"code": code, "name": label}
            for code, label in SemesterChoices.choices
        ]
        faculty_filter = (
            request.query_params.get('facultyCode')
            or request.query_params.get('faculty')
            or ''
        ).strip().upper()
        filiere_filter = (
            request.query_params.get('filiere') or ''
        ).strip().upper()

        if faculty_filter == 'FS':
            filieres = get_filiere_options(faculty_filter)
            specialties = get_specialty_options(
                faculty_filter,
                filiere_filter,
            )
        else:
            faculties_to_include = (
                [faculty_filter]
                if faculty_filter
                else [code for code, _ in FacultyChoices.choices]
            )
            filieres = sorted(
                {
                    option
                    for faculty_code in faculties_to_include
                    for option in get_filiere_options(faculty_code)
                },
                key=str.casefold,
            )
            specialties = (
                get_specialty_options(faculty_filter, filiere_filter)
                if faculty_filter
                else []
            )
        return Response({
            "faculties": faculties,
            "levels": levels,
            "semesters": semesters,
            "filieres": filieres,
            "specialties": specialties,
        }, status=status.HTTP_200_OK)


class HealthCheckView(APIView):
    """
    Endpoint de santé pour la passerelle API Gateway et Eureka.
    """
    def get(self, request):
        total_courses = Course.objects.count()
        total_evaluations = CmmEvaluationRecord.objects.count()
        total_sessions = CourseSession.objects.count()
        total_performance_records = CoursePerformanceRecord.objects.count()
        return Response({
            "status": "UP",
            "service": "course-service",
            "developer": "Lauren",
            "role": "Service des cours",
            "database": "course_db (isolated)",
            "metrics": {
                "coursesCount": total_courses,
                "cmmEvaluationsCount": total_evaluations,
                "sessionsCount": total_sessions,
                "performanceRecordsCount": total_performance_records,
            }
        }, status=status.HTTP_200_OK)


class ClassroomListView(CourseActorAPIView):
    allowed_roles_by_method = {'GET': {'ADMIN'}}

    def get(self, request):
        classrooms = Classroom.objects.filter(is_active=True)
        return Response(
            ClassroomSerializer(classrooms, many=True).data,
            status=status.HTTP_200_OK,
        )


class CourseScheduleAvailabilityView(CourseActorAPIView):
    allowed_roles_by_method = {'GET': {'ADMIN'}}

    def get(self, request):
        course_signature = (
            request.query_params.get('courseSignature') or ''
        ).strip().upper()
        requested_date = parse_date(request.query_params.get('date', ''))
        if not course_signature:
            raise ValidationError({
                'courseSignature': "La signature du cours est obligatoire."
            })
        if requested_date is None:
            raise ValidationError({
                'date': "La date est obligatoire au format AAAA-MM-JJ."
            })

        try:
            course = Course.objects.get(course_signature=course_signature)
        except Course.DoesNotExist:
            raise NotFound({"detail": f"Cours '{course_signature}' introuvable."})

        policy, available_slots = (
            CourseScheduleAvailabilityService(
                EnrollmentServiceClient(),
            ).get_available_slots(course, requested_date, request)
        )
        results = [
            {
                'startTime': slot_start.strftime('%H:%M'),
                'endTime': slot_end.strftime('%H:%M'),
            }
            for slot_start, slot_end in available_slots
        ]
        return Response({
            'courseSignature': course.course_signature,
            'date': requested_date.isoformat(),
            'policy': {
                'opensAt': policy.opens_at.strftime('%H:%M'),
                'closesAt': policy.closes_at.strftime('%H:%M'),
                'sessionMinutes': policy.session_minutes,
                'breakMinutes': policy.break_minutes,
            },
            'count': len(results),
            'results': results,
        }, status=status.HTTP_200_OK)


class LecturerListView(CourseActorAPIView):
    """
    Proxy de lecture vers le service Lecturer directement.
    """
    allowed_roles_by_method = {'GET': {'ADMIN'}}

    def get(self, request):
        lecturer_url = f"{settings.LECTURER_SERVICE_URL.rstrip('/')}/colleagues"
        request_headers = _lecturer_service_headers(request)

        try:
            response = requests.get(
                lecturer_url,
                params=request.query_params,
                headers={**request_headers, 'Accept': 'application/json'},
                timeout=2.5,
            )
        except requests.RequestException as error:
            logger.warning(
                "[LECTURER-LIST] Impossible de contacter directement le service Lecturer: %s",
                error,
            )
            return Response(
                {"detail": "Le service Lecturer est inaccessible directement."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        try:
            data = response.json()
        except ValueError:
            logger.error(
                "[LECTURER-LIST] Réponse JSON invalide du service Lecturer (HTTP %s).",
                response.status_code,
            )
            return Response(
                {"detail": "Le service Lecturer a retourné une réponse invalide."},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response(data, status=response.status_code)
