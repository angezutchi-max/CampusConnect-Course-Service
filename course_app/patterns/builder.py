"""
Patrons de conception : Builder et Factory pour la création de cours.
Garantit l'encapsulation de la construction des cours, l'unicité des signatures,
la validation systématique et la gestion des capacités maximales.
"""

from typing import Optional, Dict, Any
from rest_framework.exceptions import ValidationError
from course_app.models import Course
from course_app.patterns.validators import CourseSignatureValidator


class CourseBuilder:
    """
    Builder Pattern: Construction fluide d'une instance Course avec garanties de cohérence.
    """
    def __init__(self):
        self._faculty_code: str = ""
        self._academic_level: str = ""
        self._code: str = ""
        self._title: str = ""
        self._description: str = ""
        self._filiere: str = ""
        self._specialty: str = ""
        self._credits: int = 4
        self._semester: str = "S1"
        self._room: str = ""
        self._schedule: str = ""
        self._total_sessions: int = 0
        self._max_capacity: int = 60
        self._has_practical_score: bool = False
        self._course_signature: Optional[str] = None
        self._assigned_lecturer_id: Optional[str] = None
        self._assigned_lecturer_name: Optional[str] = None

    def with_faculty(self, faculty_code: str) -> 'CourseBuilder':
        self._faculty_code = (faculty_code or "").strip().upper()
        return self

    def with_level(self, academic_level: str) -> 'CourseBuilder':
        self._academic_level = (academic_level or "").strip().upper()
        return self

    def with_code(self, code: str) -> 'CourseBuilder':
        self._code = (code or "").strip().upper().replace(' ', '')
        return self

    def with_title(self, title: str) -> 'CourseBuilder':
        self._title = (title or "").strip()
        return self

    def with_description(self, description: str) -> 'CourseBuilder':
        self._description = (description or "").strip()
        return self

    def with_filiere(self, filiere: str) -> 'CourseBuilder':
        self._filiere = (filiere or "").strip()
        return self

    def with_specialty(self, specialty: str) -> 'CourseBuilder':
        self._specialty = (specialty or "").strip()
        return self

    def with_credits(self, credits: int) -> 'CourseBuilder':
        self._credits = max(1, int(credits or 4))
        return self

    def with_semester(self, semester: str) -> 'CourseBuilder':
        self._semester = (semester or "S1").strip().upper()
        return self

    def with_schedule(self, room: str, schedule: str, total_sessions: int) -> 'CourseBuilder':
        self._room = (room or "").strip()
        self._schedule = (schedule or "").strip()
        self._total_sessions = max(0, int(total_sessions or 0))
        return self

    def with_capacity(self, max_capacity: int) -> 'CourseBuilder':
        if max_capacity is None:
            self._max_capacity = 60
        else:
            self._max_capacity = int(max_capacity)
        return self

    def with_practical_score(self, has_practical_score: bool) -> 'CourseBuilder':
        self._has_practical_score = bool(has_practical_score)
        return self

    def with_signature(self, course_signature: Optional[str]) -> 'CourseBuilder':
        if course_signature:
            self._course_signature = course_signature.strip().upper()
        return self

    def with_lecturer(self, lecturer_id: Optional[str], lecturer_name: Optional[str] = None) -> 'CourseBuilder':
        self._assigned_lecturer_id = lecturer_id
        self._assigned_lecturer_name = lecturer_name
        return self

    def build(self) -> Course:
        """
        Construit, valide et retourne l'instance Course (non encore persistée).
        """
        if not self._faculty_code:
            raise ValidationError({'faculty_code': "Le code de la faculté est obligatoire."})

        if not self._academic_level:
            raise ValidationError({'academic_level': "Le niveau académique est obligatoire."})

        if not self._code:
            raise ValidationError({'code': "Le code du cours est obligatoire (ex: INF4057)."})

        if not self._title:
            raise ValidationError({'title': "L'intitulé du cours est obligatoire."})

        # Capacité maximale obligatoire et strictement positive (Étape 2)
        if self._max_capacity <= 0:
            raise ValidationError({'max_capacity': "La capacité maximale du cours doit être strictement positive (> 0)."})

        # Génération ou validation de la signature
        if not self._course_signature:
            self._course_signature = CourseSignatureValidator.generate_signature(
                self._faculty_code,
                self._academic_level,
                self._code
            )

        # Validation stricte via CourseSignatureValidator (SRP)
        validated_sig = CourseSignatureValidator.validate(
            self._course_signature,
            self._faculty_code,
            self._academic_level
        )

        # Vérification d'unicité de la signature
        if Course.objects.filter(course_signature=validated_sig).exists():
            raise ValidationError({
                'course_signature': f"Un cours avec la signature '{validated_sig}' existe déjà dans le catalogue."
            })

        course = Course(
            faculty_code=self._faculty_code,
            academic_level=self._academic_level,
            course_signature=validated_sig,
            code=self._code,
            title=self._title,
            description=self._description,
            filiere=self._filiere,
            specialty=self._specialty,
            credits=self._credits,
            semester=self._semester,
            room=self._room,
            schedule=self._schedule,
            total_sessions=self._total_sessions,
            max_capacity=self._max_capacity,
            current_enrolled_count=0,
            has_practical_score=self._has_practical_score,
            assigned_lecturer_id=self._assigned_lecturer_id,
            assigned_lecturer_name=self._assigned_lecturer_name,
            is_active=True,
        )
        return course


class CourseFactory:
    """
    Factory Pattern: Crée des cours standardisés selon les spécifications universitaires.
    """
    @staticmethod
    def create_from_dict(data: Dict[str, Any]) -> Course:
        builder = (
            CourseBuilder()
            .with_faculty(data.get('faculty_code') or data.get('facultyCode'))
            .with_level(data.get('academic_level') or data.get('academicLevel'))
            .with_code(data.get('code'))
            .with_title(data.get('title'))
            .with_description(data.get('description', ''))
            .with_filiere(data.get('filiere', ''))
            .with_specialty(data.get('specialty', ''))
            .with_credits(data.get('credits', 4))
            .with_semester(data.get('semester', 'S1'))
            .with_schedule(
                data.get('room', ''),
                data.get('schedule', ''),
                data.get('total_sessions', data.get('totalSessions', 0)),
            )
            .with_capacity(data.get('max_capacity') or data.get('maxCapacity', 60))
            .with_practical_score(
                data.get('has_practical_score', data.get('hasPracticalScore', False))
            )
            .with_signature(data.get('course_signature') or data.get('courseSignature'))
            .with_lecturer(
                data.get('assigned_lecturer_id') or data.get('assignedLecturerId'),
                data.get('assigned_lecturer_name') or data.get('assignedLecturerName')
            )
        )
        course = builder.build()
        course.save()
        return course
