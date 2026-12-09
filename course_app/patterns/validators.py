"""
Single Responsibility Principle (SRP) : CourseSignatureValidator
Valide rigoureusement la conformité des signatures de cours.

Règles de validation :
1. Format structuré : <FACULTE>-<NIVEAU>-<CODE> (ex: FS-M1-INF4057, FET-L3-CEG3102).
2. Le préfixe de la signature doit correspondre exactement à la faculté et au niveau spécifiés.
3. Aucune partie vide, caractères alphanumériques et tirets autorisés.
"""

import re
from rest_framework.exceptions import ValidationError


class CourseSignatureValidator:
    """
    Validateur à responsabilité unique pour les signatures de cours universitaires.
    """
    SIGNATURE_REGEX = re.compile(r'^[A-Z0-9]+-[A-Z0-9]+-[A-Z0-9_-]+$')

    @classmethod
    def validate(cls, course_signature: str, faculty_code: str, academic_level: str) -> str:
        """
        Valide une signature de cours par rapport à la faculté et au niveau.
        Lève une ValidationError explicite en cas de non-respect.
        """
        if not course_signature:
            raise ValidationError({
                'course_signature': "La signature du cours est obligatoire (ex: FS-M1-INF4057)."
            })

        clean_sig = course_signature.strip().upper()
        clean_fac = (faculty_code or '').strip().upper()
        clean_lvl = (academic_level or '').strip().upper()

        if not clean_fac:
            raise ValidationError({'faculty_code': "Le code de faculté est obligatoire."})

        if not clean_lvl:
            raise ValidationError({'academic_level': "Le niveau académique est obligatoire."})

        # 1. Vérification du format global
        if not cls.SIGNATURE_REGEX.match(clean_sig):
            raise ValidationError({
                'course_signature': (
                    f"Format de signature invalide '{clean_sig}'. "
                    f"Le format attendu est '<FACULTE>-<NIVEAU>-<CODE>' (ex: {clean_fac}-{clean_lvl}-INF4057)."
                )
            })

        # 2. Décomposition de la signature
        parts = clean_sig.split('-', 2)
        if len(parts) < 3:
            raise ValidationError({
                'course_signature': "La signature doit contenir au moins 3 segments séparés par des tirets."
            })

        sig_fac, sig_lvl, sig_code = parts[0], parts[1], parts[2]

        # 3. Vérification de la correspondance préfixe faculté
        if sig_fac != clean_fac:
            raise ValidationError({
                'course_signature': (
                    f"Incohérence de faculté : le préfixe de la signature '{sig_fac}' "
                    f"ne correspond pas à la faculté sélectionnée '{clean_fac}'."
                )
            })

        # 4. Vérification de la correspondance niveau académique
        if sig_lvl != clean_lvl:
            raise ValidationError({
                'course_signature': (
                    f"Incohérence de niveau académique : le segment de niveau '{sig_lvl}' "
                    f"ne correspond pas au niveau sélectionné '{clean_lvl}'."
                )
            })

        # 5. Vérification du code de cours
        if not sig_code or len(sig_code) < 2:
            raise ValidationError({
                'course_signature': "Le code de fin de signature doit contenir au moins 2 caractères (ex: INF4057)."
            })

        return clean_sig

    @classmethod
    def generate_signature(cls, faculty_code: str, academic_level: str, code: str) -> str:
        """
        Génère une signature canonique propre à partir de la faculté, du niveau et du code.
        """
        fac = (faculty_code or '').strip().upper()
        lvl = (academic_level or '').strip().upper()
        clean_code = (code or '').strip().upper().replace(' ', '')
        return f"{fac}-{lvl}-{clean_code}"


class LecturerMatriculeValidator:
    """Validate official lecturer matricules."""

    OFFICIAL_REGEX = re.compile(r'^ENS\d{4}[A-Z0-9]{2,8}\d{2,}$')

    @classmethod
    def normalize(cls, matricule: str) -> str:
        clean_matricule = (matricule or '').strip().upper()
        if not cls.OFFICIAL_REGEX.fullmatch(clean_matricule):
            raise ValidationError({
                'lecturerId': (
                    "Matricule enseignant invalide. Format attendu : "
                    "ENS<année><code filière><ordre> (ex: ENS2026INF03)."
                )
            })
        return clean_matricule
