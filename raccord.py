"""Raccord SRT — relire deux exports ou l'index Git et le fichier de travail."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from functools import cached_property
from html import escape
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

VERSION = "1.1.0"
MAX_BYTES = 4 * 1024 * 1024
MAX_CUES = 10_000
MAX_TEXT = 8_192
TIME = r"([0-9]{2}):([0-5][0-9]):([0-5][0-9]),([0-9]{3})"
TIMING = re.compile(TIME + " --> " + TIME)
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u2028\u2029]")


class Error(Exception):
    """Erreur exploitable sans exposer les dialogues ni un chemin absolu."""


@dataclass(frozen=True)
class Cue:
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class Source:
    name: str
    cues: dict[int, Cue]
    style: str


@dataclass(frozen=True)
class Row:
    number: int
    before: Cue | None
    after: Cue | None
    shift: int

    @property
    def text_changed(self):
        return bool(self.before and self.after and self.before.text != self.after.text)

    @property
    def residual(self):
        if not self.before or not self.after:
            return None
        return (self.after.start - self.before.start - self.shift,
                self.after.end - self.before.end - self.shift)

    @property
    def labels(self):
        if not self.before:
            return ["Ajout"]
        if not self.after:
            return ["Retrait"]
        labels = ["Texte"] if self.text_changed else []
        for title, value in zip(("Début", "Fin"), self.residual):
            if value:
                labels.append(f"{title} {value:+d} ms")
        return labels


@dataclass(frozen=True)
class Review:
    left: Source
    right: Source
    shift: int
    votes: int
    rows: list[Row]

    @property
    def structure(self):
        return self.left.cues.keys() != self.right.cues.keys()

    @cached_property
    def references(self) -> dict[int, int]:
        """Ancien numéro vers nouveau numéro, sans changer les paires de la revue."""
        # Zéro milliseconde peut être attesté. Sans vote, zéro est une valeur par défaut.
        # Un renvoi unique implique deux repères distincts hors du groupe des témoins.
        if not self.votes or len(self.rows) - self.votes < 2:
            return {}

        def unique(cues, offset):
            index = {}
            for number, cue in cues.items():
                key = (cue.start + offset, cue.end + offset, cue.text)
                # Même un repère regroupé peut rendre la correspondance ambiguë.
                index[key] = None if key in index else number
            return index

        before = unique(self.left.cues, self.shift)
        after = unique(self.right.cues, 0)
        links = {}
        for key, old in before.items():
            new = after.get(key)
            if old is not None and new is not None and old != new:
                links[old] = new
        return links

    @property
    def notices(self):
        notes = []
        if self.structure:
            notes.append("Numéros différents. Comparaison par numéro, sans décalage déduit. "
                         "Vérifier les ajouts, retraits et renumérotations.")
        if (self.left.style != self.right.style or "mixte" in self.left.style
                or "lignes vides en plus" in self.left.style):
            notes.append(f"Format avant · {self.left.style}. Après · {self.right.style}.")
        if self.references:
            if len(self.references) == 1:
                old, new = next(iter(self.references.items()))
                detail = (f"Après décalage, l’ancien n° {old} et le nouveau n° {new} "
                          "ont le même texte, le même début et la même fin.")
            else:
                detail = (f"{len(self.references)} renvois signalent un texte et deux bornes "
                          "identiques après décalage.")
            notes.append(f"Numérotation à vérifier. {detail} Les écarts restent calculés par numéro.")
        return notes


def millis(groups):
    h, m, s, ms = map(int, groups)
    return ((h * 60 + m) * 60 + s) * 1000 + ms


def clock(value):
    seconds, ms = divmod(value, 1000)
    minutes, s = divmod(seconds, 60)
    h, m = divmod(minutes, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def timing(cue):
    return f"{clock(cue.start)} → {clock(cue.end)}"


def parse(data, name):
    if len(data) > MAX_BYTES:
        raise Error(f"{name} · taille supérieure à 4 Mio.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise Error(f"{name} · UTF-8 attendu, octet invalide vers la position {exc.start + 1}.") from exc

    def reject(index, message):
        raise Error(f"{name} · ligne {index + 1} · {message}.")

    crlf = text.count("\r\n")
    eol = "LF" if not crlf else ("CRLF" if crlf == text.count("\n") else "mixte LF/CRLF")
    bom = "avec BOM" if data.startswith(b"\xef\xbb\xbf") else "sans BOM"
    raw = text.replace("\r\n", "\n")
    ending = "saut final" if raw.endswith("\n") else "sans saut final"
    lines = raw.removesuffix("\n").split("\n")
    cues = {}
    i, previous, blanks = 0, 0, 0
    while i < len(lines):
        if lines[i] == "":
            blanks += 1
            i += 1
            continue
        if not re.fullmatch(r"[1-9][0-9]{0,8}", lines[i]):
            reject(i, "numéro attendu, de 1 à 9 chiffres sans zéro initial")
        number = int(lines[i])
        if number <= previous:
            reject(i, "numéro répété ou décroissant")
        if len(cues) >= MAX_CUES:
            reject(i, "limite de 10 000 repères dépassée")
        previous = number
        i += 1
        match = TIMING.fullmatch(lines[i]) if i < len(lines) else None
        if not match:
            reject(i, "minutage attendu, par exemple 00:00:01,000 --> 00:00:03,000")
        start, end = millis(match.groups()[:4]), millis(match.groups()[4:])
        if end <= start:
            reject(i, "la fin doit suivre le début")
        i += 1
        first = i
        while i < len(lines) and lines[i] != "":
            if "-->" in lines[i]:
                reject(i, "flèche dans le texte, vérifier la ligne vide entre repères")
            if CONTROL.search(lines[i]) or "\r" in lines[i]:
                reject(i, "caractère de contrôle non accepté")
            if not lines[i].strip():
                reject(i, "une ligne de séparation doit être entièrement vide")
            i += 1
        body = "\n".join(lines[first:i])
        if not body:
            reject(first, "texte du repère manquant")
        if len(body) > MAX_TEXT:
            reject(first, "texte supérieur à 8 192 caractères")
        cues[number] = Cue(start, end, body)
    if not cues:
        raise Error(f"{name} · aucun repère SRT.")
    extra = blanks - len(cues) + 1
    style = f"UTF-8 {bom}, {eol}, {ending}"
    if extra:
        style += f", lignes vides en plus ({extra})"
    return Source(name, cues, style)


def compare(left, right):
    a, b = left.cues, right.cues
    shift = votes = 0
    # Le texte ET la durée doivent corroborer la même translation exacte.
    # Un changement de numérotation désactive toute déduction.
    if a.keys() == b.keys():
        offsets = Counter(
            b[k].start - c.start for k, c in a.items()
            if c.text == b[k].text and b[k].end - c.end == b[k].start - c.start
        )
        if offsets:
            delta, count = offsets.most_common(1)[0]
            if count >= 3 and 2 * count > len(a):
                shift, votes = delta, count
    rows = [Row(n, a.get(n), b.get(n), shift) for n in sorted(a.keys() | b.keys())]
    return Review(left, right, shift, votes, rows)


def require_file(path):
    if path.is_symlink() or not path.is_file():
        raise Error(f"{path.name} · fichier ordinaire attendu, sans lien symbolique.")


def read_file(path):
    require_file(path)
    with path.open("rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise Error(f"{path.name} · fichier ordinaire attendu.")
        return stream.read(MAX_BYTES + 1)


def standard_git(path):
    """Valide la sélection avant de lire le moindre dialogue."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1"}
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR",
                "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
        if key in env:
            raise Error(f"Sélection Git par {key} non prise en charge. Indiquer deux exports SRT.")
    env.pop("GIT_PREFIX", None)
    selected = env.pop("GIT_INDEX_FILE", None)

    def git(*args):
        try:
            run = subprocess.run(
                ["git", "--no-pager", "--no-optional-locks", "--no-replace-objects",
                 "--no-lazy-fetch", "--literal-pathspecs", "-c", "core.fsmonitor=false",
                 *args], cwd=path.parent, env=env, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15
            )
        except FileNotFoundError as exc:
            raise Error("Git introuvable. Indiquer deux fichiers pour comparer sans Git.") from exc
        except subprocess.TimeoutExpired as exc:
            raise Error("Lecture Git interrompue après 15 secondes.") from exc
        if run.returncode:
            raise Error("Lecture Git impossible. Vérifier le dépôt local, la présence du blob "
                        "et la prise en charge de --no-lazy-fetch, ou indiquer deux fichiers.")
        return run.stdout

    if selected is not None:
        # L’index explicite est relatif au dossier de lancement, pas à celui
        # du sous-titre. Ne jamais ouvrir le chemin fourni pour le vérifier.
        message = ("GIT_INDEX_FILE ne désigne pas un index standard vérifiable. "
                   "Indiquer deux exports SRT.")
        if os.path.basename(selected) != "index":
            raise Error(message)
        try:
            raw = git("rev-parse", "--path-format=absolute", "--git-path", "index")
            expected = Path(os.fsdecode(raw.removesuffix(b"\n").removesuffix(b"\r")))
            requested = Path.cwd() / selected
        except (Error, OSError, ValueError) as exc:
            raise Error(message) from exc
        # Comparaison stricte, y compris la casse. Les alias ambigus sont refusés.
        if not expected.is_absolute() or str(requested) != str(expected):
            raise Error(message)
    return git


def read_index(path):
    """Lit le blob brut du niveau 0. Aucun filtre, checkout ou changement de réglages."""
    git = standard_git(path)
    require_file(path)
    listing = git("ls-files", "--stage", "-z", "--", "./" + path.name)
    if not listing:
        raise Error(f"{path.name} · absent de l’index Git. Indiquer deux fichiers pour comparer.")
    # ls-files accepte aussi un répertoire, même en mode littéral. Depuis le
    # dossier parent, une correspondance exacte doit être le seul nom de base.
    entry = re.fullmatch(rb"100(?:644|755) ([0-9a-f]{40}|[0-9a-f]{64}) 0\t([^\x00]+)\x00", listing)
    if not entry:
        raise Error("Index ambigu, fichier en conflit ou type non pris en charge.")
    if entry.group(2) != os.fsencode(path.name):
        raise Error("Aucun fichier au chemin exact dans l’index Git. Indiquer deux exports SRT.")
    oid = entry.group(1).decode("ascii")
    if int(git("cat-file", "-s", oid)) > MAX_BYTES:
        raise Error("Index Git · taille supérieure à 4 Mio.")
    return git("cat-file", "blob", oid)


def load(paths):
    if len(paths) not in (1, 2):
        raise Error("Indiquer un fichier suivi par Git ou deux fichiers SRT.")
    if any(p.suffix.lower() != ".srt" or CONTROL.search(p.name) or "\n" in p.name
           or "\r" in p.name or "\t" in p.name for p in paths):
        raise Error("Choisir des noms de fichiers .srt sans caractères de contrôle.")
    if len(paths) == 1:
        path = paths[0]
        left = parse(read_index(path), "Index Git · " + path.name)
        right = parse(read_file(path), "Travail · " + path.name)
    else:
        left, right = (parse(read_file(p), p.name) for p in paths)
    return compare(left, right)


def heading(n):
    if n == 0:
        return "Aucun repère à relire"
    return f"{n} repère{'s' if n > 1 else ''} à relire"


def explanation(review):
    if review.shift:
        return (f"Décalage commun {review.shift:+d} ms · {review.votes}/{len(review.rows)} repères témoins. "
                "Les écarts indiqués sont mesurés après décalage.")
    if review.votes:
        return "Décalage commun 0 ms. Les écarts sont mesurés par rapport à l’original."
    return "Aucun décalage déduit. Les écarts sont mesurés par rapport à l’original."


def dialogue_pair(row, *, html):
    if row.text_changed:
        return changed_text(row.before.text, row.after.text, html=html)
    texts = [cue.text if cue else "" for cue in (row.before, row.after)]
    return [escape(t) for t in texts] if html else texts


def console(review, show_all):
    selected = [r for r in review.rows if r.labels]
    print(f"Raccord SRT · {review.left.name} → {review.right.name}")
    print(f"{heading(len(selected))} · {len(review.rows)} au total")
    print(explanation(review))
    for notice in review.notices:
        print(notice)
    for row in review.rows if show_all else selected:
        print(f"\n#{row.number} · {' · '.join(row.labels) or 'Conforme'}")
        texts = dialogue_pair(row, html=False)
        for label, cue, text in zip(("Avant", "Après"), (row.before, row.after), texts):
            if cue:
                prefix = f"  {label}  {timing(cue)}  "
                print(prefix + text.replace("\n", "\n" + " " * len(prefix)))
        if row.number in review.references:
            print(f"  Renvoi · Avant n° {row.number} → Après n° {review.references[row.number]}")


def changed_text(old, new, *, html=True):
    """Une seule plage de différence, bornée par le préfixe et le suffixe communs."""
    i, j, n = 0, 0, min(len(old), len(new))
    while i < n and old[i] == new[i]:
        i += 1
    while j < n - i and old[-1 - j] == new[-1 - j]:
        j += 1

    def mark(value, tag):
        end = len(value) - j
        part = value[i:end]
        if not part:
            return escape(value) if html else value
        if part.isspace():
            part = part.replace(" ", "·").replace("\t", "⇥").replace("\n", "↵\n")
        part = part.replace("\u00a0", "[espace insécable]").replace("\u202f", "[espace fine insécable]")
        if not html:
            return value[:i] + part + value[end:]
        return escape(value[:i]) + f"<{tag}>{escape(part)}</{tag}>" + escape(value[end:])

    return mark(old, "del"), mark(new, "ins")


def side_id(number, label):
    """Fragments ASCII distincts. Le fragment #rN continue de viser la fiche entière."""
    return f"r{number}-{'avant' if label == 'Avant' else 'apres'}"


def panel(row, *, previous=None, following=None):
    labels = " · ".join(row.labels)
    texts = dialogue_pair(row, html=True)
    parts = []
    for label, cue, body in zip(("Avant", "Après"), (row.before, row.after), texts):
        if not cue:
            parts.append(f'<div class="side"><span>{label}</span><p>Repère absent</p></div>')
            continue
        times = [clock(cue.start), clock(cue.end)]
        if row.residual and label == "Après":
            times = [f"<mark>{t}</mark>" if d else t for t, d in zip(times, row.residual)]
        number, side = (following, "Après") if label == "Avant" else (previous, "Avant")
        caption, target, link = label, "", ""
        if number is not None:
            # La cible reçoit le focus sans ajouter d’arrêt à la lecture ordinaire.
            # Le premier lien dans cette moitié est toujours le trajet inverse.
            caption = f"N° {row.number} · {label}"
            target = (f' id="{side_id(row.number, label)}" tabindex="-1" '
                      f'role="group" aria-label="{caption}"')
            link = (f'<a class="renvoi" href="#{side_id(number, side)}">'
                    f'Voir le n° {number} ({side.lower()})</a>')
        parts.append(f'<div class="side"{target}><span>{caption}</span>'
                     f'<div class="time">{times[0]} → {times[1]}</div>'
                     f'<p dir="auto">{body}</p>{link}</div>')
    expected = ""
    if row.shift and row.residual and any(row.residual):
        values = (row.before.start + row.shift, row.before.end + row.shift)
        times = [clock(t) if t >= 0 else "−" + clock(-t) for t in values]
        expected = f'<p class="expected">Avec le seul décalage commun · <b>{times[0]} → {times[1]}</b></p>'
    layout = "pair linked" if previous is not None or following is not None else "pair"
    return (f'<article id="r{row.number}" tabindex="-1">'
            f'<h3><span class="num">N° {row.number}</span>{labels}</h3>'
            f'<div class="{layout}">{"".join(parts)}</div>{expected}</article>')


def grouped_html(rows, shift):
    if not rows:
        return ""
    meaning = ("Texte identique, début et fin décalés de la même valeur."
               if shift else "Texte, début et fin identiques.")
    items = "".join(
        f'<li id="r{r.number}" tabindex="-1"><b>N° {r.number}</b><p dir="auto">{escape(r.before.text)}</p>'
        f'<div class="time"><span>Avant</span> {timing(r.before)}<br>'
        f'<span>Après</span> {timing(r.after)}</div></li>'
        for r in rows
    )
    return (f'<section class="rest"><h2>Repères regroupés <small>{len(rows)}</small></h2>'
            f'<p>{meaning}</p><ul>{items}</ul></section>')


LINK_STYLES = """
.renvoi {
  display: inline-block; margin-top: .6rem; padding: .55rem .78rem; border-radius: .42rem;
  background: var(--foam); color: var(--sea); font-size: .92rem; font-weight: 600;
  text-underline-offset: .18em; overflow-wrap: anywhere;
}
.renvoi:hover, .renvoi:focus-visible { background: var(--sea); color: white }
@media screen {
  .linked .side { padding-block: .9rem; scroll-margin-block-start: .82rem }
  .linked .side > span { display: block; width: fit-content; margin: 0 0 .32rem }
  .side:target { outline: 3px solid var(--sea); outline-offset: -3px; border-radius: .62rem; background: #f2faf6 }
  .side:target > span {
    background: var(--sea); color: white; border-radius: .12rem; box-shadow: 0 0 0 .23rem var(--sea);
  }
}
"""


def report(review):
    todo = [r for r in review.rows if r.labels]
    rest = [r for r in review.rows if not r.labels]
    total = len(review.rows)
    title = heading(len(todo))
    delta = f"{review.shift:+,}".replace(",", "\u202f") if review.shift else "0"
    if review.votes:
        value = delta + " ms"
        detail = f"{review.votes} sur {total} · même texte et même durée"
    else:
        value, detail = "Non déduit", "Comparaison des horaires d’origine"
    notices = "".join(f'<p class="note">{escape(s)}</p>' for s in review.notices)
    if total <= 24:
        anchors = "".join(
            f'<a href="#r{r.number}" class="{"flag" if r.labels else "calm"}" '
            f'aria-label="Repère {r.number} · {" · ".join(r.labels) or "regroupé"}">{r.number}</a>'
            for r in review.rows
        )
        legend = '<span><i></i> À relire</span>' if todo else ""
        nav = (f'<nav aria-label="Aller à un repère"><div>Les repères{legend}</div>'
               f'<div class="rail">{anchors}</div></nav>')
    else:
        nav = ""
    issues = ""
    if todo:
        note = ("Les écarts de début et de fin sont mesurés après le décalage commun."
                if review.shift else "Les écarts sont mesurés par rapport à l’original.")
        links = review.references
        reverse = {new: old for old, new in links.items()}
        panels = "".join(panel(r, previous=reverse.get(r.number), following=links.get(r.number))
                         for r in todo)
        issues = ('<section class="issues"><h2>À relire</h2>'
                  f'<p>{note}</p>{panels}</section>')
    css = Path(__file__).with_name("rapport.css").read_text(encoding="utf-8")
    if review.references:
        css += LINK_STYLES
    return f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{title} · Raccord SRT</title>
<style>{css}</style>
</head>
<body id="haut">
<header><div class="bar"><strong><span class="sign" aria-hidden="true"></span>Raccord <em>SRT</em></strong>
<span>Rapport de relecture</span></div></header>
<main>
<div class="summary">
<div><h1>{title}</h1><p class="files"><bdi>{escape(review.left.name)}</bdi> → <bdi>{escape(review.right.name)}</bdi></p></div>
<div class="shift"><span>Décalage commun</span><strong>{value}</strong><span>{detail}</span></div>
</div>
{notices}{nav}{issues}{grouped_html(rest, review.shift)}
</main>
<footer><p>Raccord SRT {VERSION} · {total} repère{"s" if total > 1 else ""} · Comparaison par numéro</p>
<a href="#haut">Retour en haut ↑</a></footer>
</body></html>
"""


def export_html(path, review):
    reserved = getattr(os.path, "isreserved", lambda p: p.is_reserved())
    if (path.suffix.lower() != ".html" or reserved(path) or re.search(r"[\x00-\x1f\x7f-\x9f]", path.name)
            or (os.name == "nt" and ":" in path.name)):
        raise Error("Donner un nouveau nom terminé par .html.")
    data = report(review).encode("utf-8")
    try:
        stream = path.open("xb")
    except FileExistsError as exc:
        raise Error("Le rapport existe déjà. Choisir un autre nom, aucun écrasement.") from exc
    try:
        with stream:
            stream.write(data)
    except OSError:
        # Le mode exclusif garantit que ce fichier vient d’être créé ici.
        path.unlink(missing_ok=True)
        raise


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(
        prog="raccord.py", description="Relire un SRT de travail face à son index Git ou deux exports SRT.",
        usage="%(prog)s [--tout] [--html RAPPORT.html] [AVANT.srt] APRES.srt",
        add_help=False, allow_abbrev=False)
    parser._positionals.title = "Entrées"
    parser.add_argument("-h", "--help", action="help", help="afficher cette aide")
    parser.add_argument("--version", action="version", version="Raccord SRT " + VERSION,
                        help="afficher la version")
    parser.add_argument("--tout", action="store_true", help="inclure aussi les repères regroupés")
    parser.add_argument("--html", type=Path, metavar="RAPPORT.html",
                        help="créer une page locale autonome sans écraser un fichier")
    parser.add_argument("files", type=Path, nargs="+", metavar="SRT",
                        help="un fichier suivi par Git, ou deux fichiers dans l’ordre avant puis après")
    args = parser.parse_args()
    try:
        review = load(args.files)
        if args.html:
            export_html(args.html, review)
        console(review, args.tout)
        if args.html:
            print(f"\nRapport créé · {args.html.name}")
    except Error as exc:
        print(f"Raccord · {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"Raccord · accès local impossible ({exc.strerror}). Vérifier les fichiers et le dossier de sortie.",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
