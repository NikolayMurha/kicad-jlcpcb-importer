"""Build-only normalization across families, including ambiguous input."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from db_build.attributes import attribute_value, normalize_attributes
from db_build.db_output import PartsDatabaseBuilder
from db_build.review import export
from db_build.review_batches import all_batches
from db_build.review_gpt import prepare
from db_build.review_local import audit, spelling_candidates
from db_build.tests.test_pipeline import create_v2


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class NormalizationTests(unittest.TestCase):
    def test_truncated_labels_across_families(self):
        for key in ("Mounting Style", "Installation Method", "Mounting Sytle"):
            self.assertEqual(normalize_attributes({key: "op View Mount"}),
                             {"Mounting Style": "Top Mount"})
        sample = {"upply Voltage (Vcc)": "3.3V", "Rated Impeance": "8Ω",
                  "Strike Gundam": "NO", "Circuit": "NO", "Pins Structure": "1X3P (1 pin missing)",
                  "Logic Gate Type": "ORGate;NORGate;XORGate",
                  "Features": "Over Current Protection;Short-Circuit  Protection;Unknown (A, B)"}
        expected = {"Supply Voltage (Vcc)": "3.3V", "Rated Impedance": "8Ω",
                    "Bracket": "Without Bracket", "Circuit": "NO", "Pin Structure": "1×3P (missing 1P)",
                    "Logic Gate Type": "OR Gate;NOR Gate;XOR Gate",
                    "Features": "Overcurrent Protection;Short Circuit Protection;Unknown (A, B)"}
        self.assertEqual(normalize_attributes(sample), expected)
        self.assertEqual(normalize_attributes(expected), expected)
        self.assertEqual(attribute_value("Package", "MCRO_USB"), "Micro-USB")
        self.assertEqual(attribute_value("Package", "Thru Hole,P=2.54mm"), "THT, P=2.54 mm")
        self.assertEqual(attribute_value("Series", "op View Mount"), "op View Mount")

    def test_context_is_required_and_never_cached_across_parts(self):
        for val, description, package, result in [
            ("Brick nogging", "Surface Mount,Vertical", "SMD", "SMD (vertical)"),
            ("Brick nogging", "Surface Mount,Vertical", "THT", "Brick nogging"),
            ("Brick nogging", "Right Angle", "SMD", "Brick nogging"),
            ("Positive post", "Top-mount LED", "0603", "Top Mount"),
            ("Positive post", "Top-mount or Side View Mount", "0603", "Positive post"),
            ("Positive post", "", "0603", "Positive post"),
            ("Positive post", "Side View Mount", "0603", "Positive post"),
        ]:
            row = normalize_attributes({"Mounting Style": val}, description=description, package=package)
            self.assertEqual(row["Mounting Style"], result)
        row = {"Gender": "Mother", "Connector Type": "Mother"}
        self.assertEqual(normalize_attributes(row, description="Female connector"),
                         {"Gender": "Female", "Connector Type": "Mother"})
        self.assertEqual(normalize_attributes(row, description="Male to Female"), row)

    def test_numeric_terms_keep_qualifiers_and_ambiguous_contacts(self):
        for label in ("100万次", "One Million Times", "1000000 cycles", "1,000,000 Cycles"):
            self.assertEqual(attribute_value("Mechanical Life", label), "1,000,000 cycles")
        for raw in ("5000 Cuts", "1,00 times", "1000 cycles at 1A", "10,000 cycles, 100 cycles"):
            self.assertEqual(attribute_value("Life", raw), raw)
        self.assertEqual(attribute_value("Type", "2PCSPChannel(Common Drain)"),
                         "2 P-Channel (Common Drain)")
        self.assertEqual(attribute_value("Type", "1PCSN-Channel&1PCSP-Channel"),
                         "1 N-Channel + 1 P-Channel")
        self.assertEqual(attribute_value("Contact Form", "1 Set Normally Open: 1A (SPST NO)"),
                         "SPST-NO (1 Form A)")
        for raw in ("One normally open: 2A (SPST-NO)", "SPST", "SPDT (DB/DM)"):
            self.assertEqual(attribute_value("Contact Form", raw), raw)

    def test_spelling_candidates_are_review_only(self):
        groups = {"Memory": {"EPROM": ("EPROM", 5), "EEPROM": ("EEPROM", 20)},
                  "Style": {"op View Mount": ("Top Mount", 2), "Top View Mount": ("Top Mount", 1)},
                  "Other": {"View Mount": ("View Mount", 7)},
                  None: {"upply Voltage": ("upply Voltage", 3), "Supply Voltage": ("Supply Voltage", 4)}}
        pairs = list(spelling_candidates(groups))
        self.assertEqual([(p["field"], p["raw"], p["other"]) for p in pairs],
                         [("Memory", "EPROM", "EEPROM"), (None, "upply Voltage", "Supply Voltage")])
        self.assertEqual(attribute_value("Program Memory Type", "EPROM"), "EPROM")

    def test_equivalent_packages_and_explicit_pin_counts(self):
        for raw, expected, derived in [
            ("LED_0603", "0603", {"Package Size": "0603"}),
            ("C0805", "0805", {"Package Size": "0805"}),
            ("6-PLCC", "PLCC-6", {"Number of Pins": "6"}),
            ("100-TQFP (14x14)", "TQFP-100 (14 × 14 mm)", {"Number of Pins": "100"}),
            ("SMD3225-6P", "SMD3225-6P", {"Package Size": "3225", "Number of Pins": "6",
                                          "Mounting Style": "SMD"}),
            ("SOT-23", "SOT-23", {}), ("TO-220", "TO-220", {}),
        ]:
            with self.subTest(raw=raw):
                label = attribute_value("Package", raw)
                self.assertEqual(label, expected)
                self.assertEqual(normalize_attributes({}, package=label), derived)
        explicit = {"Number of Pins": "4", "Pitch": "2mm", "Mounting Style": "THT"}
        self.assertEqual(normalize_attributes(explicit, package="SMD-2P, P=1 mm"), explicit)
        self.assertEqual(normalize_attributes({}, package="SMD-2P, P=1 mm")["Pitch"], "1mm")

    def test_units_ranges_and_field_aliases(self):
        sample = {"Output Current(Max)": "1000mA", "Supply Current(Max)": "0.5A~1000mA",
                  "Mounting Type": "SMT", "Number of Pins": "4P", "Output Voltage": "3.3V @ 2A"}
        normalized = {"Output Current (Max)": "1A", "Supply Current (Max)": "500mA~1A",
                      "Mounting Style": "SMD", "Number of Pins": "4", "Output Voltage": "3.3V @ 2A"}
        self.assertEqual(normalize_attributes(sample), normalized)
        self.assertEqual(normalize_attributes(normalized), normalized)

    def test_ambiguous_values_are_preserved_verbatim(self):
        sample = {"vendor_flag_x": "5E_Ab", "Number of Rows": "Plugin",
                  "Switch Circuit": "双刀三掷(SP4T)", "Lens Color": "XyZ-7 Lens",
                  "Type": "黑色,  待翻译", "Package": "插件,未知字段（A）"}
        self.assertEqual(normalize_attributes(sample), sample)
        self.assertEqual(normalize_attributes({}, package="SMD-2P, 未知字段"), {})


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "source.db"
        self.vocab = self.root / "vocab"
        create_v2(self.source)
        with closing(sqlite3.connect(self.source)) as db, db:
            db.execute("DELETE FROM lcsc_components")
            for i, (color, package) in enumerate([("Yellow", "LED_0603"), ("Yellow lens", "0603"),
                                                  ("黄色透镜", "插件,未知字段（A）")]):
                db.execute("UPDATE jlc_components SET attributes=?,package=? WHERE lcsc=?",
                           (json.dumps({"Lens Color": color, "Number of Rows": "Plugin",
                                        "Rated Current": "1000mA", "title": "Private title"}),
                            package, (1002, 1003, 9999)[i]))
        self.expected = export(self.source, self.vocab)

    def test_offline_dictionary_and_batch_coverage(self):
        output = self.root / "audit"
        stats = audit(self.vocab, output)
        self.assertEqual(stats["distinct_raw_values"], 8)
        phrases = read_rows(output / "phrases.jsonl")
        self.assertIn({"field": "Lens Color", "phrase": "Yellow", "occurrences": 3}, phrases)
        self.assertEqual(stats["unresolved_by_field"], {"Number of Rows": 1, "Package": 1})
        self.assertEqual(stats["unresolved_occurrences"], 4)
        for row in read_rows(output / "unresolved.jsonl"):
            self.assertEqual(row["label"], row["raw"])
        rules = json.loads((output / "dictionary.json").read_text(encoding="utf-8"))
        self.assertEqual(rules["names"]["Rated Current"], "Current Rating")
        self.assertEqual(rules["values"]["Lens Color"]["Yellow lens"], "Yellow")
        self.assertNotIn("Plugin", rules["values"].get("Number of Rows", {}))
        stats = all_batches(self.vocab, size=1)
        self.assertEqual(stats["chunks"], self.expected["names"] + self.expected["values"])
        docs = self.root / "offline"
        report = prepare(self.vocab, docs)
        self.assertEqual(stats, report["coverage"])
        manifest = read_rows(docs / "manifest.jsonl")
        ids = [key for row in manifest for key in row["ids"]]
        self.assertCountEqual(ids, [row["id"] for row in read_rows(output / "decisions.jsonl")])
        requests = [r for path in (docs / "input").glob("*.jsonl") for r in read_rows(path)]
        self.assertEqual(len(set(r["custom_id"] for r in requests)), stats["chunks"])
        self.assertCountEqual([r["custom_id"] for r in requests], [r["custom_id"] for r in manifest])
        for request in requests:
            body = request["body"]
            self.assertNotIn("Private title", body["input"])
            self.assertEqual(body["text"]["format"]["schema"]["required"],
                             list(json.loads(body["input"])["rows"]))

    def test_incomplete_duplicate_and_substituted_vocabulary(self):
        path = self.vocab / "vocabulary.jsonl"
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        for idx, broken in enumerate([lines[:-1], lines + lines[-1:]]):
            path.write_text("".join(broken), encoding="utf-8")
            with self.assertRaises(ValueError):
                all_batches(self.vocab)
            with self.assertRaises(ValueError):
                audit(self.vocab, self.root / str(idx))
        path.write_text("".join(lines).replace("Yellow lens", "Blue lens"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Source mismatch"):
            audit(self.vocab, self.root / "mismatch")

    def test_build_keeps_ambiguous_rows_searchable(self):
        out = self.root / "parts.db"
        PartsDatabaseBuilder(self.source, out, include_not_present=True, deep_validation=True).build()
        with closing(sqlite3.connect(out)) as db:
            def choices(field):
                return dict(db.execute("""SELECT v.label, sum(v.part_count) FROM attributes a
                        JOIN attribute_values v ON a.id=v.attribute_id WHERE a.name=? GROUP BY v.label""",
                                       (field,)))
            self.assertEqual(choices("Package"), {"0603": 2, "插件,未知字段（A）": 1})
            self.assertEqual(choices("Lens Color"), {"Yellow": 3})
            self.assertEqual(choices("Number of Rows"), {"Plugin": 3})
            self.assertEqual(choices("Current Rating"), {"1A": 3})
            self.assertEqual(choices("Package Size"), {"0603": 2})
            for package, attrs in db.execute("SELECT Package, Attributes FROM parts"):
                self.assertEqual(json.loads(attrs)["Number of Rows"], "Plugin")
                self.assertIn(package, ("0603", "插件,未知字段（A）"))
