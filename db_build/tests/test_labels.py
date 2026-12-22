"""Regression tests for supplier spellings and the build-only review queue."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from db_build.attributes import attribute_value, normalize_attributes
from db_build.db_output import PartsDatabaseBuilder
from db_build.review import export
from db_build.review_batches import batches
from db_build.tests.test_pipeline import create_v2


class LabelTest(unittest.TestCase):
    def test_lens_tints_and_finishes(self):
        examples = {
            "Yellow": ["Yellow", "Yellow lens", "Yellow Lens", "黄色透镜", "  yellow  LENS "],
            "White": ["White Lens", "白色透镜", "WHITE"],
            "Frosted Yellow": ["Frosted Yellow Lens", "Foggy yellow lens", "雾状黄透镜"],
            "Frosted White": ["White Frosted Lens", "雾状白透镜"],
            "Yellow Green": ["Yellow Green Lens"],
            "Clear": ["Water Clear", "无色透明透镜", "Colorless transparent lens"],
            "Diffused Clear": ["Diffused colorless transparent lens"],
            "Frosted Translucent White": ["Foggy white translucent lens"],
            "Red, Green": ["Red Lens, Green Lens", "红色透镜,绿色透镜"],
            "Diffused Red, Diffused Green": ["Diffused red, green lenses"],
        }
        for label, spellings in examples.items():
            for value in [label, *spellings]:
                self.assertEqual(attribute_value("Lens Color", value), label, value)
        self.assertEqual(attribute_value("Color", "Yellow Lens"), "Yellow Lens")
        self.assertEqual(attribute_value("Emitted Color", "Yellow,Green"), "Yellow, Green")

    def test_technical_fields(self):
        for field, raw, label in [
                ("Mechanical Life", "1000万次", "10000000 cycles"),
                ("Switch Circuit", "单刀四掷(SP4T)", "SP4T"),
                ("Switch Circuit", "双刀三掷", "DP3T"),
                ("Switch Circuit", "双刀三掷(SP4T)", "Unclassified"),
                ("Rail to Rail", "轨到轨", "Rail-to-Rail"),
                ("Contact Plating", "锡铋", "Tin-Bismuth"),
                ("Contact Plating", "Sn-Bi", "Tin-Bismuth"),
                ("Number of Rows", "Double Row", "2"),
                ("Number of Rows", "双排", "2"),
                ("Number of Rows", "Plugin", "Unclassified"),
                ("Type", "金属箔电阻", "Metal foil resistor"),
                ("Type", "待翻译", "Unclassified"),
                ("Manufacturer", "ACME/示例", "ACME"),
                ("mpn", "ABCµXYZ", "ABCµXYZ"),
        ]:
            self.assertEqual(attribute_value(field, raw), label)
            self.assertEqual(attribute_value(field, label), label)
        self.assertEqual(normalize_attributes({"Emitted Color": "Blue", "Lens Color": "黄色透镜"}),
                         {"Emitted Color": "Blue", "Lens Color": "Yellow"})

    def test_inventory_does_not_install_suggestions(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.db"
            create_v2(source)
            with closing(sqlite3.connect(source)) as db, db:
                db.execute("DELETE FROM lcsc_components")
                db.execute("UPDATE jlc_components SET attributes=?,package=?",
                           (json.dumps({"Lens Color": "黄色透镜", "Type": "待翻译",
                                        "title": "not a facet"}), "0603"))
            stats = export(source, root / "review")
            self.assertEqual(stats["occurrences"], 9)
            self.assertEqual((stats["han"], stats["unresolved"], stats["affected"]), (2, 1, 3))
            pending = root / "review" / "translate.jsonl"
            task = json.loads(pending.read_text(encoding="utf-8"))
            self.assertEqual(task["raw"], "待翻译")
            self.assertTrue(task["contexts"])
            self.assertEqual(batches(root / "review"), 1)
            batch = json.loads((root / "review" / "requests.jsonl").read_text(encoding="utf-8"))
            self.assertEqual(batch["field"], "Type")
            self.assertEqual(batch["items"][0]["count"], 3)
            pending.write_text('{"label":"Incorrect"}', encoding="utf-8")
            output = root / "parts.db"
            PartsDatabaseBuilder(source, output, include_not_present=True).build()
            with closing(sqlite3.connect(output)) as db:
                self.assertEqual(db.execute("""SELECT a.name, v.label, sum(v.part_count)
                    FROM attributes a JOIN attribute_values v ON a.id=v.attribute_id
                    WHERE a.name IN ('Lens Color','Type') GROUP BY a.name, v.label ORDER BY 1""").fetchall(),
                    [("Lens Color", "Yellow", 3), ("Type", "Unclassified", 3)])
            with self.assertRaisesRegex(ValueError, "unnormalized"):
                export(output, root / "second")
