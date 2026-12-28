"""Contrôles locaux de Raccord SRT, sans dépendances ni accès à un dépôt existant."""
from html.parser import HTMLParser
import os
from pathlib import Path
import random
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
BEFORE = HERE / "exemples" / "avant.srt"
AFTER = HERE / "exemples" / "apres.srt"
R = SimpleNamespace(**runpy.run_path(str(HERE / "raccord.py")))


def source(data):
    return R.parse(data.encode("utf-8") if isinstance(data, str) else data, "essai.srt")


def scene(n, delta=0):
    return R.Source("essai.srt", {
        k: R.Cue(5000 * k + delta, 5000 * k + 2000 + delta, f"Titre {k}")
        for k in range(1, n + 1)
    }, "LF")


def changes(review):
    return {r.number: r.labels for r in review.rows if r.labels}


class Lecture(unittest.TestCase):
    sample = "1\n00:00:01,000 --> 00:00:02,001\nUne ligne.\nUne autre."

    def test_bom_unicode_crlf_et_fin_sans_saut(self):
        a = source(self.sample + " 🛶")
        b = source("\ufeff" + self.sample.replace("\n", "\r\n") + " 🛶\r\n")
        self.assertEqual(b.cues[1], R.Cue(1000, 2001, "Une ligne.\nUne autre. 🛶"))
        self.assertEqual(changes(R.compare(a, b)), {})
        self.assertIn("CRLF", R.compare(a, b).notices[0])

    def test_bornes_de_temps(self):
        cue = source("8\n00:00:00,000 --> 99:59:59,999\nLarge").cues[8]
        self.assertEqual((cue.start, cue.end), (0, 359999999))
        self.assertEqual(R.clock(cue.end), "99:59:59,999")

    def test_entrees_invalides(self):
        for wrong in ["", b"\xff", "1", self.sample[:31], self.sample.replace("01,000", "03,000"),
                      self.sample.replace("02,001", "01,000"), self.sample.replace("01,000", "60,000"),
                      self.sample.replace("01,000", "01.000"), self.sample.replace("-->", "->"),
                      "0" + self.sample, self.sample + "\n\n" + self.sample, self.sample + "\x00",
                      self.sample + "\n  ", self.sample + "\rma ligne", self.sample + "\x1b[2J"]:
            with self.subTest(case=repr(wrong)[:45]), self.assertRaises(R.Error):
                source(wrong)

    def test_pas_de_fusion_silencieuse(self):
        data = self.sample + "\n2\n00:00:05,200 --> 00:00:06,500\nSuite"
        with self.assertRaisesRegex(R.Error, "ligne 6"):
            source(data)

    def test_limites(self):
        with self.assertRaisesRegex(R.Error, "4 Mio"):
            source(b"z" * (R.MAX_BYTES + 1))
        with self.assertRaisesRegex(R.Error, "8 192"):
            source(self.sample + "z" * R.MAX_TEXT)
        many = "\n\n".join(str(k) + self.sample[1:] for k in range(1, R.MAX_CUES + 1))
        self.assertEqual(len(source(many).cues), 10_000)
        with self.assertRaisesRegex(R.Error, "10 000"):
            source(many + "\n\n10001" + self.sample[1:])


class Comparaison(unittest.TestCase):
    def test_scene_principale(self):
        result = R.load([BEFORE, AFTER])
        self.assertEqual((result.shift, result.votes, len(result.rows)), (1800, 10, 12))
        self.assertEqual(changes(result), {4: ["Texte"], 9: ["Fin +320 ms"]})
        self.assertEqual(result.rows[8].after.end, 29420)
        self.assertIn("place à bord", result.rows[3].after.text)

    def test_deux_montages_sans_majorite(self):
        result = R.load([BEFORE, HERE / "exemples" / "deux-decalages.srt"])
        self.assertEqual((result.shift, result.votes, len(changes(result))), (0, 0, 12))
        self.assertEqual(result.rows[5].residual, (1800, 1800))
        self.assertEqual(result.rows[6].residual, (1300, 1300))

    def test_moins_de_trois_temoins(self):
        result = R.compare(scene(2), scene(2, 300))
        self.assertEqual((result.shift, len(changes(result))), (0, 2))
        self.assertEqual(R.compare(scene(3), scene(3, 300)).shift, 300)

    def test_textes_modifies_exclus_du_vote(self):
        right = scene(6, 1000)
        for k in (1, 2, 3):
            c = right.cues[k]
            right.cues[k] = R.Cue(c.start, c.end, "Modifié")
        result = R.compare(scene(6), right)
        self.assertEqual((result.shift, len(changes(result))), (0, 6))

    def test_decalage_negatif_et_oubli(self):
        left, right = scene(5), scene(5, -1500)
        right.cues[2] = left.cues[2]
        result = R.compare(left, right)
        self.assertEqual((result.shift, result.votes), (-1500, 4))
        self.assertEqual(changes(result), {2: ["Début +1500 ms", "Fin +1500 ms"]})

    def test_debut_fin_et_texte_sur_le_meme_repere(self):
        a, b = scene(5), scene(5, 150)
        b.cues[2] = R.Cue(10151, 12149, "Titre 2 ")
        self.assertEqual(changes(R.compare(a, b)), {2: ["Texte", "Début +1 ms", "Fin -1 ms"]})

    def test_numeros_differents(self):
        a, b = scene(6), scene(6, 200)
        b.cues[7] = b.cues.pop(2)
        result = R.compare(a, b)
        self.assertTrue(result.structure)
        self.assertIn("Numéros différents", result.notices[0])
        self.assertEqual(result.shift, 0)
        self.assertEqual((changes(result)[2], changes(result)[7]), (["Retrait"], ["Ajout"]))
        self.assertEqual(len(changes(result)), 7)
        self.assertIn("Repère absent", R.report(result))

    def test_inversion_des_fichiers(self):
        result = R.load([AFTER, BEFORE])
        self.assertEqual(result.shift, -1800)
        self.assertEqual(changes(result), {4: ["Texte"], 9: ["Fin -320 ms"]})

    def test_100_scenes_generees(self):
        rng = random.Random(28)
        for _ in range(100):
            n = rng.randrange(7, 90)
            shift = rng.randint(-4500, 4500)
            a, b = scene(n), scene(n, shift)
            edits = set(rng.sample(range(1, n + 1), rng.randrange(0, (n + 1) // 2)))
            for k in edits:
                c = b.cues[k]
                b.cues[k] = R.Cue(c.start, c.end + rng.randint(1, 700), c.text)
            result = R.compare(a, b)
            self.assertEqual((result.shift, set(changes(result))), (shift, edits))
            self.assertEqual(len(result.rows), n)


class Balises(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.ids, self.links, self.tags = [], [], []
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        for name, value in attrs:
            if name == "id":
                self.ids.append(value)
            if name in ("href", "src"):
                self.links.append(value)


class Rapport(unittest.TestCase):
    def test_liens_et_valeurs(self):
        html = R.report(R.load([BEFORE, AFTER]))
        parser = Balises(html)
        self.assertEqual(len(parser.ids), len(set(parser.ids)))
        self.assertEqual(set(parser.ids), {"haut"} | {f"r{k}" for k in range(1, 13)})
        self.assertEqual(set(parser.links), {"#" + key for key in parser.ids})
        self.assertIn("<del>a</del>", html)
        self.assertIn("<ins>à</ins>", html)
        self.assertIn("00:00:29,100", html)
        self.assertIn("<mark>00:00:29,420</mark>", html)
        self.assertEqual((HERE / "rapport.html").read_text(encoding="utf-8"), html)

    def test_balises_du_dialogue_inertes(self):
        a = source("1\n00:00:02,000 --> 00:00:02,300\nAvant")
        b = source('1\n00:00:02,000 --> 00:00:02,300\n<i>Ça & là</i><img src="essai"><script>texte</script>')
        page = R.report(R.compare(a, b))
        parser = Balises(page)
        self.assertFalse({"script", "img", "iframe"} & set(parser.tags))
        self.assertIn("&lt;script&gt;", page)
        self.assertTrue(all(link.startswith("#") for link in parser.links))

    def test_aucun_ecart(self):
        result = R.load([BEFORE, BEFORE])
        self.assertEqual(changes(result), {})
        self.assertIn("Aucun repère à relire", R.report(result))

    def test_espaces_et_sauts(self):
        self.assertIn("<ins>·</ins>", R.changed_text("ab", "a b")[1])
        self.assertIn("↵", R.changed_text("ab", "a\nb")[1])

    def test_insecables_dans_une_correction(self):
        before, after = R.changed_text("Bonjour\u00a0!", "Bonjour\u202f!")
        self.assertEqual(before, "Bonjour<del>[espace insécable]</del>!")
        self.assertEqual(after, "Bonjour<ins>[espace fine insécable]</ins>!")
        texts = R.changed_text("<i>Salut\u00a0!</i>", "<i>Bonjour\u202f!</i>")
        self.assertIn("&lt;i&gt;", texts[0])
        self.assertIn("[espace fine insécable]", texts[1])
        unchanged = R.changed_text("Oui\u202f! Ici", "Oui\u202f! Là")
        self.assertTrue(all(t.startswith("Oui\u202f!") for t in unchanged))


def tree(folder):
    """Dossiers et octets, avec date de dernière écriture de chaque fichier."""
    return {p.relative_to(folder): (p.read_bytes(), p.stat().st_mtime_ns) if p.is_file() else None
            for p in folder.rglob("*")}


class Isolated(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=HERE, prefix="essai-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.profile = self.root / "profil"
        self.profile.mkdir()
        config = self.profile / ".gitconfig"
        config.write_bytes(b"[core]\n\tautocrlf = false\n")
        self.work = self.root / "projet"
        self.work.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=str(self.profile), USERPROFILE=str(self.profile),
                        XDG_CONFIG_HOME=str(self.profile), GIT_CONFIG_NOSYSTEM="1",
                        GIT_CONFIG_GLOBAL=str(config), GIT_CEILING_DIRECTORIES=str(self.root),
                        GIT_TERMINAL_PROMPT="0")
        self.script = HERE / "raccord.py"

    def execute(self, *args):
        return subprocess.run(args, capture_output=True, cwd=self.work, env=self.env,
                              encoding="utf-8", errors="replace", timeout=25)

    def app(self, *args):
        return self.execute(sys.executable, "-I", "-B", self.script, *args)


class Commande(Isolated):
    def test_index_non_standard_sans_acces_au_depot(self):
        for value in ("selection.index", "ailleurs/privé.bin", "", ".git/index/"):
            with self.subTest(index=value), patch.dict(os.environ, {"GIT_INDEX_FILE": value}, clear=True), \
                    patch.object(Path, "open", side_effect=AssertionError("lecture prématurée")), \
                    patch.object(subprocess, "run", side_effect=AssertionError("appel Git prématuré")):
                with self.assertRaisesRegex(R.Error, "GIT_INDEX_FILE") as result:
                    R.load([AFTER])
                self.assertNotIn("privé", str(result.exception))

    def test_index_impossible_a_verifier(self):
        with patch.dict(os.environ, {"GIT_INDEX_FILE": ".git/index"}, clear=True), \
                patch.object(Path, "open", side_effect=AssertionError("lecture prématurée")), \
                patch.object(subprocess, "run", side_effect=FileNotFoundError):
            with self.assertRaisesRegex(R.Error, "GIT_INDEX_FILE"):
                R.load([AFTER])

    def test_refus_avant_toute_lecture_de_dialogue(self):
        # La seule commande permise avant le refus demande le chemin d’index standard.
        def metadata(args, **kwargs):
            self.assertEqual(args[-4:], ["rev-parse", "--path-format=absolute", "--git-path", "index"])
            self.assertNotIn("GIT_INDEX_FILE", kwargs["env"])
            return subprocess.CompletedProcess(args, 0, stdout=os.fsencode(self.work / ".git/index") + b"\n")

        selection = {"GIT_INDEX_FILE": str(self.root / "autre" / "index")}
        with patch.dict(os.environ, selection, clear=True), patch.object(subprocess, "run", metadata), \
                patch.object(Path, "open", side_effect=AssertionError("lecture SRT prématurée")):
            with self.assertRaisesRegex(R.Error, "GIT_INDEX_FILE"):
                R.load([BEFORE])

    def test_autres_selections_de_depot_refusees(self):
        for key in ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE",
                    "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
            with self.subTest(key=key), patch.dict(os.environ, {key: "confidentiel"}, clear=True), \
                    patch.object(Path, "open", side_effect=AssertionError("lecture prématurée")), \
                    patch.object(subprocess, "run", side_effect=AssertionError("appel Git prématuré")):
                with self.assertRaisesRegex(R.Error, key) as result:
                    R.load([BEFORE])
                self.assertNotIn("confidentiel", str(result.exception))

    def test_deux_exports_sous_selection_explicite(self):
        self.env.update(GIT_INDEX_FILE="ailleurs/index", GIT_DIR="ailleurs", PATH="")
        sample = "1\r\n00:00:01,000 --> 00:00:03,500\r\nBonjour"
        a = self.work / "-Été & hiver [fr].srt"
        b = self.work / "après.srt"
        a.write_bytes((sample + "\u00a0!").encode("utf-8-sig"))
        b.write_bytes((sample + "\u202f!").encode("utf-8-sig"))
        initial = tree(self.root)
        proc = self.app("--html", "lecture.html", "--", a.name, b.name)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        page = self.work / "lecture.html"
        for output in (proc.stdout, page.read_text(encoding="utf-8")):
            self.assertIn("[espace insécable]", output)
            self.assertIn("[espace fine insécable]", output)
        self.assertIn("#1 · Texte", proc.stdout)
        page.unlink()
        self.assertEqual(initial, tree(self.root))

    def test_deux_exports_sans_git_et_retrait_du_rapport(self):
        self.env["PATH"] = ""
        original = tree(self.root)
        proc = self.app("--html", "sortie.html", "--tout", BEFORE, AFTER)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(re.findall(r"^#\d+ ·", proc.stdout, re.MULTILINE)), 12)
        page = self.work / "sortie.html"
        self.assertEqual(page.read_bytes(), R.report(R.load([BEFORE, AFTER])).encode())
        page.unlink()
        self.assertEqual(original, tree(self.root))

    def test_aucun_ecrasement(self):
        (self.work / "sortie.html").write_bytes(b"autre fichier")
        original = tree(self.root)
        for name in ("sortie.html", "recopie.srt", "sans-extension"):
            with self.subTest(name=name):
                proc = self.app(BEFORE, AFTER, "--html", name)
                self.assertEqual(proc.returncode, 2)
                self.assertEqual(proc.stdout, "")
                self.assertEqual(original, tree(self.root))

    def test_erreur_avant_creation(self):
        (self.work / "illisible.srt").write_bytes(b"1\nillisible\nNe pas afficher\n")
        original = tree(self.root)
        proc = self.app(BEFORE, "illisible.srt", "--html", "interdit.html")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertIn("ligne 2", proc.stderr)
        self.assertNotIn("Ne pas afficher", proc.stderr)
        self.assertEqual(original, tree(self.root))


@unittest.skipUnless(shutil.which("git"), "Git absent")
class Git(Isolated):
    def setUp(self):
        super().setUp()
        self.git("init", "--quiet", "--template=")

    def git(self, *args):
        call = self.execute("git", "--literal-pathspecs", *args)
        self.assertEqual(call.returncode, 0, call.stderr)
        return call.stdout

    def test_index_alternatif_deux_sens(self):
        path = Path("Série [fr]") / "film.srt"
        target = self.work / path
        target.parent.mkdir()
        standard = b"1\n00:00:01,000 --> 00:00:03,500\nOn part demain.\n"
        other = standard.replace(b"demain", b"dimanche")
        target.write_bytes(standard)
        self.git("add", "--", path)
        alt = self.work / "selection privee" / "index"
        alt.parent.mkdir()
        self.env["GIT_INDEX_FILE"] = str(alt)
        target.write_bytes(other)
        self.git("add", "--", path)
        self.assertEqual(self.git("show", ":" + path.as_posix()), other.decode())
        for case, selected in enumerate((str(alt), str(alt.relative_to(self.work)))):
            self.env["GIT_INDEX_FILE"] = selected
            for content in (standard, other):
                with self.subTest(index=selected, modifie=content == standard):
                    target.write_bytes(content)
                    diff = self.git("diff", "--", path)
                    self.assertEqual("dimanche" in diff, content == standard)
                    snapshot = tree(self.root)
                    report = f"refus-{case}-{int(content == standard)}.html"
                    proc = self.app(path, "--tout", "--html", report)
                    self.assertEqual(proc.returncode, 2)
                    self.assertEqual(proc.stdout, "")
                    self.assertIn("GIT_INDEX_FILE", proc.stderr)
                    self.assertIn("deux", proc.stderr)
                    self.assertNotRegex(proc.stderr, r"demain|dimanche|selection privee|film\.srt|Traceback")
                    self.assertFalse((self.work / report).exists())
                    self.assertEqual(snapshot, tree(self.root))

    def test_index_standard_implicite_et_explicite(self):
        path = Path("Dossier [été]") / "épisode.srt"
        target = self.work / path
        target.parent.mkdir()
        target.write_bytes(BEFORE.read_bytes())
        self.git("add", "--", path)
        target.write_bytes(AFTER.read_bytes())
        initial = tree(self.root)
        for selection in (None, ".git/index", str(self.work / ".git" / "index")):
            with self.subTest(index=selection):
                if selection:
                    self.env["GIT_INDEX_FILE"] = selection
                proc = self.app(path)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn("#4 · Texte", proc.stdout)
                self.assertIn("#9 · Fin +320 ms", proc.stdout)
                self.assertEqual(initial, tree(self.root))

    def test_depot_avec_metadonnees_separees(self):
        data = self.root / "gestion"
        checkout = self.root / "copie de travail"
        self.git("init", "--quiet", "--template=", "--separate-git-dir=" + str(data), checkout)
        self.assertTrue((checkout / ".git").is_file())
        target = checkout / "film.srt"
        target.write_bytes(BEFORE.read_bytes())
        self.git("-C", checkout, "add", "--", target.name)
        target.write_bytes(AFTER.read_bytes())
        initial = tree(self.root)
        self.env["GIT_INDEX_FILE"] = str(data / "index")
        proc = self.app(target)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("#9 · Fin +320 ms", proc.stdout)
        self.assertEqual(initial, tree(self.root))

    def test_arbre_de_travail_lie(self):
        linked = self.root / "branche"
        self.git("worktree", "add", "--quiet", "--orphan", "-b", "revision", linked)
        target = linked / "film.srt"
        target.write_bytes(BEFORE.read_bytes())
        self.git("-C", linked, "add", "--", target.name)
        target.write_bytes(AFTER.read_bytes())
        initial = tree(self.root)
        proc = self.app(target)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("#9 · Fin +320 ms", proc.stdout)
        self.env["GIT_INDEX_FILE"] = str(self.work / ".git/index")
        wrong = self.app(target, "--html", "refus.html")
        self.assertEqual(wrong.returncode, 2)
        self.assertIn("GIT_INDEX_FILE", wrong.stderr)
        self.assertEqual(wrong.stdout, "")
        self.assertEqual(initial, tree(self.root))

    def test_descendant_unique_refuse(self):
        target = self.work / "plan.srt"
        target.mkdir()
        nested = target / "fr.srt"
        rain = b"1\n00:00:01,000 --> 00:00:02,000\nPluie.\n"
        nested.write_bytes(rain)
        self.git("add", "--", "plan.srt/fr.srt")
        nested.unlink()
        target.rmdir()
        for word in ("Pluie.", "Vent."):
            with self.subTest(texte=word):
                target.write_bytes(rain.replace(b"Pluie.", word.encode()))
                self.assertEqual(self.execute("git", "show", ":plan.srt").returncode, 128)
                self.assertEqual(self.git("ls-files", "-z", "--", "./plan.srt"), "plan.srt/fr.srt\x00")
                snapshot = tree(self.root)
                output = word[:-1] + ".html"
                proc = self.app("plan.srt", "--html", output)
                self.assertEqual(proc.returncode, 2, proc.stdout)
                self.assertIn("chemin exact", proc.stderr)
                self.assertEqual(proc.stdout, "")
                self.assertNotRegex(proc.stderr, r"Pluie|Vent|relire|Traceback")
                self.assertFalse((self.work / output).exists())
                self.assertEqual(snapshot, tree(self.root))

    def test_chemin_exact_espaces_crochets(self):
        path = Path("Sous titres [fr]") / "plan [été 1].srt"
        target = self.work / path
        target.parent.mkdir()
        target.write_bytes(BEFORE.read_bytes())
        self.git("add", "--", path)
        target.write_bytes(AFTER.read_bytes())
        snapshot = tree(self.root)
        proc = self.app(path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Index Git · plan [été 1].srt", proc.stdout)
        self.assertIn("#4 · Texte", proc.stdout)
        self.assertIn("#9 · Fin +320 ms", proc.stdout)
        self.assertEqual(snapshot, tree(self.root))

    def test_non_indexe(self):
        (self.work / "nouveau.srt").write_bytes(BEFORE.read_bytes())
        original = tree(self.root)
        proc = self.app("nouveau.srt", "--html", "interdit.html")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("absent de l’index", proc.stderr)
        self.assertFalse(proc.stdout)
        self.assertEqual(original, tree(self.root))

    def test_conflit_index(self):
        target = self.work / "conflit.srt"
        target.write_bytes(BEFORE.read_bytes())
        a = self.git("hash-object", "-w", "--", target.name).strip()
        target.write_bytes(AFTER.read_bytes())
        b = self.git("hash-object", "-w", "--", target.name).strip()
        entries = f"100644 {a} 2\tconflit.srt\n100644 {b} 3\tconflit.srt\n"
        subprocess.run(["git", "update-index", "--index-info"], input=entries.encode(),
                       cwd=self.work, env=self.env, check=True, timeout=15)
        original = tree(self.root)
        proc = self.app(target.name, "--html", "interdit.html")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("conflit", proc.stderr)
        self.assertFalse(proc.stdout)
        self.assertEqual(original, tree(self.root))

    def test_git_temoin_copie_propre_et_retrait(self):
        target = self.work / "plan.srt"
        target.write_bytes(BEFORE.read_bytes())
        self.git("add", "--", target.name)
        target.write_bytes(AFTER.read_bytes())
        raw = self.git("diff", "--no-color", "--unified=0", "--", target.name)
        filtered = self.git("diff", "--no-color", "--unified=0",
                            "--ignore-matching-lines=-->", "--", target.name)
        self.assertEqual(len(re.findall(r"^\+\d.*-->", raw, re.MULTILINE)), 12)
        self.assertIn("00:00:29,420", raw)
        self.assertIn("place à bord", filtered)
        self.assertNotIn("00:00:29,420", filtered)
        original = tree(self.root)
        with tempfile.TemporaryDirectory(dir=self.root, prefix="outil ") as dest:
            for name in ("raccord.py", "rapport.css"):
                shutil.copyfile(HERE / name, Path(dest) / name)
            self.script = Path(dest) / "raccord.py"
            installed = tree(self.root)
            proc = self.app(target.name, "--html", "resultat.html")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(re.findall(r"^#.*$", proc.stdout, re.MULTILINE),
                             ["#4 · Texte", "#9 · Fin +320 ms"])
            self.assertIn("Décalage commun +1800 ms", proc.stdout)
            page = self.work / "resultat.html"
            text = page.read_text(encoding="utf-8")
            self.assertIn("Index Git · plan.srt", text)
            self.assertIn("00:00:29,420", text)
            self.assertIn("00:00:29,100", text)
            page.unlink()
            self.assertEqual(installed, tree(self.root))
        self.assertEqual(original, tree(self.root))


if __name__ == "__main__":
    unittest.main(verbosity=2)
