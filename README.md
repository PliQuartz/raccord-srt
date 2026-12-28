# Raccord SRT

[**Rapport fictif · Sample report**](https://pliquartz.github.io/raccord-srt/) · [**ZIP hors ligne · Offline ZIP**](https://github.com/PliQuartz/raccord-srt/releases/download/v1.0.0/raccord-srt-1.0.0.zip) · [MIT](LICENSE)

**Douze sous-titres commencent 1,8 seconde plus tard. Deux sont à relire.** Ouvrez le [rapport fictif](https://pliquartz.github.io/raccord-srt/) pour voir l’accent corrigé au repère **4** et les **320 ms** supplémentaires au repère **9**.

La démo montre un exemple fixe. Pour le lire hors ligne, extrayez tout le ZIP et ouvrez `rapport.html`. Le rapport se lit dans un navigateur, même sans Python. Pour refaire le calcul, utilisez les fichiers [avant](exemples/avant.srt) et [après](exemples/apres.srt). Les rapports contiennent tous les dialogues et les noms des fichiers. Gardez vos rapports de travail privés.

[![Au repère 4, à bord retrouve son accent. Au 9, la réplique reste affichée 320 ms de plus.](apercu.png)](https://pliquartz.github.io/raccord-srt/)

## Quick start

**All 12 subtitles start 1.8 seconds later. Two need a closer look.** Extract the entire ZIP, then open `rapport.html` in a browser. Choose **4** to spot the corrected accent and **9** for the extra 320 ms. The report and command output are in French.

Use Python 3.10+ to compare two UTF-8 SRT files locally. All 36 tests passed on Windows with Python 3.10.11 and 3.13.2. No extra packages are required. To create your own report, run the following command in the extracted folder.

```sh
python -I -B raccord.py exemples/avant.srt exemples/apres.srt --html review.html
```

With one file, Raccord compares it to the standard Git index. For a custom index, use two exports instead. Cues are matched by number, so check renumbering by hand. Keep your reports private. They include every line of dialogue and both filenames.

**Try this offline.** Copy `exemples/deux-decalages.srt` to `sept.srt` next to `raccord.py`. Replace only cue 7’s timing line with the one from cue 7 in `exemples/apres.srt`. Run `python -I -B raccord.py exemples/avant.srt sept.srt`. Which cue numbers still need review? If the result differs, give only the expected and observed cue numbers. Keep dialogue, reports, paths, screenshots and terminal output private.

## Essayer en une minute

1. Double-cliquer sur **rapport.html**. Les boutons 4 et 9 mènent aux deux corrections de la scène du lac.
2. Pour refaire la comparaison, ouvrir PowerShell dans le dossier contenant `raccord.py`. Le programme vise Python 3.10 ou plus récent. Les 36 tests ont réussi avec Python 3.10.11 et 3.13.2. Aucune bibliothèque à installer.

```powershell
python -I -B raccord.py exemples/avant.srt exemples/apres.srt
```

Le minutage change sur les **12** répliques. Dix se déplacent exactement de **+1 800 ms** à texte et durée constants. Deux demandent une relecture.

| Repère | Ce qui change |
| --- | --- |
| 4 | « Il reste une place a bord. » devient « Il reste une place à bord. » |
| 9 | Le décalage seul donnerait une fin à 00:00:29,100. La fin réelle est 00:00:29,420, soit **320 ms de plus**. |

Pour produire une nouvelle page, ajouter `--html mon-rapport.html` à la commande. Le nom doit être libre. La page embarque sa mise en forme et s’ouvre hors ligne. Elle contient **tous les dialogues** et les noms de fichiers, y compris ceux des repères regroupés. La conserver avec les mêmes précautions que les sous-titres.

## Utiliser ses propres fichiers

Deux chemins désignent l’original puis la révision. Un seul chemin sélectionne le mode Git. Les chemins relatifs partent du dossier où la commande est lancée.

```powershell
python -I -B raccord.py "avant montage.srt" "version finale.srt" --html lecture.html
python -I -B raccord.py "Sous titres [fr]/film.srt"
```

En mode Git, l’original est le contenu brut **déjà indexé** au chemin exact du fichier dans l’arbre de travail concerné. Respecter les majuscules et minuscules du chemin indexé, même sous Windows. La révision est sur disque. Comparer avant d’indexer les nouvelles modifications. Si elles sont déjà indexées, choisir deux exports. Raccord n’interprète ni les filtres Git ni les pointeurs vers des fichiers volumineux. Un conflit, un chemin absent ou un dossier indexé à la place du fichier provoque un refus.

**Si Git utilise un autre index**, fournir directement les deux fichiers SRT voulus. La commande à un fichier accepte uniquement l’index standard de l’arbre de travail, y compris dans un arbre lié. Quand `GIT_INDEX_FILE` est défini, Raccord vérifie le chemin de cet index auprès de Git. Un chemin relatif part du dossier de lancement. La comparaison des chemins est stricte, y compris pour la casse. Un alias ou un chemin avec `..` peut être refusé.

Si la sélection diffère ou reste incertaine, Raccord s’arrête avant de lire les dialogues, sans créer de rapport. Même refus si le terminal impose le dépôt ou ses objets avec `GIT_DIR`, `GIT_WORK_TREE`, `GIT_COMMON_DIR`, `GIT_OBJECT_DIRECTORY` ou `GIT_ALTERNATE_OBJECT_DIRECTORIES`. Les deux exports fonctionnent dans ce même terminal, sans changer sa configuration.

## Lire le résultat

- `--tout` affiche aussi les repères regroupés dans le terminal. Pour les noms commençant par un tiret, placer `--` avant les chemins et les options avant `--`.
- `--help` affiche les options. Le code de sortie vaut 0 si la comparaison aboutit, même avec des écarts, et 2 si la demande échoue.
- Le rapport place les écarts en premier, puis les autres repères. Jusqu’à 24 repères, une barre de liens permet de sauter directement à chacun. Au-delà, chercher son numéro avec `Ctrl+F`, par exemple « N° 814 ».
- Dans le terminal et le rapport, la plage modifiée va de la première à la dernière différence de texte. Les mentions `[espace insécable]` (U+00A0) et `[espace fine insécable]` (U+202F) y distinguent les deux espaces. Si cette plage ne contient que des caractères d’espacement, les signes `·`, `⇥` et `↵` signalent aussi les espaces ordinaires, tabulations et sauts de ligne. Les fichiers sources restent intacts.

## Quand garder tous les changements

```powershell
python -I -B raccord.py exemples/avant.srt exemples/deux-decalages.srt
```

Six répliques commencent 1 800 ms plus tard, les six autres 1 300 ms plus tard. Aucun groupe ne l’emporte. Les **12 changements** restent visibles.

Raccord associe les repères par numéro. Pour retenir un décalage, les deux listes de numéros doivent coïncider. Il faut au moins trois témoins et strictement plus de la moitié de tous les repères. Chaque témoin doit avoir le même texte et le même déplacement du début et de la fin, à la milliseconde près. Les écarts affichés sont les variations observées moins ce décalage. Un repère resté en place alors que les autres ont bougé ressort donc aussi.

Une différence de numérotation désactive la déduction. Les ajouts et retraits sont signalés par numéro. En cas de renumérotation, de fusion ou de découpage, vérifier les correspondances manuellement. Un décalage majoritaire peut lui-même être une erreur. Seule une lecture avec le son et l’image permet de juger la synchronisation.

## Formats acceptés

- Fichiers ordinaires `.srt` en UTF-8 avec ou sans BOM, fins de ligne LF ou CRLF. Les différences de format sont séparées des écarts de dialogue. Le détail de chaque ligne vide ou fin de ligne n’est pas conservé dans le rapport.
- Numéros positifs croissants sur 1 à 9 chiffres, sans zéro initial. Les sauts de numéro sont permis. Minutage strict comme `00:00:01,000 --> 00:00:03,200`. Fin après début, sans coordonnées ni commentaire sur la ligne.
- Une ou plusieurs lignes de texte, une ligne entièrement vide entre repères. Les retours internes, espaces, accents et balises de texte comptent. Les balises apparaissent littéralement. La séquence `-->` dans un dialogue est refusée pour détecter une séparation manquante.
- De 1 à 10 000 repères, 4 Mio par fichier au maximum et 8 192 caractères de texte par repère. Un message indique la ligne concernée pour une erreur de syntaxe.

## Vérifier ou retirer

```powershell
python -I -B -X utf8 tests.py
```

Les tests créent des dossiers temporaires à côté de `tests.py`, avec des dépôts et un profil d’essai isolés, puis les retirent. Les épreuves Git sont sautées si Git est absent. Pour rejouer seulement les contrôles Git, ajouter `Git` à cette commande.

En usage normal, seule la lecture des sources est nécessaire. Le mode à un fichier lance Git en lecture locale, sans récupération d’objet distant. Il exige une version qui accepte `--no-lazy-fetch` et, pour vérifier un index explicite, `git rev-parse --path-format=absolute --git-path index`. Le mode deux exports fonctionne sans Git. L’option `--html` lit aussi `rapport.css` et demande le droit de créer un fichier dans un dossier existant.

Conserver `raccord.py` et `rapport.css` ensemble. Pour retirer l’outil, supprimer la copie du dossier et, si souhaité, les rapports créés à part. Garder ses propres sous-titres hors du dossier à retirer. Aucun réglage Git à annuler.

Version 1.0 · Essais sur Windows x64 avec Python 3.10.11 et 3.13.2, Git 2.56.0.windows.4. Autres systèmes et versions non vérifiés.

## Crédits et signalements

La scène et les trois extraits sont fictifs. Les tests sur les chemins et les index Git reprennent des défauts signalés pendant la relecture.

**À vérifier hors ligne.** Copiez `exemples/deux-decalages.srt` sous le nom `sept.srt` à côté de `raccord.py`. Au repère 7, remplacez uniquement la ligne de minutage par celle du 7 de `exemples/apres.srt`. Lancez `python -I -B raccord.py exemples/avant.srt sept.srt`. Quels numéros restent à relire ? Pour signaler un écart, indiquez seulement les numéros attendus et obtenus. Gardez les dialogues, rapports, chemins, captures et sorties du terminal privés.

Pour proposer un correctif, ajoutez un test qui reproduit l’écart.

[Signaler un problème · Report an issue](https://github.com/PliQuartz/raccord-srt/issues) · Please give the expected and observed cue numbers only. No files or screenshots.

---

**PliQuartz** · Raccord SRT 1.0
