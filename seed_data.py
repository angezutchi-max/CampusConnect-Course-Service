"""
Script d'initialisation des données pour course_db.
Peuple les cours obligatoires par faculté et niveau, ainsi que les métriques CMM initiales.
"""

import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'course_project.settings')
django.setup()

from course_app.models import Course, CmmEvaluationRecord, CmmMaturityLevel
from course_app.patterns.builder import CourseFactory
from course_app.patterns.events import CourseEventPublisher

SAMPLE_COURSES = [
    {
        "faculty_code": "FS",
        "academic_level": "M1",
        "code": "INF4057",
        "title": "Génie Logiciel Avancé et Architectures Microservices",
        "description": "Patrons de conception, architecture microservices, Spring Cloud, Django REST, Docker, RabbitMQ et CMM/SEI.",
        "credits": 6,
        "semester": "S1",
        "max_capacity": 60,
        "course_signature": "FS-M1-INF4057",
        "filiere": "INFORMATIQUE",
        "specialty": "Système d'informations et génie logiciel",
        "assigned_lecturer_id": "ENS2026INF03",
        "assigned_lecturer_name": "Dr. Prince Manga",
        "cmm": {
            "maturity_level": CmmMaturityLevel.LEVEL_3,
            "kpa_requirements_score": 85.0,
            "kpa_architecture_score": 92.0,
            "kpa_code_quality_score": 88.0,
            "kpa_testing_ci_score": 80.0,
            "evaluator_name": "Commission CMM Génie Logiciel",
            "rubric_metrics": {
                "solidCompliance": 95,
                "microserviceDecoupling": 90,
                "testCoverage": 82,
            }
        }
    },
    {
        "faculty_code": "FS",
        "academic_level": "M1",
        "code": "INF4027",
        "title": "Ingénierie des Modèles et Génération Automatique",
        "description": "Transformation de modèles, SysML, MDA, DSL et validation sémantique des diagrammes.",
        "credits": 4,
        "semester": "S1",
        "max_capacity": 55,
        "course_signature": "FS-M1-INF4027",
        "filiere": "INFORMATIQUE",
        "specialty": "Système d'informations et génie logiciel",
        "assigned_lecturer_id": "ENS2026INF01",
        "assigned_lecturer_name": "Dr. Valery Monkam",
        "cmm": {
            "maturity_level": CmmMaturityLevel.LEVEL_3,
            "kpa_requirements_score": 82.0,
            "kpa_architecture_score": 80.0,
            "kpa_code_quality_score": 78.0,
            "kpa_testing_ci_score": 75.0,
            "evaluator_name": "Commission CMM",
            "rubric_metrics": {"modelVerification": 85}
        }
    },
    {
        "faculty_code": "FS",
        "academic_level": "L3",
        "code": "INF3015",
        "title": "Bases de Données Relationnelles et NoSQL",
        "description": "Conception relationnelle normalisée, transactions ACID, MongoDB et optimisation des requêtes.",
        "credits": 4,
        "semester": "S1",
        "max_capacity": 120,
        "course_signature": "FS-L3-INF3015",
        "filiere": "INFORMATIQUE",
        "assigned_lecturer_id": "ENS2026BD01",
        "assigned_lecturer_name": "Dr. René Ndoundam",
        "cmm": {
            "maturity_level": CmmMaturityLevel.LEVEL_2,
            "kpa_requirements_score": 72.0,
            "kpa_architecture_score": 75.0,
            "kpa_code_quality_score": 70.0,
            "kpa_testing_ci_score": 68.0,
            "evaluator_name": "Commission CMM",
            "rubric_metrics": {"acidCompliance": 80}
        }
    },
    {
        "faculty_code": "FET",
        "academic_level": "L3",
        "code": "CEG3102",
        "title": "Software Engineering and Design Patterns",
        "description": "Object-oriented analysis, UML state machines, creational and structural patterns.",
        "credits": 4,
        "semester": "S1",
        "max_capacity": 80,
        "course_signature": "FET-L3-CEG3102",
        "assigned_lecturer_id": "ENS2026SD01",
        "assigned_lecturer_name": "Pr. Emmanuel Kamgnia",
        "cmm": {
            "maturity_level": CmmMaturityLevel.LEVEL_4,
            "kpa_requirements_score": 90.0,
            "kpa_architecture_score": 89.0,
            "kpa_code_quality_score": 92.0,
            "kpa_testing_ci_score": 88.0,
            "evaluator_name": "FET Quality Board",
            "rubric_metrics": {"designClarity": 94}
        }
    },
    {
        "faculty_code": "FS",
        "academic_level": "M2",
        "code": "SIGL501",
        "title": "Audit Logiciel et Qualité CMM/SEI",
        "description": "Modèles de maturité CMMI, audits de conformité ISO, métriques de complexité cyclomatique.",
        "credits": 6,
        "semester": "S2",
        "max_capacity": 45,
        "course_signature": "FS-M2-SIGL501",
        "filiere": "INFORMATIQUE",
        "specialty": "Système d'informations et génie logiciel",
        "assigned_lecturer_id": "ENS2026SAC01",
        "assigned_lecturer_name": "Dr. Rodrigue Tchamna",
        "cmm": {
            "maturity_level": CmmMaturityLevel.LEVEL_5,
            "kpa_requirements_score": 96.0,
            "kpa_architecture_score": 98.0,
            "kpa_code_quality_score": 95.0,
            "kpa_testing_ci_score": 97.0,
            "evaluator_name": "Comité National CMM",
            "rubric_metrics": {"optimizingProcess": 98}
        }
    }
]

def seed():
    print("🌱 Initialisation des cours dans course_db...")
    created_count = 0
    for item in SAMPLE_COURSES:
        sig = item["course_signature"]
        course = Course.objects.filter(course_signature=sig).first()
        if not course:
            course = Course.objects.create(
                faculty_code=item["faculty_code"],
                academic_level=item["academic_level"],
                course_signature=sig,
                code=item["code"],
                title=item["title"],
                description=item["description"],
                filiere=item.get("filiere", ""),
                specialty=item.get("specialty", ""),
                credits=item["credits"],
                semester=item["semester"],
                max_capacity=item["max_capacity"],
                current_enrolled_count=24 if sig == "FS-M1-INF4057" else 15,
                assigned_lecturer_id=item["assigned_lecturer_id"],
                assigned_lecturer_name=item["assigned_lecturer_name"],
                is_active=True,
            )
            created_count += 1
            print(f"  + Cours créé : {course.course_signature} ({course.title})")

            # Création de l'évaluation CMM initiale
            cmm_data = item.get("cmm")
            if cmm_data:
                CmmEvaluationRecord.objects.create(
                    course=course,
                    maturity_level=cmm_data["maturity_level"],
                    kpa_requirements_score=cmm_data["kpa_requirements_score"],
                    kpa_architecture_score=cmm_data["kpa_architecture_score"],
                    kpa_code_quality_score=cmm_data["kpa_code_quality_score"],
                    kpa_testing_ci_score=cmm_data["kpa_testing_ci_score"],
                    average_grade=cmm_data["average_grade"],
                    pass_rate=cmm_data["pass_rate"],
                    evaluator_name=cmm_data["evaluator_name"],
                    rubric_metrics=cmm_data["rubric_metrics"]
                )
                print(f"    * CMM Evaluation ajoutée (Niveau {cmm_data['maturity_level']})")

    print(f"✅ Seeding terminé : {created_count} cours ajoutés. Total en base : {Course.objects.count()}")


if __name__ == '__main__':
    seed()
