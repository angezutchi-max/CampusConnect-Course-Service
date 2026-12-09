import json
import logging


logger = logging.getLogger('course_app.api')
SENSITIVE_KEY_PARTS = ('email', 'password', 'token', 'secret', 'authorization')


def _redact_sensitive_values(value):
    if isinstance(value, dict):
        return {
            key: (
                '[REDACTED]'
                if any(part in str(key).casefold() for part in SENSITIVE_KEY_PARTS)
                else _redact_sensitive_values(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact_sensitive_values(item) for item in value]
    return value


class ApiResponseLoggingMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith('/api/'):
            if response.streaming:
                details = '[streaming response body omitted]'
            elif response.get('Content-Type', '').startswith('application/json'):
                try:
                    payload = json.loads(
                        response.content.decode(response.charset or 'utf-8')
                    )
                    details = json.dumps(
                        _redact_sensitive_values(payload),
                        ensure_ascii=False,
                        indent=2,
                    )
                except (UnicodeDecodeError, json.JSONDecodeError):
                    details = '[JSON response body could not be decoded]'
            else:
                details = '[non-JSON response body omitted]'

            logger.info(
                'API %s %s -> %s\nResponse details:\n%s',
                request.method,
                request.path,
                response.status_code,
                details,
            )
        return response
