#!/usr/bin/env bash
# Script de lancement du microservice des cours (Lauren - Membre 4)
cd "$(dirname "$0")"

echo "========================================================"
echo " CampusConnect - Service des Cours (course-service)"
echo " Auteur : Lauren (Membre 4)"
echo " Base de données isolée : course_db"
echo " Port d'écoute : 8000"
echo "========================================================"

# Migrations & Seeding
python3 manage.py migrate --noinput
python3 seed_data.py

# Démarrage du serveur Django REST
echo "🚀 Démarrage du serveur Django sur http://0.0.0.0:8000..."
python3 manage.py runserver 0.0.0.0:8000
