"""
Modèles du domaine pour le Service des Cours (course-service).
Microservice CampusConnect - Lauren (Membre 4)
Base de données isolée : course_db
"""

import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from django.db import models


class FacultyChoices(models.TextChoices):
    FS = 'FS', 'Faculté des Sciences'
    FET = 'FET', 'Faculty of Engineering and Technology'
    FMSB = 'FMSB', 'Faculté de Médecine et des Sciences Biomédicales'
    FALSH = 'FALSH', 'Faculté des Arts, Lettres et Sciences Humaines'
    FDSP = 'FDSP', 'Faculté des Sciences Juridiques et Politiques'
    ENSP = 'ENSP', 'École Nationale Supérieure Polytechnique'


class AcademicLevelChoices(models.TextChoices):
    L1 = 'L1', 'Licence 1'
    L2 = 'L2', 'Licence 2'
    L3 = 'L3', 'Licence 3'
    M1 = 'M1', 'Master 1'
    M2 = 'M2', 'Master 2'
    DOC = 'DOC', 'Doctorat'


class SemesterChoices(models.TextChoices):
    S1 = 'S1', 'Semestre 1'
    S2 = 'S2', 'Semestre 2'


class FiliereCatalogEntry(models.Model):
    faculty_code = models.CharField(
        max_length=20,
        choices=FacultyChoices.choices,
    )
    name = models.CharField(max_length=120)

    class Meta:
        db_table = 'course_filiere_catalog'
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                fields=['faculty_code', 'name'],
                name='course_unique_filiere_catalog_entry',
            ),
        ]

    def __str__(self):
        return f"{self.faculty_code} - {self.name}"


class CourseSpecialtyCatalogEntry(models.Model):
    faculty_code = models.CharField(
        max_length=20,
        choices=FacultyChoices.choices,
    )
    filiere = models.CharField(max_length=120)
    name = models.CharField(max_length=120)

    class Meta:
        db_table = 'course_specialty_catalog'
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                fields=['faculty_code', 'filiere', 'name'],
                name='course_unique_specialty_catalog_entry',
            ),
        ]


class Lecturer(models.Model):
    """
    Enseignant universitaire référencé dans le service des cours.
    Permet la sélection dynamique et l'affectation aux cours.
    """
    lecturer_id = models.CharField(
        max_length=50,
        unique=True,
        db_index=True,
        help_text="Matricule ENS de l'enseignant (ex: ENS2026INF03)"
    )
    full_name = models.CharField(
        max_length=150,
        help_text="Nom complet et titre académique (ex: Dr. Prince Manga)"
    )
    email = models.EmailField(
        blank=True,
        default="",
        help_text="Email académique de l'enseignant"
    )
    filiere = models.CharField(
        max_length=100,
        default="INFORMATIQUE",
        help_text="Filière de rattachement"
    )
    specialty = models.CharField(max_length=120, blank=True, default="")
    faculty_code = models.CharField(
        max_length=20,
        choices=FacultyChoices.choices,
        default=FacultyChoices.FS,
        help_text="Faculté d'appartenance"
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'course_lecturers'
        ordering = ['full_name']
        verbose_name = 'Enseignant'
        verbose_name_plural = 'Enseignants'

    def __str__(self):
        return f"{self.full_name} ({self.lecturer_id})"


class Classroom(models.Model):
    class Type(models.TextChoices):
        CLASSROOM = 'CLASSROOM', 'Salle de classe'
        AMPHITHEATER = 'AMPHITHEATER', 'Amphithéâtre'

    room_code = models.CharField(max_length=20, primary_key=True)
    room_type = models.CharField(
        max_length=20,
        choices=Type.choices,
        default=Type.CLASSROOM,
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'course_classrooms'
        ordering = ['room_code']
        verbose_name = 'Salle'
        verbose_name_plural = 'Salles'

    def __str__(self):
        return self.room_code


class CourseSchedulePolicy(models.Model):
    opens_at = models.TimeField(default=time(7, 5))
    closes_at = models.TimeField(default=time(18, 55))
    session_minutes = models.PositiveSmallIntegerField(default=170)
    break_minutes = models.PositiveSmallIntegerField(default=10)
    working_days = models.JSONField(default=list)

    class Meta:
        db_table = 'course_schedule_policy'

    def daily_slots(self):
        current = datetime.combine(date.min, self.opens_at)
        closing = datetime.combine(date.min, self.closes_at)
        duration = timedelta(minutes=self.session_minutes)
        break_duration = timedelta(minutes=self.break_minutes)
        slots = []

        while current + duration <= closing:
            end = current + duration
            slots.append((current.time(), end.time()))
            current = end + break_duration

        return slots


class Course(models.Model):
    """
    Entité principale Course (Étape 2).
    La signature est générée à partir de la faculté, du niveau et du code.
    """
    faculty_code = models.CharField(
        max_length=20,
        choices=FacultyChoices.choices,
        help_text="Code de la faculté (ex: FS, FET, ENSP)"
    )
    academic_level = models.CharField(
        max_length=10,
        choices=AcademicLevelChoices.choices,
        help_text="Niveau académique (ex: L1, L2, L3, M1, M2)"
    )
    course_signature = models.CharField(
        max_length=50,
        unique=True,
        db_index=True,
        help_text="Signature générée depuis la faculté, le niveau et le code du cours"
    )
    code = models.CharField(
        max_length=30,
        help_text="Code du cours (ex: INF4057)"
    )
    title = models.CharField(
        max_length=200,
        help_text="Intitulé officiel du cours"
    )
    description = models.TextField(
        blank=True,
        default="",
        help_text="Description, objectifs et syllabus du cours"
    )
    filiere = models.CharField(max_length=100, blank=True, default="")
    specialty = models.CharField(max_length=120, blank=True, default="")
    credits = models.PositiveIntegerField(
        default=4,
        help_text="Nombre de crédits académiques"
    )
    semester = models.CharField(
        max_length=10,
        choices=SemesterChoices.choices,
        default='S1',
        help_text="Semestre d'enseignement (ex: S1, S2)"
    )
    room = models.CharField(max_length=100, blank=True, default="")
    schedule = models.CharField(
        max_length=250,
        blank=True,
        default="",
        help_text="Horaire global du cours (ex: lundi 08:00-10:00)",
    )
    total_sessions = models.PositiveIntegerField(default=0)
    max_capacity = models.PositiveIntegerField(
        default=60,
        help_text="Capacité maximale d'étudiants pouvant s'inscrire"
    )
    current_enrolled_count = models.PositiveIntegerField(
        default=0,
        help_text="Nombre d'étudiants actuellement inscrits"
    )
    has_practical_score = models.BooleanField(
        default=False,
        help_text="Indique si ce cours comporte une note de travaux pratiques"
    )
    assigned_lecturer_id = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        help_text="Identifiant de l'enseignant responsable (provenant du service des enseignants)"
    )
    assigned_lecturer_name = models.CharField(
        max_length=150,
        blank=True,
        null=True,
        help_text="Nom de l'enseignant responsable"
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Statut d'activation du cours"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'courses'
        ordering = ['faculty_code', 'academic_level', 'code']
        verbose_name = 'Cours'
        verbose_name_plural = 'Cours'

    def __str__(self):
        return f"{self.course_signature} - {self.title}"

    @property
    def is_full(self) -> bool:
        return self.current_enrolled_count >= self.max_capacity

    @property
    def available_places(self) -> int:
        return max(0, self.max_capacity - self.current_enrolled_count)


class CourseSession(models.Model):
    class Status(models.TextChoices):
        PLANNED = 'PLANNED', 'Planifiée'
        COMPLETED = 'COMPLETED', 'Effectuée'

    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name='sessions',
        to_field='course_signature',
    )
    session_number = models.PositiveIntegerField()
    session_date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    room = models.CharField(max_length=100)
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PLANNED,
    )
    validated_by = models.CharField(max_length=50, blank=True, default="")
    validated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'course_sessions'
        ordering = ['session_date', 'start_time', 'session_number']
        constraints = [
            models.UniqueConstraint(
                fields=['course', 'session_number'],
                name='unique_course_session_number',
            ),
        ]

    def __str__(self):
        return f"{self.course_id} - séance {self.session_number}"


class CourseSeatReservation(models.Model):
    """
    Idempotent record of the seat decision returned to the Enrollment service.
    """
    class Status(models.TextChoices):
        CONFIRMED = 'CONFIRMED', 'Place réservée'
        FAILED = 'FAILED', 'Place indisponible'
        RELEASED = 'RELEASED', 'Place libérée'

    enrollment_id = models.CharField(max_length=100, unique=True)
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name='seat_reservations',
        to_field='course_signature',
    )
    status = models.CharField(max_length=10, choices=Status.choices)
    failure_reason = models.CharField(max_length=30, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    released_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'course_seat_reservations'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.enrollment_id} - {self.status} ({self.course_id})"


class CoursePerformanceRecord(models.Model):
    """
    Academic scores for one student in one course.
    """
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name='performance_records',
        to_field='course_signature',
    )
    student_id = models.CharField(max_length=100, db_index=True)
    continuous_assessment_score = models.DecimalField(max_digits=5, decimal_places=2)
    practical_score = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )
    exam_score = models.DecimalField(max_digits=5, decimal_places=2)
    final_grade = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    letter_grade = models.CharField(max_length=2, default='F')
    pass_status = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'course_performance_records'
        ordering = ['course__course_signature', 'student_id']
        constraints = [
            models.UniqueConstraint(
                fields=['course', 'student_id'],
                name='unique_course_student_performance',
            ),
        ]

    def save(self, *args, **kwargs):
        if self.course.has_practical_score:
            if self.practical_score is None:
                raise ValueError("La note de travaux pratiques est obligatoire pour ce cours.")
            weighted_grade = (
                self.continuous_assessment_score * Decimal('0.30')
                + self.practical_score * Decimal('0.20')
                + self.exam_score * Decimal('0.50')
            )
        else:
            self.practical_score = None
            weighted_grade = (
                self.continuous_assessment_score * Decimal('0.40')
                + self.exam_score * Decimal('0.60')
            )

        self.final_grade = weighted_grade.quantize(
            Decimal('0.01'),
            rounding=ROUND_HALF_UP,
        )
        self.pass_status = self.final_grade >= 10
        if self.final_grade >= 16:
            self.letter_grade = 'A'
        elif self.final_grade >= 14:
            self.letter_grade = 'B'
        elif self.final_grade >= 12:
            self.letter_grade = 'C'
        elif self.final_grade >= 10:
            self.letter_grade = 'D'
        else:
            self.letter_grade = 'F'
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.student_id} - {self.course_id}: {self.final_grade}/20"


class CmmMaturityLevel(models.IntegerChoices):
    LEVEL_1 = 1, 'Niveau 1 - Initial'
    LEVEL_2 = 2, 'Niveau 2 - Reproductible / Géré'
    LEVEL_3 = 3, 'Niveau 3 - Défini'
    LEVEL_4 = 4, 'Niveau 4 - Géré quantitativement'
    LEVEL_5 = 5, 'Niveau 5 - En optimisation'


class CmmEvaluationRecord(models.Model):
    """
    Évaluations et métriques CMM par cours de Génie Logiciel (Étape 2 & 3).
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name='cmm_evaluations',
        to_field='course_signature'
    )
    maturity_level = models.IntegerField(
        choices=CmmMaturityLevel.choices,
        default=CmmMaturityLevel.LEVEL_3,
        help_text="Niveau de maturité CMM (1 à 5)"
    )
    kpa_requirements_score = models.FloatField(
        default=80.0,
        help_text="Score KPA Gestion des exigences (0-100)"
    )
    kpa_architecture_score = models.FloatField(
        default=85.0,
        help_text="Score KPA Conception logicielle & Architecture (0-100)"
    )
    kpa_code_quality_score = models.FloatField(
        default=75.0,
        help_text="Score KPA Qualité du code et revues (0-100)"
    )
    kpa_testing_ci_score = models.FloatField(
        default=78.0,
        help_text="Score KPA Tests automatisés & Intégration continue (0-100)"
    )
    average_grade = models.FloatField(
        default=14.0,
        help_text="Moyenne générale de la classe (sur 20)"
    )
    pass_rate = models.FloatField(
        default=82.0,
        help_text="Taux de réussite de la classe en pourcentage (0-100)"
    )
    evaluator_name = models.CharField(
        max_length=150,
        default="Commission CMM Génie Logiciel"
    )
    rubric_metrics = models.JSONField(
        default=dict,
        blank=True,
        help_text="Détails supplémentaires des métriques CMM"
    )
    evaluated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'course_cmm_evaluations'
        ordering = ['-evaluated_at']
        verbose_name = 'Évaluation CMM du cours'
        verbose_name_plural = 'Évaluations CMM des cours'

    def __str__(self):
        return f"{self.course.course_signature} - CMM Level {self.maturity_level} ({self.evaluated_at.strftime('%Y-%m-%d')})"

    @property
    def global_cmm_score(self) -> float:
        scores = [
            self.kpa_requirements_score,
            self.kpa_architecture_score,
            self.kpa_code_quality_score,
            self.kpa_testing_ci_score
        ]
        return round(sum(scores) / len(scores), 2)


class OutboxEvent(models.Model):
    """
    Pattern Transactional Outbox (Étape 4 : Communication pilotée par événements).
    Garantit la publication atomique des événements CourseCreated et CourseAssignedToLecturer.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event_type = models.CharField(
        max_length=100,
        help_text="Type d'événement (CourseCreated, CourseAssignedToLecturer)"
    )
    topic = models.CharField(
        max_length=100,
        default='courses.events'
    )
    payload = models.JSONField()
    status = models.CharField(
        max_length=20,
        choices=[
            ('PENDING', 'En attente'),
            ('PUBLISHED', 'Publié'),
            ('FAILED', 'Échec'),
        ],
        default='PENDING'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'course_outbox_events'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.event_type} ({self.status}) - {self.id}"
