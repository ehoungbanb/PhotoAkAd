# Phase 1 — Socle : bilan

Date : 8 décembre 2026.

## Ce qui est livré

- **Import** de dossiers (sous-dossiers inclus, fichiers cachés ignorés) : JPEG, PNG 8/16 bits, HEIC, RAW (via LibRaw :
  CR3, ARW, NEF, DNG, RAF…). Orientation EXIF, conversion des profils couleur (Display P3 → sRGB), date et appareil lus.
- **Bibliothèque** : grille de vignettes, filtres (toutes, non rejetées, retenues, retouchées), sélection au clic,
  ⌘clic et ⇧clic, notes 0–5 (touches 0–5), drapeaux retenue/rejet (P, X, U).
- **Éditeur** : aperçu calculé par le même code que l'export (aperçu fidèle), comparaison « Après », « Rideau »
  et « Côte à côte » avec étiquettes Avant/Après, touche `\` pour voir l'original, zoom 100 % en pleine résolution,
  navigation ← →, bandeau de photos.
- **Modules** : « Réglages de base » (exposition, contraste, température, teinte, saturation — provisoire, remplacé
  en Phase 2) et « Recadrage et rotation » (formats 4:5, 9:16, 1:1, 2:3, 3:2, 16:9, libre, original ; outil de
  recadrage à poignées ; redressement ; quarts de tour ; miroir).
- **Réglages JSON par photo**, rejouables sans l'app (chemin + empreinte SHA-256 de l'original + réglages +
  historique). **Historique** annuler/rétablir (⌘Z, ⇧⌘Z) et retour à n'importe quelle étape.
- **Presets** (modules choisis) et **synchronisation** depuis une photo de référence, module par module, sur la
  sélection ou tout le lot.
- **Export par lot** en tâche de fond : JPEG (qualité, EXIF gardés ou non) ou PNG 8/16 bits, taille du grand côté,
  formats réseaux 4:5 / 9:16 / 1:1, modèle de nom (`{nom}`, `{n}`, `{date}`, `{collection}`, `{format}`), profil
  sRGB intégré. Toujours dans un dossier de sortie ; un fichier existant n'est jamais remplacé (suffixe `-2`).

## Tests automatiques

| Suite | Résultat |
| --- | --- |
| Python (`backend`, pytest) | 36 réussis : décodage des 4 familles + 2 vrais RAW, orientation, 16 bits, rendu déterministe, aperçu = export, formats, redressement sans coin vide, synchro par module, historique, JSON rejouable, export (formats, noms, non-écrasement), **originaux intacts** (empreintes avant/après) |
| Angular (Vitest) | 9 réussis : géométrie du recadrage (mêmes règles que le moteur), sélection |
| Bout en bout (Playwright, Chromium) | 1 parcours réussi : import → réglages → 4:5 → annuler/rétablir → preset → synchro du lot → export 4:5 → originaux intacts |

## Démo sur les vrais dossiers

Copies dans `demo/` ; les dossiers de `~/Downloads` n'ont pas été touchés (empreintes SHA-256 identiques avant et
après pour les 52 + 583 fichiers, voir `demo/manifestes/`). Look de démo volontairement discret : exposition −4,
contraste +18, température +6, saturation −12, format 4:5 pour le studio.

| Étape | Photos | Durée |
| --- | --- | --- |
| Import « photoshoot studio » (PNG 12 Mpx) | 52 | 12,8 s |
| Import « dossier sans titre » (HEIC iPhone + JPEG/PNG) | 583 | 155,9 s |
| Import RAW de test (Canon CR3, Sony ARW, CC0) | 2 | 1,0 s |
| Export studio 4:5 pleine résolution | 52 | 50,2 s |
| Export 12 photos TikTok 9:16 (1920 px) | 12 | 5,1 s |
| Export dossier perso (2048 px) | 583 | 328,5 s |
| Export RAW en PNG 16 bits | 2 | 4,1 s |

Aucun échec. Planches avant/après et captures d'interface : `demo/captures/`.
Exports : `demo/exports/`. Chiffres bruts : `demo/rapport-phase1.json`.

## Ce qui reste imparfait

1. **Rendu RAW terne** : LibRaw donne une image linéaire sans la courbe de tons ni le profil de l'appareil ;
   à côté d'un JPEG d'appareil, le RAW paraît plat. À traiter en Phase 2 (profils, courbe de base).
2. **HEIC iPhone en SDR** : la carte de gain HDR des photos iPhone est ignorée ; le rendu est la version SDR
   convertie en sRGB.
3. **Export HEIC lent** : environ 0,56 s par photo même pour un export réduit, car le HEIC est toujours décodé en
   pleine résolution. Piste : décoder à taille réduite quand l'export est petit.
4. **Pas d'EXIF à l'export des RAW**, ni de profil ICC dans les PNG 16 bits (lus comme sRGB par défaut partout,
   mais non explicites).
5. **Formats réseaux centrés** : le recadrage 4:5 / 9:16 à l'export est centré sur l'image ; il ne suit pas encore
   le visage (Phase 3, détection des visages).
6. **Curseurs bipolaires** remplis depuis la gauche au lieu de partir du centre (cosmétique).
7. **Pas de sélecteur de fichiers dans le navigateur** : le bouton « Choisir… » ouvre le sélecteur natif de macOS
   via le serveur ; sur une autre plateforme il faut coller le chemin.
8. **Synchro** : la géométrie copiée est un cadre normalisé ; sur des photos de cadrages très différents,
   il faudra le retoucher photo par photo (comme dans Evoto).
9. Bug trouvé et corrigé pendant la démo : la synchro répondait avant d'avoir fini d'écrire les réglages.

## Licences

Phase 1 sans modèle d'IA. Dépendances : FastAPI, NumPy, OpenCV, Pillow, pillow-heif (LGPL via libheif, lié
dynamiquement), rawpy/LibRaw (LGPL/CDDL), Angular (MIT). **À remplacer avant toute vente : ViTMatte** (prévu en
Phase 4, entraîné sur un jeu de données Adobe restreint). Les zones du visage viendront des 478 points MediaPipe
(Apache 2.0) et le contrôle d'identité se fera sans InsightFace.
