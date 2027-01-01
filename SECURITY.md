# Sécurité

## Signaler une faille

**N'ouvrez pas de ticket public.** Dans l'onglet **Security** du dépôt, choisissez **Report a
vulnerability** : seul l'auteur du projet verra votre message.

Indiquez la version de l'application, comment reproduire le problème et ce qu'il permet. N'y
mettez ni mot de passe, ni code PIN, ni l'adresse d'un NAS réel.

C'est un projet personnel : aucun délai de réponse n'est garanti. Merci de laisser le temps
de publier une correction avant d'en parler publiquement.

## Versions corrigées

Seule la dernière version publiée reçoit des corrections.

## Ce que l'application suppose

- Elle reste sur le **réseau local**. N'ouvrez et ne redirigez aucun port de votre box vers
  elle : elle n'est pas conçue pour être exposée sur Internet.
- Le code PIN protège contre un usage de passage, pas contre quelqu'un qui administre le NAS.
- En HTTP, le code PIN et les photos passent en clair sur le réseau local. Le
  [guide HTTPS](docs/HTTPS.md) explique comment les chiffrer.

Le détail est dans [Sécurité et vie privée](README.md#sécurité-et-vie-privée).
