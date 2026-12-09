import re
import unicodedata

from django.db import migrations, models


FILIERE_CODES = {
    'genie logiciel': 'INF',
    'systemes distribues': 'SD',
    'bases de donnees': 'BD',
    'securite audit cmm': 'SAC',
}
IGNORED_WORDS = {'a', 'au', 'aux', 'de', 'des', 'du', 'et', 'la', 'le', 'les'}


def _filiere_code(filiere):
    normalized = unicodedata.normalize('NFKD', filiere or '')
    normalized = ''.join(character for character in normalized if not unicodedata.combining(character))
    words = re.findall(r'[a-z0-9]+', normalized.lower())
    normalized_name = ' '.join(words)
    if normalized_name in FILIERE_CODES:
        return FILIERE_CODES[normalized_name]

    initials = ''.join(word[0] for word in words if word not in IGNORED_WORDS)
    return (initials[:8] if len(initials) >= 2 else 'GEN').upper()


def _replace_matricules(value, mapping):
    if isinstance(value, dict):
        return {
            key: _replace_matricules(item, mapping)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_replace_matricules(item, mapping) for item in value]
    return mapping.get(value, value) if isinstance(value, str) else value


def migrate_legacy_matricules(apps, schema_editor):
    Lecturer = apps.get_model('course_app', 'Lecturer')
    Course = apps.get_model('course_app', 'Course')
    CourseSession = apps.get_model('course_app', 'CourseSession')
    OutboxEvent = apps.get_model('course_app', 'OutboxEvent')
    database = schema_editor.connection.alias

    lecturers = list(Lecturer.objects.using(database).all())
    lecturer_by_id = {lecturer.lecturer_id: lecturer for lecturer in lecturers}
    old_ids = {
        lecturer.lecturer_id
        for lecturer in lecturers
        if lecturer.lecturer_id.startswith('LEC-')
    }
    old_ids.update(
        Course.objects.using(database)
        .filter(assigned_lecturer_id__startswith='LEC-')
        .values_list('assigned_lecturer_id', flat=True)
    )
    old_ids.update(
        CourseSession.objects.using(database)
        .filter(validated_by__startswith='LEC-')
        .values_list('validated_by', flat=True)
    )
    if not old_ids:
        return

    courses = {
        course.assigned_lecturer_id: course
        for course in Course.objects.using(database)
        .filter(assigned_lecturer_id__in=old_ids)
        .order_by('course_signature')
    }
    matricule_codes = {}
    for old_id in old_ids:
        lecturer = lecturer_by_id.get(old_id)
        course = courses.get(old_id)
        filiere = lecturer.filiere if lecturer else (course.filiere if course else '')
        code = _filiere_code(filiere)
        if code == 'GEN' and course:
            course_code = re.match(r'[A-Z]{2,8}', course.code.upper())
            if course_code:
                code = course_code.group(0)
        matricule_codes[old_id] = code

    occupied_ids = set(
        Lecturer.objects.using(database).values_list('lecturer_id', flat=True)
    )
    mapping = {}
    for old_id in sorted(old_ids, key=lambda value: (matricule_codes[value], value)):
        prefix = f'ENS2026{matricule_codes[old_id]}'
        sequence = max(
            (
                int(existing_id[len(prefix):])
                for existing_id in occupied_ids
                if existing_id.startswith(prefix)
                and existing_id[len(prefix):].isdigit()
            ),
            default=0,
        )
        while True:
            sequence += 1
            new_id = f'{prefix}{sequence:02d}'
            if new_id not in occupied_ids:
                break
        mapping[old_id] = new_id
        occupied_ids.add(new_id)

    for lecturer in lecturers:
        new_id = mapping.get(lecturer.lecturer_id)
        if new_id:
            lecturer.lecturer_id = new_id
            lecturer.save(using=database, update_fields=['lecturer_id'])

    for old_id, new_id in mapping.items():
        Course.objects.using(database).filter(
            assigned_lecturer_id=old_id,
        ).update(assigned_lecturer_id=new_id)
        CourseSession.objects.using(database).filter(
            validated_by=old_id,
        ).update(validated_by=new_id)

    for event in OutboxEvent.objects.using(database).all().iterator():
        updated_payload = _replace_matricules(event.payload, mapping)
        if updated_payload != event.payload:
            event.payload = updated_payload
            event.save(using=database, update_fields=['payload'])


class Migration(migrations.Migration):

    dependencies = [
        ('course_app', '0007_auto_20261207_2228'),
    ]

    operations = [
        migrations.RunPython(migrate_legacy_matricules),
        migrations.AlterField(
            model_name='lecturer',
            name='lecturer_id',
            field=models.CharField(
                db_index=True,
                help_text="Matricule ENS de l'enseignant (ex: ENS2026INF03)",
                max_length=50,
                unique=True,
            ),
        ),
    ]
