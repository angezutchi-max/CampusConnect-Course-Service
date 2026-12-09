"""Canonical program options and validation for Course records."""

from rest_framework.exceptions import ValidationError

from course_app.models import CourseSpecialtyCatalogEntry, FiliereCatalogEntry


FILIERE_BY_CODE_PREFIX = {
    'INF': 'INFORMATIQUE',
    'MAT': 'MATHEMATIQUE',
    'PHY': 'PHYSIQUE',
}


def infer_filiere_from_code(code):
    normalized_code = (code or '').strip().upper()
    for prefix, filiere in FILIERE_BY_CODE_PREFIX.items():
        if normalized_code.startswith(prefix):
            return filiere
    return ''


def get_filiere_options(faculty_code):
    faculty = (faculty_code or '').strip().upper()
    if faculty != 'FS':
        return []
    return list(
        FiliereCatalogEntry.objects.filter(
            faculty_code=faculty,
        ).values_list('name', flat=True)
    )


def get_specialty_options(faculty_code, filiere):
    faculty = (faculty_code or '').strip().upper()
    program = (filiere or '').strip().upper()
    if faculty != 'FS' or program != 'INFORMATIQUE':
        return []
    return list(
        CourseSpecialtyCatalogEntry.objects.filter(
            faculty_code=faculty,
            filiere=program,
        ).values_list('name', flat=True)
    )


def normalize_filiere(faculty_code, value, code='', required=False):
    clean_value = (value or '').strip()
    faculty = (faculty_code or '').strip().upper()
    if faculty != 'FS':
        return clean_value

    inferred_filiere = infer_filiere_from_code(code)
    if inferred_filiere:
        if clean_value and clean_value.casefold() != inferred_filiere.casefold():
            raise ValidationError({
                'filiere': (
                    f"Le code du cours indique la filière {inferred_filiere}."
                )
            })
        return inferred_filiere

    if not clean_value:
        if required:
            raise ValidationError({
                'filiere': "La filière est obligatoire pour les cours de la FS."
            })
        return clean_value

    options = get_filiere_options(faculty)
    canonical = next(
        (option for option in options if option.casefold() == clean_value.casefold()),
        None,
    )
    if canonical is None:
        raise ValidationError({
            'filiere': (
                "Filière ou spécialité invalide pour cette faculté et ce niveau. "
                "Choisissez une valeur parmi les options de GET /api/courses/meta/options/."
            )
        })
    return canonical


def normalize_specialty(faculty_code, filiere, value, required=False):
    clean_value = (value or '').strip()
    if not clean_value:
        if required and (faculty_code or '').strip().upper() == 'FS' and (
            filiere or ''
        ).strip().upper() == 'INFORMATIQUE':
            raise ValidationError({
                'specialty': (
                    "La spécialité est obligatoire pour les cours de niveau "
                    "M1 ou supérieur en Informatique."
                )
            })
        return clean_value

    options = get_specialty_options(faculty_code, filiere)
    canonical = next(
        (option for option in options if option.casefold() == clean_value.casefold()),
        None,
    )
    if canonical is None:
        raise ValidationError({
            'specialty': (
                "Spécialité invalide pour cette filière. Choisissez une valeur "
                "parmi les options de GET /api/courses/meta/options/."
            )
        })
    return canonical
