import hmac
from types import SimpleNamespace

from django.conf import settings
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed


class CourseDevHeaderAuthentication(BaseAuthentication):
    """
    Accept trusted identity from the Gateway or local-only development headers.
    """

    ALLOWED_ROLES = {'STUDENT', 'LECTURER', 'ADMIN', 'ENROLLMENT_SERVICE'}
    GATEWAY_ROLES = {'STUDENT', 'LECTURER', 'ADMIN', 'ENROLLMENT_SERVICE'}

    def authenticate(self, request):
        role = request.headers.get('X-Course-Role')
        user_id = request.headers.get('X-Course-User-Id')
        gateway_secret = request.headers.get('X-Gateway-Secret')

        if gateway_secret is not None:
            configured_secret = settings.GATEWAY_SHARED_SECRET
            if not configured_secret or not hmac.compare_digest(
                gateway_secret.encode('utf-8'),
                configured_secret.encode('utf-8'),
            ):
                raise AuthenticationFailed('Identité Gateway invalide.')
            return self._build_actor(role, user_id, self.GATEWAY_ROLES, 'gateway')

        if not settings.DEBUG or not settings.COURSE_DEV_ROLE_HEADERS:
            return None

        if not role and not user_id:
            return None
        return self._build_actor(role, user_id, self.ALLOWED_ROLES, 'development-headers')

    @staticmethod
    def _build_actor(role, user_id, allowed_roles, mode):
        if not role or not user_id:
            raise AuthenticationFailed(
                'Les en-têtes X-Course-Role et X-Course-User-Id sont obligatoires.'
            )

        role = role.strip().upper()
        user_id = user_id.strip()
        if role not in allowed_roles:
            raise AuthenticationFailed('Rôle Course invalide.')
        if not user_id:
            raise AuthenticationFailed("L'identifiant de l'acteur Course est obligatoire.")

        actor = SimpleNamespace(
            is_authenticated=True,
            role=role,
            user_id=user_id,
        )
        return actor, {'mode': mode}

    def authenticate_header(self, request):
        return 'X-Course-Role'
