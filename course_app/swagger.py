"""
Documentation interactive Swagger / OpenAPI pour le Service des Cours.
Permet de tester tous les endpoints directement dans le navigateur via Swagger UI.
Auteur: Lauren (Membre 4)
"""

from copy import deepcopy

from django.conf import settings
from django.http import JsonResponse, HttpResponse
from django.views import View

from course_app.models import (
    AcademicLevelChoices,
    Classroom,
    FacultyChoices,
)
from course_app.program_catalog import get_filiere_options, get_specialty_options

COURSE_CREATE_REQUEST_SCHEMA = {
    "type": "object",
    "required": [
        "facultyCode",
        "academicLevel",
        "filiere",
        "code",
        "title",
        "maxCapacity",
    ],
    "properties": {
        "facultyCode": {"type": "string"},
        "academicLevel": {
            "type": "string",
            "enum": [level for level, _ in AcademicLevelChoices.choices],
        },
        "filiere": {
            "type": "string",
            "description": "À sélectionner avant le code du cours.",
        },
        "code": {"type": "string", "example": "INF4057"},
        "title": {"type": "string", "example": "Génie Logiciel Avancé"},
        "description": {"type": "string", "example": "Architecture et microservices"},
        "specialty": {
            "type": "string",
            "enum": [
                "Système d'informations et génie logiciel",
                "Cybersécurité",
                "Data Science",
                "Sécurité et Réseau",
                "Toutes les spécialités",
            ],
            "example": "Toutes les spécialités",
            "description": (
                "Choisir une spécialité précise ou « Toutes les spécialités » "
                "pour un cours commun."
            ),
        },
        "credits": {"type": "integer", "example": 6},
        "semester": {"type": "string", "enum": ["S1", "S2"], "example": "S1"},
        "room": {"type": "string", "example": "300"},
        "schedule": {"type": "string", "example": "Jeudi 07:05-09:55"},
        "totalSessions": {"type": "integer", "minimum": 0, "example": 24},
        "maxCapacity": {"type": "integer", "example": 60},
        "hasPracticalScore": {"type": "boolean", "example": True},
    },
}

OPENAPI_SPEC = {
    "openapi": "3.0.3",
    "info": {
        "title": "CampusConnect - Service des Cours API",
        "description": (
            "API du Service Course. En mode DEBUG local, utilisez Authorize pour "
            "renseigner X-Course-Role et X-Course-User-Id sans jeton Auth Service. "
            "Ces en-têtes ne remplacent pas l'authentification de production. "
            "Via la Gateway, utilisez le schéma "
            "BearerAuth avec un JWT signé par Auth Service."
        ),
        "version": "1.0.0",
        "contact": {
            "name": "Lauren (Membre 4)",
            "email": "lauren@campusconnect.edu"
        }
    },
    "servers": [
        {"url": "/", "description": "Même origine (Gateway ou Course direct)"}
    ],
    "components": {
        "securitySchemes": {
            "BearerAuth": {
                "type": "http",
                "scheme": "bearer",
                "bearerFormat": "JWT",
                "description": "Jeton valide émis par Auth Service, pour les appels via la Gateway.",
            },
            "CourseActorRole": {
                "type": "apiKey",
                "in": "header",
                "name": "X-Course-Role",
                "description": "Rôle de test local: STUDENT, LECTURER, ADMIN ou ENROLLMENT_SERVICE.",
            },
            "CourseActorUserId": {
                "type": "apiKey",
                "in": "header",
                "name": "X-Course-User-Id",
                "description": "Matricule ENS de l'acteur, par exemple ENS2026INF03.",
            },
        }
    },
    "security": [
        {"BearerAuth": []},
        {"CourseActorRole": [], "CourseActorUserId": []},
    ],
    "paths": {
        "/api/courses/": {
            "get": {
                "summary": "Liste filtrée des cours",
                "description": "Catalogue public : filtrez aussi par filière et semestre.",
                "security": [],
                "parameters": [
                    {"name": "faculty", "in": "query", "description": "Filtrer par code de faculté (ex: FS, FET, FMSB)", "schema": {"type": "string"}},
                    {"name": "level", "in": "query", "description": "Filtrer par niveau académique (ex: L1, L2, L3, M1, M2)", "schema": {"type": "string"}},
                    {"name": "semester", "in": "query", "description": "Semestre (S1 ou S2)", "schema": {"type": "string", "enum": ["S1", "S2"]}},
                    {"name": "filiere", "in": "query", "description": "Filtrer par filière", "schema": {"type": "string"}},
                    {"name": "signature", "in": "query", "description": "Rechercher par signature (ex: FS-M1-INF4057)", "schema": {"type": "string"}},
                    {"name": "lecturerId", "in": "query", "description": "Matricule ENS de l'enseignant (ex: ENS2026INF03)", "schema": {"type": "string"}},
                    {"name": "search", "in": "query", "description": "Recherche textuelle par intitulé, code ou description", "schema": {"type": "string"}}
                ],
                "responses": {
                    "200": {
                        "description": "Liste des cours retournée avec succès",
                        "content": {
                            "application/json": {
                                "example": {
                                    "count": 1,
                                    "results": [
                                        {
                                            "id": 1,
                                            "courseSignature": "FS-M1-INF4057",
                                            "code": "INF4057",
                                            "title": "Génie Logiciel Avancé et Architectures Microservices",
                                            "facultyCode": "FS",
                                            "academicLevel": "M1",
                                            "credits": 6,
                                            "semester": "S1",
                                            "maxCapacity": 60,
                                            "currentEnrolledCount": 24,
                                            "availablePlaces": 36,
                                            "isFull": False,
                                            "assignedLecturerId": "ENS2026INF03",
                                            "assignedLecturerName": "Dr. Prince Manga"
                                        }
                                    ]
                                }
                            }
                        }
                    }
                }
            },
            "post": {
                "summary": "Créer un nouveau cours",
                "description": "Réservé à ADMIN. Sélectionner la faculté et la filière avant de saisir le code du cours. En FS, INFORMATIQUE/MATHEMATIQUE/PHYSIQUE préfixent le code par INF/MAT/PHY. Pour les cours M1 et plus en INFORMATIQUE, fournir aussi specialty. Utiliser « Toutes les spécialités » si le cours est commun à toutes les spécialités.",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/x-www-form-urlencoded": {
                            "schema": COURSE_CREATE_REQUEST_SCHEMA,
                        },
                        "application/json": {
                            "schema": COURSE_CREATE_REQUEST_SCHEMA,
                        }
                    }
                },
                "responses": {
                    "201": {"description": "Cours créé avec succès et événement CourseCreated émis"},
                    "400": {"description": "Signature fournie manuellement ou paramètres invalides"}
                }
            }
        },
        "/api/courses/{signature}/": {
            "get": {
                "summary": "Détails d'un cours",
                "description": "STUDENT et ADMIN peuvent consulter tout cours; LECTURER doit être affecté au cours.",
                "parameters": [
                    {"name": "signature", "in": "path", "required": True, "description": "Signature du cours (ex: FS-M1-INF4057)", "schema": {"type": "string"}}
                ],
                "responses": {
                    "200": {"description": "Détails du cours"},
                    "404": {"description": "Cours introuvable"}
                }
            },
            "patch": {
                "summary": "Modifier les détails et le planning d'un cours",
                "description": "Réservé à ADMIN. Signature, faculté et niveau sont immuables; la capacité ne peut passer sous le nombre d'inscrits.",
                "parameters": [
                    {"name": "signature", "in": "path", "required": True, "schema": {"type": "string"}}
                ],
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "properties": {
                                    "title": {"type": "string"},
                                    "description": {"type": "string"},
                                    "filiere": {"type": "string"},
                                    "credits": {"type": "integer", "minimum": 1},
                                    "semester": {"type": "string", "enum": ["S1", "S2"]},
                                    "room": {"type": "string"},
                                    "schedule": {"type": "string"},
                                    "maxCapacity": {"type": "integer", "minimum": 1},
                                    "totalSessions": {"type": "integer", "minimum": 0},
                                    "hasPracticalScore": {"type": "boolean"},
                                    "isActive": {"type": "boolean"}
                                }
                            }
                        }
                    }
                },
                "responses": {
                    "200": {"description": "Cours modifié"},
                    "400": {"description": "Champs invalides ou capacité/nombre de séances incohérent"},
                    "403": {"description": "Réservé à ADMIN"},
                    "404": {"description": "Cours introuvable"}
                }
            }
        },
        "/api/courses/grades/me/": {
            "get": {
                "summary": "Consulter mes notes",
                "description": (
                    "Réservé à STUDENT. Course résout le profil courant auprès de Student Service "
                    "(endpoint /me avec jeton, ou matricule en mode local) et ne retourne que ses notes."
                ),
                "responses": {
                    "200": {
                        "description": "Notes de l'étudiant connecté",
                        "content": {
                            "application/json": {
                                "example": {
                                    "studentId": "student-123",
                                    "count": 1,
                                    "results": [{
                                        "courseSignature": "FS-M1-INF4057",
                                        "courseTitle": "Génie Logiciel Avancé",
                                        "studentId": "student-123",
                                        "continuousAssessmentScore": "15.00",
                                        "practicalScore": "14.00",
                                        "examScore": "16.00",
                                        "finalGrade": "15.10",
                                        "letterGrade": "B",
                                        "passStatus": True,
                                        "updatedAt": "2026-12-01T12:00:00Z",
                                    }]
                                }
                            }
                        }
                    },
                    "403": {"description": "Réservé aux étudiants"},
                    "404": {"description": "Profil étudiant introuvable"},
                    "503": {"description": "Student Service indisponible"}
                }
            }
        },
        "/api/courses/{signature}/grades/": {
            "get": {
                "summary": "Lister les notes d'un cours",
                "description": "Réservé à ADMIN ou à l'enseignant affecté au cours.",
                "parameters": [
                    {"name": "signature", "in": "path", "required": True, "description": "Signature du cours", "schema": {"type": "string"}}
                ],
                "responses": {
                    "200": {"description": "Liste des notes du cours"},
                    "403": {"description": "Enseignant non affecté à ce cours"},
                    "404": {"description": "Cours introuvable"}
                }
            }
        },
        "/api/courses/{signature}/grades/{studentId}/": {
            "put": {
                "summary": "Saisir ou mettre à jour les notes d'un étudiant",
                "description": (
                    "Réservé à ADMIN ou à l'enseignant affecté. Student Service vérifie que "
                    "l'étudiant existe. Notes sur 20 ; CC 30 %, TP 20 %, examen 50 %, ou "
                    "CC 40 % et examen 60 % si le cours n'a pas de TP. Réussite à 10/20."
                ),
                "parameters": [
                    {"name": "signature", "in": "path", "required": True, "description": "Signature du cours", "schema": {"type": "string"}},
                    {"name": "studentId", "in": "path", "required": True, "description": "Identifiant du profil dans Student Service", "schema": {"type": "string"}}
                ],
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["continuousAssessmentScore", "examScore"],
                                "properties": {
                                    "continuousAssessmentScore": {"type": "number", "minimum": 0, "maximum": 20, "example": 15},
                                    "practicalScore": {"type": "number", "minimum": 0, "maximum": 20, "nullable": True, "example": 14},
                                    "examScore": {"type": "number", "minimum": 0, "maximum": 20, "example": 16},
                                    "CC": {"type": "number", "minimum": 0, "maximum": 20, "description": "Alias de continuousAssessmentScore"},
                                    "TP": {"type": "number", "minimum": 0, "maximum": 20, "nullable": True, "description": "Alias de practicalScore"},
                                    "SN": {"type": "number", "minimum": 0, "maximum": 20, "description": "Alias de examScore"},
                                }
                            }
                        }
                    }
                },
                "responses": {
                    "200": {"description": "Notes mises à jour"},
                    "201": {"description": "Notes créées"},
                    "400": {"description": "Notes hors de l'intervalle 0–20 ou TP incohérent avec le cours"},
                    "403": {"description": "Enseignant non affecté à ce cours"},
                    "404": {"description": "Cours ou étudiant introuvable"},
                    "503": {"description": "Student Service indisponible"}
                }
            }
        },
        "/api/courses/{signature}/capacity/": {
            "get": {
                "summary": "Consulter la capacité d'un cours",
                "description": "Retourne la capacité maximale, les places occupées et les places restantes.",
                "parameters": [
                    {"name": "signature", "in": "path", "required": True, "description": "Signature du cours", "schema": {"type": "string"}}
                ],
                "responses": {
                    "200": {
                        "description": "Capacité du cours",
                        "content": {
                            "application/json": {
                                "example": {
                                    "courseSignature": "FS-M1-INF4057",
                                    "maxCapacity": 60,
                                    "occupiedPlaces": 24,
                                    "availablePlaces": 36,
                                    "isFull": False,
                                    "isActive": True,
                                }
                            }
                        }
                    },
                    "/api/courses/{signature}/sessions/": {
                        "get": {
                            "summary": "Consulter les séances planifiées",
                            "description": "Réservé à ADMIN ou à l'enseignant affecté au cours.",
                            "parameters": [
                                {"name": "signature", "in": "path", "required": True, "schema": {"type": "string"}}
                            ],
                            "responses": {"200": {"description": "Séances triées par date et heure"}}
                        },
                        "post": {
                            "summary": "Planifier une séance",
                            "description": "Réservé à ADMIN. Le numéro est automatique s'il n'est pas fourni. Utilisez une salle du référentiel et l'un des créneaux de 2 h 50; 10 minutes séparent les créneaux.",
                            "parameters": [
                                {"name": "signature", "in": "path", "required": True, "schema": {"type": "string"}}
                            ],
                            "requestBody": {
                                "required": True,
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "type": "object",
                                            "required": ["sessionDate", "startTime", "endTime", "room"],
                                            "properties": {
                                                "sessionNumber": {"type": "integer", "minimum": 1},
                                                "sessionDate": {"type": "string", "format": "date", "example": "2026-12-10"},
                                                "startTime": {"type": "string", "format": "time", "example": "07:05:00"},
                                                "endTime": {"type": "string", "format": "time", "example": "09:55:00"},
                                                "room": {"type": "string", "example": "S001"}
                                            }
                                        }
                                    }
                                }
                            },
                            "responses": {
                                "201": {"description": "Séance planifiée"},
                                "400": {"description": "Salle inconnue ou horaire différent de la grille quotidienne"},
                                "409": {"description": "Numéro de séance déjà utilisé"}
                            }
                        }
                    },
                    "/api/courses/{signature}/sessions/{sessionId}/": {
                        "get": {
                            "summary": "Consulter une séance",
                            "parameters": [
                                {"name": "signature", "in": "path", "required": True, "schema": {"type": "string"}},
                                {"name": "sessionId", "in": "path", "required": True, "schema": {"type": "integer"}}
                            ],
                            "responses": {"200": {"description": "Séance"}, "404": {"description": "Séance introuvable"}}
                        },
                        "patch": {
                            "summary": "Modifier une séance planifiée",
                            "description": "Réservé à ADMIN; une séance effectuée ne peut plus être modifiée.",
                            "parameters": [
                                {"name": "signature", "in": "path", "required": True, "schema": {"type": "string"}},
                                {"name": "sessionId", "in": "path", "required": True, "schema": {"type": "integer"}}
                            ],
                            "requestBody": {
                                "required": True,
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "type": "object",
                                            "properties": {
                                                "sessionDate": {"type": "string", "format": "date"},
                                                "startTime": {"type": "string", "format": "time"},
                                                "endTime": {"type": "string", "format": "time"},
                                                "room": {"type": "string"}
                                            }
                                        }
                                    }
                                }
                            },
                            "responses": {"200": {"description": "Séance modifiée"}, "400": {"description": "Horaire invalide"}}
                        }
                    },
                    "/api/courses/{signature}/sessions/{sessionId}/validate/": {
                        "post": {
                            "summary": "Valider une séance effectuée",
                            "description": "Réservé à ADMIN ou à l'enseignant affecté; l'identité et la date de validation sont enregistrées.",
                            "parameters": [
                                {"name": "signature", "in": "path", "required": True, "schema": {"type": "string"}},
                                {"name": "sessionId", "in": "path", "required": True, "schema": {"type": "integer"}}
                            ],
                            "responses": {"200": {"description": "Séance validée"}, "403": {"description": "Enseignant non affecté"}}
                        }
                    },
                    "/api/courses/{signature}/students/": {
                        "get": {
                            "summary": "Lister les étudiants inscrits au cours",
                            "description": "Réservé à ADMIN ou à l'enseignant affecté. Les identifiants actifs viennent d'Enrollment et les profils de Student Service.",
                            "parameters": [
                                {"name": "signature", "in": "path", "required": True, "schema": {"type": "string"}}
                            ],
                            "responses": {
                                "200": {"description": "Liste matricule, nom, email et statut d'inscription"},
                                "503": {"description": "Enrollment Service ou Student Service indisponible"}
                            }
                        }
                    },
                    "/api/courses/{signature}/students/export.csv": {
                        "get": {
                            "summary": "Télécharger la liste des étudiants en CSV",
                            "description": "Réservé à ADMIN ou à l'enseignant affecté.",
                            "parameters": [
                                {"name": "signature", "in": "path", "required": True, "schema": {"type": "string"}}
                            ],
                            "responses": {"200": {"description": "Fichier CSV", "content": {"text/csv": {"schema": {"type": "string"}}}}}
                        }
                    },
                    "/api/courses/grades/me/performance/": {
                        "get": {
                            "summary": "Consulter ma performance et ma MGP",
                            "description": "Réservé à STUDENT. MGP pondérée par les crédits, tous semestres confondus ou filtrée sur S1/S2.",
                            "parameters": [
                                {"name": "semester", "in": "query", "schema": {"type": "string", "enum": ["S1", "S2"]}}
                            ],
                            "responses": {"200": {"description": "MGP, total de crédits et résultats par cours"}}
                        }
                    },
                    "/api/courses/students/{studentId}/performance/": {
                        "get": {
                            "summary": "Consulter la performance d'un étudiant",
                            "description": "Réservé à ADMIN, à l'enseignant affecté (résultats de ses cours uniquement) ou à l'étudiant concerné.",
                            "parameters": [
                                {"name": "studentId", "in": "path", "required": True, "description": "Identifiant du profil dans Student Service", "schema": {"type": "string"}},
                                {"name": "semester", "in": "query", "schema": {"type": "string", "enum": ["S1", "S2"]}}
                            ],
                            "responses": {"200": {"description": "MGP pondérée par crédits et résultats des cours"}}
                        }
                    },
                    "/api/courses/results/pv/": {
                        "get": {
                            "summary": "Télécharger le procès-verbal PDF",
                            "description": "Réservé à ADMIN. Filtrage requis par faculté, niveau et filière; semestre facultatif.",
                            "parameters": [
                                {"name": "faculty", "in": "query", "required": True, "schema": {"type": "string"}},
                                {"name": "level", "in": "query", "required": True, "schema": {"type": "string"}},
                                {"name": "filiere", "in": "query", "required": True, "schema": {"type": "string"}},
                                {"name": "semester", "in": "query", "schema": {"type": "string", "enum": ["S1", "S2"]}}
                            ],
                            "responses": {"200": {"description": "Procès-verbal téléchargeable", "content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}}, "400": {"description": "Filtres manquants ou invalides"}}
                        }
                    },
                    "404": {"description": "Cours introuvable"}
                }
            }
        },
        "/api/courses/{signature}/enrollments/": {
            "post": {
                "summary": "Réserver une place et retourner la décision d'inscription",
                "description": (
                    "Réservé au rôle ENROLLMENT_SERVICE. L'identifiant d'inscription rend "
                    "les nouvelles tentatives idempotentes. Le statut retourné est la "
                    "décision de capacité; Enrollment reste responsable du statut réel."
                ),
                "parameters": [
                    {"name": "signature", "in": "path", "required": True, "description": "Signature du cours", "schema": {"type": "string"}}
                ],
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["enrollmentId"],
                                "properties": {
                                    "enrollmentId": {"type": "string", "example": "ENR-001"}
                                }
                            }
                        }
                    }
                },
                "responses": {
                    "200": {
                        "description": "Décision de réservation (CONFIRMED, FAILED ou RELEASED)",
                        "content": {
                            "application/json": {
                                "example": {
                                    "enrollmentId": "ENR-001",
                                    "courseSignature": "FS-M1-INF4057",
                                    "enrollmentStatus": "CONFIRMED",
                                    "confirmed": True,
                                    "message": "Une place a été réservée pour cette inscription.",
                                    "reason": None,
                                    "maxCapacity": 60,
                                    "occupiedPlaces": 25,
                                    "availablePlaces": 35,
                                }
                            }
                        }
                    },
                    "400": {"description": "Identifiant d'inscription manquant ou invalide"},
                    "404": {"description": "Cours introuvable"},
                    "409": {"description": "Identifiant d'inscription déjà utilisé pour un autre cours"}
                }
            }
        },
        "/api/courses/{signature}/enrollments/{enrollmentId}/": {
            "delete": {
                "summary": "Libérer une place après abandon",
                "description": "Réservé à ENROLLMENT_SERVICE. La libération décrémente le compteur une seule fois; une répétition retourne la décision RELEASED.",
                "parameters": [
                    {"name": "signature", "in": "path", "required": True, "schema": {"type": "string"}},
                    {"name": "enrollmentId", "in": "path", "required": True, "schema": {"type": "string"}}
                ],
                "responses": {
                    "200": {"description": "Place libérée ou déjà libérée"},
                    "404": {"description": "Réservation ou cours introuvable"},
                    "409": {"description": "Réservation non confirmée ou compteur incohérent"}
                }
            }
        },
        "/api/courses/{signature}/assign-lecturer/{lecturerId}/": {
            "put": {
                "summary": "Affecter un enseignant",
                "description": "Réservé à ADMIN. Saisir dans l'URL le matricule ENS provenant du service Lecturer. Course vérifie cet identifiant directement auprès de Lecturer et reprend le nom renvoyé par Lecturer, sans consulter la table Lecturer de course_db ni accepter de nom fourni par le client. En DEBUG seulement, si la recherche par matricule retourne 404, Course consulte /me et accepte uniquement si le lecturerId du profil correspond exactement au matricule saisi. Cette solution temporaire ne reconnaît que le profil lié à auth-user-03.",
                "parameters": [
                    {"name": "signature", "in": "path", "required": True, "description": "Signature du cours", "schema": {"type": "string"}},
                    {"name": "lecturerId", "in": "path", "required": True, "description": "Matricule ENS (ex: ENS2026INF03)", "schema": {"type": "string"}}
                ],
                "responses": {
                    "200": {"description": "Enseignant affecté avec succès et événement CourseAssignedToLecturer émis"},
                    "400": {"description": "Enseignant non éligible"},
                    "404": {"description": "Cours ou enseignant introuvable"},
                    "503": {"description": "Service Lecturer inaccessible"}
                }
            }
        },
        "/api/courses/{signature}/performance-cmm/": {
            "get": {
                "summary": "Suivi CMM",
                "description": "Tous les rôles peuvent consulter le CMM; LECTURER doit être affecté au cours.",
                "parameters": [
                    {"name": "signature", "in": "path", "required": True, "description": "Signature du cours", "schema": {"type": "string"}}
                ],
                "responses": {
                    "200": {"description": "Indicateurs de performance et maturité CMM"}
                }
            }
        },
        "/api/courses/{signature}/cmm-metrics/": {
            "post": {
                "summary": "Enregistrer des métriques CMM",
                "description": "ADMIN ou LECTURER affecté au cours peut enregistrer une évaluation CMM.",
                "parameters": [
                    {"name": "signature", "in": "path", "required": True, "description": "Signature du cours", "schema": {"type": "string"}}
                ],
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["maturityLevel"],
                                "properties": {
                                    "maturityLevel": {"type": "integer", "minimum": 1, "maximum": 5, "example": 3},
                                    "kpaRequirementsScore": {"type": "number", "example": 85.0},
                                    "kpaArchitectureScore": {"type": "number", "example": 90.0},
                                    "kpaCodeQualityScore": {"type": "number", "example": 80.0},
                                    "kpaTestingCiScore": {"type": "number", "example": 78.0},
                                    "evaluatorName": {"type": "string", "example": "Comité Pédagogique"}
                                }
                            }
                        }
                    }
                },
                "responses": {
                    "201": {"description": "Indicateurs CMM enregistrés avec succès"},
                    "400": {"description": "Niveau CMM invalide ou champs de notes académiques fournis; utiliser l'endpoint de notes"}
                }
            }
        },
        "/api/courses/health/": {
            "get": {
                "summary": "Vérification de santé du microservice",
                "description": "Endpoint de monitoring pour Eureka et l'API Gateway.",
                "security": [],
                "responses": {
                    "200": {"description": "Service opérationnel"}
                }
            }
        },
        "/api/courses/meta/options/": {
            "get": {
                "summary": "Options universitaires normalisées",
                "description": "Retourne les listes des facultés, niveaux, semestres et filières. Pour FS, INF/MAT/PHY déterminent la filière. Fournir facultyCode=FS&filiere=INFORMATIQUE pour obtenir les spécialités Informatique.",
                "security": [],
                "parameters": [
                    {"name": "facultyCode", "in": "query", "description": "Code faculté (ex: FS)", "schema": {"type": "string"}},
                    {"name": "filiere", "in": "query", "description": "Filière pour retourner ses spécialités (ex: INFORMATIQUE)", "schema": {"type": "string"}}
                ],
                "responses": {
                    "200": {"description": "Métadonnées retournées"}
                }
            }
        },
        "/api/courses/lecturers/": {
            "get": {
                "summary": "Liste des enseignants universitaires",
                "description": "Réservé à ADMIN. Relais direct vers GET /api/lecturers/colleagues du service Lecturer; la réponse provient de la base Lecturer et aucune donnée de la table Lecturer de course_db n'est utilisée.",
                "parameters": [
                    {"name": "faculty", "in": "query", "description": "Filtrer par faculté (ex: FS, FET)", "schema": {"type": "string"}},
                    {"name": "filiere", "in": "query", "description": "Filtrer par filière", "schema": {"type": "string"}},
                    {"name": "search", "in": "query", "description": "Recherche par nom ou matricule enseignant", "schema": {"type": "string"}}
                ],
                "responses": {
                    "200": {
                        "description": "Liste des enseignants retournée avec succès",
                        "content": {
                            "application/json": {
                                "example": [
                                    {
                                        "id": 1,
                                        "lecturerId": "ENS2026INF03",
                                        "fullName": "Dr. Prince Manga",
                                        "email": "prince.manga@campusconnect.edu",
                                        "filiere": "INFORMATIQUE",
                                        "specialty": "Système d'informations et génie logiciel",
                                        "facultyCode": "FS",
                                        "isActive": True
                                    }
                                ]
                            }
                        },
                        "503": {"description": "Service Lecturer inaccessible"}
                    }
                }
            }
        }
    }
}

# Endpoint definitions are first-class OpenAPI paths; keep them out of the
# neighboring capacity operation's response map.
_capacity_responses = OPENAPI_SPEC["paths"][
    "/api/courses/{signature}/capacity/"
]["get"]["responses"]
for _path in tuple(_capacity_responses):
    if _path.startswith("/api/courses/"):
        OPENAPI_SPEC["paths"][_path] = _capacity_responses.pop(_path)

OPENAPI_SPEC["paths"]["/api/courses/classrooms/"] = {
    "get": {
        "summary": "Lister les salles et amphithéâtres",
        "description": "Réservé à ADMIN. Retourne le référentiel des salles enregistré dans course_db.",
        "responses": {
            "200": {
                "description": "Référentiel des salles",
                "content": {
                    "application/json": {
                        "example": [
                            {"roomCode": "S001", "roomType": "CLASSROOM", "isActive": True},
                            {"roomCode": "300", "roomType": "AMPHITHEATER", "isActive": True},
                        ]
                    }
                },
            }
        },
    }
}

OPENAPI_SPEC["paths"]["/api/courses/schedules/availability/"] = {
    "get": {
        "summary": "Lister les créneaux libres d'un cours",
        "description": (
            "Réservé à ADMIN. Un créneau est bloqué si une séance datée d'un autre "
            "cours partage au moins un étudiant actif avec le cours cible. "
            "L'occupation physique d'une salle n'entre pas dans ce calcul."
        ),
        "parameters": [
            {
                "name": "courseSignature",
                "in": "query",
                "required": True,
                "schema": {"type": "string", "example": "FS-M1-INF4057"},
            },
            {
                "name": "date",
                "in": "query",
                "required": True,
                "schema": {"type": "string", "format": "date", "example": "2026-12-10"},
            },
        ],
        "responses": {
            "200": {
                "description": "Créneaux quotidiens encore disponibles pour les étudiants du cours",
                "content": {
                    "application/json": {
                        "example": {
                            "courseSignature": "FS-M1-INF4057",
                            "date": "2026-12-10",
                            "policy": {
                                "opensAt": "07:05",
                                "closesAt": "18:55",
                                "sessionMinutes": 170,
                                "breakMinutes": 10,
                            },
                            "count": 4,
                            "results": [
                                {"startTime": "07:05", "endTime": "09:55"},
                                {"startTime": "10:05", "endTime": "12:55"},
                                {"startTime": "13:05", "endTime": "15:55"},
                                {"startTime": "16:05", "endTime": "18:55"},
                            ],
                        }
                    }
                },
            },
            "400": {"description": "Date ou signature manquante ou invalide"},
            "404": {"description": "Cours introuvable"},
            "503": {"description": "Enrollment Service indisponible"},
        },
    }
}


class OpenApiJsonView(View):
    def get(self, request):
        spec = deepcopy(OPENAPI_SPEC)
        create_schema = spec["paths"]["/api/courses/"]["post"][
            "requestBody"
        ]["content"]["application/x-www-form-urlencoded"]["schema"]
        create_properties = create_schema["properties"]
        create_properties["facultyCode"]["enum"] = [
            "",
            *(code for code, _ in FacultyChoices.choices),
        ]
        filiere_options = {
            option
            for faculty_code, _ in FacultyChoices.choices
            for option in get_filiere_options(faculty_code)
        }
        create_properties["filiere"]["enum"] = [
            "",
            *sorted(filiere_options, key=str.casefold),
        ]
        create_properties["room"]["enum"] = list(
            Classroom.objects.filter(is_active=True)
            .order_by("room_code")
            .values_list("room_code", flat=True)
        )
        create_properties["specialty"]["enum"] = get_specialty_options(
            "FS",
            "INFORMATIQUE",
        )
        return JsonResponse(spec)


class SwaggerUiView(View):
    """
    Interface utilisateur Swagger interactive (Swagger UI).
    """
    def get(self, request):
        html = """<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8">
  <title>CampusConnect - Swagger UI (Service des Cours)</title>
  <link rel="stylesheet" type="text/css" href="https://unpkg.com/swagger-ui-dist@5/swagger-ui.css" />
  <style>
    html { box-sizing: border-box; overflow: -moz-scrollbars-vertical; overflow-y: scroll; }
    *, *:before, *:after { box-sizing: inherit; }
    body { margin:0; background: #fafafa; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
    .topbar { background-color: #0f172a !important; padding: 12px 0; }
    .topbar a { color: #ffffff !important; font-weight: bold; text-decoration: none; font-size: 18px; margin-left: 20px; }
  </style>
</head>
<body>
  <div class="topbar">
    <a href="#">🎓 CampusConnect — Service des Cours (Documentation Swagger)</a>
  </div>
  <div id="swagger-ui"></div>
  <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
  <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-standalone-preset.js"></script>
  <script>
    window.onload = function() {
      window.ui = SwaggerUIBundle({
        url: "/api/courses/openapi.json",
        dom_id: '#swagger-ui',
        deepLinking: true,
        requestInterceptor: function(request) {
          const path = new URL(request.url, window.location.origin).pathname;
          const devAuthEnabled = __COURSE_DEV_AUTH_ENABLED__;
          if (devAuthEnabled && path.startsWith('/api/courses/')) {
            request.headers = request.headers || {};
            const headerNames = Object.keys(request.headers).map(
              name => name.toLowerCase()
            );
            if (!headerNames.includes('x-course-role')) {
              request.headers['X-Course-Role'] = 'ADMIN';
            }
            if (!headerNames.includes('x-course-user-id')) {
              request.headers['X-Course-User-Id'] = 'ADMIN';
            }
          }
          const contentType = Object.entries(request.headers || {})
            .find(([name]) => name.toLowerCase() === 'content-type');
          if (
            request.method === 'POST'
            && path === '/api/courses/'
            && contentType
            && contentType[1].includes('application/x-www-form-urlencoded')
            && typeof request.body === 'string'
          ) {
            const form = new URLSearchParams(request.body);
            const prefixByFiliere = {
              INFORMATIQUE: 'INF',
              MATHEMATIQUE: 'MAT',
              PHYSIQUE: 'PHY'
            };
            const prefix = form.get('facultyCode') === 'FS'
              ? prefixByFiliere[form.get('filiere')]
              : '';
            if (prefix) {
              const code = (form.get('code') || '').toUpperCase();
              const suffix = code.replace(/^(INF|MAT|PHY)/, '');
              form.set('code', prefix + suffix);
            }
            if (!['M1', 'M2', 'DOC'].includes(form.get('academicLevel'))) {
              form.delete('specialty');
            }
            request.body = form.toString();
          }
          return request;
        },
        presets: [
          SwaggerUIBundle.presets.apis,
          SwaggerUIStandalonePreset
        ],
        layout: "BaseLayout"
      });

      const updateCourseCreateFields = function() {
        const operation = document.querySelector(
          '#operations-default-post_api_courses_'
        );
        if (!operation) return;

        const faculty = operation.querySelector(
          'tr[data-property-name="facultyCode"] select'
        );
        const filiere = operation.querySelector(
          'tr[data-property-name="filiere"] select'
        );
        const code = operation.querySelector(
          'tr[data-property-name="code"] input'
        );
        const level = operation.querySelector(
          'tr[data-property-name="academicLevel"] select'
        );
        const specialtyRow = operation.querySelector(
          'tr[data-property-name="specialty"]'
        );
        if (!faculty || !filiere || !code || !level || !specialtyRow) return;

        filiere.disabled = !faculty.value;
        code.disabled = !faculty.value || !filiere.value;
        if (!faculty.value || !filiere.value) {
          if (code.value) setFormControlValue(code, '', 'input');
        } else if (faculty.value === 'FS') {
          const prefixByFiliere = {
            INFORMATIQUE: 'INF',
            MATHEMATIQUE: 'MAT',
            PHYSIQUE: 'PHY'
          };
          const prefix = prefixByFiliere[filiere.value];
          if (prefix) {
            const currentCode = code.value.toUpperCase().replace(/\s+/g, '');
            const suffix = currentCode.replace(/^(INF|MAT|PHY)/, '');
            const prefixedCode = prefix + suffix;
            if (currentCode !== prefixedCode) {
              setFormControlValue(code, prefixedCode, 'input');
            }
          }
        }

        const showSpecialty = ['M1', 'M2', 'DOC'].includes(level.value);
        specialtyRow.style.display = showSpecialty ? '' : 'none';
        if (!showSpecialty) {
          const specialty = specialtyRow.querySelector('select');
          if (specialty) specialty.value = '';
        }
      };

      const setFormControlValue = function(control, value, eventName) {
        const prototype = control instanceof HTMLSelectElement
          ? HTMLSelectElement.prototype
          : HTMLInputElement.prototype;
        const setter = Object.getOwnPropertyDescriptor(prototype, 'value').set;
        setter.call(control, value);
        control.dispatchEvent(new Event(eventName, { bubbles: true }));
      };

      document.addEventListener('change', function(event) {
        const operation = document.querySelector(
          '#operations-default-post_api_courses_'
        );
        if (!operation) return;

        if (
          event.target.matches(
            '#operations-default-post_api_courses_ tr[data-property-name="facultyCode"] select'
          )
        ) {
          const filiere = operation.querySelector(
            'tr[data-property-name="filiere"] select'
          );
          const code = operation.querySelector(
            'tr[data-property-name="code"] input'
          );
          if (filiere) setFormControlValue(filiere, '', 'change');
          if (code) setFormControlValue(code, '', 'input');
        }
        updateCourseCreateFields();
      });
      document.addEventListener('input', updateCourseCreateFields);
      new MutationObserver(updateCourseCreateFields).observe(
        document.body,
        { childList: true, subtree: true }
      );
    };
  </script>
</body>
</html>"""
        html = html.replace(
            "__COURSE_DEV_AUTH_ENABLED__",
            str(settings.DEBUG and settings.COURSE_DEV_ROLE_HEADERS).lower(),
        )
        return HttpResponse(html, content_type="text/html")
