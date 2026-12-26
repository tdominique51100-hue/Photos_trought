# Photos Trought

Logiciel Windows qui range un énorme dossier de photos en vrac : il reconnaît les visages, écarte les doublons
et crée des dossiers par personne, par famille et par vacances. **Tes photos d'origine ne sont jamais modifiées**
et rien n'est envoyé sur Internet.

## Installer

1. Sur GitHub, ouvre l'onglet **Actions**, puis la dernière exécution verte de « Installateur Windows ».
2. En bas de la page, télécharge **PhotosTrought-Installation**, puis décompresse le fichier.
3. Lance `PhotosTrought-Installation.exe`. Windows peut afficher « Windows a protégé votre ordinateur », car le logiciel
   n'est pas signé : clique sur **Informations complémentaires**, puis **Exécuter quand même**.

Windows 10 ou 11, 64 bits.

## Utiliser

1. **Choisir** le dossier à trier et celui où créer le classement, puis analyser. On peut interrompre et reprendre.
2. **Doublons** : les fichiers identiques sont écartés seuls ; les copies presque identiques sont à valider.
3. **Qui est-ce ?** : donner un nom à chaque personne, une seule fois.
4. **Où était-ce ?** : donner le lieu des photos à plusieurs, période par période.
5. **Aperçu et rangement** : vérifier, puis ranger. Le rangement peut être annulé.

```
Personnes/Marie/2023/
Vacances/2023 - Vacances été Crète/
Famille/2023 - Noël chez Mamie/
Sans visage/2023/
À vérifier/
```

On peut changer un nom ou ajouter des photos, puis ranger à nouveau : les copies sont reclassées, pas refaites.

Pour mettre à jour, installe la nouvelle version par-dessus l'ancienne : les noms, les lieux et les photos déjà analysées
sont conservés, et le logiciel se rouvre là où tu t'étais arrêté.

Les vidéos et les fichiers RAW ne sont pas traités. Les données du logiciel (noms, visages, vignettes) sont dans
`%LOCALAPPDATA%\PhotosTrought` ; la désinstallation les laisse en place.

## Développer

```
pip install -r requirements-dev.txt
python tools/fetch_models.py
python -m photos_trought
python -m pytest
```

Chaque envoi sur GitHub construit l'installateur et l'essaie sur une machine Windows.
Composants tiers : [LICENCES.md](LICENCES.md).
