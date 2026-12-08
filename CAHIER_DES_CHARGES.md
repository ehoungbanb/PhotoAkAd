# Prompt Claude Code – Clone d'Evoto

Dec 8, 2026 · @betsy

Ce cahier des charges décrit une application de retouche photo en lot qui reprend toutes les fonctions d'Evoto, en combinant des modèles d'IA open source (sur le Mac) et des modèles génératifs dans le cloud pour ce que le Mac ne peut pas faire seul.

## Mode d'emploi

Exporte ce document en Markdown (menu Exporter), place le fichier `CAHIER_DES_CHARGES.md` à la racine d'un dossier vide, ouvre Claude Code dans ce dossier et colle le prompt ci-dessous. Claude Code travaille ensuite phase par phase et te montre chaque étape avant de passer à la suivante.

```markdown
Lis entièrement CAHIER_DES_CHARGES.md : c'est le cahier des charges d'une application de retouche photo en lot qui doit reproduire toutes les fonctionnalités d'Evoto.

Avant d'écrire du code :
1. Résume-moi l'architecture que tu proposes et les choix techniques, en signalant tout ce qui te paraît irréaliste ou mal choisi dans le document (modèle dépassé, licence incompatible, matériel insuffisant).
2. Vérifie sur le web que chaque modèle cité existe toujours, sa licence et sa dernière version ; propose un remplaçant si un meilleur est sorti.
3. Propose un plan détaillé de la Phase 1 et attends ma validation.

Ensuite, développe une phase à la fois. À la fin de chaque phase : tests automatiques, une démo sur un dossier de photos d'exemple avec des captures avant/après, et la liste de ce qui reste imparfait. Ne passe jamais à la phase suivante sans mon accord.

Contraintes permanentes : rendu naturel avant tout, originaux jamais modifiés, chaque réglage réglable par curseur et synchronisable sur tout un lot, coût cloud affiché avant toute génération payante.
```

Ma stack : Angular (front) et .NET / C# ou Python (back). Le document impose Python pour le traitement d'image, car tout l'écosystème d'IA vision est en Python.

## Objectif et principes

L'application retouche des séries de 50 à 500 photos de mode et lifestyle (portraits, duos, plein pied, assis) avec un rendu de studio professionnel, en quelques minutes au lieu de plusieurs heures.

**Le flux de travail à reproduire, comme dans Evoto :**

1. Importer un dossier (JPEG, PNG, HEIC, RAW).
2. Trier automatiquement les photos (netteté, yeux ouverts, doublons) et garder les meilleures.
3. Régler une photo de référence avec des curseurs, avec un aperçu avant/après fidèle (l'aperçu montre toujours le rendu final complet).
4. Enregistrer ces réglages en preset, puis les synchroniser sur tout le lot ou sur une sélection, module par module.
5. Corriger au cas par cas les photos qui le demandent (pinceau, masque, outil génératif).
6. Exporter en JPEG ou PNG dans un nouveau dossier, avec formats Instagram et TikTok (4:5, 9:16, 1:1).

**Principes non négociables :**

- **Naturel d'abord** : texture de peau conservée, aucun halo de détourage, pieds posés au sol, ombres cohérentes avec la lumière.
- **Non destructif** : les originaux ne sont jamais modifiés ; chaque photo garde un fichier de réglages JSON rejouable.
- **Détection par personne** : chaque visage et chaque corps est détecté séparément, avec la possibilité d'appliquer des réglages différents à chaque personne (ex. contouring plus fort sur une seule personne d'un duo).
- **Local par défaut, cloud quand il le faut** : tout ce qui tourne bien sur un Mac Apple Silicon reste local et gratuit ; les fonctions génératives lourdes passent par un GPU cloud, avec le coût affiché avant de lancer.

## Architecture

L'interface en Angular parle à une API Python ; chaque photo passe par une file de traitement qui appelle d'abord les modèles locaux, et le cloud seulement pour les éditions génératives.

&#91;embedded content: architecture · du clic à l'export\]

Le résultat génératif n'est jamais pris tel quel : seule la zone retouchée est recomposée sur la photo d'origine, après contrôle de l'identité.

## Fonctionnalités à reproduire

La liste reprend les panneaux d'Evoto 8 (portrait, vêtements, arrière-plan, couleur, AI Lab, effets créatifs, tri). Chaque fonction a un curseur de 0 à 100, se règle par personne et se synchronise sur le lot. « Local » = sur le Mac, gratuit ; « Cloud » = GPU loué, payant à l'image.

| Module | Fonction (comme Evoto) | Comment la reproduire | Outil / modèle | Où |
| --- | --- | --- | --- | --- |
| Tri | Tri intelligent : netteté, yeux ouverts, doublons, meilleures poses | Variance du laplacien pour le flou, ouverture des yeux par points du visage, empreinte perceptuelle pour les doublons | OpenCV, MediaPipe Face Landmarker, imagehash | Local |
| Peau | Taches, acné, rousseurs (option garder les grains de beauté) | Détection des petits défauts dans le masque peau, puis remplissage local | Face parsing (BiSeNet) + LaMa | Local |
| Peau | Aplanir / sculpter (dodge & burn), lissage texturé, séparation de fréquences, adoucir | Séparation de fréquences guidée par le masque peau : on lisse la basse fréquence, on garde la texture | OpenCV + face parsing | Local |
| Peau | Brillance, cernes, poches, rides (front, lion, yeux, sourire, cou), double menton | Atténuation ciblée sur des zones tracées à partir des 478 points du visage | MediaPipe Face Landmarker | Local |
| Peau | Teint : température, éclat, teint rosé, uniformiser visage et corps, marques de bronzage | Correction couleur limitée au masque peau | Face et body parsing | Local |
| Visage | Remodelage (yeux, nez, mâchoire, front, menton), expression faciale | Déformation de maillage guidée par les points du visage | MediaPipe + warping | Local |
| Yeux et dents | Blanc des yeux, éclat de l'iris, dents blanchies | Masques issus des points du visage + ajustement de luminosité et de saturation | MediaPipe | Local |
| Maquillage | Yeux, lèvres, sourcils, eyeliner, cils, blush, contouring, hautes lumières | Couleur appliquée par masques, en mode de fusion lumière douce, avec curseur d'intensité | MediaPipe | Local |
| Cheveux | Mèches rebelles, lissage, éclat, noircir les cheveux blancs | Segmentation des cheveux, remplissage des mèches hors silhouette, filtrage directionnel | BiRefNet + LaMa | Local |
| Cheveux | Raie trop large, ligne capillaire, volume, couleur | Masque de la raie + édition générative « remplir la raie avec des cheveux », puis recomposition | Qwen-Image-Edit-2511 ou FLUX.1 Fill | Cloud |
| Mains, ongles, pieds | Peau et veines des mains, ongles nets, **vernis sur ongles nus**, veines des pieds | Ajustements locaux ; vernis par édition générative sur le masque des ongles | MediaPipe Hands + Qwen-Image-Edit-2511 | Local + Cloud |
| Corps | Taille, épaules, bras, jambes, poitrine, hanches, hauteur, ventre | Liquify guidé par les 33 points du corps, fond protégé puis réparé par remplissage | MediaPipe Pose + LaMa | Local |
| Vêtements | Défroisser (haut / bas, plis fins / profonds), peluches, auréoles, moiré | Masque du vêtement + édition générative « enlever les plis, garder la texture du tissu », puis recomposition | SAM 3 + Qwen-Image-Edit-2511 ou FLUX.1 Kontext | Cloud |
| Vêtements | Changer la couleur d'un vêtement | Ajustement HSL dans le masque du vêtement | SAM 3 | Local |
| Vêtements | Retirer mannequin, cintre, crochet | Masque de l'objet + remplissage | SAM 3 + LaMa | Local |
| Vêtements | Sous-vêtement visible : soutien-gorge, bretelle ou bande qui dépasse d'un bustier, d'un décolleté ou d'une emmanchure | Détection automatique sur tout le lot (segmentation par texte « soutien-gorge », « bretelle ») puis signalement des photos concernées ; effacement par remplissage génératif dans le masque, en prolongeant la peau ou le tissu voisin, puis recomposition et grain identique | SAM 3 + Qwen-Image-Edit-2511 (LaMa pour une bretelle fine sur peau) | Local + Cloud |
| Fond | Nettoyer un fond uni (plis, taches, coutures), unifier l'éclairage | Masque du fond, lissage basse fréquence qui garde les ombres, LaMa pour les taches | BiRefNet + LaMa | Local |
| Fond | Supprimer les distractions et les passants | Sélection par texte ou par clic, puis remplissage | SAM 3 + LaMa | Local |
| Fond | Changer de fond (studio uni, couleur, image) avec détourage naturel | Détourage fin des cheveux, ombre de contact au sol, réharmonisation de la lumière sur le sujet | BiRefNet + ViTMatte + IC-Light | Local + Cloud |
| Fond | Extension générative : agrandir le cadre, passer en 4:5 ou 9:16 | Outpainting | FLUX.1 Fill ou Qwen-Image-Edit-2511 | Cloud |
| Fond | Remplacer le ciel, remplir le gazon | Segmentation puis remplacement ou remplissage | SAM 3 + LaMa | Local |
| Couleur | Profils, balance des blancs, exposition, courbes, TSL, étalonnage, détail, grain, objectif, perspective | Chaîne couleur classique en 16 bits | rawpy (LibRaw), OpenCV, colour-science, lensfun | Local |
| Couleur | Cohérence multi-images, couleur du fond identique sur tout le lot | Transfert statistique en espace Lab, calé sur les zones neutres (fond, blanc des yeux) | colour-science | Local |
| Couleur | Looks et presets de style | LUT .cube + presets JSON | OpenCV | Local |
| Créatif | Flou d'objectif (bokeh), glow / black mist, vignettage | Flou piloté par une carte de profondeur | Depth Anything V2 | Local |
| Flux de travail | Presets, synchronisation par module, historique, avant/après, export par lot, renommage, formats réseaux | Réglages JSON par photo, file de traitement en tâche de fond | FastAPI + Celery ou RQ | Local |

## Modèles d'IA retenus

Qwen-Image-Edit-2511 est le modèle génératif principal : licence Apache 2.0 (usage commercial permis), bonne conservation de l'identité, et disponible en API à 0,03 $ par mégapixel. Les modèles FLUX.1 \[dev\] sont excellents mais réservés à un usage non commercial sans licence payante.

| Modèle | Rôle dans l'app | Licence | Où le faire tourner |
| --- | --- | --- | --- |
| [Qwen-Image-Edit-2511](https://fal.ai/models/fal-ai/qwen-image-edit-2511) | Édition générative : plis, raie, vernis, retouches complexes | Apache 2.0 | Cloud (fal.ai) ; local possible en version 4 bits avec beaucoup de mémoire |
| FLUX.1 Kontext \[dev\] | Édition par instruction, très stable sur plusieurs passes | Non commerciale | Cloud, ou Mac via mflux |
| FLUX.1 Fill \[dev\] | Remplissage et extension sur masque (outpainting) | Non commerciale | Cloud |
| FLUX.2 \[klein\] 4B | Édition rapide et légère, plan B local | Apache 2.0 | Local (Mac) |
| LaMa | Effacer de petits objets, taches, cintres, passants | Apache 2.0 | Local |
| [BiRefNet](https://ice-ice-bear.github.io/posts/2026-04-15-birefnet/) (checkpoint portrait) | Détourage haute résolution du sujet | À vérifier | Local |
| ViTMatte | Affinage du détourage des cheveux à partir d'une trimap | À vérifier | Local |
| [SAM 3](https://ai.meta.com/sam3/) | Sélection d'objets par texte ou par clic (« veste », « cintre ») | Licence Meta, à vérifier | Local |
| MediaPipe (Face Landmarker, Pose, Hands) | Points du visage (478), du corps (33) et des mains | Apache 2.0 | Local |
| BiSeNet (face parsing) | Zones peau, lèvres, yeux, sourcils, cheveux | À vérifier | Local |
| [IC-Light](https://github.com/lllyasviel/IC-Light) | Réharmoniser la lumière du sujet sur un nouveau fond | Apache 2.0 | Cloud (pensé pour GPU NVIDIA) |
| Depth Anything V2 (Small) | Carte de profondeur pour le flou d'objectif | Apache 2.0 pour la version Small | Local |
| InsightFace | Contrôle que le visage reste identique après chaque édition | À vérifier pour usage commercial | Local |

## Règles de qualité

Une retouche est ratée dès qu'on voit qu'elle a été faite : ces règles s'appliquent à chaque module.

- **Toujours travailler dans un masque.** Chaque effet ne touche que sa zone (peau, vêtement, raie, fond), avec un bord adouci de quelques pixels.
- **Recomposer après chaque édition générative.** On ne garde du résultat généré que la zone masquée ; tout le reste reprend les pixels d'origine. Les modèles dérivent un peu à chaque passe.
- **Contrôler l'identité.** Après une édition qui touche le visage ou les cheveux, comparer l'empreinte du visage avant et après (InsightFace) ; en dessous d'un seuil, rejeter et relancer.
- **Garder la texture.** Jamais de flou global sur la peau ou les tissus : lisser seulement la basse fréquence, et ajouter un grain identique à la photo sur les zones recréées.
- **Respecter la lumière.** Une ombre ajoutée suit la direction de la lumière de la photo ; les pieds ont une ombre de contact ; jamais d'ombre générique sur le côté.
- **Protéger ce qui entoure.** Le remodelage du corps ne doit déformer ni le fond, ni un fauteuil, ni une autre personne : zones protégées, puis réparation du fond si besoin.
- **Traiter chaque personne séparément.** Dans un duo, chaque réglage peut viser une seule personne.
- **Aperçu fidèle.** L'aperçu avant/après montre toujours le rendu final complet, avec une étiquette claire « Avant » / « Après ».

## Plan de développement

Six phases, chacune livrée avec une démo sur un vrai dossier de photos et validée avant la suivante. Les phases 1 à 4 sont entièrement locales et gratuites.

1. **Socle** : import (JPEG, PNG, HEIC, RAW), bibliothèque, aperçu avant/après, réglages JSON par photo, presets, synchronisation par module, export par lot et formats réseaux.
2. **Couleur** : balance des blancs, exposition, courbes, TSL, étalonnage, LUT, cohérence multi-images.
3. **Portrait** : détection des visages, face parsing, peau (défauts, séparation de fréquences, brillance, cernes, rides), yeux, dents, maquillage, contouring, remodelage du visage, réglages par personne.
4. **Corps, cheveux et fond (sans génératif)** : remodelage du corps avec protection du fond, mèches rebelles, nettoyage de fond uni, détourage fin et changement de fond, suppression d'objets avec LaMa, tri intelligent.
5. **Génératif cloud** : défroissage des vêtements, raie des cheveux, vernis, extension du cadre, réharmonisation de la lumière ; coût affiché avant chaque lancement, contrôle d'identité, recomposition.
6. **Finitions** : effets créatifs (flou d'objectif, glow, vignettage), raccourcis clavier, performances sur 500 photos, et, si l'app devient un produit, comptes utilisateurs et facturation.

## Coûts et limites

Tout sauf le génératif est gratuit ; une édition générative coûte quelques centimes si l'app n'envoie que la zone à retoucher.

- **Prix cloud** : Qwen-Image-Edit-2511 sur fal.ai coûte 0,03 $ par mégapixel. Une photo d'iPhone entière (12 Mpx) reviendrait à environ 0,36 $ ; un recadrage de 1 à 2 Mpx autour du vêtement ou de la raie revient à 0,03-0,06 $. L'app doit donc toujours découper la zone, l'éditer, puis la recomposer.
- **Comparaison** : le forfait Evoto Débutant revient à environ 0,18 € par photo (10,99 € pour 60 crédits).
- **Licences** : FLUX.1 \[dev\] (Kontext, Fill) est non commercial sans licence payante. Pour un usage perso, ce n'est pas un problème ; pour vendre l'app (SaaS), rester sur des modèles Apache 2.0 ou MIT et vérifier chaque licence marquée « à vérifier ».
- **Matériel** : les modèles génératifs de 12 à 20 milliards de paramètres sont lents ou impossibles sur un Mac sans beaucoup de mémoire unifiée ; c'est pour ça qu'ils passent par le cloud.
- **Qualité** : Evoto s'appuie sur des modèles entraînés sur des millions de portraits. Les résultats seront proches sur la couleur, la peau et le fond, plus inégaux sur les vêtements et les cheveux ; il faudra des réglages et des contrôles photo par photo.

## Sources

- [Evoto 8 : test et liste des fonctions (Phototrend, nov. 2026)](https://phototrend.fr/en/2026/11/evoto-8-review-ai-photo-editing-software/)
- [Evoto : exports sans crédits](https://support.evoto.ai/?p=16030)
- [Comparatif des éditeurs par instruction : Kontext, Qwen, Step1X](https://builderai.tools/blog/ai-image-editing-flux-kontext-qwen-image-edit-step1x)
- [Panorama des modèles d'inpainting (sept. 2026)](https://github.com/varvedesign/varve/blob/master/docs/research/generative-inpainting-model-landscape-2026-09-15.md)
- [Qwen-Image-Edit-2511 sur fal.ai (prix)](https://fal.ai/models/fal-ai/qwen-image-edit-2511)
- [IC-Light (dépôt officiel)](https://github.com/lllyasviel/IC-Light)
- [Bibliothèques de détourage : BiRefNet, ViTMatte, MatAnyone](https://ice-ice-bear.github.io/posts/2026-04-13-matting-libraries)
- [SAM 3 (Meta)](https://ai.meta.com/sam3/)
