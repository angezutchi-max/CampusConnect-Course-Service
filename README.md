# CampusConnect — Microservice des Cours (`course-service`)
**Membre de l'équipe :** Lauren (Membre 4)
**Matière :** INF 4057 — Architecture de Microservices
**Technologie :** Python 3.8 / Django 3.2 / Django REST Framework
**Base de données isolée :** `course_db` (`course_db.sqlite3`)
**Port par défaut :** 8000 (Routé via Spring Cloud Gateway sur le port 8080 : `/api/courses/**`)

---

## 1. Respect des Principes SOLID et Patrons de Conception

| Principe / Patron | Implémentation dans le service |
|---|---|
| **Single Responsibility Principle (SRP)** | `CourseSignatureValidator` : validateur dédié uniquement à la cohérence des signatures de cours. Modèles séparés des sérialiseurs et de la logique événementielle. |
| **Open / Closed Principle (OCP)** | Découpage extensible des stratégies de validation et des indicateurs de maturité CMM sans altérer le modèle de base. |
| **Builder & Factory Patterns** | `CourseBuilder` et `CourseFactory` (`course_app/patterns/builder.py`) garantissant une instanciation sécurisée, l'unicité des signatures et le respect des capacités maximales (> 0). |
| **Transactional Outbox + RabbitMQ** | `CourseEventPublisher` enregistre les événements dans la même transaction que le changement métier; la commande `publish_course_events` publie sur l'échange durable `courses.events` et ne marque les événements publiés qu'après confirmation RabbitMQ. |
| **Dependency Inversion (DIP)** | Contrôleurs REST découplés des implémentations de transport et d'accès aux données. |

---

## 2. Spécification des Points de Terminaison REST

| Méthode | URL | Description | Rôles autorisés |
|---|---|---|---|
| `GET` | `/api/courses/` | Catalogue public filtrable (`?faculty=FS&level=M1&semester=S1&filiere=...&signature=...&search=...`) | PUBLIC |
| `POST` | `/api/courses/` | Création d'un cours avec génération automatique de la signature par Factory/Builder | ADMIN |
| `GET` | `/api/courses/{signature}/` | Détails complets d'un cours par sa signature | STUDENT, LECTURER, ADMIN |
| `PATCH` | `/api/courses/{signature}/` | Modifier les détails, la filière, la salle, l'horaire et le nombre de séances | ADMIN |
| `GET`, `POST` | `/api/courses/{signature}/sessions/` | Consulter ou planifier les séances datées sur les créneaux autorisés | LECTURER affecté (GET), ADMIN |
| `GET`, `PATCH` | `/api/courses/{signature}/sessions/{sessionId}/` | Consulter ou modifier une séance planifiée | LECTURER affecté (GET), ADMIN |
| `POST` | `/api/courses/{signature}/sessions/{sessionId}/validate/` | Valider une séance effectuée | LECTURER affecté, ADMIN |
| `GET` | `/api/courses/{signature}/students/` | Liste des étudiants inscrits avec matricule et profil | LECTURER affecté, ADMIN |
| `GET` | `/api/courses/{signature}/students/export.csv` | Télécharger cette liste au format CSV | LECTURER affecté, ADMIN |
| `GET` | `/api/courses/grades/me/` | Notes de l'étudiant connecté, résolu auprès du Student Service | STUDENT |
| `GET` | `/api/courses/grades/me/performance/?semester=S1` | Résultats et MGP pondérée par les crédits, filtrable par semestre | STUDENT |
| `GET` | `/api/courses/students/{studentId}/performance/?semester=S1` | Performance/MGP d'un profil étudiant, filtrable par semestre | ADMIN, LECTURER (cours affectés), étudiant concerné |
| `GET` | `/api/courses/results/pv/?faculty=FS&level=M1&filiere=INFORMATIQUE` | Générer et télécharger le procès-verbal PDF | ADMIN |
| `GET` | `/api/courses/{signature}/grades/` | Liste des notes du cours | LECTURER affecté, ADMIN |
| `PUT` | `/api/courses/{signature}/grades/{studentId}/` | Saisie/mise à jour des notes et calcul du résultat final | LECTURER affecté, ADMIN |
| `GET` | `/api/courses/{signature}/capacity/` | Capacité maximale, places occupées et restantes | STUDENT, LECTURER, ADMIN, ENROLLMENT_SERVICE |
| `POST` | `/api/courses/{signature}/enrollments/` | Réservation atomique d'une place et décision `CONFIRMED` ou `FAILED` (requiert `enrollmentId`) | ENROLLMENT_SERVICE |
| `DELETE` | `/api/courses/{signature}/enrollments/{enrollmentId}/` | Libérer idempotemment une place après abandon | ENROLLMENT_SERVICE |
| `PUT` | `/api/courses/{signature}/assign-lecturer/{lecturerId}/` | Affectation d'un enseignant après vérification de son éligibilité | ADMIN |
| `GET` | `/api/courses/{signature}/performance-cmm/` | Niveau de maturité CMM et indicateurs logiciels (KPA) du cours | LECTURER, ADMIN, STUDENT |
| `POST` | `/api/courses/{signature}/cmm-metrics/` | Enregistrement des indicateurs CMM/KPA (niveau 1 à 5) | LECTURER, ADMIN |
| `GET` | `/api/courses/lecturers/` | Relais direct vers `GET LECTURER_SERVICE_URL/colleagues` | ADMIN |
| `GET` | `/api/courses/classrooms/` | Référentiel des salles de classe et amphithéâtres | ADMIN |
| `GET` | `/api/courses/schedules/availability/?courseSignature=...&date=YYYY-MM-DD` | Créneaux libres au regard des étudiants actifs du cours | ADMIN |
| `GET` | `/api/courses/meta/options/?facultyCode=FS` | Filières FS; ajouter `&filiere=INFORMATIQUE` pour obtenir les spécialités Informatique | PUBLIC |
| `GET` | `/api/courses/health/` | Endpoint de santé pour l'API Gateway et Eureka | PUBLIC |

### Communication Course ↔ Lecturer

L'affectation se fait avec `PUT /api/courses/{signature}/assign-lecturer/{lecturerId}/`.
Course appelle Lecturer en HTTP côté serveur (pas depuis le navigateur) à
`GET {LECTURER_SERVICE_URL}/{lecturerId}`. L'adresse directe actuellement
configurée est `http://192.168.253.183:8085/api/lecturers`; Course (`192.168.253.186`)
et Lecturer doivent pouvoir se joindre sur le réseau et le port `8085`.

Course transmet les en-têtes reçus ou construits pour l'acteur : `Authorization`
si présent, `X-User-Id` et `X-User-Role`. En mode local (`DEBUG=True` et
`COURSE_DEV_ROLE_HEADERS=True`), l'identifiant `auth-user-03` est aussi envoyé
dans `authUserId` et `X-User-Id`; Swagger utilise normalement le rôle `ADMIN`.
`LECTURER_SERVICE_AUTH_USER_ID` permet de changer cette valeur de test. Ces
en-têtes locaux ne sont pas ajoutés hors DEBUG. La réponse Lecturer fournit le
nom retenu par Course (`fullName`, `name`, ou `firstName` + `lastName`) et,
si elle le précise, le statut d'emploi doit être `ACTIVE`. Le nom saisi par le
client n'est pas utilisé comme source de vérité.

Le Swagger Lecturer actuellement disponible expose `/api/lecturers/me`, mais
pas de recherche par matricule. En attendant `GET /api/lecturers/{lecturerId}`,
un repli **DEBUG uniquement** appelle `/api/lecturers/me` si la recherche
directe retourne 404. L'affectation n'est acceptée que si le `lecturerId`
renvoyé par `/me` correspond exactement au matricule demandé. Avec
`auth-user-03`, cela permet de confirmer le profil associé à cette identité
(actuellement `ENS2026INF01`), mais pas de rechercher arbitrairement d'autres
enseignants. Quand Lecturer fournira le GET par ID, Course devra pouvoir
utiliser cette route et le repli `/me` pourra être retiré.

La table historique `Lecturer` de `course_db` n'est pas consultée pour les
affectations; `seed_data.py` ne l'alimente plus. La migration
`0014_deactivate_course_db_lecturers` marque inactives les lignes existantes,
sans les supprimer. Exécuter `python3 manage.py migrate` sur chaque base Course
déployée.

`GET /api/courses/lecturers/` relaie `GET` vers
`{LECTURER_SERVICE_URL}/colleagues`, la route de liste visible dans le Swagger
actuel de Lecturer. Course transmet les filtres de requête et les en-têtes
d'identité; la réponse provient du service Lecturer, pas de la table locale
CourseDB. `/api/lecturers/me` est le profil de l'appelant et n'est pas utilisé
pour afficher la liste.

### Basculer les appels Lecturer vers l'API Gateway plus tard

Course n'a pas besoin de modifier son code pour changer de transport : l'URL est
configurable par `LECTURER_SERVICE_URL`. La Gateway du dépôt route déjà
`/api/lecturers/**`, mais sa configuration actuelle utilise par défaut
`STUDENT-SERVICE` comme destination Lecturer. Avant la bascule, son responsable
doit corriger la destination ou démarrer la Gateway avec
`LECTURER_SERVICE_NAME=LECTURER-SERVICE`, et vérifier que le service Lecturer
est enregistré dans Eureka sous ce nom exact.

Quand l'Auth Service et la Gateway seront opérationnels :

1. Utiliser une adresse de Gateway joignable **depuis la machine Course** et
   un JWT valide pour cette Gateway.
2. Configurer Course avec `LECTURER_SERVICE_URL` pointant sur le chemin Gateway
   (ne pas inclure un matricule dans la valeur) :

   ```bash
   LECTURER_SERVICE_URL=http://<IP_GATEWAY>:8080/api/lecturers \
   python3 manage.py runserver 0.0.0.0:8000
   ```

3. Envoyer le JWT au endpoint Course via la Gateway. Course transmet `Authorization`
   et les en-têtes d'identité à l'appel Lecturer; le code de test `auth-user-03`
   n'est utilisé qu'en DEBUG et doit être désactivé pour ce déploiement.
4. Vérifier depuis la machine Course que le chemin Gateway répond, puis tester
   l'affectation. Le HTTP direct vers `192.168.253.183:8085` ne sera alors plus
   utilisé pour les appels Lecturer.

La Gateway exige un JWT pour les routes non publiques. Tant que Auth n'est pas
disponible, le mode direct DEBUG reste le chemin de test prévu. La Gateway
utilise Eureka pour résoudre la destination Lecturer; elle ne remplace ni
l'enregistrement Eureka ni la connectivité réseau entre ses services.

Course ne crée pas de profils enseignants : cette responsabilité appartient au
service Lecturer. Course ne conserve que le matricule et le nom associé dans les
cours; le service Lecturer reste la source de vérité. Les matricules suivent le format
`ENS<année><code filière><ordre>`; les matricules historiques ont été convertis
par migration et ne sont plus acceptés par l'API. En FS, les codes de cours
préfixés par `INF`, `MAT` et `PHY` déterminent respectivement les filières
`INFORMATIQUE`, `MATHEMATIQUE` et `PHYSIQUE`. Pour un cours d'Informatique en
M1/M2/DOC, la spécialité est stockée séparément de la filière et se choisit
dans les options de `GET /api/courses/meta/options/?facultyCode=FS&filiere=INFORMATIQUE`.

Les séances sont planifiées avec une date, une heure de début/fin et une salle.
Le référentiel en base contient les salles `S001`–`S008`, `S101`–`S111` et les
amphithéâtres `300`, `350`, `500`, `1001`, `1002` et `1003`. La grille quotidienne
en base va de 07:05 à 18:55, avec des séances de 2 h 50 et 10 minutes de pause :
07:05–09:55, 10:05–12:55, 13:05–15:55 et 16:05–18:55.
La disponibilité est calculée pour une date et un cours cible à partir des séances
datées et des listes d'étudiants actifs du service Enrollment. Seuls les conflits
avec au moins un étudiant inscrit en commun bloquent un créneau; l'occupation
physique d'une salle par un autre groupe n'est pas prise en compte.
Le nombre `totalSessions` est défini par l'administration et augmente si une
séance créée dépasse ce total.
L'enseignant affecté valide les séances réalisées; une séance validée devient
non modifiable. La MGP est calculée comme la moyenne des notes finales pondérée
par les crédits des cours dont les résultats sont disponibles.

Les réponses JSON des routes `/api/` sont détaillées dans le terminal avec la méthode, l'URL et le code HTTP. Les champs sensibles tels que les emails et jetons sont masqués.

### Découverte Eureka et API Gateway

Lors du lancement de `runserver`, le service s'enregistre auprès d'Eureka et renouvelle son bail toutes les 30 secondes. Configurez `EUREKA_SERVER_URL` et `COURSE_SERVICE_IP` pour que l'adresse annoncée soit joignable par Eureka et les autres services. Utilisez `COURSE_EUREKA_ENABLED=False` pour désactiver explicitement l'enregistrement local.

La Spring Cloud Gateway est disponible dans `../api-gateway`. Elle expose
`/api/courses/**`, valide les JWT, puis route vers `lb://COURSE-SERVICE`.
Course vérifie aussi le secret partagé Gateway pour ne pas faire confiance aux
en-têtes d'identité fournis directement par un client. En développement local
(`DEBUG=True`), Swagger accepte les en-têtes de test `X-Course-Role` et
`X-Course-User-Id` sans jeton Auth Service. Swagger ajoute automatiquement
l'acteur de test `ADMIN` pour faciliter la création locale; utiliser
`Authorize` avec `CourseActorRole` et `CourseActorUserId` pour choisir un autre
acteur. Cette authentification de test est désactivée lorsque `DEBUG=False`;
`COURSE_DEV_ROLE_HEADERS=False` permet aussi de la désactiver explicitement.

La liste filtrée `GET /api/courses/` est publique (y compris via la Gateway).
Les autres rôles sont vérifiés par l'API Course. Pour tester avant l'intégration
avec Auth, le service accepte les en-têtes `X-Course-Role` et
`X-Course-User-Id` lorsque `DEBUG=True` et `COURSE_DEV_ROLE_HEADERS=True`;
cette dernière option est activée par défaut en mode DEBUG et peut être
désactivée explicitement. Cette identité de développement est un mécanisme
temporaire de test, pas une authentification de production.

### Tester Course sans Auth ni Gateway, avec Eureka

Eureka doit déjà être démarré et accessible sur `192.168.253.183:8761`. Sur la
machine qui héberge Course (`192.168.253.186`), initialisez la base si nécessaire
puis démarrez Django en mode développement avec son enregistrement Eureka actif :

```bash
cd ~/Bureau/CampusConnect-INF4057/services/course-service
python3 manage.py migrate
python3 seed_data.py
DJANGO_DEBUG=True COURSE_DEV_ROLE_HEADERS=True COURSE_EUREKA_ENABLED=True \
EUREKA_SERVER_URL=http://192.168.253.183:8761/eureka/ \
LECTURER_SERVICE_URL=http://192.168.253.183:8085/api/lecturers \
COURSE_SERVICE_IP=192.168.253.186 COURSE_SERVICE_PORT=8000 \
python3 manage.py runserver 0.0.0.0:8000
```

Le testeur ouvre `http://192.168.253.186:8000/swagger/` (remplacer l'adresse si
l'IP de la machine Course change). En mode local, Swagger ajoute l'acteur
`ADMIN` automatiquement; aucun jeton ni clic sur **Authorize** n'est requis
pour créer un cours. Pour tester avec un autre rôle, utiliser **Authorize** et
renseigner `CourseActorRole` et `CourseActorUserId`.

Cette identité est entièrement simulée par Course : aucun JWT ni Gateway n'est
requis. Eureka sert à l'enregistrement/découverte du service; il ne relaie pas
les requêtes HTTP du navigateur. C'est pourquoi le testeur ouvre l'adresse
réseau du service Course sur le port 8000. Limitez cet accès au réseau de
confiance de l'équipe et arrêtez le service après les tests. N'utilisez jamais
cette configuration en production : tout client qui atteint ce serveur peut
choisir son rôle.

Les routes de capacité, catalogue, CMM et réservation Enrollment fonctionnent
sans les autres services. Les routes de notes `grades/me` et de création/mise à
jour d'une note contactent Student Service et ne peuvent pas être testées de
bout en bout sans ce service (ou un stub de test). L'affectation d'un enseignant
peut aussi consulter le service externe des enseignants.

- Les étudiants consultent le catalogue, les détails et le CMM.
- Les étudiants consultent leurs résultats via `GET /api/courses/grades/me/`; l'API résout leur profil auprès de Student Service et ne prend pas d'identifiant étudiant arbitraire.
- Les enseignants consultent uniquement les cours qui leur sont affectés et peuvent enregistrer leurs notes et le CMM de ces cours.
- Les administrateurs gèrent les cours, les affectations, les notes et les évaluations CMM; les profils enseignants sont créés par le service Lecturer.
- La liste en lecture seule des enseignants est réservée aux administrateurs. Les routes de santé et de métadonnées restent publiques.

Pour la Faculté des Sciences (FS), les niveaux L1 à L3 utilisent les filières
`INFORMATIQUE`, `MATHEMATIQUE` et `PHYSIQUE`. À partir de M1, les options
enregistrées sont les spécialités Informatique : `Système d'informations et
génie logiciel`, `Cybersécurité`, `Data Science` et `Sécurité et Réseau`.
L'option `Toutes les spécialités` permet d'indiquer qu'un cours M1 ou supérieur
en Informatique est commun à toutes les spécialités. Elle est enregistrée dans
le champ `specialty` et les options sont retournées par
`GET /api/courses/meta/options/?facultyCode=FS&filiere=INFORMATIQUE`.
Le service valide également ces valeurs lors de la création ou modification
d'un cours FS. Dans Swagger, le niveau et la salle sont des listes alimentées
par les valeurs autorisées et le référentiel actif; le champ de spécialité
n'apparaît qu'aux niveaux M1, M2 et DOC, auxquels la validation Course le rend
applicable.

### Intégration du service Enrollment

Le service Enrollment peut lire les compteurs d'un cours avec `GET /api/courses/{signature}/capacity/`.
Pour prendre une place sans dépasser la capacité, il appelle
`POST /api/courses/{signature}/enrollments/` avec `{"enrollmentId": "<identifiant>"}`.
La réservation est atomique et idempotente pour cet identifiant. La réponse contient
`enrollmentStatus: "CONFIRMED"` si une place est réservée, sinon `"FAILED"` (avec une
raison telle que `COURSE_FULL` ou `COURSE_INACTIVE`). Enrollment doit appliquer cette
décision à son propre enregistrement; le course-service ne crée ni ne gère les inscriptions.
En local, les deux endpoints peuvent être testés avec les en-têtes `X-Course-Role:
ENROLLMENT_SERVICE` et `X-Course-User-Id: enrollment-service`.

### Délimitation des services et ordre d'intégration

- **Auth et Student : frontend JavaScript/React Native uniquement** dans le périmètre de Lauren; les écrans préparent les appels vers les endpoints backend fournis par leurs responsables. Ne pas modifier leurs backends ni leurs données depuis le dépôt Course.
- **Course : frontend JavaScript/React Native + backend Django REST**. Le backend et son contrat OpenAPI/Swagger sont développés et validés indépendamment d'Auth et Student, puis le frontend est connecté aux endpoints vérifiés.
- La gestion des cours inclut le modèle de maturité **CMM/SE** ainsi que les résultats académiques individuels. Le CMM décrit la maturité du processus logiciel, distincte des notes d'étudiants.

### Notes académiques et Student Service

Chaque résultat est identifié par le cours et l'identifiant du profil étudiant renvoyé par Student Service. Les bases restent isolées : Course conserve les notes, et Student Service reste la source de vérité pour le profil. Pour créer ou mettre à jour les notes, Course vérifie l'étudiant via `GET /api/students/{studentId}`. Pour le dashboard, `GET /api/courses/grades/me/` résout le profil courant avec `GET /api/students/me` lorsque le jeton est transmis; en développement sans jeton, la résolution utilise `GET /api/students/by-matricule/{matricule}`.

Configurez `API_GATEWAY_URL` (par défaut `http://10.123.36.183:8080`) ou
`STUDENT_SERVICE_URL` (base de `/api/students`) et, si nécessaire,
`STUDENT_SERVICE_AUTH_TOKEN`. Le jeton Authorization reçu est transmis au
Student Service. Les erreurs ou indisponibilités de Student Service sont
renvoyées explicitement; Course ne crée pas de faux profil étudiant.

Pour le roster, configurez `ENROLLMENT_SERVICE_URL` (base de `/api/enrollments`,
par défaut `http://localhost:8002/api/enrollments`). Course demande les IDs
actifs à `GET /courses/{courseSignature}/students` puis résout chaque profil
auprès de Student Service. La Gateway du dépôt ne route pas Enrollment; ce
service doit donc être joignable directement ou une route doit être ajoutée à
la Gateway pour votre déploiement.

Les notes sont sur 20 : contrôle continu 30 %, travaux pratiques 20 %, examen 50 %. Pour les cours sans travaux pratiques, les pondérations sont contrôle continu 40 % et examen 60 %. La réussite est accordée à partir de 10/20. Les lettres sont calculées ainsi : A (16+), B (14–15,99), C (12–13,99), D (10–11,99), F (<10).

---

## 3. Format Structuré des Signatures de Cours
La signature de chaque cours est générée automatiquement à partir de la faculté,
du niveau académique et du code fourni :
`<CODE_FACULTE>-<NIVEAU_ACADEMIQUE>-<CODE_COURS>`
*Exemples :*
- `FS-M1-INF4057` : Faculté des Sciences, Master 1, Génie Logiciel Avancé
- `FS-M1-INF4027` : Faculté des Sciences, Master 1, Ingénierie des Modèles
- `FET-L3-CEG3102` : Faculty of Engineering, Licence 3, Software Engineering

---

## 4. Démarrage et Tests

### Exécuter les tests unitaires et d'intégration :
```bash
python3 manage.py test
```

### Initialiser la base de données et les données de démonstration :
```bash
python3 manage.py migrate
python3 seed_data.py
```

Le jeu de données associe le matricule `ENS2026INF03` au cours `FS-M1-INF4057`. Dans le fallback local de connexion, utilisez `ENS2026INF03` pour tester l'espace enseignant et `ADMIN` pour tester la gestion; si le service Auth répond, ces comptes doivent y exister et fournir leur rôle dans la session.

### Lancer le serveur Django :
```bash
cd ~/Bureau/CampusConnect-INF4057/services/course-service
read -s -p "GATEWAY_SHARED_SECRET: " GATEWAY_SHARED_SECRET; printf '\n'; export GATEWAY_SHARED_SECRET
DJANGO_DEBUG=False COURSE_DEV_ROLE_HEADERS=False COURSE_EUREKA_ENABLED=True \
EUREKA_SERVER_URL=http://192.168.253.183:8761/eureka/ \
COURSE_SERVICE_IP=192.168.253.186 COURSE_SERVICE_PORT=8000 \
API_GATEWAY_URL=http://10.123.36.183:8080 \
python3 manage.py runserver 0.0.0.0:8000
```

### Tester l'API depuis une autre machine

Pour tester avec la sécurité de la Gateway, ouvrir Swagger à cette adresse sur
le poste du testeur :

```text
http://10.123.36.183:8080/api/courses/swagger/
```

Le navigateur doit appeler les routes via `10.123.36.183:8080`; dans Swagger,
utiliser **Authorize** avec un JWT valide émis par Auth Service. Ne pas ouvrir
`http://localhost:8000/swagger/` sur le poste du testeur : `localhost` désigne
ce poste, pas le serveur Course. Pour tester Course directement sans Gateway,
ouvrir `http://192.168.253.186:8000/swagger/` et s'assurer que le port 8000 est
accessible sur le réseau.

### Publier les événements Outbox vers RabbitMQ

Configurez `RABBITMQ_URL` si nécessaire, puis lancez le worker dans un autre terminal :
```bash
python3 manage.py publish_course_events
```

Le worker publie avec confirmation dans l'échange topic durable `courses.events`, avec les clés `CourseCreated` et `CourseAssignedToLecturer`. Les services consommateurs doivent créer leurs files durables et les lier à cet échange avec les clés correspondantes. En cas d'indisponibilité du broker, les événements restent `PENDING` et seront réessayés.

### Tester les rôles dans Swagger

En mode local, Swagger utilise automatiquement l'acteur `ADMIN`. Pour tester
un autre acteur, ouvrir `http://localhost:8000/swagger/`, cliquer sur
**Authorize** et renseigner les deux valeurs :

| Acteur | `X-Course-Role` | `X-Course-User-Id` |
|---|---|---|
| Étudiant | `STUDENT` | `26G00675` |
| Enseignant | `LECTURER` | `ENS2026INF03` |
| Administrateur | `ADMIN` | `ADMIN` |

Exemple de requête terminal étudiant :
```bash
curl -H "X-Course-Role: STUDENT" \
     -H "X-Course-User-Id: 26G00675" \
     http://localhost:8000/api/courses/
```

Les appels effectués par le frontend ajoutent ces en-têtes uniquement aux requêtes Course. Auth et Student ne sont pas modifiés.

## 5. Déployer le backend Course sur Render

Le dépôt contient un Blueprint Render à la racine (`render.yaml`). Il configure
le service web Docker et une base PostgreSQL, tous deux en région Frankfurt.
Dans Render, choisir **New → Blueprint**, connecter ce dépôt et appliquer le
Blueprint. L'image démarre avec Gunicorn sur le port `PORT` fourni par Render;
les migrations et `collectstatic` s'exécutent au démarrage.

La configuration de déploiement utilise `DJANGO_DEBUG=False`,
`COURSE_DEV_ROLE_HEADERS=False` et désactive Eureka. Elle génère
`DJANGO_SECRET_KEY`, utilise `DATABASE_URL` vers PostgreSQL, et n'embarque pas
la base SQLite locale. Les données de démonstration de `seed_data.py` ne sont
pas chargées en production : la migration initialise les salles et la politique
horaire, mais le catalogue de cours reste à créer via les routes autorisées.

Après le déploiement, vérifier :

```text
https://<nom-du-service>.onrender.com/api/courses/health/
https://<nom-du-service>.onrender.com/api/courses/swagger/
```

### Variables à configurer avant d'ouvrir l'API

- Définir `GATEWAY_SHARED_SECRET` avec la même valeur secrète (32 caractères
  minimum) que la Gateway. Garder les en-têtes de développement désactivés et
  ne jamais publier `auth-user-03` comme identité d'accès.
- Les IP privées `192.168.*`, `10.*` et `localhost` ne sont pas joignables
  depuis Render. Quand les services correspondants seront déployés ou joignables
  sur le réseau Render, définir `LECTURER_SERVICE_URL`,
  `STUDENT_SERVICE_URL` et `ENROLLMENT_SERVICE_URL` avec leurs URLs accessibles.
  Course n'utilise volontairement aucune de ces adresses privées par défaut
  en production.
- Définir `CORS_ALLOWED_ORIGINS` avec les origines HTTPS du frontend, séparées
  par des virgules. Sans valeur, seuls les appels same-origin sont autorisés.
- Configurer `RABBITMQ_URL` et démarrer séparément
  `python manage.py publish_course_events` si la publication Outbox est utilisée.

Le Blueprint sélectionne les offres gratuites pour faciliter un premier essai.
Render met en veille les services web gratuits après inactivité et les bases
PostgreSQL gratuites expirent après 30 jours : ces offres ne conviennent pas à
une production avec données à conserver. Choisir une offre PostgreSQL payante
avant d'y stocker des données durables.

## Résumé de reprise pour un prochain agent

### Périmètre et décisions

- Le périmètre demandé est le backend `services/course-service` uniquement.
  Ne pas modifier le frontend ni les backends Auth/Student/Lecturer sans demande.
- L'utilisateur teste depuis Swagger et Auth n'est pas encore intégré.
  `DEBUG=True` active les en-têtes locaux; le Swagger Course ajoute
  automatiquement `ADMIN`. Ne jamais activer cette identité simulée en
  production.
- La machine Course utilise actuellement `192.168.253.186:8000`; Lecturer est
  `192.168.253.183:8085`; Eureka est `192.168.253.183:8761`. Vérifier les IP
  avant de diagnostiquer : elles peuvent changer selon le réseau.

### Changements Course déjà réalisés

- Swagger de création : faculté, filière, niveau, spécialité et salle en
  sélecteurs; la spécialité ne s'applique qu'aux niveaux M1/M2/DOC; le code
  FS reçoit `INF`, `MAT` ou `PHY` selon la filière choisie.
- Référentiel FS : filières `INFORMATIQUE`, `MATHEMATIQUE`, `PHYSIQUE`;
  spécialités Informatique, dont `Toutes les spécialités`.
- Swagger retire une spécialité périmée des requêtes L1/L2/L3; l'auth locale
  transmet l'identité de test nécessaire aux endpoints protégés.
- L'API Course comprend le catalogue, les salles, les horaires libres,
  l'affectation d'enseignant, les séances, notes, CMM, capacités et réservations
  Enrollment.
- La table historique `Lecturer` de `course_db` a été conservée mais
  `0014_deactivate_course_db_lecturers` marque toutes ses lignes inactives.
  Sur la base vérifiée, il y avait 6 lignes et 0 active après migration.
  L'affectation ne lit pas cette table et `seed_data.py` ne crée plus de
  profils Lecturer.

### État de l'intégration Lecturer

- Course appelle directement Lecturer avec `LECTURER_SERVICE_URL`; la valeur
  par défaut actuelle est
  `http://192.168.253.183:8085/api/lecturers`.
- Les appels transmettent `Authorization` quand il existe, ainsi que
  `X-User-Id` et `X-User-Role`. En mode DEBUG, `authUserId` et `X-User-Id`
  valent par défaut `auth-user-03`; ce réglage est configurable par
  `LECTURER_SERVICE_AUTH_USER_ID`.
- Le service Lecturer a répondu au test réseau; sans en-tête d'identité il
  renvoyait `401 missing authenticated user header`. L'appel Course inclut
  maintenant l'identité de test et le rôle ADMIN.
- Le Swagger Lecturer partagé ne montrait pas `GET /api/lecturers/{id}`.
  Si cette recherche retourne 404 en DEBUG, le repli actuel appelle `/me` et
  accepte seulement un `lecturerId` correspondant exactement. Avec
  `auth-user-03`, seul le profil associé (testé comme `ENS2026INF01`) peut être
  confirmé. Ce repli ne permet pas de reconnaître d'autres matricules.
- Le nom affecté provient de la réponse Lecturer (`fullName`, `name`, ou
  `firstName` + `lastName`). Le champ `lecturerName` du client n'est plus
  affiché dans le schéma Swagger et n'écrase pas la réponse distante.
- La liste des enseignants appelle `GET /api/lecturers/colleagues`, route
  montrée dans le Swagger Lecturer. L'ancienne version Course appelait
  `GET /api/lecturers/` (racine sans route GET), ce qui renvoyait `404
  text/plain` du service Lecturer puis `502` côté Course. Le proxy a été corrigé
  pour appeler `/colleagues` et demander une réponse JSON.

### Basculer vers la Gateway

- Course n'a pas besoin d'une modification du code source pour changer l'URL :
  redéfinir `LECTURER_SERVICE_URL` vers
  `http://<IP_GATEWAY>:8080/api/lecturers`.
- **Point à corriger côté Gateway avant usage :** dans
  `services/api-gateway/src/main/resources/application.yml`, la route
  `/api/lecturers/**` utilise par défaut `STUDENT-SERVICE`. Définir
  `LECTURER_SERVICE_NAME=LECTURER-SERVICE` au démarrage de la Gateway, ou
  corriger sa valeur par défaut. Vérifier le nom Eureka réel du service Lecturer.
- La Gateway protège les routes non publiques par JWT. Quand Auth sera prêt,
  appeler Course via la Gateway avec un JWT valide; Course transmettra le
  jeton et l'identité à l'appel Lecturer. Ne pas utiliser les valeurs de test
  `auth-user-03` hors DEBUG.

### Validation connue et fichiers centraux

- Après les derniers changements de comportement : 4 tests ciblés d'affectation
  passaient; `manage.py check`, `makemigrations --check --dry-run` et
  `git diff --check` étaient OK. Le test complet (73 tests) avait passé avant
  les dernières modifications; le relancer après toute nouvelle modification.
- Fichiers centraux : `course_app/views.py` (appels Lecturer et affectations),
  `course_project/settings.py` (URLs et mode DEBUG),
  `course_app/swagger.py` (OpenAPI/Swagger),
  `course_app/tests.py`, `seed_data.py`,
  `course_app/migrations/0014_deactivate_course_db_lecturers.py` et ce README.
