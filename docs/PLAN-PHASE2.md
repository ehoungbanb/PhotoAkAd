# Plan de la Phase 2 — Couleur, HEIC HDR et RAW

Statut : proposé le 8 décembre 2026, en attente de validation.

## Constats de départ (vérifiés sur tes fichiers)

- Les 578 HEIC de « dossier sans titre » (iPhone 17 Pro) contiennent tous une **carte de gain HDR** Apple
  (demi-résolution, norme ISO 21496-1) et une carte de profondeur. La Phase 1 l'ignore : rendu SDR seulement,
  plus terne que dans Photos sur l'écran XDR du Mac.
- Le moteur d'Apple (Core Image, celui de Photos) s'utilise depuis Python (pyobjc, licence MIT). Testé : décodage
  HDR jusqu'à 6× le blanc SDR, environ 25 % des pixels au-dessus du blanc sur les photos fond blanc au soleil,
  moins de 0,1 s en taille réduite. Il sait aussi écrire des JPEG et HEIC avec carte de gain.
- Les HEIC iPhone sont en **Display P3**. La Phase 1 convertit tout en sRGB : les rouges et verts les plus saturés
  sont écrêtés.
- Les 52 PNG de « photoshoot studio » sont des PNG 8 bits sans profil ni HDR : rien à récupérer, ils servent de
  témoin.
- Le cache des aperçus pèse 6,9 Go pour 637 photos : à réduire.

## Lot 1 — HEIC iPhone et HDR (priorité 1)

1. Décodage par Core Image : image SDR de base + version HDR (carte de gain appliquée) + marge HDR. Repli
   libheif (SDR) hors macOS.
2. Espace de travail **Display P3 linéaire** au lieu de sRGB. Export au choix : Display P3 (défaut, iPhone et
   Instagram) ou sRGB.
3. Retouche des photos HDR : les réglages s'appliquent à l'image de base, puis la carte de gain d'origine est
   réappliquée au résultat. Les hautes lumières gardent leur éclat HDR après retouche (même principe que Photos).
4. Aperçu HDR dans l'app (bouton HDR / SDR) sur l'écran XDR.
5. Export « HDR (carte de gain) » en JPEG et en HEIC : HDR dans Photos, sur iPhone, dans Safari et Chrome ; SDR
   ailleurs. Activé par défaut pour les sources HDR.
6. **Comparaison avec Photos** (critère d'acceptation) sur 5 HEIC du dossier perso et 5 PNG du studio :
   - référence rendue par le moteur de Photos ; page HTML de comparaison côte à côte à ouvrir dans Safari
     (affichage HDR), plus des planches SDR ;
   - mesures sans retouche : écart de couleur ΔE2000 moyen < 1 en SDR, marge HDR conservée à ±5 %, pas plus de
     pixels écrêtés que Photos ;
   - jugement final : toi, à côté de l'app Photos.
7. Cache d'aperçus HDR plus léger (demi-flottant compressé) : objectif au moins 3× plus petit.

## Lot 2 — RAW (priorité 1 aussi)

1. Profils : « Auto (comme l'appareil) », « Neutre », « Standard », « Vif », « Portrait ».
2. **Couleurs proches du JPEG de l'appareil** : le profil Auto cale, pour chaque fichier, la courbe de tons et
   la saturation sur le JPEG que l'appareil a intégré dans le RAW. Mesure : écart ΔE au JPEG intégré, avant et
   après (objectif : divisé au moins par 2).
3. Hautes lumières : reconstruction LibRaw et marge au-dessus du blanc conservée pour le curseur
   « Hautes lumières ».
4. iPhone ProRAW (DNG) et RAW d'appareil testés ; démo sur les 2 RAW libres de droits et sur tes premiers RAW.

## Lot 3 — Moteur couleur

Chaque groupe est un module synchronisable séparément :

- **Balance des blancs** : température, teinte, pipette, bouton Auto (zones neutres).
- **Lumière** : profil, exposition, contraste, hautes lumières, ombres, blancs, noirs.
- **Couleur** : vibrance, saturation, TSL sur 8 teintes (teinte, saturation, luminance), calculée en OKLab
  (espace perceptif : on règle la peau sans toucher aux autres teintes).
- **Courbes** : RVB et R, V, B, avec points déplaçables.
- **Étalonnage** : ombres, tons moyens, hautes lumières, global (teinte, saturation, luminance), fusion, équilibre.
- **Look** : LUT .cube importable et intensité.
- **Détail** : netteté avec masque (épargne la peau), réduction du bruit luminance et couleur. Rayons
  proportionnels à la taille de l'image, pour que l'aperçu reste fidèle à l'export.
- **Grain** : quantité, taille, identique à l'aperçu et à l'export.
- Histogramme RVB avec la zone HDR.
- Migration automatique des réglages et presets de la Phase 1.

## Lot 4 — Cohérence du lot

« Harmoniser le lot » depuis une photo de référence : ajuste la balance des blancs et l'exposition de chaque photo
pour que le fond (zones neutres) ait la même couleur partout. Le résultat reste en curseurs modifiables ; les
photos où la mesure est peu fiable sont signalées.

## Lot 5 — Preset « Blanc cassé chaud studio »

- Cibles mesurables : fond L* 95–97 et b* +3 à +5 (blanc cassé chaud, pas jaune) ; peau plus chaude et plus
  lumineuse ; rouges et verts +15 à +20 % de saturation en P3, sans écrêtage.
- Calé sur tes photos studio ; sur des exports Evoto validés si tu en fournis (écart mesuré sur fond, peau,
  rouge, vert).
- Combiné à « Harmoniser le lot » pour un fond identique sur toute la série.

## Lot 6 — Interface (tes retours)

1. Curseurs : glissement moins sensible, mode précis avec Alt (10× plus fin), valeur modifiable en la tapant,
   double-clic pour remettre à 0, flèches du clavier, remplissage depuis le centre pour les curseurs bipolaires.
2. Côte à côte : « Avant » montre la photo d'origine entière, sans recadrage. Le rideau garde le même cadre des
   deux côtés (sinon les deux moitiés ne s'alignent pas).
3. Annuler / rétablir bien visibles : icône et libellé, état actif / inactif contrasté, infobulle
   « Annuler : Exposition ».
4. Export : dossier proposé par défaut `~/Pictures/PhotoAKAD/Exports/<collection>`, modifiable.
5. Panneau de réglages en sections repliables.

## Lot 7 — Tests et démo

- Tests : chaque module (neutre = aucun changement, sélectivité TSL, courbes monotones, LUT identité, pipette,
  harmonisation, aperçu fidèle à l'export pour le détail), HDR (marge conservée après retouche, carte de gain écrite
  puis relue), RAW (écart au JPEG intégré), migration, curseurs (mode précis, saisie), parcours Playwright étendu.
- Démo : comparaison avec Photos (5 HEIC + 5 PNG), RAW comparés au JPEG de l'appareil, preset « Blanc cassé chaud
  studio » + harmonisation sur tout le studio, planches avant/après, page HTML HDR, liste des imperfections.

## Hors Phase 2

- Corrections d'objectif et de perspective (lensfun) : proposées en Phase 6.
- Retouches locales (pinceau, masques) : Phases 3 et 4.

## Licences

pyobjc (MIT), Core Image (système macOS), OKLab (formules libres), LibRaw (LGPL / CDDL) : compatibles avec une
vente. Aucun nouveau modèle d'IA dans cette phase.
