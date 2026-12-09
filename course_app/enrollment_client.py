"""HTTP client for active enrollment IDs belonging to a course."""

import logging
from urllib.parse import quote

import requests
from django.conf import settings
from rest_framework import status
from rest_framework.exceptions import APIException


logger = logging.getLogger(__name__)


class EnrollmentServiceUnavailable(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "Le service Enrollment est momentanément indisponible."
    default_code = "enrollment_service_unavailable"


class EnrollmentServiceClient:
    def get_active_students(self, course_signature, request=None):
        url = (
            f"{settings.ENROLLMENT_SERVICE_URL.rstrip('/')}/courses/"
            f"{quote(course_signature, safe='')}/students"
        )
        headers = {}
        authorization = request.headers.get('Authorization') if request else None
        if authorization:
            headers['Authorization'] = authorization
        try:
            response = requests.get(
                url,
                headers=headers,
                timeout=settings.STUDENT_SERVICE_TIMEOUT,
            )
        except requests.RequestException as error:
            logger.warning("Enrollment Service request failed: %s", error)
            raise EnrollmentServiceUnavailable()

        if response.status_code != status.HTTP_200_OK:
            logger.error(
                "Enrollment Service returned HTTP %s for %s",
                response.status_code,
                url,
            )
            raise EnrollmentServiceUnavailable(
                f"Enrollment Service a retourné le statut HTTP {response.status_code}."
            )

        try:
            payload = response.json()
        except ValueError:
            logger.error("Enrollment Service returned invalid JSON for %s", url)
            raise EnrollmentServiceUnavailable(
                "Enrollment Service a retourné une réponse JSON invalide."
            )

        if isinstance(payload, dict) and isinstance(payload.get('data'), (dict, list)):
            payload = payload['data']
        if isinstance(payload, dict):
            for key in ('students', 'studentIds', 'student_ids', 'results'):
                if key in payload:
                    payload = payload[key]
                    break
        if not isinstance(payload, list):
            raise EnrollmentServiceUnavailable(
                "Enrollment Service n'a pas retourné une liste d'étudiants inscrits."
            )

        students = []
        for item in payload:
            if isinstance(item, dict):
                student_id = (
                    item.get('studentId')
                    or item.get('student_id')
                    or item.get('id')
                )
                enrollment_status = (
                    item.get('enrollmentStatus')
                    or item.get('status')
                    or 'ACTIVE'
                )
                if str(enrollment_status).upper() not in {
                    'ACTIVE', 'CONFIRMED', 'ENROLLED',
                }:
                    continue
            else:
                student_id = item
                enrollment_status = 'ACTIVE'

            if student_id is None or not str(student_id).strip():
                raise EnrollmentServiceUnavailable(
                    "Enrollment Service a retourné un étudiant sans identifiant."
                )
            students.append({
                'student_id': str(student_id).strip(),
                'enrollment_status': str(enrollment_status),
            })
        return students
