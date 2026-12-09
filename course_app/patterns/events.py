"""Transactional Outbox and RabbitMQ publisher for Course domain events."""

import json

import pika
from django.conf import settings
from django.utils import timezone

from course_app.models import OutboxEvent, Course


class CourseEventPublisher:
    """
    Gestionnaire centralisé d'émission des événements du domaine Course.
    Utilise le pattern Outbox pour la fiabilité transactionnelle.
    """
    TOPIC_COURSES = "courses.events"
    EVENT_COURSE_CREATED = "CourseCreated"
    EVENT_COURSE_ASSIGNED = "CourseAssignedToLecturer"

    @classmethod
    def publish_course_created(cls, course: Course) -> OutboxEvent:
        """
        Enregistre CourseCreated dans l'Outbox de la même transaction que le cours.
        """
        payload = {
            "eventType": cls.EVENT_COURSE_CREATED,
            "courseSignature": course.course_signature,
            "facultyCode": course.faculty_code,
            "academicLevel": course.academic_level,
            "code": course.code,
            "title": course.title,
            "maxCapacity": course.max_capacity,
            "credits": course.credits,
            "semester": course.semester,
            "timestamp": timezone.now().isoformat(),
        }

        event = OutboxEvent.objects.create(
            event_type=cls.EVENT_COURSE_CREATED,
            topic=cls.TOPIC_COURSES,
            payload=payload,
            status='PENDING',
        )
        return event

    @classmethod
    def publish_course_assigned_to_lecturer(cls, course: Course, lecturer_id: str, lecturer_name: str) -> OutboxEvent:
        """
        Enregistre CourseAssignedToLecturer dans l'Outbox transactionnelle.
        """
        payload = {
            "eventType": cls.EVENT_COURSE_ASSIGNED,
            "courseSignature": course.course_signature,
            "lecturerId": lecturer_id,
            "lecturerName": lecturer_name,
            "facultyCode": course.faculty_code,
            "academicLevel": course.academic_level,
            "timestamp": timezone.now().isoformat(),
        }

        event = OutboxEvent.objects.create(
            event_type=cls.EVENT_COURSE_ASSIGNED,
            topic=cls.TOPIC_COURSES,
            payload=payload,
            status='PENDING',
        )
        return event

    @classmethod
    def publish_pending_events(cls, limit=100):
        """
        Publishes queued events with publisher confirms and marks them only after ACK.
        """
        events = list(
            OutboxEvent.objects.filter(status='PENDING').order_by('created_at')[:limit]
        )
        if not events:
            return 0

        parameters = pika.URLParameters(settings.RABBITMQ_URL)
        parameters.connection_attempts = 1
        parameters.socket_timeout = settings.RABBITMQ_SOCKET_TIMEOUT
        connection = pika.BlockingConnection(parameters)

        try:
            channel = connection.channel()
            channel.confirm_delivery()
            for event in events:
                channel.exchange_declare(
                    exchange=event.topic,
                    exchange_type='topic',
                    durable=True,
                )
                channel.basic_publish(
                    exchange=event.topic,
                    routing_key=event.event_type,
                    body=json.dumps(event.payload, ensure_ascii=False),
                    properties=pika.BasicProperties(
                        content_type='application/json',
                        delivery_mode=2,
                        message_id=str(event.id),
                        type=event.event_type,
                    ),
                    mandatory=True,
                )
                OutboxEvent.objects.filter(
                    pk=event.pk,
                    status='PENDING',
                ).update(
                    status='PUBLISHED',
                    published_at=timezone.now(),
                )
            return len(events)
        finally:
            if connection.is_open:
                connection.close()
