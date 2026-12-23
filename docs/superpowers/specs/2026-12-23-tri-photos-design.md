# Photos Trought — conception (validée le 23/12/2026)

**But.** Ranger un énorme dossier de photos en vrac sans des semaines de tri manuel, sur un PC Windows.

**Buts.** Reconnaissance des visages, nommage unique de chaque personne, doublons écartés, dossiers
nommés selon la personne, l'événement, la saison et le lieu ; interface en français, simple.
**Hors périmètre.** Vidéos et RAW (signalés, pas traités), envoi en ligne.
**À ne jamais faire.** Modifier, déplacer ou supprimer un original ; envoyer une photo sur Internet.

## Parcours
Choisir → Analyse (interruptible, reprend) → Doublons → Qui est-ce ? → Où était-ce ? → Aperçu et rangement (annulable).

## Résultat
```
Personnes/Marie/2023/
Vacances/2023 - Vacances été Crète/
Famille/2023 - Noël chez Mamie/
Sans visage/2023/
À vérifier/
```

## Règles
- Une seule personne → son dossier, sauf pendant des vacances identifiées : la photo rejoint les vacances.
- Doublon identique octet pour octet → un seul exemplaire copié.
- Copie presque identique → montrée côte à côte, la meilleure est présélectionnée ; sans validation, tout est gardé.
- Photo de groupe → réunie par période ; Vacances proposé si le GPS est loin du domicile, sinon Famille.
- Photo sans date (ni EXIF, ni nom de fichier) → question posée une fois par dossier d'origine.
- Rien n'est écrit avant « Ranger ». L'annulation ne supprime que les copies intactes dont l'original existe encore.

## Approches
1. **Copier (retenu par l'utilisateur)** : originaux intacts, demande de l'espace disque.
2. Déplacer avec historique : pas d'espace en plus, mais le dossier d'origine est modifié.

Technique (choix du développeur) : Python, PySide6, OpenCV YuNet + SFace, SQLite, GeoNames hors ligne,
PyInstaller + Inno Setup, construction et essai sur une machine Windows de GitHub Actions.
