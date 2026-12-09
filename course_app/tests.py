"""
Tests automatisés complets pour le Service des Cours (course-service).
Auteur: Lauren (Membre 4)
Couvre les principes SOLID, les patrons de conception (Builder, Factory, Outbox),
le validateur CourseSignatureValidator et tous les endpoints REST.
"""

import json
from urllib.parse import urlencode

import pika
from django.test import TestCase, override_settings
from rest_framework.test import APITestCase
from rest_framework import status
from rest_framework.exceptions import ValidationError
from unittest.mock import Mock, patch
import requests

import eureka_client
from course_app.models import (
    Course,
    CourseSeatReservation,
    CoursePerformanceRecord,
    CmmEvaluationRecord,
    OutboxEvent,
    CmmMaturityLevel,
    Lecturer,
    CourseSession,
    Classroom,
)
from course_app.patterns.validators import CourseSignatureValidator
from course_app.patterns.builder import CourseBuilder, CourseFactory
from course_app.patterns.events import CourseEventPublisher


class CourseSignatureValidatorTestCase(TestCase):
    """
    Test du validateur CourseSignatureValidator (SRP).
    """
    def test_valid_signature_accepted(self):
        sig = CourseSignatureValidator.validate("FS-M1-INF4057", "FS", "M1")
        self.assertEqual(sig, "FS-M1-INF4057")

    def test_signature_faculty_mismatch_rejected(self):
        with self.assertRaises(ValidationError) as ctx:
            CourseSignatureValidator.validate("FET-M1-INF4057", "FS", "M1")
        self.assertIn("Incohérence de faculté", str(ctx.exception))

    def test_signature_level_mismatch_rejected(self):
        with self.assertRaises(ValidationError) as ctx:
            CourseSignatureValidator.validate("FS-L3-INF4057", "FS", "M1")
        self.assertIn("Incohérence de niveau", str(ctx.exception))

    def test_malformed_signature_rejected(self):
        with self.assertRaises(ValidationError):
            CourseSignatureValidator.validate("INF4057", "FS", "M1")

    def test_generate_signature_helper(self):
        sig = CourseSignatureValidator.generate_signature("FS", "M1", "INF4057")
        self.assertEqual(sig, "FS-M1-INF4057")


class CourseBuilderTestCase(TestCase):
    """
    Test du patron Builder et de la gestion de capacité maximale.
    """
    def test_builder_creates_valid_course(self):
        builder = (
            CourseBuilder()
            .with_faculty("FS")
            .with_level("M1")
            .with_code("INF4099")
            .with_title("DevOps et Cloud")
            .with_capacity(50)
            .with_credits(4)
        )
        course = builder.build()
        self.assertEqual(course.course_signature, "FS-M1-INF4099")
        self.assertEqual(course.max_capacity, 50)
        self.assertEqual(course.current_enrolled_count, 0)
        self.assertFalse(course.is_full)

    def test_builder_rejects_negative_capacity(self):
        builder = (
            CourseBuilder()
            .with_faculty("FS")
            .with_level("M1")
            .with_code("INF4099")
            .with_title("DevOps")
            .with_capacity(0)
        )
        with self.assertRaises(ValidationError) as ctx:
            builder.build()
        self.assertIn("max_capacity", str(ctx.exception))


class CourseEventPublisherTestCase(TestCase):
    def setUp(self):
        self.course = Course.objects.create(
            faculty_code="FS",
            academic_level="M1",
            course_signature="FS-M1-EVENT01",
            code="EVENT01",
            title="Cours événementiel",
            max_capacity=30,
        )

    @patch('course_app.patterns.events.pika.BlockingConnection')
    def test_outbox_event_is_marked_published_only_after_rabbitmq_confirm(self, connect):
        channel = Mock()
        connection = Mock()
        connection.channel.return_value = channel
        connection.is_open = True
        connect.return_value = connection

        event = CourseEventPublisher.publish_course_created(self.course)
        self.assertEqual(event.status, 'PENDING')

        published_count = CourseEventPublisher.publish_pending_events()

        event.refresh_from_db()
        self.assertEqual(published_count, 1)
        self.assertEqual(event.status, 'PUBLISHED')
        self.assertIsNotNone(event.published_at)
        channel.confirm_delivery.assert_called_once_with()
        message = channel.basic_publish.call_args.kwargs
        self.assertEqual(message['exchange'], 'courses.events')
        self.assertEqual(message['routing_key'], 'CourseCreated')
        self.assertEqual(json.loads(message['body'])['courseSignature'], 'FS-M1-EVENT01')
        self.assertEqual(message['properties'].message_id, str(event.id))

    @patch('course_app.patterns.events.pika.BlockingConnection')
    def test_rabbitmq_failure_leaves_event_pending_for_retry(self, connect):
        connect.side_effect = pika.exceptions.AMQPConnectionError('broker unavailable')
        event = CourseEventPublisher.publish_course_created(self.course)

        with self.assertRaises(pika.exceptions.AMQPConnectionError):
            CourseEventPublisher.publish_pending_events()

        event.refresh_from_db()
        self.assertEqual(event.status, 'PENDING')
        self.assertIsNone(event.published_at)

    @patch('course_app.patterns.events.pika.BlockingConnection')
    def test_lecturer_assignment_event_uses_its_rabbitmq_routing_key(self, connect):
        channel = Mock()
        connection = Mock()
        connection.channel.return_value = channel
        connection.is_open = True
        connect.return_value = connection

        CourseEventPublisher.publish_course_assigned_to_lecturer(
            self.course,
            lecturer_id='ENS2026SD01',
            lecturer_name='Professeur Exemple',
        )
        CourseEventPublisher.publish_pending_events()

        message = channel.basic_publish.call_args.kwargs
        self.assertEqual(message['routing_key'], 'CourseAssignedToLecturer')
        self.assertEqual(
            json.loads(message['body'])['lecturerId'],
            'ENS2026SD01',
        )


class EurekaRegistrationTestCase(TestCase):
    @patch('eureka_client.requests.post')
    def test_registration_posts_course_service_instance_metadata(self, post):
        post.return_value.status_code = 204

        registered = eureka_client.register_with_eureka()

        self.assertTrue(registered)
        args, kwargs = post.call_args
        self.assertEqual(
            args[0],
            'http://192.168.253.183:8761/eureka/apps/COURSE-SERVICE',
        )
        self.assertEqual(kwargs['json']['instance']['app'], 'COURSE-SERVICE')
        self.assertEqual(
            kwargs['json']['instance']['statusPageUrl'],
            'http://192.168.253.186:8000/api/courses/health/',
        )


@override_settings(COURSE_DEV_ROLE_HEADERS=True, DEBUG=True)
class CourseApiEndpointsTestCase(APITestCase):
    """
    Test exhaustif des endpoints REST de course-service.
    """
    def setUp(self):
        self.set_actor('ADMIN', 'ADMIN')
        Lecturer.objects.create(
            lecturer_id="ENS2026INF03",
            full_name="Dr. Prince Manga",
            filiere="INFORMATIQUE",
            specialty="Système d'informations et génie logiciel",
            faculty_code="FS",
        )
        Lecturer.objects.create(
            lecturer_id="ENS2026INF01",
            full_name="Dr. Valery Monkam",
            filiere="INFORMATIQUE",
            specialty="Système d'informations et génie logiciel",
            faculty_code="FS",
        )

        # Création d'un cours de référence
        self.course = Course.objects.create(
            faculty_code="FS",
            academic_level="M1",
            course_signature="FS-M1-INF4057",
            code="INF4057",
            title="Génie Logiciel Avancé et Architectures Microservices",
            description="Microservices et patrons SOLID",
            credits=6,
            semester="S1",
            max_capacity=60,
            current_enrolled_count=20,
            assigned_lecturer_id="ENS2026INF03",
            assigned_lecturer_name="Dr. Prince Manga",
            is_active=True,
        )

        self.cmm_record = CmmEvaluationRecord.objects.create(
            course=self.course,
            maturity_level=CmmMaturityLevel.LEVEL_3,
            kpa_requirements_score=85.0,
            kpa_architecture_score=90.0,
            kpa_code_quality_score=80.0,
            kpa_testing_ci_score=78.0,
            evaluator_name="Comité CMM",
        )

    def set_actor(self, role, user_id):
        self.client.credentials(
            HTTP_X_COURSE_ROLE=role,
            HTTP_X_COURSE_USER_ID=user_id,
        )

    def test_course_api_requires_development_actor_headers(self):
        self.client.credentials()

        response = self.client.post('/api/courses/', {}, format='json')

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    @override_settings(COURSE_DEV_ROLE_HEADERS=True, DEBUG=False)
    def test_development_actor_headers_are_disabled_outside_debug(self):
        response = self.client.get('/api/courses/FS-M1-INF4057/')

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    @override_settings(COURSE_DEV_ROLE_HEADERS=False, DEBUG=True)
    def test_development_actor_headers_are_disabled_by_default_configuration(self):
        response = self.client.get('/api/courses/FS-M1-INF4057/')

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_partial_or_invalid_development_actor_headers_are_rejected(self):
        self.client.credentials(HTTP_X_COURSE_ROLE='ADMIN')
        partial_response = self.client.get('/api/courses/')
        self.set_actor('UNKNOWN', 'USER-1')
        invalid_role_response = self.client.get('/api/courses/')

        self.assertEqual(partial_response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(invalid_role_response.status_code, status.HTTP_401_UNAUTHORIZED)

    @override_settings(GATEWAY_SHARED_SECRET='g' * 32, DEBUG=False)
    def test_gateway_identity_headers_require_shared_secret_and_are_accepted(self):
        response = self.client.get(
            '/api/courses/',
            HTTP_X_GATEWAY_SECRET='g' * 32,
            HTTP_X_COURSE_ROLE='ADMIN',
            HTTP_X_COURSE_USER_ID='ADMIN',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    @override_settings(GATEWAY_SHARED_SECRET='g' * 32, DEBUG=False)
    def test_gateway_accepts_enrollment_service_identity(self):
        self.client.credentials(
            HTTP_X_GATEWAY_SECRET='g' * 32,
            HTTP_X_COURSE_ROLE='ENROLLMENT_SERVICE',
            HTTP_X_COURSE_USER_ID='enrollment-service',
        )
        response = self.client.post(
            '/api/courses/FS-M1-INF4057/enrollments/',
            {'enrollmentId': 'ENR-GATEWAY'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['enrollmentStatus'], 'CONFIRMED')

    @override_settings(GATEWAY_SHARED_SECRET='g' * 32, DEBUG=False)
    def test_invalid_gateway_secret_is_rejected_even_with_development_headers(self):
        response = self.client.get(
            '/api/courses/',
            HTTP_X_GATEWAY_SECRET='wrong',
            HTTP_X_COURSE_ROLE='ADMIN',
            HTTP_X_COURSE_USER_ID='ADMIN',
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_health_check(self):
        self.client.credentials()
        response = self.client.get('/api/courses/health/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data.get('status'), 'UP')
        self.assertEqual(response.data.get('developer'), 'Lauren')

    def test_metadata_is_public(self):
        self.client.credentials()

        response = self.client.get('/api/courses/meta/options/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('semesters', response.data)
        self.assertIn('filieres', response.data)

    def test_metadata_returns_fs_filieres_and_informatique_specialties(self):
        undergraduate = self.client.get(
            '/api/courses/meta/options/?facultyCode=FS'
        )
        specialties = self.client.get(
            '/api/courses/meta/options/?facultyCode=FS&filiere=INFORMATIQUE'
        )

        self.assertEqual(
            undergraduate.data['filieres'],
            ['INFORMATIQUE', 'MATHEMATIQUE', 'PHYSIQUE'],
        )
        self.assertCountEqual(
            specialties.data['specialties'],
            [
                'Cybersécurité',
                'Data Science',
                "Système d'informations et génie logiciel",
                'Sécurité et Réseau',
                'Toutes les spécialités',
            ],
        )

    def test_create_course_for_all_informatics_specialties(self):
        response = self.client.post(
            '/api/courses/',
            data=urlencode({
                'facultyCode': 'FS',
                'academicLevel': 'M1',
                'code': 'INF6092',
                'title': 'Cours commun aux spécialités',
                'filiere': 'INFORMATIQUE',
                'specialty': 'Toutes les spécialités',
                'maxCapacity': 35,
            }),
            content_type='application/x-www-form-urlencoded',
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['filiere'], 'INFORMATIQUE')
        self.assertEqual(response.data['specialty'], 'Toutes les spécialités')

    def test_create_undergraduate_courses_without_specialty(self):
        for level, code in [('L1', 'INF1199'), ('L2', 'INF2199'), ('L3', 'INF3199')]:
            with self.subTest(level=level):
                response = self.client.post(
                    '/api/courses/',
                    data=urlencode({
                        'facultyCode': 'FS',
                        'academicLevel': level,
                        'code': code,
                        'title': 'Cours de licence sans spécialité',
                        'filiere': 'INFORMATIQUE',
                        'maxCapacity': 35,
                    }),
                    content_type='application/x-www-form-urlencoded',
                )

                self.assertEqual(response.status_code, status.HTTP_201_CREATED)
                self.assertEqual(response.data['academicLevel'], level)
                self.assertEqual(response.data['filiere'], 'INFORMATIQUE')
                self.assertEqual(response.data['specialty'], '')

    def test_student_can_read_course_catalog_details_and_cmm(self):
        self.set_actor('STUDENT', '26G00675')

        list_response = self.client.get('/api/courses/')
        detail_response = self.client.get('/api/courses/FS-M1-INF4057/')
        cmm_response = self.client.get('/api/courses/FS-M1-INF4057/performance-cmm/')

        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_response.status_code, status.HTTP_200_OK)
        self.assertEqual(cmm_response.status_code, status.HTTP_200_OK)

    def test_openapi_documents_actor_headers_and_public_endpoints(self):
        response = self.client.get('/api/courses/openapi.json')
        swagger_page = self.client.get('/swagger/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(swagger_page.status_code, status.HTTP_200_OK)
        self.assertIn('/api/courses/openapi.json', swagger_page.content.decode('utf-8'))
        self.assertEqual(
            response.json()['security'],
            [
                {'BearerAuth': []},
                {'CourseActorRole': [], 'CourseActorUserId': []},
            ],
        )
        self.assertIn(
            'X-Course-Role',
            [
                scheme.get('name')
                for scheme in response.json()['components']['securitySchemes'].values()
            ],
        )
        self.assertIn(
            'BearerAuth',
            response.json()['components']['securitySchemes'],
        )
        self.assertEqual(response.json()['paths']['/api/courses/health/']['get']['security'], [])
        self.assertEqual(response.json()['paths']['/api/courses/']['get']['security'], [])
        course_properties = response.json()['paths']['/api/courses/']['post'][
            'requestBody'
        ]['content']['application/json']['schema']['properties']
        self.assertNotIn('courseSignature', course_properties)
        create_content = response.json()['paths']['/api/courses/']['post'][
            'requestBody'
        ]['content']
        self.assertIn('application/x-www-form-urlencoded', create_content)
        create_properties = create_content['application/x-www-form-urlencoded'][
            'schema'
        ]['properties']
        specialty_enum = create_properties['specialty']['enum']
        self.assertIn('Toutes les spécialités', specialty_enum)
        self.assertIn('Cybersécurité', specialty_enum)
        self.assertEqual(
            create_properties['academicLevel']['enum'],
            ['L1', 'L2', 'L3', 'M1', 'M2', 'DOC'],
        )
        self.assertIn('FS', create_properties['facultyCode']['enum'])
        self.assertIn('INFORMATIQUE', create_properties['filiere']['enum'])
        self.assertCountEqual(
            create_properties['filiere']['enum'],
            ['', 'INFORMATIQUE', 'MATHEMATIQUE', 'PHYSIQUE'],
        )
        self.assertLess(
            list(create_properties).index('filiere'),
            list(create_properties).index('code'),
        )
        self.assertCountEqual(
            create_properties['room']['enum'],
            Classroom.objects.filter(is_active=True).values_list(
                'room_code',
                flat=True,
            ),
        )
        swagger_html = swagger_page.content.decode('utf-8')
        self.assertIn('const devAuthEnabled = true;', swagger_html)
        self.assertIn("request.headers['X-Course-Role'] = 'ADMIN'", swagger_html)
        self.assertIn('updateCourseCreateFields', swagger_html)
        self.assertIn('requestInterceptor', swagger_html)
        self.assertIn('prefixByFiliere', swagger_html)
        lecturer_parameters = response.json()['paths']['/api/courses/lecturers/']['get']['parameters']
        lecturer_parameter_names = [parameter['name'] for parameter in lecturer_parameters]
        self.assertIn('filiere', lecturer_parameter_names)
        self.assertNotIn('department', lecturer_parameter_names)
        paths = response.json()['paths']
        self.assertNotIn('post', paths['/api/courses/lecturers/'])
        self.assertIn('/api/courses/classrooms/', paths)
        self.assertIn('/api/courses/schedules/availability/', paths)
        self.assertIn('/api/courses/grades/me/', paths)
        self.assertIn('/api/courses/{signature}/grades/{studentId}/', paths)
        self.assertIn('/api/courses/{signature}/grades/', paths)

    @override_settings(DEBUG=False, COURSE_DEV_ROLE_HEADERS=True)
    def test_swagger_disables_development_actor_injection_outside_debug(self):
        response = self.client.get('/swagger/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn(
            'const devAuthEnabled = false;',
            response.content.decode('utf-8'),
        )

    def test_list_courses_with_filtering(self):
        self.client.credentials()
        response = self.client.get('/api/courses/?faculty=FS&level=M1')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(response.data['count'], 1)
        sigs = [c['courseSignature'] for c in response.data['results']]
        self.assertIn("FS-M1-INF4057", sigs)

    def test_get_course_detail(self):
        response = self.client.get('/api/courses/FS-M1-INF4057/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['courseSignature'], "FS-M1-INF4057")
        self.assertEqual(response.data['maxCapacity'], 60)
        self.assertEqual(response.data['availablePlaces'], 40)

    def test_capacity_endpoint_returns_occupied_and_available_places(self):
        response = self.client.get('/api/courses/FS-M1-INF4057/capacity/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['maxCapacity'], 60)
        self.assertEqual(response.data['occupiedPlaces'], 20)
        self.assertEqual(response.data['availablePlaces'], 40)
        self.assertFalse(response.data['isFull'])

    def test_enrollment_service_reserves_a_seat_and_retry_is_idempotent(self):
        self.set_actor('ENROLLMENT_SERVICE', 'enrollment-service')
        payload = {'enrollmentId': 'ENR-001'}

        first_response = self.client.post(
            '/api/courses/FS-M1-INF4057/enrollments/',
            payload,
            format='json',
        )
        retry_response = self.client.post(
            '/api/courses/FS-M1-INF4057/enrollments/',
            payload,
            format='json',
        )

        self.course.refresh_from_db()
        self.assertEqual(first_response.status_code, status.HTTP_200_OK)
        self.assertEqual(first_response.data['enrollmentStatus'], 'CONFIRMED')
        self.assertEqual(retry_response.data['enrollmentStatus'], 'CONFIRMED')
        self.assertEqual(self.course.current_enrolled_count, 21)
        self.assertEqual(CourseSeatReservation.objects.count(), 1)

    def test_full_course_returns_failed_without_incrementing_count(self):
        self.course.current_enrolled_count = self.course.max_capacity
        self.course.save(update_fields=['current_enrolled_count'])
        self.set_actor('ENROLLMENT_SERVICE', 'enrollment-service')

        response = self.client.post(
            '/api/courses/FS-M1-INF4057/enrollments/',
            {'enrollmentId': 'ENR-FULL'},
            format='json',
        )

        self.course.refresh_from_db()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['enrollmentStatus'], 'FAILED')
        self.assertEqual(response.data['reason'], 'COURSE_FULL')
        self.assertEqual(self.course.current_enrolled_count, self.course.max_capacity)

    def test_enrollment_seat_release_decrements_once_and_is_idempotent(self):
        self.set_actor('ENROLLMENT_SERVICE', 'enrollment-service')
        self.client.post(
            '/api/courses/FS-M1-INF4057/enrollments/',
            {'enrollmentId': 'ENR-RELEASE'},
            format='json',
        )
        url = '/api/courses/FS-M1-INF4057/enrollments/ENR-RELEASE/'

        first_release = self.client.delete(url)
        retry_release = self.client.delete(url)

        self.course.refresh_from_db()
        self.assertEqual(first_release.status_code, status.HTTP_200_OK)
        self.assertEqual(first_release.data['enrollmentStatus'], 'RELEASED')
        self.assertEqual(retry_release.status_code, status.HTTP_200_OK)
        self.assertEqual(self.course.current_enrolled_count, 20)
        self.assertEqual(CourseSeatReservation.objects.get().status, 'RELEASED')

    def test_enrollment_reservation_is_only_allowed_to_enrollment_service(self):
        self.set_actor('STUDENT', '26G00675')

        response = self.client.post(
            '/api/courses/FS-M1-INF4057/enrollments/',
            {'enrollmentId': 'ENR-002'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.course.current_enrolled_count, 20)

    @patch('course_app.student_client.requests.get')
    def test_assigned_lecturer_records_weighted_student_grades(self, get_student):
        self.course.has_practical_score = True
        self.course.save(update_fields=['has_practical_score'])
        self.set_actor('LECTURER', 'ENS2026INF03')
        get_student.return_value.status_code = status.HTTP_200_OK
        get_student.return_value.json.return_value = {
            'id': 'student-123',
            'matriculationNumber': '26G00675',
        }

        response = self.client.put(
            '/api/courses/FS-M1-INF4057/grades/student-123/',
            {
                'continuousAssessmentScore': 15,
                'practicalScore': 10,
                'examScore': 18,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['studentId'], 'student-123')
        self.assertEqual(response.data['finalGrade'], '15.50')
        self.assertEqual(response.data['letterGrade'], 'B')
        self.assertTrue(response.data['passStatus'])
        get_student.assert_called_once()

    @patch('course_app.student_client.requests.get')
    def test_updating_student_grades_does_not_create_duplicate_records(self, get_student):
        self.set_actor('LECTURER', 'ENS2026INF03')
        get_student.return_value.status_code = status.HTTP_200_OK
        get_student.return_value.json.return_value = {'id': 'student-789'}
        url = '/api/courses/FS-M1-INF4057/grades/student-789/'

        first_response = self.client.put(
            url,
            {'continuousAssessmentScore': 10, 'examScore': 12},
            format='json',
        )
        update_response = self.client.put(
            url,
            {'continuousAssessmentScore': 15, 'examScore': 16},
            format='json',
        )

        self.assertEqual(first_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(update_response.status_code, status.HTTP_200_OK)
        self.assertEqual(update_response.data['finalGrade'], '15.60')
        self.assertEqual(CoursePerformanceRecord.objects.count(), 1)

    @patch('course_app.student_client.requests.get')
    def test_course_without_practical_uses_reweighted_grades(self, get_student):
        self.set_actor('LECTURER', 'ENS2026INF03')
        get_student.return_value.status_code = status.HTTP_200_OK
        get_student.return_value.json.return_value = {'id': 'student-456'}

        response = self.client.put(
            '/api/courses/FS-M1-INF4057/grades/student-456/',
            {
                'continuousAssessmentScore': 10,
                'examScore': 15,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['finalGrade'], '13.00')
        self.assertEqual(response.data['practicalScore'], None)
        self.assertTrue(response.data['passStatus'])

    @patch('course_app.student_client.requests.get')
    def test_student_dashboard_returns_only_authenticated_students_grades(self, get_student):
        CoursePerformanceRecord.objects.create(
            course=self.course,
            student_id='student-123',
            continuous_assessment_score=12,
            exam_score=16,
        )
        CoursePerformanceRecord.objects.create(
            course=self.course,
            student_id='student-other',
            continuous_assessment_score=18,
            exam_score=19,
        )
        self.set_actor('STUDENT', '26G00675')
        get_student.return_value.status_code = status.HTTP_200_OK
        get_student.return_value.json.return_value = {
            'data': {'id': 'student-123'},
        }

        response = self.client.get('/api/courses/grades/me/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['studentId'], 'student-123')
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['studentId'], 'student-123')
        self.assertEqual(
            get_student.call_args.args[0],
            'http://10.123.36.183:8080/api/students/by-matricule/26G00675',
        )

    @patch('course_app.student_client.requests.get')
    def test_student_dashboard_forwards_token_to_student_service_me_endpoint(self, get_student):
        self.set_actor('STUDENT', '26G00675')
        self.client.credentials(
            HTTP_X_COURSE_ROLE='STUDENT',
            HTTP_X_COURSE_USER_ID='26G00675',
            HTTP_AUTHORIZATION='Bearer test-student-token',
        )
        get_student.return_value.status_code = status.HTTP_200_OK
        get_student.return_value.json.return_value = {'id': 'student-123'}

        response = self.client.get('/api/courses/grades/me/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            get_student.call_args.args[0],
            'http://10.123.36.183:8080/api/students/me',
        )
        self.assertEqual(
            get_student.call_args.kwargs['headers']['Authorization'],
            'Bearer test-student-token',
        )

    @patch('course_app.student_client.requests.get')
    def test_grade_entry_rejects_student_missing_from_student_service(self, get_student):
        self.set_actor('LECTURER', 'ENS2026INF03')
        get_student.return_value.status_code = status.HTTP_404_NOT_FOUND

        response = self.client.put(
            '/api/courses/FS-M1-INF4057/grades/unknown-student/',
            {
                'continuousAssessmentScore': 12,
                'examScore': 13,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(CoursePerformanceRecord.objects.exists())

    @patch('course_app.student_client.requests.get')
    def test_grade_entry_requires_practical_score_when_course_has_practical(self, get_student):
        self.course.has_practical_score = True
        self.course.save(update_fields=['has_practical_score'])
        self.set_actor('LECTURER', 'ENS2026INF03')

        response = self.client.put(
            '/api/courses/FS-M1-INF4057/grades/student-123/',
            {
                'continuousAssessmentScore': 12,
                'examScore': 13,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        get_student.assert_not_called()
        self.assertFalse(CoursePerformanceRecord.objects.exists())

    @patch('course_app.student_client.requests.get')
    def test_only_assigned_lecturer_or_admin_can_submit_course_grades(self, get_student):
        self.set_actor('LECTURER', 'ENS2026INF01')

        response = self.client.put(
            '/api/courses/FS-M1-INF4057/grades/student-123/',
            {
                'continuousAssessmentScore': 12,
                'examScore': 13,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        get_student.assert_not_called()
        self.assertFalse(CoursePerformanceRecord.objects.exists())

    def test_create_course_success(self):
        payload = {
            "facultyCode": "FET",
            "academicLevel": "L3",
            "code": "CEG3200",
            "title": "Cloud Computing and Docker",
            "maxCapacity": 40,
            "credits": 4,
            "semester": "S2",
        }
        with self.assertLogs('course_app.api', level='INFO') as api_logs:
            response = self.client.post('/api/courses/', payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['courseSignature'], "FET-L3-CEG3200")
        log_output = '\n'.join(api_logs.output)
        self.assertIn('POST /api/courses/ -> 201', log_output)
        self.assertIn('"courseSignature": "FET-L3-CEG3200"', log_output)
        self.assertIn('"title": "Cloud Computing and Docker"', log_output)

        # Vérifier que l'événement a bien été stocké dans l'outbox
        event = OutboxEvent.objects.filter(
            event_type='CourseCreated',
            payload__courseSignature="FET-L3-CEG3200"
        ).first()
        self.assertIsNotNone(event)
        self.assertEqual(event.status, 'PENDING')

    def test_fs_course_infers_filiere_from_code_and_validates_specialty(self):
        payload = {
            "facultyCode": "FS",
            "academicLevel": "M1",
            "code": "INF6091",
            "title": "Cours de spécialité",
            "maxCapacity": 35,
        }
        missing_filiere = self.client.post(
            '/api/courses/',
            payload,
            format='json',
        )
        payload['filiere'] = 'MATHEMATIQUE'
        mismatched_filiere = self.client.post(
            '/api/courses/',
            payload,
            format='json',
        )
        payload['filiere'] = 'INFORMATIQUE'
        payload['specialty'] = 'Data Science'
        valid_filiere = self.client.post(
            '/api/courses/',
            payload,
            format='json',
        )

        self.assertEqual(missing_filiere.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(mismatched_filiere.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(valid_filiere.status_code, status.HTTP_201_CREATED)
        self.assertEqual(valid_filiere.data['filiere'], 'INFORMATIQUE')
        self.assertEqual(valid_filiere.data['specialty'], 'Data Science')

    def test_create_course_rejects_client_provided_signature(self):
        response = self.client.post(
            '/api/courses/',
            {
                "facultyCode": "FET",
                "academicLevel": "L3",
                "code": "CEG3201",
                "title": "Réseaux avancés",
                "maxCapacity": 40,
                "courseSignature": "CUSTOM-SIGNATURE",
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('courseSignature', response.data)
        self.assertFalse(Course.objects.filter(code='CEG3201').exists())

    def test_create_course_duplicate_rejected(self):
        payload = {
            "facultyCode": "FS",
            "academicLevel": "M1",
            "filiere": "INFORMATIQUE",
            "specialty": "Système d'informations et génie logiciel",
            "code": "INF4057",
            "title": "Doublon",
            "maxCapacity": 60,
        }
        response = self.client.post('/api/courses/', payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_student_cannot_create_or_assign_courses_or_manage_lecturers(self):
        self.set_actor('STUDENT', '26G00675')
        course_payload = {
            "facultyCode": "FET",
            "academicLevel": "L3",
            "code": "CEG3200",
            "title": "Cloud Computing",
            "maxCapacity": 40,
        }

        create_response = self.client.post('/api/courses/', course_payload, format='json')
        assign_response = self.client.put(
            '/api/courses/FS-M1-INF4057/assign-lecturer/ENS2026INF01/'
        )
        lecturers_response = self.client.get('/api/courses/lecturers/')

        self.assertEqual(create_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(assign_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(lecturers_response.status_code, status.HTTP_403_FORBIDDEN)

    def test_lecturer_can_only_list_and_view_assigned_courses(self):
        other_course = Course.objects.create(
            faculty_code="FS",
            academic_level="M2",
            course_signature="FS-M2-INF4058",
            code="INF4058",
            title="Autre cours",
            credits=4,
            semester="S2",
            max_capacity=30,
            assigned_lecturer_id="ENS2026INF01",
            assigned_lecturer_name="Dr. Valery Monkam",
            is_active=True,
        )
        self.set_actor('LECTURER', 'ENS2026INF03')

        list_response = self.client.get('/api/courses/?lecturerId=ENS2026INF01')
        own_detail = self.client.get('/api/courses/FS-M1-INF4057/')
        other_detail = self.client.get(f'/api/courses/{other_course.course_signature}/')
        own_cmm = self.client.get('/api/courses/FS-M1-INF4057/performance-cmm/')
        other_cmm = self.client.get(
            f'/api/courses/{other_course.course_signature}/performance-cmm/'
        )

        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [course['courseSignature'] for course in list_response.data['results']],
            ['FS-M1-INF4057'],
        )
        self.assertEqual(own_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(other_detail.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(own_cmm.status_code, status.HTTP_200_OK)
        self.assertEqual(other_cmm.status_code, status.HTTP_403_FORBIDDEN)

    def test_lecturer_can_submit_cmm_only_for_assigned_course(self):
        other_course = Course.objects.create(
            faculty_code="FS",
            academic_level="M2",
            course_signature="FS-M2-INF4058",
            code="INF4058",
            title="Autre cours",
            credits=4,
            semester="S2",
            max_capacity=30,
            assigned_lecturer_id="ENS2026INF01",
            assigned_lecturer_name="Dr. Valery Monkam",
            is_active=True,
        )
        self.set_actor('LECTURER', 'ENS2026INF03')
        payload = {"maturityLevel": 4}

        own_response = self.client.post(
            '/api/courses/FS-M1-INF4057/cmm-metrics/',
            payload,
            format='json',
        )
        other_response = self.client.post(
            f'/api/courses/{other_course.course_signature}/cmm-metrics/',
            payload,
            format='json',
        )

        self.assertEqual(own_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(other_response.status_code, status.HTTP_403_FORBIDDEN)

    def test_student_cannot_submit_cmm_metrics(self):
        self.set_actor('STUDENT', '26G00675')

        response = self.client.post(
            '/api/courses/FS-M1-INF4057/cmm-metrics/',
            {"maturityLevel": 4},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    @patch('course_app.views.requests.get')
    def test_assign_lecturer(self, get_lecturer):
        get_lecturer.return_value.status_code = 200
        get_lecturer.return_value.json.return_value = {
            "fullName": "Dr. Valery Monkam",
        }
        url = '/api/courses/FS-M1-INF4057/assign-lecturer/ENS2026INF01/'
        payload = {
            "lecturerName": "Ancien nom saisi manuellement"
        }
        response = self.client.put(url, payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.course.refresh_from_db()
        self.assertEqual(self.course.assigned_lecturer_id, "ENS2026INF01")
        self.assertEqual(self.course.assigned_lecturer_name, "Dr. Valery Monkam")

        # Vérifier l'enregistrement de l'événement dans l'Outbox
        event = OutboxEvent.objects.filter(
            event_type='CourseAssignedToLecturer',
            payload__lecturerId="ENS2026INF01"
        ).first()
        self.assertIsNotNone(event)
        self.assertEqual(event.status, 'PENDING')
        get_lecturer.assert_called_once()

    @patch('course_app.views.requests.get')
    def test_assign_lecturer_forwards_authorization_to_lecturer_service(
        self,
        get_lecturer,
    ):
        get_lecturer.return_value.status_code = 200
        get_lecturer.return_value.json.return_value = {
            "fullName": "Dr. Valery Monkam",
        }
        self.client.credentials(
            HTTP_X_COURSE_ROLE='ADMIN',
            HTTP_X_COURSE_USER_ID='ADMIN',
            HTTP_AUTHORIZATION='Bearer test-admin-token',
        )

        response = self.client.put(
            '/api/courses/FS-M1-INF4057/assign-lecturer/ENS2026INF01/',
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            get_lecturer.call_args.kwargs['headers']['Authorization'],
            'Bearer test-admin-token',
        )
        self.assertEqual(
            get_lecturer.call_args.kwargs['headers']['X-User-Id'],
            'auth-user-03',
        )
        self.assertEqual(
            get_lecturer.call_args.kwargs['headers']['authUserId'],
            'auth-user-03',
        )
        self.assertEqual(
            get_lecturer.call_args.kwargs['headers']['X-User-Role'],
            'ADMIN',
        )

    @override_settings(
        DEBUG=False,
        COURSE_DEV_ROLE_HEADERS=False,
        GATEWAY_SHARED_SECRET='g' * 32,
    )
    @patch('course_app.views.requests.get')
    def test_assignment_does_not_forward_dev_auth_user_id_in_production(
        self,
        get_lecturer,
    ):
        get_lecturer.return_value.status_code = 200
        get_lecturer.return_value.json.return_value = {
            "fullName": "Dr. Valery Monkam",
        }
        self.client.credentials(
            HTTP_X_GATEWAY_SECRET='g' * 32,
            HTTP_X_COURSE_ROLE='ADMIN',
            HTTP_X_COURSE_USER_ID='gateway-admin',
        )

        response = self.client.put(
            '/api/courses/FS-M1-INF4057/assign-lecturer/ENS2026INF01/',
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        headers = get_lecturer.call_args.kwargs['headers']
        self.assertEqual(headers['X-User-Id'], 'gateway-admin')
        self.assertEqual(headers['X-User-Role'], 'ADMIN')
        self.assertNotIn('authUserId', headers)

    def test_assign_lecturer_requires_lecturer_id_in_path(self):
        response = self.client.put(
            '/api/courses/FS-M1-INF4057/assign-lecturer/',
            {'lecturerId': 'ENS2026INF01'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    @patch('course_app.views.requests.get')
    def test_assignment_requires_lecturer_service_confirmation(self, get_lecturer):
        get_lecturer.return_value.status_code = 404

        response = self.client.put(
            '/api/courses/FS-M1-INF4057/assign-lecturer/ENS2026INF01/'
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.course.refresh_from_db()
        self.assertEqual(self.course.assigned_lecturer_id, 'ENS2026INF03')

    @override_settings(
        LECTURER_SERVICE_URL='http://lecturer.test/api/lecturers',
    )
    @patch('course_app.views.requests.get')
    def test_debug_assignment_falls_back_to_matching_lecturer_me_profile(
        self,
        get_lecturer,
    ):
        lookup_response = Mock(status_code=404)
        me_response = Mock(status_code=200)
        me_response.json.return_value = {
            'lecturerId': 'ENS2026INF01',
            'firstName': 'Jean',
            'lastName': 'Mbarga',
            'employmentStatus': 'ACTIVE',
        }
        get_lecturer.side_effect = [lookup_response, me_response]

        response = self.client.put(
            '/api/courses/FS-M1-INF4057/assign-lecturer/ENS2026INF01/',
            {'lecturerName': 'Dr. Prince Manga'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.course.refresh_from_db()
        self.assertEqual(self.course.assigned_lecturer_name, 'Jean Mbarga')
        self.assertEqual(
            get_lecturer.call_args_list[1].args[0],
            'http://lecturer.test/api/lecturers/me',
        )
        self.assertEqual(
            get_lecturer.call_args_list[1].kwargs['headers']['authUserId'],
            'auth-user-03',
        )

    @patch('course_app.views.requests.get')
    def test_debug_me_fallback_rejects_a_different_lecturer_id(
        self,
        get_lecturer,
    ):
        lookup_response = Mock(status_code=404)
        me_response = Mock(status_code=200)
        me_response.json.return_value = {
            'lecturerId': 'ENS2026INF01',
            'firstName': 'Jean',
            'lastName': 'Mbarga',
            'employmentStatus': 'ACTIVE',
        }
        get_lecturer.side_effect = [lookup_response, me_response]

        response = self.client.put(
            '/api/courses/FS-M1-INF4057/assign-lecturer/ENS2026INF99/'
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.course.refresh_from_db()
        self.assertEqual(self.course.assigned_lecturer_id, 'ENS2026INF03')

    def test_assign_unregistered_lecturer_is_rejected(self):
        with patch(
            'course_app.views.requests.get',
            side_effect=requests.ConnectionError('Lecturer service offline'),
        ):
            response = self.client.put(
                '/api/courses/FS-M1-INF4057/assign-lecturer/ENS2026INF99/'
            )

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertIn('inaccessible directement', response.data['message'])
        self.course.refresh_from_db()
        self.assertEqual(self.course.assigned_lecturer_id, "ENS2026INF03")

    @patch('course_app.views.requests.get')
    def test_assignment_uses_lecturer_service_not_inactive_course_db_copy(
        self,
        get_lecturer,
    ):
        Lecturer.objects.create(
            lecturer_id="ENS2026INF98",
            full_name="Enseignant désactivé",
            is_active=False,
        )
        get_lecturer.return_value.status_code = 200
        get_lecturer.return_value.json.return_value = {
            "fullName": "Enseignant actif dans Lecturer",
        }

        response = self.client.put(
            '/api/courses/FS-M1-INF4057/assign-lecturer/ENS2026INF98/'
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.course.refresh_from_db()
        self.assertEqual(self.course.assigned_lecturer_id, "ENS2026INF98")
        self.assertEqual(
            self.course.assigned_lecturer_name,
            "Enseignant actif dans Lecturer",
        )

    def test_get_performance_cmm(self):
        response = self.client.get('/api/courses/FS-M1-INF4057/performance-cmm/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['courseSignature'], "FS-M1-INF4057")
        self.assertEqual(response.data['maturityLevel'], 3)
        self.assertIn('kpaBreakdown', response.data)
        self.assertEqual(response.data['kpaBreakdown']['softwareArchitecture'], 90.0)

    def test_submit_cmm_metrics(self):
        payload = {
            "maturityLevel": 4,
            "kpaRequirementsScore": 92.0,
            "kpaArchitectureScore": 95.0,
            "kpaCodeQualityScore": 89.0,
            "kpaTestingCiScore": 91.0,
            "evaluatorName": "Auditeur CMM Externe",
            "rubricMetrics": {
                "quantitativeManagement": 93
            }
        }
        response = self.client.post('/api/courses/FS-M1-INF4057/cmm-metrics/', payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['maturityLevel'], 4)
        self.assertNotIn('averageGrade', response.data)
        self.assertNotIn('passRate', response.data)

        # Vérifier rafraîchissement
        resp_perf = self.client.get('/api/courses/FS-M1-INF4057/performance-cmm/')
        self.assertEqual(resp_perf.data['maturityLevel'], 4)
        self.assertNotIn('averageGrade', resp_perf.data)
        self.assertNotIn('passRate', resp_perf.data)

    def test_submit_cmm_metrics_rejects_academic_results(self):
        response = self.client.post(
            '/api/courses/FS-M1-INF4057/cmm-metrics/',
            {
                "maturityLevel": 4,
                "averageGrade": 16.0,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('grades/', response.data['detail'])

    def test_submit_cmm_metrics_rejects_grade_components(self):
        response = self.client.post(
            '/api/courses/FS-M1-INF4057/cmm-metrics/',
            {
                "maturityLevel": 4,
                "continuousAssessmentScore": 16,
                "examScore": 18,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('grades/', response.data['detail'])

    @patch('course_app.views.requests.get')
    def test_lecturer_list_proxies_to_lecturer_service(self, get_lecturers):
        remote_lecturers = [{
            'lecturerId': 'ENS2026INF05',
            'fullName': 'Enseignant Lecturer',
        }]
        get_lecturers.return_value.status_code = status.HTTP_200_OK
        get_lecturers.return_value.json.return_value = remote_lecturers

        response = self.client.get('/api/courses/lecturers/')
        create_response = self.client.post(
            '/api/courses/lecturers/',
            {
                'lecturerId': 'ENS2026INF05',
                'fullName': 'Enseignant Exemple',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, remote_lecturers)
        self.assertTrue(
            get_lecturers.call_args.args[0].endswith('/api/lecturers/colleagues')
        )
        self.assertEqual(
            get_lecturers.call_args.kwargs['headers']['Accept'],
            'application/json',
        )
        self.assertEqual(
            get_lecturers.call_args.kwargs['headers']['X-User-Id'],
            'auth-user-03',
        )
        self.assertEqual(
            get_lecturers.call_args.kwargs['headers']['authUserId'],
            'auth-user-03',
        )
        self.assertEqual(
            get_lecturers.call_args.kwargs['headers']['X-User-Role'],
            'ADMIN',
        )
        self.assertEqual(create_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(Lecturer.objects.count(), 2)

    def test_legacy_lecturer_matricule_is_rejected_by_assignment_api(self):
        response = self.client.put(
            '/api/courses/FS-M1-INF4057/assign-lecturer/LEC-TEST-01/'
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    @patch('course_app.views.requests.get')
    def test_lecturer_list_forwards_filters_to_lecturer_service(
        self,
        get_lecturers,
    ):
        remote_lecturers = [{
            'lecturerId': 'ENS2026INF05',
            'fullName': 'Enseignant Lecturer',
            'filiere': 'INFORMATIQUE',
        }]
        get_lecturers.return_value.status_code = status.HTTP_200_OK
        get_lecturers.return_value.json.return_value = remote_lecturers

        response = self.client.get('/api/courses/lecturers/?filiere=informatique')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, remote_lecturers)
        self.assertEqual(
            get_lecturers.call_args.kwargs['params']['filiere'],
            'informatique',
        )

    @patch('course_app.views.requests.get')
    def test_lecturer_list_ignores_local_inactive_records(self, get_lecturers):
        Lecturer.objects.create(
            lecturer_id="ENS2026INF98",
            full_name="Enseignant désactivé",
            is_active=False,
        )
        remote_lecturers = [{
            'lecturerId': 'ENS2026INF98',
            'fullName': 'Enseignant actif dans Lecturer',
        }]
        get_lecturers.return_value.status_code = status.HTTP_200_OK
        get_lecturers.return_value.json.return_value = remote_lecturers

        response = self.client.get('/api/courses/lecturers/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, remote_lecturers)

    def test_metadata_ignores_legacy_course_db_lecturer_filiere(self):
        Lecturer.objects.create(
            lecturer_id="ENS2026SD01",
            full_name="Enseignant historique",
            filiere="Systèmes Distribués",
            faculty_code="FET",
        )

        response = self.client.get(
            '/api/courses/meta/options/?facultyCode=FET'
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['filieres'], [])

    def test_classroom_catalog_returns_database_inventory(self):
        response = self.client.get('/api/courses/classrooms/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        room_codes = [item['roomCode'] for item in response.data]
        self.assertEqual(len(room_codes), 25)
        self.assertIn('S001', room_codes)
        self.assertIn('S008', room_codes)
        self.assertIn('S101', room_codes)
        self.assertIn('S111', room_codes)
        amphitheater = next(
            item for item in response.data if item['roomCode'] == '300'
        )
        self.assertEqual(amphitheater['roomType'], 'AMPHITHEATER')

    @patch('course_app.views.EnrollmentServiceClient.get_active_students')
    def test_schedule_availability_blocks_only_overlapping_student_rosters(
        self,
        get_active_students,
    ):
        same_students_course = Course.objects.create(
            faculty_code='FS',
            academic_level='M1',
            course_signature='FS-M1-INF4058',
            code='INF4058',
            title='Cours du même groupe',
            credits=4,
            semester='S1',
            max_capacity=30,
        )
        different_students_course = Course.objects.create(
            faculty_code='FET',
            academic_level='L3',
            course_signature='FET-L3-CEG3200',
            code='CEG3200',
            title='Cours d’un autre groupe',
            credits=4,
            semester='S1',
            max_capacity=30,
        )
        CourseSession.objects.create(
            course=same_students_course,
            session_number=1,
            session_date='2026-12-10',
            start_time='07:05',
            end_time='09:55',
            room='S001',
        )
        CourseSession.objects.create(
            course=different_students_course,
            session_number=1,
            session_date='2026-12-10',
            start_time='10:05',
            end_time='12:55',
            room='S001',
        )
        get_active_students.side_effect = [
            [{'student_id': 'student-123'}],
            [{'student_id': 'student-other'}],
            [{'student_id': 'student-123'}],
        ]

        response = self.client.get(
            '/api/courses/schedules/availability/',
            {
                'courseSignature': self.course.course_signature,
                'date': '2026-12-10',
            },
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['policy']['sessionMinutes'], 170)
        self.assertEqual(response.data['policy']['breakMinutes'], 10)
        self.assertEqual(
            response.data['results'],
            [
                {'startTime': '10:05', 'endTime': '12:55'},
                {'startTime': '13:05', 'endTime': '15:55'},
                {'startTime': '16:05', 'endTime': '18:55'},
            ],
        )
        self.assertEqual(get_active_students.call_count, 3)

    def test_session_requires_catalog_room_and_configured_time_slot(self):
        unknown_room = self.client.post(
            '/api/courses/FS-M1-INF4057/sessions/',
            {
                'sessionDate': '2026-12-10',
                'startTime': '07:05:00',
                'endTime': '09:55:00',
                'room': 'Amphi A',
            },
            format='json',
        )
        invalid_slot = self.client.post(
            '/api/courses/FS-M1-INF4057/sessions/',
            {
                'sessionDate': '2026-12-10',
                'startTime': '08:00:00',
                'endTime': '10:00:00',
                'room': 'S001',
            },
            format='json',
        )

        self.assertEqual(unknown_room.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(invalid_slot.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(CourseSession.objects.count(), 0)

    def test_course_schedule_can_be_updated_and_sessions_validated(self):
        invalid_filiere = self.client.patch(
            '/api/courses/FS-M1-INF4057/',
            {'filiere': 'Génie Logiciel'},
            format='json',
        )
        update_response = self.client.patch(
            '/api/courses/FS-M1-INF4057/',
            {
                'filiere': 'INFORMATIQUE',
                'specialty': "Système d'informations et génie logiciel",
                'room': '300',
                'schedule': 'Jeudi 07:05-09:55',
                'totalSessions': 2,
            },
            format='json',
        )
        self.assertEqual(
            invalid_filiere.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        session_response = self.client.post(
            '/api/courses/FS-M1-INF4057/sessions/',
            {
                'sessionDate': '2026-12-10',
                'startTime': '07:05:00',
                'endTime': '09:55:00',
                'room': '300',
            },
            format='json',
        )
        self.set_actor('LECTURER', 'ENS2026INF03')
        validate_response = self.client.post(
            f"/api/courses/FS-M1-INF4057/sessions/{session_response.data['id']}/validate/"
        )
        self.set_actor('ADMIN', 'ADMIN')
        invalid_capacity = self.client.patch(
            '/api/courses/FS-M1-INF4057/',
            {'maxCapacity': 10},
            format='json',
        )

        self.course.refresh_from_db()
        self.assertEqual(update_response.status_code, status.HTTP_200_OK)
        self.assertEqual(update_response.data['room'], '300')
        self.assertEqual(session_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(session_response.data['sessionNumber'], 1)
        self.assertEqual(validate_response.status_code, status.HTTP_200_OK)
        self.assertEqual(validate_response.data['status'], 'COMPLETED')
        self.assertEqual(validate_response.data['validatedBy'], 'ENS2026INF03')
        self.assertEqual(invalid_capacity.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.course.total_sessions, 2)

    @patch('course_app.student_client.requests.get')
    @patch('course_app.views.EnrollmentServiceClient.get_active_students')
    def test_course_roster_uses_enrollment_ids_and_student_profiles(
        self,
        get_enrollments,
        get_student,
    ):
        get_enrollments.return_value = [{
            'student_id': 'student-123',
            'enrollment_status': 'ACTIVE',
        }]
        student_response = Mock(status_code=status.HTTP_200_OK)
        student_response.json.return_value = {
            'id': 'student-123',
            'matriculationNumber': '26G00675',
            'firstName': 'Amina',
            'lastName': 'Talla',
            'email': 'amina@example.test',
        }
        get_student.return_value = student_response

        response = self.client.get('/api/courses/FS-M1-INF4057/students/')
        csv_response = self.client.get(
            '/api/courses/FS-M1-INF4057/students/export.csv'
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['matricule'], '26G00675')
        self.assertEqual(response.data['results'][0]['fullName'], 'Amina Talla')
        self.assertEqual(csv_response.status_code, status.HTTP_200_OK)
        self.assertTrue(csv_response['Content-Type'].startswith('text/csv'))
        self.assertIn('26G00675', csv_response.content.decode('utf-8'))

    def test_student_performance_returns_credit_weighted_mgp(self):
        CoursePerformanceRecord.objects.create(
            course=self.course,
            student_id='student-123',
            continuous_assessment_score=10,
            exam_score=15,
        )
        second_course = Course.objects.create(
            faculty_code='FS',
            academic_level='M1',
            course_signature='FS-M1-INF4058',
            code='INF4058',
            title='Cours complémentaire',
            credits=4,
            max_capacity=30,
        )
        CoursePerformanceRecord.objects.create(
            course=second_course,
            student_id='student-123',
            continuous_assessment_score=18,
            exam_score=18,
        )

        response = self.client.get(
            '/api/courses/students/student-123/performance/'
        )
        semester_response = self.client.get(
            '/api/courses/students/student-123/performance/?semester=S2'
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['mgp'], '15.00')
        self.assertEqual(response.data['totalCredits'], 10)
        self.assertEqual(response.data['courseCount'], 2)
        self.assertEqual(semester_response.status_code, status.HTTP_200_OK)
        self.assertIsNone(semester_response.data['mgp'])
        self.assertEqual(semester_response.data['semester'], 'S2')

    def test_transcript_endpoint_returns_filtered_pdf(self):
        self.course.filiere = 'INFORMATIQUE'
        self.course.specialty = "Système d'informations et génie logiciel"
        self.course.save(update_fields=['filiere', 'specialty'])
        CoursePerformanceRecord.objects.create(
            course=self.course,
            student_id='student-123',
            continuous_assessment_score=15,
            practical_score=14,
            exam_score=16,
        )

        response = self.client.get(
            '/api/courses/results/pv/',
            {
                'faculty': 'FS',
                'level': 'M1',
                'filiere': 'INFORMATIQUE',
                'semester': 'S1',
            },
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF-'))

    @patch('course_app.student_client.requests.get')
    def test_grade_entry_accepts_cc_tp_sn_aliases(self, get_student):
        self.course.has_practical_score = True
        self.course.save(update_fields=['has_practical_score'])
        self.set_actor('LECTURER', 'ENS2026INF03')
        get_student.return_value.status_code = status.HTTP_200_OK
        get_student.return_value.json.return_value = {'id': 'student-123'}

        response = self.client.put(
            '/api/courses/FS-M1-INF4057/grades/student-123/',
            {'CC': 15, 'TP': 10, 'SN': 18},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['finalGrade'], '15.50')

    def test_openapi_documents_new_course_capabilities(self):
        response = self.client.get('/api/courses/openapi.json')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        paths = response.json()['paths']
        self.assertIn('/api/courses/{signature}/sessions/', paths)
        self.assertEqual(
            set(paths['/api/courses/{signature}/']),
            {'get', 'patch'},
        )
        self.assertEqual(
            set(paths['/api/courses/{signature}/sessions/{sessionId}/']),
            {'get', 'patch'},
        )
        self.assertIn('/api/courses/{signature}/sessions/{sessionId}/validate/', paths)
        self.assertIn('/api/courses/{signature}/students/export.csv', paths)
        self.assertIn('/api/courses/{signature}/enrollments/{enrollmentId}/', paths)
        self.assertNotIn('/api/courses/{signature}/assign-lecturer/', paths)
        self.assertIn(
            'put',
            paths['/api/courses/{signature}/assign-lecturer/{lecturerId}/'],
        )
        self.assertNotIn(
            'requestBody',
            paths['/api/courses/{signature}/assign-lecturer/{lecturerId}/']['put'],
        )
        self.assertIn('/api/courses/grades/me/performance/', paths)
        self.assertIn('/api/courses/results/pv/', paths)
        self.assertEqual(
            set(paths['/api/courses/{signature}/capacity/']['get']['responses']),
            {'200', '404'},
        )
