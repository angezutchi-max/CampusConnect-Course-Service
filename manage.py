#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
import sys


def start_course_discovery():
    if sys.argv[1:2] != ['runserver']:
        return
    debug_default = os.environ.get('DJANGO_DEBUG', 'True').lower() == 'true'
    if os.environ.get(
        'COURSE_EUREKA_ENABLED',
        str(debug_default),
    ).lower() != 'true':
        return
    if os.environ.get('RUN_MAIN') != 'true' and '--noreload' not in sys.argv:
        return

    from eureka_client import start_eureka_registration

    start_eureka_registration()


def main():
    """Run administrative tasks."""
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'course_project.settings')
    start_course_discovery()
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
