"""
Serializers REST Framework pour le Service des Cours (course-service).
Fournit la sérialisation, la désérialisation et la validation DTO.
"""

from django.db import transaction
from rest_framework import serializers
from course_app.models import (
    Course,
    CoursePerformanceRecord,
    CmmEvaluationRecord,
    Classroom,
    CourseSchedulePolicy,
    FacultyChoices,
    AcademicLevelChoices,
    SemesterChoices,
    CourseSession,
)
from course_app.patterns.builder import CourseFactory, CourseBuilder
from course_app.patterns.validators import (
    CourseSignatureValidator,
    LecturerMatriculeValidator,
)
from course_app.patterns.events import CourseEventPublisher
from course_app.program_catalog import normalize_filiere, normalize_specialty


def validate_classroom_code(value):
    room_code = str(value or '').strip().upper()
    if room_code and not Classroom.objects.filter(
        room_code=room_code,
        is_active=True,
    ).exists():
        raise serializers.ValidationError(
            "La salle doit appartenir au référentiel actif du service Course."
        )
    return room_code


class ClassroomSerializer(serializers.ModelSerializer):
    roomCode = serializers.CharField(source='room_code', read_only=True)
    roomType = serializers.CharField(source='room_type', read_only=True)
    isActive = serializers.BooleanField(source='is_active', read_only=True)

    class Meta:
        model = Classroom
        fields = ['roomCode', 'roomType', 'isActive']


class CourseSerializer(serializers.ModelSerializer):
    """
    Sérialiseur standard de cours avec champs calculés pour le mobile.
    """
    isFull = serializers.BooleanField(source='is_full', read_only=True)
    availablePlaces = serializers.IntegerField(source='available_places', read_only=True)
    facultyCode = serializers.CharField(source='faculty_code')
    academicLevel = serializers.CharField(source='academic_level')
    courseSignature = serializers.CharField(source='course_signature')
    maxCapacity = serializers.IntegerField(source='max_capacity', read_only=True)
    currentEnrolledCount = serializers.IntegerField(
        source='current_enrolled_count',
        read_only=True,
    )
    filiere = serializers.CharField(required=False)
    specialty = serializers.CharField(required=False, allow_blank=True)
    room = serializers.CharField(read_only=True)
    schedule = serializers.CharField(read_only=True)
    totalSessions = serializers.IntegerField(source='total_sessions', read_only=True)
    hasPracticalScore = serializers.BooleanField(source='has_practical_score', read_only=True)
    assignedLecturerId = serializers.CharField(source='assigned_lecturer_id', allow_null=True, required=False)
    assignedLecturerName = serializers.CharField(source='assigned_lecturer_name', allow_null=True, required=False)
    isActive = serializers.BooleanField(source='is_active', read_only=True)
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)
    updatedAt = serializers.DateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = Course
        fields = [
            'id',
            'facultyCode',
            'academicLevel',
            'courseSignature',
            'code',
            'title',
            'description',
            'filiere',
            'specialty',
            'credits',
            'semester',
            'room',
            'schedule',
            'totalSessions',
            'total_sessions',
            'maxCapacity',
            'currentEnrolledCount',
            'hasPracticalScore',
            'has_practical_score',
            'availablePlaces',
            'isFull',
            'assignedLecturerId',
            'assignedLecturerName',
            'isActive',
            'is_active',
            'createdAt',
            'created_at',
            'updatedAt',
            'updated_at',
            # Aussi versions snake_case pour rétro-compatibilité
            'faculty_code',
            'academic_level',
            'course_signature',
            'max_capacity',
            'current_enrolled_count',
            'assigned_lecturer_id',
            'assigned_lecturer_name',
        ]


class CourseCreateSerializer(serializers.Serializer):
    """
    Sérialiseur de création de cours utilisant le Builder/Factory et le Validateur de signature.
    """
    faculty_code = serializers.ChoiceField(choices=FacultyChoices.choices, required=False)
    facultyCode = serializers.ChoiceField(choices=FacultyChoices.choices, required=False)

    academic_level = serializers.ChoiceField(choices=AcademicLevelChoices.choices, required=False)
    academicLevel = serializers.ChoiceField(choices=AcademicLevelChoices.choices, required=False)

    code = serializers.CharField(max_length=30)
    title = serializers.CharField(max_length=200)
    description = serializers.CharField(required=False, allow_blank=True, default="")
    credits = serializers.IntegerField(default=4, min_value=1)
    semester = serializers.ChoiceField(choices=SemesterChoices.choices, default="S1")
    filiere = serializers.CharField(required=False, allow_blank=True, max_length=100)
    specialty = serializers.CharField(required=False, allow_blank=True, max_length=120)
    room = serializers.CharField(required=False, allow_blank=True, max_length=100)
    schedule = serializers.CharField(required=False, allow_blank=True, max_length=250)
    total_sessions = serializers.IntegerField(required=False, min_value=0)
    totalSessions = serializers.IntegerField(required=False, min_value=0)
    max_capacity = serializers.IntegerField(required=False, min_value=1)
    maxCapacity = serializers.IntegerField(required=False, min_value=1)
    has_practical_score = serializers.BooleanField(required=False)
    hasPracticalScore = serializers.BooleanField(required=False)

    assigned_lecturer_id = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    assignedLecturerId = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    assigned_lecturer_name = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    assignedLecturerName = serializers.CharField(required=False, allow_null=True, allow_blank=True)

    def validate(self, attrs):
        unknown_fields = set(self.initial_data) - set(self.fields)
        if unknown_fields:
            raise serializers.ValidationError({
                field: "Champ non accepté pour la création d'un cours."
                for field in sorted(unknown_fields)
            })
        if 'course_signature' in self.initial_data or 'courseSignature' in self.initial_data:
            raise serializers.ValidationError({
                'courseSignature': "La signature du cours est générée automatiquement."
            })

        # Harmonisation camelCase / snake_case
        faculty = attrs.get('faculty_code') or attrs.get('facultyCode')
        level = attrs.get('academic_level') or attrs.get('academicLevel')
        if (
            attrs.get('faculty_code')
            and attrs.get('facultyCode')
            and attrs['faculty_code'] != attrs['facultyCode']
        ):
            raise serializers.ValidationError({
                'facultyCode': "Les valeurs facultyCode et faculty_code doivent correspondre."
            })
        if (
            attrs.get('academic_level')
            and attrs.get('academicLevel')
            and attrs['academic_level'] != attrs['academicLevel']
        ):
            raise serializers.ValidationError({
                'academicLevel': "Les valeurs academicLevel et academic_level doivent correspondre."
            })
        capacity = attrs.get('max_capacity') or attrs.get('maxCapacity') or 60
        lecturer_id = attrs.get('assigned_lecturer_id') or attrs.get('assignedLecturerId')
        lecturer_name = attrs.get('assigned_lecturer_name') or attrs.get('assignedLecturerName')
        has_practical_score = attrs.get(
            'has_practical_score',
            attrs.get('hasPracticalScore', False),
        )

        if not faculty:
            raise serializers.ValidationError({"faculty_code": "Le code de la faculté est obligatoire (ex: FS, FET)."})
        if not level:
            raise serializers.ValidationError({"academic_level": "Le niveau académique est obligatoire (ex: L1, L2, L3, M1, M2)."})
        specialty = attrs.get('specialty', '')
        filiere_value = attrs.get('filiere', '')
        if specialty and not filiere_value:
            filiere_value = 'INFORMATIQUE'
        filiere = normalize_filiere(
            faculty,
            filiere_value,
            code=attrs['code'],
            required=True,
        )
        if specialty and level not in {'M1', 'M2', 'DOC'}:
            raise serializers.ValidationError({
                'specialty': "Les spécialités sont réservées aux niveaux M1 et supérieurs."
            })
        specialty = normalize_specialty(
            faculty,
            filiere,
            specialty,
            required=(
                level in {'M1', 'M2', 'DOC'}
                and filiere == 'INFORMATIQUE'
            ),
        )
        if lecturer_id:
            lecturer_id = LecturerMatriculeValidator.normalize(lecturer_id)
        if attrs.get('room'):
            attrs['room'] = validate_classroom_code(attrs['room'])

        attrs['normalized_data'] = {
            'faculty_code': faculty,
            'academic_level': level,
            'code': attrs['code'],
            'course_signature': CourseSignatureValidator.generate_signature(
                faculty,
                level,
                attrs['code'],
            ),
            'title': attrs['title'],
            'description': attrs.get('description', ''),
            'filiere': filiere,
            'specialty': specialty,
            'credits': attrs.get('credits', 4),
            'semester': attrs.get('semester', 'S1'),
            'room': attrs.get('room', ''),
            'schedule': attrs.get('schedule', ''),
            'total_sessions': attrs.get('total_sessions', attrs.get('totalSessions', 0)),
            'max_capacity': capacity,
            'assigned_lecturer_id': lecturer_id,
            'assigned_lecturer_name': lecturer_name,
            'has_practical_score': has_practical_score,
        }
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        norm = validated_data['normalized_data']
        # Utilisation de la Factory pour encapsuler la construction et la validation
        course = CourseFactory.create_from_dict(norm)
        # Publication de l'événement CourseCreated
        CourseEventPublisher.publish_course_created(course)
        return course


class CourseUpdateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200, required=False)
    description = serializers.CharField(allow_blank=True, required=False)
    filiere = serializers.CharField(max_length=100, allow_blank=True, required=False)
    specialty = serializers.CharField(max_length=120, allow_blank=True, required=False)
    credits = serializers.IntegerField(min_value=1, required=False)
    semester = serializers.ChoiceField(choices=SemesterChoices.choices, required=False)
    room = serializers.CharField(max_length=100, allow_blank=True, required=False)
    schedule = serializers.CharField(max_length=250, allow_blank=True, required=False)
    maxCapacity = serializers.IntegerField(min_value=1, required=False)
    max_capacity = serializers.IntegerField(min_value=1, required=False)
    totalSessions = serializers.IntegerField(min_value=0, required=False)
    total_sessions = serializers.IntegerField(min_value=0, required=False)
    hasPracticalScore = serializers.BooleanField(required=False)
    has_practical_score = serializers.BooleanField(required=False)
    isActive = serializers.BooleanField(required=False)
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        unknown_fields = set(self.initial_data) - set(self.fields)
        if unknown_fields:
            raise serializers.ValidationError({
                field: "Champ non accepté pour la modification d'un cours."
                for field in sorted(unknown_fields)
            })
        pairs = (
            ('maxCapacity', 'max_capacity'),
            ('totalSessions', 'total_sessions'),
            ('hasPracticalScore', 'has_practical_score'),
            ('isActive', 'is_active'),
        )
        for camel, snake in pairs:
            if camel in attrs and snake in attrs and attrs[camel] != attrs[snake]:
                raise serializers.ValidationError({
                    camel: "Les valeurs camelCase et snake_case doivent correspondre."
                })

        normalized = {}
        for camel, snake, model_field in (
            ('maxCapacity', 'max_capacity', 'max_capacity'),
            ('totalSessions', 'total_sessions', 'total_sessions'),
            ('hasPracticalScore', 'has_practical_score', 'has_practical_score'),
            ('isActive', 'is_active', 'is_active'),
        ):
            if camel in attrs or snake in attrs:
                normalized[model_field] = attrs.get(camel, attrs.get(snake))
        for field in (
            'title', 'description', 'filiere', 'specialty', 'credits',
            'semester', 'room', 'schedule',
        ):
            if field in attrs:
                normalized[field] = attrs[field]
        course = self.context.get('course')
        if course and ('filiere' in normalized or 'specialty' in normalized):
            specialty = normalized.get('specialty', course.specialty)
            filiere_value = normalized.get('filiere', course.filiere)
            if specialty and not filiere_value:
                filiere_value = 'INFORMATIQUE'
            normalized['filiere'] = normalize_filiere(
                course.faculty_code,
                filiere_value,
                code=course.code,
                required=True,
            )
            if specialty and course.academic_level not in {'M1', 'M2', 'DOC'}:
                raise serializers.ValidationError({
                    'specialty': "Les spécialités sont réservées aux niveaux M1 et supérieurs."
                })
            normalized['specialty'] = normalize_specialty(
                course.faculty_code,
                normalized['filiere'],
                specialty,
                required=(
                    course.academic_level in {'M1', 'M2', 'DOC'}
                    and normalized['filiere'] == 'INFORMATIQUE'
                ),
            )
        if 'room' in normalized:
            normalized['room'] = validate_classroom_code(normalized['room'])
        if not normalized:
            raise serializers.ValidationError({"detail": "Au moins un champ modifiable est obligatoire."})
        return normalized


class CourseSessionSerializer(serializers.ModelSerializer):
    sessionNumber = serializers.IntegerField(source='session_number', required=False, min_value=1)
    sessionDate = serializers.DateField(source='session_date')
    startTime = serializers.TimeField(source='start_time')
    endTime = serializers.TimeField(source='end_time')
    validatedBy = serializers.CharField(source='validated_by', read_only=True)
    validatedAt = serializers.DateTimeField(source='validated_at', read_only=True)
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)
    updatedAt = serializers.DateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = CourseSession
        fields = [
            'id', 'sessionNumber', 'sessionDate', 'startTime', 'endTime', 'room',
            'status', 'validatedBy', 'validatedAt', 'createdAt', 'updatedAt',
        ]
        read_only_fields = ['id', 'status', 'validatedBy', 'validatedAt', 'createdAt', 'updatedAt']

    def validate(self, attrs):
        writable_fields = {'sessionNumber', 'sessionDate', 'startTime', 'endTime', 'room'}
        unknown_fields = set(self.initial_data) - writable_fields
        if unknown_fields:
            raise serializers.ValidationError({
                field: "Champ non modifiable pour une séance."
                for field in sorted(unknown_fields)
            })
        start_time = attrs.get('start_time', getattr(self.instance, 'start_time', None))
        end_time = attrs.get('end_time', getattr(self.instance, 'end_time', None))
        if start_time and end_time and start_time >= end_time:
            raise serializers.ValidationError({
                'endTime': "L'heure de fin doit être postérieure à l'heure de début."
            })
        if 'room' in attrs:
            attrs['room'] = validate_classroom_code(attrs['room'])
        if (
            start_time
            and end_time
            and (
                self.instance is None
                or 'start_time' in attrs
                or 'end_time' in attrs
            )
        ):
            schedule_policy = CourseSchedulePolicy.objects.get(pk=1)
            if (start_time, end_time) not in schedule_policy.daily_slots():
                raise serializers.ValidationError({
                    'startTime': (
                        "La séance doit correspondre à un créneau de 2 h 50 "
                        "dans la grille quotidienne configurée."
                    )
                })
        return attrs


class CourseStudentRosterSerializer(serializers.Serializer):
    studentId = serializers.CharField()
    matricule = serializers.CharField(allow_blank=True, allow_null=True)
    fullName = serializers.CharField(allow_blank=True)
    email = serializers.EmailField(allow_blank=True, allow_null=True)
    enrollmentStatus = serializers.CharField()


class CourseSeatReservationRequestSerializer(serializers.Serializer):
    enrollmentId = serializers.CharField(required=False, max_length=100)
    enrollment_id = serializers.CharField(required=False, max_length=100)

    def validate(self, attrs):
        enrollment_id = attrs.get('enrollmentId') or attrs.get('enrollment_id')
        if not enrollment_id or not enrollment_id.strip():
            raise serializers.ValidationError({
                'enrollmentId': "L'identifiant de l'inscription est obligatoire."
            })
        if (
            attrs.get('enrollmentId')
            and attrs.get('enrollment_id')
            and attrs['enrollmentId'].strip() != attrs['enrollment_id'].strip()
        ):
            raise serializers.ValidationError({
                'enrollmentId': "Les identifiants enrollmentId et enrollment_id doivent correspondre."
            })
        attrs['clean_enrollment_id'] = enrollment_id.strip()
        return attrs


class CoursePerformanceInputSerializer(serializers.Serializer):
    CC = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=20, required=False,
    )
    cc = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=20, required=False,
    )
    continuousAssessmentScore = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=20, required=False
    )
    continuous_assessment_score = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=20, required=False
    )
    TP = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=20,
        required=False, allow_null=True,
    )
    tp = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=20,
        required=False, allow_null=True,
    )
    practicalScore = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=20,
        required=False, allow_null=True,
    )
    practical_score = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=20,
        required=False, allow_null=True,
    )
    SN = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=20, required=False,
    )
    sn = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=20, required=False,
    )
    examScore = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=20, required=False
    )
    exam_score = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=20, required=False
    )

    def validate(self, attrs):
        allowed_fields = {
            'CC', 'cc',
            'continuousAssessmentScore',
            'continuous_assessment_score',
            'TP', 'tp',
            'practicalScore',
            'practical_score',
            'SN', 'sn',
            'examScore',
            'exam_score',
        }
        unknown_fields = set(self.initial_data) - allowed_fields
        if unknown_fields:
            raise serializers.ValidationError({
                field: "Champ non accepté; seules les notes composantes peuvent être saisies."
                for field in sorted(unknown_fields)
            })

        score_aliases = {
            'continuousAssessmentScore': (
                'CC', 'cc', 'continuousAssessmentScore', 'continuous_assessment_score',
            ),
            'practicalScore': ('TP', 'tp', 'practicalScore', 'practical_score'),
            'examScore': ('SN', 'sn', 'examScore', 'exam_score'),
        }
        normalized_values = {}
        for canonical, aliases in score_aliases.items():
            provided_values = [attrs[key] for key in aliases if key in attrs]
            if provided_values and any(value != provided_values[0] for value in provided_values[1:]):
                raise serializers.ValidationError({
                    canonical: "Les noms de champ alternatifs doivent avoir la même valeur."
                })
            normalized_values[canonical] = provided_values[0] if provided_values else None
        continuous = normalized_values['continuousAssessmentScore']
        practical = normalized_values['practicalScore']
        exam = normalized_values['examScore']

        errors = {}
        if continuous is None:
            errors['continuousAssessmentScore'] = "La note de contrôle continu est obligatoire."
        if exam is None:
            errors['examScore'] = "La note d'examen est obligatoire."
        if errors:
            raise serializers.ValidationError(errors)
        attrs['normalized_scores'] = {
            'continuous_assessment_score': continuous,
            'practical_score': practical,
            'exam_score': exam,
        }
        return attrs


class CoursePerformanceRecordSerializer(serializers.ModelSerializer):
    courseSignature = serializers.CharField(source='course.course_signature', read_only=True)
    courseTitle = serializers.CharField(source='course.title', read_only=True)
    studentId = serializers.CharField(source='student_id', read_only=True)
    continuousAssessmentScore = serializers.DecimalField(
        source='continuous_assessment_score', max_digits=5, decimal_places=2, read_only=True
    )
    practicalScore = serializers.DecimalField(
        source='practical_score', max_digits=5, decimal_places=2, allow_null=True, read_only=True
    )
    examScore = serializers.DecimalField(
        source='exam_score', max_digits=5, decimal_places=2, read_only=True
    )
    finalGrade = serializers.DecimalField(
        source='final_grade', max_digits=5, decimal_places=2, read_only=True
    )
    letterGrade = serializers.CharField(source='letter_grade', read_only=True)
    passStatus = serializers.BooleanField(source='pass_status', read_only=True)
    updatedAt = serializers.DateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = CoursePerformanceRecord
        fields = [
            'id',
            'courseSignature',
            'courseTitle',
            'studentId',
            'continuousAssessmentScore',
            'practicalScore',
            'examScore',
            'finalGrade',
            'letterGrade',
            'passStatus',
            'updatedAt',
        ]


class AssignLecturerSerializer(serializers.Serializer):
    """
    Sérialiseur pour l'affectation d'un enseignant à un cours (Étape 3).
    """
    lecturerId = serializers.CharField(required=False, allow_null=True)
    lecturer_id = serializers.CharField(required=False, allow_null=True)
    lecturerName = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    lecturer_name = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    def validate(self, attrs):
        l_id = attrs.get('lecturerId') or attrs.get('lecturer_id')
        if not l_id:
            raise serializers.ValidationError({"lecturerId": "L'identifiant de l'enseignant est obligatoire."})
        attrs['clean_lecturer_id'] = LecturerMatriculeValidator.normalize(l_id)
        attrs['clean_lecturer_name'] = (attrs.get('lecturerName') or attrs.get('lecturer_name') or "").strip()
        return attrs


class CmmEvaluationSerializer(serializers.ModelSerializer):
    """
    Sérialiseur pour l'enregistrement et la lecture des indicateurs de maturité CMM.
    """
    courseSignature = serializers.CharField(source='course.course_signature', read_only=True)
    maturityLevel = serializers.IntegerField(source='maturity_level')
    globalCmmScore = serializers.FloatField(source='global_cmm_score', read_only=True)
    kpaRequirementsScore = serializers.FloatField(source='kpa_requirements_score')
    kpaArchitectureScore = serializers.FloatField(source='kpa_architecture_score')
    kpaCodeQualityScore = serializers.FloatField(source='kpa_code_quality_score')
    kpaTestingCiScore = serializers.FloatField(source='kpa_testing_ci_score')
    evaluatorName = serializers.CharField(source='evaluator_name', required=False)
    rubricMetrics = serializers.JSONField(source='rubric_metrics', required=False)
    evaluatedAt = serializers.DateTimeField(source='evaluated_at', read_only=True)

    class Meta:
        model = CmmEvaluationRecord
        fields = [
            'id',
            'courseSignature',
            'maturityLevel',
            'globalCmmScore',
            'kpaRequirementsScore',
            'kpaArchitectureScore',
            'kpaCodeQualityScore',
            'kpaTestingCiScore',
            'evaluatorName',
            'rubricMetrics',
            'evaluatedAt',
            # Snake_case
            'maturity_level',
            'kpa_requirements_score',
            'kpa_architecture_score',
            'kpa_code_quality_score',
            'kpa_testing_ci_score',
        ]


class CoursePerformanceCmmSerializer(serializers.Serializer):
    """
    Vue synthétique des indicateurs CMM d'un cours de génie logiciel (Étape 3).
    """
    courseSignature = serializers.CharField()
    title = serializers.CharField()
    facultyCode = serializers.CharField()
    academicLevel = serializers.CharField()
    maxCapacity = serializers.IntegerField()
    currentEnrolledCount = serializers.IntegerField()
    assignedLecturerId = serializers.CharField(allow_null=True)
    assignedLecturerName = serializers.CharField(allow_null=True)
    maturityLevel = serializers.IntegerField()
    maturityLevelLabel = serializers.CharField()
    globalCmmScore = serializers.FloatField()
    kpaBreakdown = serializers.DictField()
    evaluationsHistory = CmmEvaluationSerializer(many=True)
