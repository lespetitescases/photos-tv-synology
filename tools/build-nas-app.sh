#!/usr/bin/env bash
# Assemble le dossier à copier sur le NAS dans dist/nas-app/
# (contenu de server/ + web/ dans un même dossier, racine du portail Web Station).
set -euo pipefail
cd "$(dirname "$0")/.."
rm -rf dist/nas-app
mkdir -p dist/nas-app/cache
cp server/api.php server/synology.php server/personal.php server/edit.php server/config.example.php dist/nas-app/
cp web/index.html web/style.css web/app.js dist/nas-app/
cp server/.htaccess dist/nas-app/ 2>/dev/null || true
cp server/cache/.htaccess dist/nas-app/cache/ 2>/dev/null || true
touch dist/nas-app/cache/.gitkeep
echo "Prêt : dist/nas-app/ (copiez son contenu dans web/photos-tv sur le NAS,"
echo "puis créez config.php à partir de config.example.php — voir docs/INSTALLATION.md)."
