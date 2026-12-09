import time

import pika
from django.core.management.base import BaseCommand, CommandError

from course_app.patterns.events import CourseEventPublisher


class Command(BaseCommand):
    help = 'Publie les événements Course en attente de l’Outbox vers RabbitMQ.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--once',
            action='store_true',
            help='Traite les événements en attente une seule fois puis quitte.',
        )
        parser.add_argument(
            '--interval',
            type=float,
            default=2,
            help='Délai en secondes entre deux lectures de l’Outbox.',
        )

    def handle(self, *args, **options):
        once = options['once']
        interval = max(options['interval'], 0.1)

        while True:
            try:
                published_count = CourseEventPublisher.publish_pending_events()
            except (pika.exceptions.AMQPError, OSError) as exc:
                if once:
                    raise CommandError(f'Publication RabbitMQ impossible : {exc}') from exc
                self.stderr.write(self.style.WARNING(f'RabbitMQ indisponible : {exc}'))
                published_count = 0

            if published_count:
                self.stdout.write(
                    self.style.SUCCESS(f'{published_count} événement(s) publié(s).')
                )
            elif once:
                self.stdout.write('Aucun événement Course en attente.')

            if once:
                break
            time.sleep(interval)
