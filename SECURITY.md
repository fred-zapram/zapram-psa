# Sécurité

## Signaler une faille

Ne publiez pas de faille dans un ticket, une discussion ou une demande de fusion.

Utilisez le signalement privé de GitHub : onglet **Security** du dépôt, puis
**Report a vulnerability**. Décrivez la faille, la version concernée et, si possible, comment la
reproduire. Nous accusons réception sous 5 jours ouvrés et vous tenons informé jusqu'au correctif.

## Versions suivies

Seule la dernière version publiée reçoit les correctifs de sécurité. Mettez votre installation à
jour régulièrement (voir la documentation d'installation, section « Mises à jour »).

## Bonnes pratiques d'installation

- Placez toujours le PSA derrière HTTPS et un fournisseur d'identité avec double authentification.
- Aucun secret en clair sur le disque : chiffrez-les avec `psa-secrets` (voir
  [docs/secrets.md](docs/secrets.md)) ou rangez-les dans le gestionnaire de secrets de votre
  hébergeur, jamais dans `.env`.
- Sauvegardez la base PostgreSQL et le volume `media`, et testez la restauration.
