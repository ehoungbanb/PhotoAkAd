# Phase 2 — Couleur : bilan

Date : 9 décembre 2026.

## Ce qui est livré

### HEIC d'iPhone et HDR (priorité n° 1)
- Décodage par **Core Image**, le moteur d'Apple utilisé par Photos : mêmes couleurs, même rendu des HEIC.
- **Carte de gain HDR** lue et conservée à travers toute la retouche, y compris le recadrage et la rotation.
  - L'aperçu s'affiche en HDR sur un écran compatible. Un bouton **HDR** apparaît dans la barre quand la photo en a une ; le badge HDR s'affiche aussi sous l'histogramme.
  - À l'export, le **JPEG ou le HEIC garde sa carte de gain** (option cochée par défaut). Les écrans non HDR voient la version SDR.
- Travail en **Display P3** (l'espace couleur de l'iPhone), en flottant. Export en P3 ou en sRGB, avec profil ICC intégré.
- **Cache d'aperçus 7× plus léger** (HEIC 10 bits) : 6,9 Go → 0,9 Go pour les 637 photos de démo.

### RAW (priorité n° 1 bis)
- Profils **Auto (comme l'appareil)**, Neutre, Standard, Vif et Portrait.
  - **Auto** cale la courbe de tons et la saturation (globale et par teinte) sur le JPEG intégré au fichier RAW : on part du rendu de l'appareil.
  - Le choix du profil apparaît dans « Lumière » pour les fichiers RAW.
- Les hautes lumières du capteur sont gardées au-delà du blanc et restent récupérables avec « Hautes lumières ».

### Moteur couleur (curseurs, tous synchronisables)
- **Balance des blancs** : température et teinte (vraie adaptation chromatique). Bouton **Auto** et **Pipette** (clic sur un gris ou un blanc).
- **Lumière** : exposition (en IL, ±4), contraste, hautes lumières, ombres, blancs, noirs.
  - Hautes lumières et ombres agissent localement, sans halo.
- **Couleur** : vibrance (qui ménage la peau), saturation.
  - **TSL** sur 8 plages (rouges, oranges, jaunes, verts, turquoises, bleus, violets, magentas), chacune réglable en teinte, saturation et luminance.
- **Courbes** RVB, R, V, B : clic pour ajouter un point, glisser pour le déplacer, double-clic pour le retirer. La courbe ne s'inverse jamais.
- **Étalonnage** : ombres, tons moyens, lumières et global (teinte, intensité, luminance), plus fusion et équilibre.
- **Look (LUT)** : import de fichiers `.cube` (copiés dans la bibliothèque), avec intensité réglable.
- **Détail** : netteté (rayon, masque), réduction du bruit de luminance et de couleur.
- **Grain** : quantité, taille, irrégularité. Il est identique dans l'aperçu et à l'export.
- **Histogramme** RVB, avec la part de noirs bouchés et de blancs brûlés.
- Les réglages de la Phase 1 sont **migrés automatiquement** (exposition, contraste, température, teinte, saturation).

### Cohérence d'une série
- **Harmoniser…** : donne au fond de chaque photo la même couleur et la même luminosité que sur la photo de référence, en ajustant température, teinte et exposition.
  - Le résultat s'affiche photo par photo, avec son écart (ΔE).
  - Les photos sans fond visible ou à fond coloré ne sont pas touchées ; elles sont signalées « à vérifier ».
- **Preset fourni « Blanc cassé chaud studio »** : fond blanc légèrement chaud (L* 96, b* +4), peau chaude et lumineuse, rouges et verts saturés.
  - Le fond est **calé photo par photo** : même blanc sur toute la série, quelle que soit la lumière de départ.
  - Le preset est en lecture seule (badge « fourni »).

### Vos retours de la Phase 1
| # | Retour | Ce qui a changé |
| --- | --- | --- |
| 1 | Curseurs trop sensibles | Glissement relatif, 0,6 × la course : 10 px valent environ +2 au lieu de +50. **⌥ (Alt)** donne un mode précis, 10 fois plus fin, même en cours de glissement. **Double-clic** remet à zéro. Un clic sur la valeur permet de la **taper** au clavier (virgule acceptée). Les flèches du clavier marchent aussi (⇧ ×10, ⌥ ×0,1). |
| 2 | « Avant » en côte à côte | Montre la photo d'origine **entière, sans recadrage** (étiquette « Avant · original entier »). |
| 3 | Annuler / rétablir peu visibles | Vrais boutons avec texte et icône, état actif ou grisé net, infobulle qui nomme l'étape (« Annuler « Contraste » »). |
| 4 | Dossier d'export | Proposé par défaut : `~/Exports/<nom de la collection>`. |
| 5 | Rendu RAW | Profils, dont Auto calé sur le JPEG de l'appareil (voir plus haut). |
| 6 | Preset « Blanc cassé chaud studio » | Fourni, avec calage du fond. |
| 7 | Curseurs bipolaires | Remplissage **depuis le centre**, avec un repère du zéro. |

Autres changements dans l'interface :
- panneaux repliables, avec un point orange quand un module est modifié ;
- aperçu allégé pendant un glissement (0,17 s), puis net au relâcher.

## Tests automatiques

| Suite | Résultat |
| --- | --- |
| Python (`backend`, pytest) | **76 réussis** (36 en Phase 1) |
| Angular (Vitest) | **16 réussis** : sensibilité du curseur, mode précis, bornes et pas, saisie au clavier ; courbe monotone ; histogramme |
| Bout en bout (Playwright) | **1 parcours réussi** (voir le détail ci-dessous) |

Ce que vérifient les tests Python :
- profil ICC ;
- gamut ;
- balance des blancs neutre, pipette et Auto ;
- hautes lumières et ombres sélectives ;
- pivot du contraste ;
- TSL sélective ;
- vibrance qui épargne la peau ;
- courbes ;
- étalonnage ;
- LUT ;
- aperçu = export (netteté, bruit, grain) ;
- migration des réglages v1 ;
- cache HEIC ;
- aller-retour HDR à carte de gain ;
- profil RAW Auto ;
- calage du fond (série, bornes, fond coloré, fond absent, dégradé) ;
- API (pipette, harmonisation, preset fourni, LUT, export HEIC, sRGB, PNG 16 bits, HDR).

Le parcours de bout en bout enchaîne :
1. import ;
2. saisie de valeurs au clavier ;
3. glissement de 10 px (moins de 10 points) ;
4. double-clic qui remet à 0 ;
5. remplissage depuis le centre ;
6. côte à côte avec l'original entier ;
7. format 4:5 ;
8. annuler et rétablir ;
9. preset ;
10. synchronisation ;
11. preset « Blanc cassé chaud studio » ;
12. harmonisation ;
13. export proposé dans `Exports/<collection>` ;
14. vérification que les originaux sont intacts.

## Démo

Script : `backend/scripts/demo_phase2.py`. Résultats dans `demo/phase2/`.

Le script travaille en mémoire : votre catalogue de démo n'a pas été modifié. Les dossiers de `~/Downloads` sont
**intacts** : leurs empreintes SHA-256 sont identiques à celles d'avant la Phase 1, pour les 52 + 583 fichiers.

### Comparaison avec Photos (5 HEIC HDR de « dossier sans titre » + 5 photos de « photoshoot studio »)

Référence : le rendu Core Image du fichier original, c'est-à-dire le moteur de Photos.

Ce qui est mesuré :
- **ΔE moyen** : écart de couleur SDR, en ΔE2000 (sous 1, l'écart est invisible) ;
- **Marge HDR** : luminance au 99,5e centile ; 1,0 correspond au blanc SDR.

| Photo | ΔE moyen | ΔE 95 % | Marge HDR Photos | Marge HDR de l'export PhotoAKAD | Carte de gain dans l'export |
| --- | --- | --- | --- | --- | --- |
| IMG_0688.HEIC | 0,30 | 0,90 | 2,62 | 2,62 | oui |
| IMG_0692 2.HEIC | 0,32 | 0,93 | 1,67 | 1,67 | oui |
| IMG_0786 2.HEIC | 0,24 | 0,70 | 1,62 | 1,62 | oui |
| IMG_0896.HEIC | 0,19 | 0,57 | 1,92 | 1,92 | oui |
| IMG_1049.HEIC | 0,27 | 0,74 | 2,55 | 2,55 | oui |
| 5 PNG studio | 0,25–0,33 | 0,38–0,79 | 0,94 | 0,94 | sans objet (SDR) |

Sans retouche, PhotoAKAD est **indiscernable de Photos** et garde **toute la marge HDR** jusqu'à l'export.

**Votre comparaison à l'œil** : ouvrez `demo/phase2/comparaison.html` dans **Safari**, qui affiche le HDR comme Photos. La page montre, pour chaque photo :
- l'original ;
- l'export PhotoAKAD sans retouche ;
- l'export avec le preset.

Planches SDR : `demo/phase2/heic-*.jpg`.

### RAW : écart au JPEG de l'appareil (ΔE2000 moyen)

| Fichier | Phase 1 | Profil Standard | Profil Auto |
| --- | --- | --- | --- |
| Canon EOS R6 (.CR3) | 6,5 | 2,8 | **2,2** |
| Sony A7 III (.ARW) | 21,5 | 3,9 | **2,4** |

Planches : `demo/phase2/raw-*.jpg` (JPEG de l'appareil · Standard · Auto).

### « Blanc cassé chaud studio » sur toute la série studio (52 photos)

| | Écart moyen du fond à la cible | Fond le plus clair (L*) |
| --- | --- | --- |
| Originaux | 5,1 | 95,4 |
| Preset sans calage | 3,3 | 95,9 |
| **Preset calé** | **1,1** | 96,0 |

- 45 photos calées, en 17 s pour les 52.
- 6 photos sans fond visible (gros plans) gardent le preset tel quel et sont signalées.
- 1 photo à fond rouge est laissée telle quelle et signalée.

Planches :
- `demo/phase2/serie-studio-avant-apres.jpg` : 12 photos, originaux en haut, preset calé en bas ;
- `demo/phase2/preset-*.jpg` ;
- exports HDR dans `demo/phase2/exports/`.

### Temps (sur ce Mac, tous les modules actifs)
- Aperçu net en 2048 px : **0,66 s**. Pendant un glissement, en 1024 px : **0,17 s**.
- Export pleine définition (12 Mpx) d'un HEIC HDR : 3 à 5 s (décodage compris).

## Ce qui reste imparfait

1. **Preset réglé à l'œil.**
   - « Blanc cassé chaud studio » est réglé sur les photos studio, sans référence Evoto à côté.
   - Avec 2 ou 3 photos que vous avez validées dans Evoto, je peux caler la cible (fond, peau, rouges, verts) sur des mesures.
2. **Fonds gris plus sombres.**
   - Sur IMG_0889 (mur gris clair), le fond ne remonte qu'à L* 66 au lieu de 96 : le curseur Blancs atteint sa limite (écart 20).
   - Il faudrait aussi agir sur l'exposition, ce qui éclaircirait tout le sujet. C'est à décider avec vous ; la photo n'est pas encore signalée comme « à vérifier ».
3. **Fond en dégradé.**
   - Le calage s'arrête avant de brûler plus de 15 % du fond. Le bas du fond peut donc rester un peu moins blanc que la cible.
4. **Pas de vrai fichier ProRAW (DNG d'iPhone) testé.**
   - Seuls un Canon et un Sony gratuits ont servi.
   - Le ProRAW passe par le même chemin, mais sans le calage Auto si le JPEG intégré est trop petit.
5. **EXIF des exports HEIC HDR.**
   - L'encodeur d'Apple ne permet pas d'y réinjecter les EXIF : date et appareil manquent dans les HEIC HDR. Les JPEG HDR les gardent.
6. **Aperçu de 0,66 s avec tous les modules actifs.**
   - L'aperçu allégé masque ce temps pendant les glissements, mais le passage au net reste perceptible. L'aperçu en GPU est prévu plus tard.
7. **Grain.**
   - Le bruit est procédural, sans émulation de pellicule précise.
8. **Histogramme et HDR.**
   - L'histogramme est calculé sur l'image SDR : il ne montre pas la partie HDR au-dessus du blanc.
9. **Corrections d'objectif (lensfun).**
   - Prévues en Phase 6, hors périmètre ici.
