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
STUDIO = [HERE / "exemples" / f"studio-{nom}.srt" for nom in ("avant", "apres")]
PONT = [HERE / "exemples" / f"pont-{nom}.srt" for nom in ("avant", "apres")]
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


class Renvois(unittest.TestCase):
    def verifier_trajets(self, page, paires):
        """Vérifie les deux extrémités et le premier lien de chaque côté concerné."""
        balises = Balises(page)
        self.assertEqual(len(balises.ids), len(set(balises.ids)))
        self.assertNotIn("script", balises.tags)
        self.assertTrue(all(lien.startswith("#") and lien[1:] in balises.ids for lien in balises.links))
        attendus = {}
        for avant, apres in paires.items():
            attendus[f"r{avant}-avant"] = (avant, 0, f"r{apres}-apres", f"Voir le n° {apres} (après)")
            attendus[f"r{apres}-apres"] = (apres, 1, f"r{avant}-avant", f"Voir le n° {avant} (avant)")
        self.assertEqual({i for i in balises.ids if "-" in i}, set(attendus))
        self.assertEqual(page.count('class="renvoi"'), len(attendus))
        for cible, (n, colonne, inverse, libelle) in attendus.items():
            fiche = page.split(f'<article id="r{n}"')[1].split("</article>")[0]
            cellules = fiche.split('<div class="side"')[1:]
            self.assertEqual(len(cellules), 2)
            bloc = cellules[colonne]
            debut = bloc.split(">", 1)[0]
            self.assertIn(f'id="{cible}"', debut)
            self.assertIn('tabindex="-1"', debut)
            nom = f"N° {n} · " + ("Avant" if colonne == 0 else "Après")
            self.assertIn(f'aria-label="{nom}"', debut)
            self.assertIn(f"<span>{nom}</span>", bloc)
            self.assertEqual(Balises(bloc).links, ["#" + inverse])
            self.assertIn(f'<a class="renvoi" href="#{inverse}">{libelle}</a>', bloc)
            self.assertLess(bloc.index('class="time"'), bloc.index('<p dir="auto">'))
            self.assertLess(bloc.index('</p>'), bloc.index('class="renvoi"'))

    def test_pont_quatre_trajets_et_anciens_fragments(self):
        revue = R.load(PONT)
        self.assertEqual((revue.shift, revue.votes, revue.references), (0, 3, {4: 5, 5: 4}))
        page = R.report(revue)
        self.assertEqual(page, (HERE / "pont.html").read_text(encoding="utf-8"))
        self.verifier_trajets(page, {4: 5, 5: 4})
        self.assertIn("N° 4</span>Texte · Fin +600 ms", page)
        self.assertIn("N° 5</span>Texte · Fin -600 ms", page)
        for texte in ("[La cloche tinte]", "PONT LEVÉ", "00:00:09,400", "00:00:10,000"):
            self.assertEqual(page.count(texte), 2)
        for ancien in ["haut"] + [f"r{n}" for n in range(1, 6)]:
            self.assertIn(ancien, Balises(page).ids)
            self.assertIn("#"+ancien, Balises(page).links)
        self.assertIn(".side:target", page)

    def test_pont_un_chiffre_et_une_seule_paire(self):
        original = R.load(PONT)
        a, b = original.left, original.right
        b.cues[4] = R.Cue(8000, 10001, "PONT LEVÉ")
        for origine, fin, paires, ecart in [(a,b,{4:5},"+601"),(b,a,{5:4},"-601")]:
            revue = R.compare(origine, fin)
            self.assertEqual(revue.references, paires)
            self.assertEqual(changes(revue)[4], ["Texte", f"Fin {ecart} ms"])
            self.assertEqual(set(changes(revue)), {4,5})
            self.verifier_trajets(R.report(revue), paires)

    def test_pont_doublon_avec_un_temoin_regroupe(self):
        pont = R.load(PONT)
        a, b = scene(4), scene(4)
        a.cues[3] = b.cues[3] = b.cues[4] = pont.left.cues[4]
        a.cues[4] = pont.left.cues[5]
        for origine, fin, ecart in [(a, b, "-600"), (b, a, "+600")]:
            revue = R.compare(origine, fin)
            self.assertEqual(revue.votes, 3)
            self.assertEqual(changes(revue), {4: ["Texte", f"Fin {ecart} ms"]})
            page = R.report(revue)
            self.verifier_trajets(page, {})
            self.assertIn(f"N° 4</span>Texte · Fin {ecart} ms", page)
            self.assertNotIn("Numérotation à vérifier", page)

    def test_trois_numeros_et_deux_destinations_par_fiche(self):
        a, b = scene(7), scene(7, 1250)
        b.cues[5], b.cues[6], b.cues[7] = b.cues[7], b.cues[5], b.cues[6]
        for origine, fin, paires in [(a,b,{5:6,6:7,7:5}), (b,a,{5:7,6:5,7:6})]:
            revue = R.compare(origine, fin)
            self.assertEqual(revue.references, paires)
            self.assertEqual(set(changes(revue)), {5,6,7})
            self.verifier_trajets(R.report(revue), paires)

    def test_texte_present_deux_fois_et_ecarts_conserves(self):
        revue = R.load(STUDIO)
        self.assertEqual((revue.shift, revue.votes), (800, 3))
        self.assertEqual(changes(revue), {n: ["Texte", "Début -2000 ms", "Fin -2000 ms"]
                                          for n in (4, 5)})
        self.assertEqual(revue.references, {4: 5})
        self.assertEqual(R.load(STUDIO[::-1]).references, {5: 4})
        self.assertEqual(revue.rows[3].before, R.Cue(9000, 10000, "Encore."))
        self.assertEqual(revue.rows[4].after, R.Cue(9800, 10800, "Encore."))

    def test_une_seule_borne_ou_le_texte_differe(self):
        for debut, fin, texte in [(9801, 10800, "Encore."), (9800, 10799, "Encore."),
                                   (9800, 10800, "encore."), (9800, 10800, "Encore. "),
                                   (9800, 10800, "Encore.\nEncore.")]:
            with self.subTest(debut=debut, fin=fin, texte=texte):
                original = R.load(STUDIO)
                a, b = original.left, original.right
                b.cues[5] = R.Cue(debut, fin, texte)
                revue = R.compare(a, b)
                self.assertEqual(revue.references, {})
                self.assertNotIn("renvoi", R.report(revue).lower())

    def test_plusieurs_candidats_sur_un_cote_ou_les_deux(self):
        for gauche, droite in [(True, False), (False, True), (True, True)]:
            with self.subTest(gauche=gauche, droite=droite):
                a, b = scene(7), scene(7, 100)
                b.cues[6] = b.cues[5]
                b.cues[5] = R.Cue(23600, 24100, "Ajout")
                if gauche:
                    a.cues[7] = a.cues[5]
                if droite:
                    b.cues[7] = b.cues[6]
                for avant, apres in [(a, b), (b, a)]:
                    revue = R.compare(avant, apres)
                    self.assertEqual(revue.votes, 4 + int(gauche and droite))
                    self.assertEqual(revue.references, {})

    def test_une_copie_regroupee_compte_aussi(self):
        a, b = scene(5), scene(5, 100)
        a.cues[4] = a.cues[1]
        b.cues[5] = b.cues[1]
        revue = R.compare(a, b)
        self.assertEqual((revue.votes, set(changes(revue))), (3, {4, 5}))
        self.assertEqual(revue.references, {})
        self.verifier_trajets(R.report(revue), {})

    def test_zero_atteste_ou_absence_de_majorite(self):
        for n, temoins in [(4, 2), (5, 3), (6, 3)]:
            a, b = scene(n), scene(n)
            b.cues[n] = b.cues[n - 1]
            for k in range(temoins + 1, n):
                b.cues[k] = R.Cue(999, 1111, "Autre")
            revue = R.compare(a, b)
            self.assertEqual(revue.shift, 0)
            self.assertEqual(revue.references, {4: 5} if n == 5 else {})
        a, b = scene(6), scene(6)
        b.cues[7] = b.cues.pop(6)
        self.assertTrue(R.compare(a, b).structure)
        self.assertEqual(R.compare(a, b).references, {})

    def test_permutation_et_numeros_discontinus(self):
        a, b = scene(5), scene(5, -500)
        a.cues[999999999] = a.cues.pop(5)
        b.cues[999999999], b.cues[4] = b.cues[4], b.cues.pop(5)
        revue = R.compare(a, b)
        self.assertEqual(revue.references, {4: 999999999, 999999999: 4})
        self.assertEqual(set(changes(revue)), {4, 999999999})
        self.verifier_trajets(R.report(revue), {4: 999999999, 999999999: 4})

    def test_valeurs_et_liens_dans_les_deux_sens(self):
        page = R.report(R.load(STUDIO))
        self.assertEqual((HERE / "renvois.html").read_text(encoding="utf-8"), page)
        self.assertIn("Numérotation à vérifier", page)
        self.assertIn("l’ancien n° 4 et le nouveau n° 5", page)
        self.assertIn("00:00:09,800 → 00:00:10,800", page)
        ecart = "Texte · Début -2000 ms · Fin -2000 ms"
        self.assertEqual(page.count(ecart + "</h3>"), 2)
        for numero in (4, 5):
            self.assertIn(f'aria-label="Repère {numero} · {ecart}"', page)
        self.assertEqual(page.count("<mark>"), 4)
        self.verifier_trajets(page, {4: 5})
        balises = Balises(page)
        self.assertEqual(len(balises.ids), len(set(balises.ids)))
        self.assertEqual(set(balises.links), {"#" + k for k in balises.ids})

    def test_sans_barre_de_navigation_et_sans_dialogue_dans_le_renvoi(self):
        a, b = scene(25), scene(25, 350)
        texte = "<script>fictif</script>\n& É"
        a.cues[24] = R.Cue(120000, 122000, texte)
        b.cues[25] = R.Cue(120350, 122350, texte)
        page = R.report(R.compare(a, b))
        self.assertNotIn("<nav", page)
        self.assertNotIn("<script>", page)
        self.verifier_trajets(page, {24: 25})
        self.assertEqual(set(Balises(page).links), {"#haut", "#r24-avant", "#r25-apres"})
        self.assertEqual(page.count("fictif"), 2)

    def test_ambiguites_locales_et_renvois_distincts(self):
        a, b = scene(9), scene(9, 100)
        b.cues[6], b.cues[7] = b.cues[7], b.cues[6]
        a.cues[8] = a.cues[1]
        b.cues[9] = b.cues[1]
        revue = R.compare(a, b)
        self.assertEqual(revue.references, {6: 7, 7: 6})
        self.assertIn("2 renvois", revue.notices[-1])
        self.assertEqual(set(changes(revue)), {6, 7, 8, 9})
        self.assertEqual(R.report(revue).count('class="renvoi"'), 4)

    def test_maximum_de_repetitions(self):
        a, b = scene(R.MAX_CUES), scene(R.MAX_CUES, 100)
        for k in a.cues:
            a.cues[k] = R.Cue(1000, 2000, "Oui")
            b.cues[k] = R.Cue(1100, 2100, "Oui" if k <= 5001 else "Non")
        revue = R.compare(a, b)
        self.assertEqual(revue.votes, 5001)
        self.assertEqual(revue.references, {})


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

    def test_pliage_fin_tardive_duree_raccourcie(self):
        pair = [HERE / "exemples" / f"pli-{name}.srt" for name in ("avant", "apres")]
        review = R.load(pair)
        self.assertEqual((review.shift, review.votes), (600, 3))
        self.assertEqual(changes(review), {3: ["Fin -180 ms"]})
        cue = review.rows[2]
        self.assertEqual(cue.after.end - cue.before.end, 420)
        self.assertEqual(cue.after.text, cue.before.text)
        page = R.report(review)
        self.assertIn("<mark>00:00:08,620</mark>", page)
        self.assertIn("00:00:07,600 → 00:00:08,800", page)
        self.assertEqual((HERE / "pli.html").read_text(encoding="utf-8"), page)
        reverse = R.load(pair[::-1])
        self.assertEqual((reverse.shift, reverse.votes), (-600, 3))
        self.assertEqual(changes(reverse), {3: ["Fin +180 ms"]})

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
        tmp = tempfile.TemporaryDirectory(prefix="raccord-essai-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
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
    def test_version_et_deux_entrees_du_rapport_principal(self):
        version = self.app("--version")
        self.assertEqual((version.returncode, version.stdout.strip()), (0, "Raccord SRT 1.1.1"))
        page = (HERE / "rapport.html").read_text(encoding="utf-8")
        self.assertEqual(page, (HERE / "index.html").read_text(encoding="utf-8"))
        self.assertIn(version.stdout.strip() + " · 12 repères", page)

    def test_renvoi_sans_recopier_le_dialogue(self):
        initial = tree(self.root)
        for options in ((), ("--tout",)):
            proc = self.app(*options, *STUDIO)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout.count("Renvoi · Avant n° 4 → Après n° 5"), 1)
            self.assertEqual(proc.stdout.count("Encore."), 4 if options else 2)
            self.assertEqual(proc.stdout.count("Texte · Début -2000 ms · Fin -2000 ms"), 2)
            self.assertNotIn(str(HERE), proc.stdout)
        self.assertEqual(initial, tree(self.root))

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

    def test_renvoi_index_et_travail(self):
        cible = self.work / "prise [fr].srt"
        cible.write_bytes(STUDIO[0].read_bytes())
        self.git("add", "--", cible.name)
        cible.write_bytes(STUDIO[1].read_bytes())
        initial = tree(self.root)
        proc = self.app(cible.name, "--html", "essai.html")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Renvoi · Avant n° 4 → Après n° 5", proc.stdout)
        page = self.work / "essai.html"
        self.assertIn('class="renvoi" href="#r5-apres"', page.read_text(encoding="utf-8"))
        page.unlink()
        self.assertEqual(initial, tree(self.root))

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
