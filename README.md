# Raccord SRT

[**Rapport fictif · Sample report**](https://pliquartz.github.io/raccord-srt/) · [**Suivre une réplique · Follow a cue**](https://pliquartz.github.io/raccord-srt/pont.html#r4) · [**Une fin raccourcie · Shorter cue**](https://pliquartz.github.io/raccord-srt/pli.html#r3) · [**ZIP 1.1.1**](https://github.com/PliQuartz/raccord-srt/releases/download/v1.1.1/raccord-srt-1.1.1.zip) · [MIT](LICENSE)

Raccord compare deux fichiers de sous-titres SRT par numéro. Il repère les changements de texte et de minutage en tenant compte d’un éventuel décalage commun. Après un décalage attesté, un lien rapproche deux numéros si le même texte aux mêmes bornes apparaît une seule fois de chaque côté.

**Douze sous-titres commencent 1,8 seconde plus tard. Deux sont à relire.** Ouvrez le [rapport fictif](https://pliquartz.github.io/raccord-srt/) pour voir l’accent corrigé au repère **4** et les **320 ms** supplémentaires au repère **9**.

La démo montre un exemple fixe. Pour le lire hors ligne, extrayez tout le ZIP et ouvrez `rapport.html`. Le rapport se lit dans un navigateur, même sans Python. Pour refaire le calcul, utilisez les fichiers [avant](exemples/avant.srt) et [après](exemples/apres.srt). Les rapports contiennent tous les dialogues et les noms des fichiers. Gardez vos rapports de travail privés.

[![Au repère 4, à bord retrouve son accent. Au 9, la réplique reste affichée 320 ms de plus.](apercu.png)](https://pliquartz.github.io/raccord-srt/)

## Quick start

**All 12 subtitles start 1.8 seconds later. Two need a closer look.** Extract the entire ZIP, then open `rapport.html` in a browser. Choose **4** to spot the corrected accent and **9** for the extra 320 ms. The report and command output are in French.

Use Python 3.10+ to compare two UTF-8 SRT files locally. No extra packages are required. To create your own report, run the following command in the extracted folder.

```sh
python -I -B raccord.py exemples/avant.srt exemples/apres.srt --html review.html
```

With one file, Raccord compares it to the standard Git index. For a custom index, use two exports instead. Raccord compares cues by number. *Ajout* and *Retrait* mark numbers that appear or disappear. If the number sets differ, Raccord skips shift detection and cross-links. Check where the dialogue actually changed before translating. Give the two files distinct names so you can tell them apart in the report. Keep your reports private. They include every line of dialogue and both filenames.

In [the bridge example](https://pliquartz.github.io/raccord-srt/pont.html#r4), follow the link under **4 · Avant**. The bell moves to **5 · Après** and still runs from 8.000 to 9.400 seconds. Press **Tab**, then **Enter** to return. The other link follows the sign. Try `pont.html` offline. A cue must match exactly once on each side by text and both times after the common shift. The differences by number remain visible. A match alone cannot explain an edit.

**Try this offline.** Copy `exemples/deux-decalages.srt` to `sept.srt` next to `raccord.py`. Replace only cue 7’s timing line with the one from cue 7 in `exemples/apres.srt`. Run `python -I -B raccord.py exemples/avant.srt sept.srt`. Which cue numbers still need review? If the result differs, give only the expected and observed cue numbers. Keep dialogue, reports, paths, screenshots and terminal output private.

### Find a shortened cue after a global SRT shift

[Open cue 3](https://pliquartz.github.io/raccord-srt/pli.html#r3) or use `pli.html` offline. The words are unchanged and the cue ends 420 ms later. Why does the report say **Fin -180 ms**?

*Avant* is the first file and *Après* the second. Cues 1, 2 and 4 start and end 600 ms later. *Fin* compares the actual end with the end expected after that common shift (*Décalage commun*). Cue 3 starts exactly as expected but ends at 8.620 s instead of 8.800 s. Its duration drops from 1.200 s to 1.020 s. Check the cut against the picture.

```sh
python -I -B raccord.py exemples/pli-avant.srt exemples/pli-apres.srt
```

Reverse the two files to get a −600 ms shift and **Fin +180 ms** on the same cue.

## Essayer en une minute

1. Double-cliquer sur **rapport.html**. Les boutons 4 et 9 mènent aux deux corrections de la scène du lac.
2. Pour refaire la comparaison, ouvrir PowerShell dans le dossier contenant `raccord.py`. Le programme vise Python 3.10 ou plus récent. Aucune bibliothèque à installer.

```powershell
python -I -B raccord.py exemples/avant.srt exemples/apres.srt
```

Le minutage change sur les **12** répliques. Dix se déplacent exactement de **+1 800 ms** à texte et durée constants. Deux demandent une relecture.

| Repère | Ce qui change |
| --- | --- |
| 4 | « Il reste une place a bord. » devient « Il reste une place à bord. » |
| 9 | Le décalage seul donnerait une fin à 00:00:29,100. La fin réelle est 00:00:29,420, soit **320 ms de plus**. |

Pour produire une nouvelle page, ajouter `--html mon-rapport.html` à la commande. Le nom doit être libre. La page embarque sa mise en forme et s’ouvre hors ligne. Elle contient **tous les dialogues** et les noms de fichiers, y compris ceux des repères regroupés. La conserver avec les mêmes précautions que les sous-titres.

## Une fin plus tardive, une réplique plus courte

Dans [le pliage, repère 3](https://pliquartz.github.io/raccord-srt/pli.html#r3), « Le losange pivote. » disparaît **420 ms plus tard**. Pourquoi le rapport indique-t-il **Fin -180 ms** ?

| | Début | Fin | Durée |
| --- | ---: | ---: | ---: |
| Avant | 7,000 s | 8,200 s | 1,200 s |
| Avec le seul décalage de +600 ms | 7,600 s | 8,800 s | 1,200 s |
| Après | 7,600 s | 8,620 s | 1,020 s |

Les trois autres répliques ont glissé de 600 ms sans changer de durée. Pour la troisième, **8,620 − 8,800 = −0,180 s**. Son texte est intact. Vérifiez au montage si cette coupe est voulue. Le décalage commun n’établit pas à lui seul la synchronisation avec l’image.

Pour refaire le rapport, comparez [le premier sous-titrage](exemples/pli-avant.srt) et [sa révision](exemples/pli-apres.srt) dans cet ordre. Ouvrez `pli.html` pour consulter le résultat fourni ou gardez un nom libre pour votre copie.

```sh
python -I -B raccord.py exemples/pli-avant.srt exemples/pli-apres.srt --html mon-pli.html
```

Pour inverser les fichiers, omettez `--html mon-pli.html` ou choisissez un autre nom. Raccord laisse le premier rapport intact. Vous devez retrouver uniquement le repère 3, avec **−600 ms** de décalage et **+180 ms** d’écart de fin.

```sh
python -I -B raccord.py exemples/pli-apres.srt exemples/pli-avant.srt
```

**Un chiffre change le diagnostic.** Dans une copie de `pli-apres.srt`, remplacez le début `00:00:07,600` du repère 3 par `00:00:07,400`. Comparez `pli-avant.srt` à cette copie. Le rapport indique `Début -200 ms · Fin -180 ms`. La réplique dure maintenant 1,220 s, soit **20 ms de plus** qu’à l’origine. Pour calculer la variation de durée, retranchez l’écart de début à l’écart de fin.

## Une réplique sous un autre numéro

### Une cloche et un panneau commencent ensemble

Ouvrez [la scène du pont](https://pliquartz.github.io/raccord-srt/pont.html#r4) ou `pont.html` hors ligne. À 8 s, deux sous-titres apparaissent. Ils ont changé de numéro. Les écarts de fin par numéro restent **+600 ms au 4** et **−600 ms au 5**.

1. Sous **N° 4 · Avant**, suivez **Voir le n° 5 (après)**. Le cadre désigne **N° 5 · Après**. La cloche va toujours de 8,000 à 9,400 s.
2. Appuyez sur **Tab**, puis **Entrée**. Vous revenez à **N° 4 · Avant**.
3. Sous **N° 4 · Après**, suivez le lien vers **N° 5 · Avant**. Cette fois, le panneau « PONT LEVÉ » reste affiché jusqu’à 10,000 s.

Pour obtenir le même rapport avec les fichiers [avant](exemples/pont-avant.srt) et [après](exemples/pont-apres.srt), choisissez un nom libre.

```sh
python -I -B raccord.py exemples/pont-avant.srt exemples/pont-apres.srt --html mon-pont.html
```

Dans une copie du second fichier, remplacez uniquement la fin du n° 4, `00:00:10,000`, par `00:00:10,001`. Relancez la comparaison avec cette copie et un autre nom de rapport. Seule la cloche a encore un renvoi. La fin du n° 4 affiche **+601 ms**.

### Une même phrase prononcée deux fois

Dans la [scène du studio](renvois.html), « Encore. » apparaît deux fois. Les trois premiers repères attestent **+800 ms**. Suivez le lien sous le **4 avant** pour retrouver le **5 après**. De 9,800 à 10,800 s, le texte et les deux bornes coïncident exactement. Au n° 2, les mêmes mots sont prononcés plus tôt.

Pour refaire le calcul à partir des deux fichiers [avant](exemples/studio-avant.srt) et [après](exemples/studio-apres.srt), choisissez un nom de rapport libre.

```sh
python -I -B raccord.py exemples/studio-avant.srt exemples/studio-apres.srt --html ma-prise.html
```

Le terminal indique **Avant n° 4 → Après n° 5**. Le rapport permet aussi le retour. Les deux écarts par numéro restent visibles. Une insertion suivie d’un retrait pourrait les expliquer. Deux réécritures et deux changements d’horaire aussi. Vérifiez le montage avant de corriger les dialogues.

Un renvoi demande un décalage attesté, y compris **0 ms** si le vote le confirme. Le texte, le début et la fin après décalage doivent coïncider sous deux numéros différents, une seule fois dans chaque fichier. Même les repères regroupés comptent. Une différence de casse, un espace, un saut de ligne ou 1 ms sur une seule borne suffit à exclure la paire. En cas de doublon exact sur le même créneau, aucun candidat n’est désigné pour cette réplique.

L’absence de renvoi ne garantit pas que les numéros sont restés stables. Raccord ne change ni les fichiers, ni les horaires, ni la comparaison par numéro.

## Utiliser ses propres fichiers

Donnez des noms distincts à vos deux exports. Le rapport affiche les noms des fichiers sans leurs dossiers.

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
- Les liens comme `#r4` gardent la fiche entière pour cible. Les renvois comme `#r4-avant` et `#r5-apres` ciblent le côté indiqué. Ils fonctionnent sans JavaScript. Une longue réplique peut nécessiter de faire défiler la page. Le lien de retour se trouve juste après le texte.
- Dans le terminal et le rapport, la plage modifiée va de la première à la dernière différence de texte. Les mentions `[espace insécable]` (U+00A0) et `[espace fine insécable]` (U+202F) y distinguent les deux espaces. Si cette plage ne contient que des caractères d’espacement, les signes `·`, `⇥` et `↵` signalent aussi les espaces ordinaires, tabulations et sauts de ligne. Les fichiers sources restent intacts.

## Quand garder tous les changements

```powershell
python -I -B raccord.py exemples/avant.srt exemples/deux-decalages.srt
```

Six répliques commencent 1 800 ms plus tard, les six autres 1 300 ms plus tard. Aucun groupe ne l’emporte. Les **12 changements** restent visibles.

Raccord associe les repères par numéro. Pour retenir un décalage, les deux listes de numéros doivent coïncider. Il faut au moins trois témoins et strictement plus de la moitié de tous les repères. Chaque témoin doit avoir le même texte et le même déplacement du début et de la fin, à la milliseconde près. Les écarts affichés sont les variations observées moins ce décalage. Un repère resté en place alors que les autres ont bougé ressort donc aussi.

Si les listes de numéros diffèrent, Raccord ne déduit aucun décalage et ne propose aucun renvoi. « Ajout » et « Retrait » désignent les numéros qui apparaissent ou disparaissent. Une insertion au 6 peut créer un numéro 8 pour une ancienne réplique. Retrouvez la phrase à traduire en vérifiant le montage. En cas de renumérotation, de fusion ou de découpage, vérifier les correspondances manuellement. Un décalage majoritaire peut lui-même être une erreur. Seule une lecture avec le son et l’image permet de juger la synchronisation.

## Formats acceptés

- Fichiers ordinaires `.srt` en UTF-8 avec ou sans BOM, fins de ligne LF ou CRLF. Les différences de format sont séparées des écarts de dialogue. Le détail de chaque ligne vide ou fin de ligne n’est pas conservé dans le rapport.
- Numéros positifs croissants sur 1 à 9 chiffres, sans zéro initial. Les sauts de numéro sont permis. Minutage strict comme `00:00:01,000 --> 00:00:03,200`. Fin après début, sans coordonnées ni commentaire sur la ligne.
- Une ou plusieurs lignes de texte, une ligne entièrement vide entre repères. Les retours internes, espaces, accents et balises de texte comptent. Les balises apparaissent littéralement. La séquence `-->` dans un dialogue est refusée pour détecter une séparation manquante.
- De 1 à 10 000 repères, 4 Mio par fichier au maximum et 8 192 caractères de texte par repère. Un message indique la ligne concernée pour une erreur de syntaxe.

## Vérifier ou retirer

```powershell
python -I -B -X utf8 tests.py
```

Les tests créent des dossiers dans le répertoire temporaire du système, avec des dépôts et un profil d’essai isolés, puis les retirent. Les épreuves Git sont sautées si Git est absent. Pour rejouer seulement les contrôles Git, ajouter `Git` à cette commande.

En usage normal, seule la lecture des sources est nécessaire. Le mode à un fichier lance Git en lecture locale, sans récupération d’objet distant. Il exige une version qui accepte `--no-lazy-fetch` et, pour vérifier un index explicite, `git rev-parse --path-format=absolute --git-path index`. Le mode deux exports fonctionne sans Git. L’option `--html` lit aussi `rapport.css` et demande le droit de créer un fichier dans un dossier existant.

Conserver `raccord.py` et `rapport.css` ensemble. Pour retirer l’outil, supprimer la copie du dossier et, si souhaité, les rapports créés à part. Garder ses propres sous-titres hors du dossier à retirer. Aucun réglage Git à annuler.

La version 1.1.1 ajoute un rapport et un test sur la durée. La méthode de comparaison reste celle de la 1.1.0. Le programme vise Python 3.10 ou plus récent. Pour vérifier votre environnement, lancez les 54 tests ci-dessus. Utilisez un navigateur récent pour les rapports. Le fonctionnement avec un lecteur d’écran reste à vérifier.

## Crédits et signalements

Les scènes du lac, du pont, du studio et du pliage sont fictives. Les tests sur les chemins et les index Git reprennent des défauts signalés pendant la relecture.

**À vérifier hors ligne.** Copiez `exemples/deux-decalages.srt` sous le nom `sept.srt` à côté de `raccord.py`. Au repère 7, remplacez uniquement la ligne de minutage par celle du 7 de `exemples/apres.srt`. Lancez `python -I -B raccord.py exemples/avant.srt sept.srt`. Quels numéros restent à relire ? Pour signaler un écart, indiquez seulement les numéros attendus et obtenus. Gardez les dialogues, rapports, chemins, captures et sorties du terminal privés.

Pour proposer un correctif, ajoutez un test qui reproduit l’écart.

[Signaler un problème · Report an issue](https://github.com/PliQuartz/raccord-srt/issues) · Please give the expected and observed cue numbers only. No files or screenshots.

---

**PliQuartz** · Raccord SRT 1.1.1
