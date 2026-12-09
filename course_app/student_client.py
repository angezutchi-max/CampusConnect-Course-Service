"""
HTTP client for reading student identities from the Student Service.
"""

import logging
from urllib.parse import quote

import requests
from django.conf import settings
from rest_framework import status
from rest_framework.exceptions import APIException, NotFound

logger = logging.getLogger(__name__)


class StudentServiceUnavailable(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "Le service étudiant est momentanément indisponible."
    default_code = "student_service_unavailable"


class StudentServiceClient:
    def _get_student(self, path, request=None):
        headers = {}
        authorization = request.headers.get('Authorization') if request else None
        token = authorization or getattr(settings, 'STUDENT_SERVICE_AUTH_TOKEN', '')
        if token:
            headers['Authorization'] = (
                token if token.lower().startswith('bearer ') else f"Bearer {token}"
            )

        base_url = settings.STUDENT_SERVICE_URL.rstrip('/')
        url = f"{base_url}/{path.lstrip('/')}"
        try:
            response = requests.get(
                url,
                headers=headers,
                timeout=settings.STUDENT_SERVICE_TIMEOUT,
            )
        except requests.RequestException as error:
            logger.warning("Student Service request failed: %s", error)
            raise StudentServiceUnavailable()

        if response.status_code == status.HTTP_404_NOT_FOUND:
            raise NotFound({"detail": "Étudiant introuvable dans Student Service."})
        if response.status_code != status.HTTP_200_OK:
            logger.error(
                "Student Service returned HTTP %s for %s",
                response.status_code,
                url,
            )
            raise StudentServiceUnavailable(
                f"Student Service a retourné le statut HTTP {response.status_code}."
            )

        try:
            student = response.json()
        except ValueError:
            logger.error("Student Service returned invalid JSON for %s", url)
            raise StudentServiceUnavailable(
                "Student Service a retourné une réponse JSON invalide."
            )

        if isinstance(student, dict) and isinstance(student.get('data'), dict):
            student = student['data']
        if not isinstance(student, dict):
            raise StudentServiceUnavailable(
                "Student Service a retourné un profil étudiant invalide."
            )
        return student

    def get_by_id(self, student_id, request=None):
        return self._get_student(quote(str(student_id), safe=''), request)

    def get_by_matricule(self, matricule, request=None):
        return self._get_student(
            f"by-matricule/{quote(str(matricule), safe='')}",
            request,
        )

    def get_current_student(self, request):
        if request.headers.get('Authorization') or settings.STUDENT_SERVICE_AUTH_TOKEN:
            return self._get_student('me', request)
        return self.get_by_matricule(request.user.user_id, request)

    @staticmethod
    def get_student_id(student):
        student_id = (
            student.get('id')
            or student.get('studentId')
            or student.get('student_id')
        )
        if student_id is None or not str(student_id).strip():
            raise StudentServiceUnavailable(
                "Le profil Student Service ne contient pas d'identifiant étudiant."
            )
        return str(student_id).strip()
