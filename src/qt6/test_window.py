"""Offline Qt smoke test with a temporary project and FTS catalog."""

from contextlib import closing
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import ANY, Mock, call, patch
from zipfile import ZipFile

from ..core.standalone import load_settings
from ..importers.test_unzip_parts import _make_database

try:
    from PySide6.QtCore import QObject, QPoint, Qt, QUrl
    from PySide6.QtQuick import QQuickWindow
    from PySide6.QtTest import QTest
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from .backend import Backend
except ModuleNotFoundError as exc:
    if exc.name != "PySide6":
        raise
    QGuiApplication = None


@unittest.skipUnless(QGuiApplication and os.getenv("QT_QPA_PLATFORM") == "offscreen", "requires offscreen Qt")
class WindowTest(unittest.TestCase):
    def test_activation_and_close_lifecycle(self):
        from .__main__ import WindowEvents

        app = QGuiApplication.instance() or QGuiApplication([])
        root = Path(self.enterContext(TemporaryDirectory(dir="."))).resolve()
        self.enterContext(patch.dict(os.environ, JLCPCB_PLUGIN_SETTINGS_PATH=str(root)))
        backend = Backend(root, True)
        self.addCleanup(backend.shutdown)
        backend.library.path = root / "missing.db"
        engine = QQmlApplicationEngine()
        engine.setInitialProperties({"backend": backend})
        engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("Main.qml").resolve())))
        window = engine.rootObjects()[0]
        coordinator = Mock()
        events = WindowEvents(window, backend, coordinator)
        activate = coordinator.set_activation_callback.call_args.args[0]
        for _ in range(100):
            app.processEvents()
            if not backend.busy:
                break
            time.sleep(.01)
        self.assertFalse(backend.busy)
        window.hide()
        activate()
        self.assertTrue(window.isVisible())
        window.showMinimized()
        activate()
        self.assertEqual(window.windowState(), Qt.WindowNoState)
        backend._busy = "Import"
        backend.busyChanged.emit()
        self.assertFalse(window.close())
        coordinator.stop_accepting.assert_not_called()
        backend._busy = ""
        backend.busyChanged.emit()
        self.assertTrue(window.close())
        coordinator.stop_accepting.assert_called_once_with()
        events.activate.emit()
        self.assertFalse(window.isVisible())
        del events, window, engine

    def test_plugin_text_size_preview_cancel_and_restart(self):
        app = QGuiApplication.instance() or QGuiApplication([])
        root = Path(self.enterContext(TemporaryDirectory(dir="."))).resolve()
        self.enterContext(patch.dict(os.environ, JLCPCB_PLUGIN_SETTINGS_PATH=str(root)))
        backend = Backend(root, True)
        self.addCleanup(backend.shutdown)
        backend.library.path = root / "missing.db"
        engine = QQmlApplicationEngine()
        engine.setInitialProperties({"backend": backend})
        engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("Main.qml").resolve())))
        window = engine.rootObjects()[0]
        panel = window.findChild(QObject, "categoryPanel")
        settings = window.findChild(QObject, "settings")
        QTest.qWait(100)

        def click(name):
            button = settings.findChild(QObject, name)
            self.assertTrue(button.isVisible() and button.isEnabled(), name)
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, button.mapToScene(QPoint(14, 14)).toPoint())
            QTest.qWait(60)

        settings.edit()
        QTest.qWait(80)
        click("pluginTab")
        self.assertEqual(panel.property("textSize"), 16)
        click("largerText")
        click("largerText")
        self.assertFalse(settings.findChild(QObject, "largerText").isEnabled())
        self.assertEqual(panel.property("textSize"), 20)
        self.assertEqual(window.property("bodySize"), 18)
        self.assertEqual(backend.textSizeLevel, 0)
        self.assertFalse(backend.rememberCategoryFilters)
        click("rememberCategoryFilters")
        settings.close()
        QTest.qWait(100)
        self.assertEqual(panel.property("textSize"), 16)
        settings.edit()
        QTest.qWait(80)
        click("pluginTab")
        self.assertFalse(settings.findChild(QObject, "rememberCategoryFilters").property("checked"))
        click("rememberCategoryFilters")
        click("smallerText")
        self.assertFalse(settings.findChild(QObject, "smallerText").isEnabled())
        click("resetText")
        self.assertEqual(panel.property("textSize"), 16)
        click("largerText")
        settings.save()
        QTest.qWait(100)
        self.assertEqual(panel.property("textSize"), 18)
        self.assertFalse(backend.config.exists())
        other = Backend(root / "another-project", True)
        self.addCleanup(other.shutdown)
        self.assertEqual(other.textSizeLevel, 1)
        self.assertTrue(other.rememberCategoryFilters)
        window.close()
        del window, engine

    def test_category_filters_are_opt_in_and_scoped_to_project_and_category(self):
        root = Path(self.enterContext(TemporaryDirectory(dir="."))).resolve()
        self.enterContext(patch.dict(os.environ, JLCPCB_PLUGIN_SETTINGS_PATH=str(root)))
        category = ("Passives", "Resistors")
        filters = {"Resistance": {"values": [], "min": "10k", "max": ""}}
        backend = Backend(root, True)
        self.addCleanup(backend.shutdown)
        self.assertTrue(backend.setRememberCategoryFilters(True))
        backend.saveFacets(*category, filters)
        reopened = Backend(root, True)
        self.addCleanup(reopened.shutdown)
        self.assertEqual(reopened.savedFacets(*category), filters)
        self.assertEqual(reopened.savedFacets("Passives", ""), {})
        other = Backend(root / "other", True)
        self.addCleanup(other.shutdown)
        self.assertEqual(other.savedFacets(*category), {})
        self.assertTrue(reopened.setRememberCategoryFilters(False))
        self.assertEqual(reopened.savedFacets(*category), {})
        reopened.saveFacets(*category, {})
        self.assertTrue(reopened.setRememberCategoryFilters(True))
        self.assertEqual(reopened.savedFacets(*category), filters)
        reopened.saveFacets(*category, {})
        self.assertEqual(reopened.savedFacets(*category), {})

    def test_favorites_shared_across_projects_and_independent_of_history(self):
        with TemporaryDirectory(dir=".") as temp, patch.dict(os.environ, JLCPCB_PLUGIN_SETTINGS_PATH=temp):
            root = Path(temp).resolve()
            category = "LED Indication - Discrete"
            first = Backend(root, True)
            first.setCategoryFavorite("Optoelectronics", category, True)
            first.setCategoryFavorite("Optoelectronics", category, True)
            first.setCategoryFavorite("Other", category, True)
            first.setCategoryFavorite("Other", category, False)
            first.clearHistory()
            first.shutdown()
            second = Backend(root / "another-project", True)
            self.assertEqual(second.favoriteCategories, [{"first": "Optoelectronics", "second": category}])
            second.setCategoryFavorite("Optoelectronics", category, False)
            self.assertEqual(second.favoriteCategories, [])
            second.shutdown()

    def test_import_then_place_and_reuse_symbol(self):
        with TemporaryDirectory(dir=".") as temp, patch.dict(os.environ, JLCPCB_PLUGIN_SETTINGS_PATH=temp):
            project = Path(temp).resolve()
            provider = Mock()
            backend = Backend(project, schematic=provider)
            self.addCleanup(backend.shutdown)
            target = Path(backend.libraryPath)
            resolved = ("Project:DemoRes", target)
            args = dict(code="C1002", importMissing=True)
            stages = []
            backend.placementStage.connect(stages.append)
            with patch("src.core.schematic_ipc.project_symbol", side_effect=[None, resolved, resolved]), \
                    patch.object(backend, "_import_results", return_value=[{"ok": True}]) as import_parts:
                backend._perform("Place", args)
                backend.offline = True
                backend._perform("Place", dict(args, importMissing=False))
                import_parts.assert_called_once_with(["C1002"])
                self.assertEqual(provider.place.call_args_list, [
                    call(*resolved, provider.check_project.return_value, "C1002", refresh=True, report=ANY),
                    call(*resolved, provider.check_project.return_value, "C1002", refresh=False, report=ANY),
                ])
                self.assertEqual(stages.count("Importing C1002…"), 1)
                self.assertIn("Imported C1002 · Reading symbol library…", stages)

    def test_failed_import_never_places(self):
        with TemporaryDirectory(dir=".") as temp, patch.dict(os.environ, JLCPCB_PLUGIN_SETTINGS_PATH=temp):
            provider = Mock()
            backend = Backend(Path(temp).resolve(), schematic=provider)
            self.addCleanup(backend.shutdown)
            with patch.object(backend, "_import_results", return_value=[{"ok": False, "error": "failed"}]):
                with self.assertRaisesRegex(RuntimeError, "failed"):
                    backend._perform("Place", dict(code="C1002", importMissing=True))
            provider.place.assert_not_called()

    def test_history_restart(self):
        with TemporaryDirectory(dir=".") as temp, patch.dict(os.environ, JLCPCB_PLUGIN_SETTINGS_PATH=temp):
            project = Path(temp).resolve()
            config = project / "jlcpcb_importer.json"
            config.write_text('{"qt6_search_history":["10k 0402"]}')
            first = Backend(project, True)
            self.assertEqual(first.searchHistory, ["10k 0402"])
            first.rememberSearch("10 µF")
            first.shutdown()
            config.write_text('{}')
            second = Backend(project, True)
            self.assertEqual(second.searchHistory, ["10 µF", "10k 0402"])
            second.clearHistory()
            second.shutdown()
            config.write_text('{"qt6_search_history":["10k 0402"]}')
            self.assertEqual(Backend(project, True).searchHistory, [])

    def test_cached_photo_in_offline_window(self):
        app = QGuiApplication.instance() or QGuiApplication([])
        with TemporaryDirectory(dir=".") as temp, patch.dict(os.environ, JLCPCB_PLUGIN_SETTINGS_PATH=temp):
            project = Path(temp).resolve()
            first = Backend(project, False)
            url, _ = first.photos.gallery("C1002", False, lambda code: dict(image="https://example.invalid/a", photos=[]))
            with patch("src.qt6.photo_cache._require_requests") as requests:
                requests.return_value.get.return_value.content = (Path(__file__).parent / "icons/chip.svg").read_bytes()
                first.photos.image(url.removeprefix("image://parts/"), False)
            first.shutdown()
            backend = Backend(project, True)
            backend.library.path = project / "parts.db"
            _make_database(backend.library.path, "C1002")
            with closing(sqlite3.connect(backend.library.path)) as db:
                db.execute("UPDATE parts SET [Library Type]='Basic'")
                db.commit()
            engine = QQmlApplicationEngine()
            backend.register_photos(engine)
            engine.setInitialProperties({"backend": backend})
            engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("Main.qml").resolve())))
            window = engine.rootObjects()[0]
            window.findChild(QObject, "keyword").setProperty("text", "C1002")
            release = Event()
            gallery = backend.photos.gallery

            def slow_gallery(*args):
                release.wait(5)
                return gallery(*args)

            with patch.object(backend.photos, "gallery", side_effect=slow_gallery):
                try:
                    window.search()
                    for _ in range(200):
                        QTest.qWait(10)
                        row = window.findChild(QObject, "results").property("currentItem")
                        if row:
                            break
                    self.assertIsNotNone(row)
                    self.assertTrue(row.findChild(QObject, "photoLoader-C1002").isVisible())
                    self.assertFalse(row.findChild(QObject, "placeholder-C1002").isVisible())
                finally:
                    release.set()
            for _ in range(250):
                app.processEvents()
                row = window.findChild(QObject, "results").property("currentItem")
                if row and row.findChild(QObject, "thumbnail-C1002").isVisible():
                    break
                time.sleep(.01)
            else:
                self.fail("Cached thumbnail was not shown offline")
            self.assertFalse(row.findChild(QObject, "photoLoader-C1002").isVisible())
            settings = window.findChild(QObject, "settings")
            settings.edit()
            QTest.qWait(100)
            settings.findChild(QObject, "settingsTabs").setProperty("currentIndex", 1)
            QTest.qWait(50)
            clear = settings.findChild(QObject, "clearPhotoCache")
            self.assertTrue(clear.isEnabled())
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, clear.mapToScene(QPoint(12, 12)).toPoint())
            self.assertEqual(backend.cacheInfo["count"], 0)
            settings.findChild(QObject, "cacheLimit").setProperty("value", 125)
            settings.save()
            self.assertEqual(backend.cacheInfo["limit"], 125)
            window.close()
            del window, engine

    def test_visible_and_selected_quotes(self):
        from .test_quotes import fixture

        app = QGuiApplication.instance() or QGuiApplication([])
        root = Path(self.enterContext(TemporaryDirectory(dir="."))).resolve()
        self.enterContext(patch.dict(os.environ, JLCPCB_PLUGIN_SETTINGS_PATH=str(root)))
        backend = Backend(root)
        self.addCleanup(backend.shutdown)
        backend.library.path = root / "parts.db"
        _make_database(backend.library.path, "C1002")
        with closing(sqlite3.connect(backend.library.path)) as db, db:
            db.execute("INSERT INTO parts ([LCSC Part]) VALUES ('C1003')")
            db.execute("""UPDATE parts SET [Library Type]='Basic', Stock='22', Price='1-:0.1',
                          Attributes='{"Last known":"2026-09-10"}'""")
        # A disk photo hit must not suppress price refresh.
        self.enterContext(patch.object(backend.photos, "gallery", return_value=("", [])))
        lookup = self.enterContext(patch("src.qt6.backend.details", side_effect=fixture))
        errors = []
        backend.result.connect(lambda name, data: errors.append(data) if name == "Error" else None)
        engine = QQmlApplicationEngine()
        engine.setInitialProperties({"backend": backend})
        engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("Main.qml").resolve())))
        window = engine.rootObjects()[0]
        window.findChild(QObject, "keyword").setProperty("text", "C1002,C1003")
        window.search()
        for _ in range(150):
            QTest.qWait(20)
            if len(window.property("quotes").toVariant()) == 2:
                break
        self.assertEqual(lookup.call_args_list, [call("C1002"), call("C1003")])
        self.assertEqual(window.property("quotes").toVariant()["C1003"]["price"], "$0.064")
        fields = window.property("currentDetails").toVariant()
        self.assertNotIn("Last known", fields)
        self.assertEqual(fields["Stock"], "372")
        self.assertEqual(window.findChild(QObject, "inspectorPrice").property("text"), "$0.064")
        window.select(1, 0)
        backend._selected.submit(lambda: None).result(timeout=2)
        app.processEvents()
        self.assertEqual(lookup.call_count, 2)
        with patch("src.qt6.quotes.time", return_value=time.time()+90000):
            lookup.side_effect = TimeoutError
            window.select(1, 0)
            backend._selected.submit(lambda: None).result(timeout=2)
            app.processEvents()
            self.assertEqual(lookup.call_count, 3)
            self.assertEqual(window.property("currentDetails").toVariant()["Stock"], "372")
        self.assertFalse(errors)
        window.close()
        app.processEvents()

    def test_category_tree_filters(self):
        from .test_parametric import sample

        app = QGuiApplication.instance() or QGuiApplication([])
        root = Path(self.enterContext(TemporaryDirectory(dir="."))).resolve()
        self.enterContext(patch.dict(os.environ, JLCPCB_PLUGIN_SETTINGS_PATH=str(root)))
        backend = Backend(root, True)
        self.addCleanup(backend.shutdown)
        backend.library.path = root / "test.db"
        sample(backend.library.path)
        with closing(sqlite3.connect(backend.library.path)) as db, db:
            db.execute("""UPDATE parts SET Attributes=json_set(Attributes, '$.packaging_num', 500)
                          WHERE [LCSC Part]='C1000'""")
        engine = QQmlApplicationEngine()
        warnings = []
        engine.warnings.connect(lambda errors: warnings.extend(e.toString() for e in errors))
        engine.setInitialProperties({"backend": backend})
        engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("Main.qml").resolve())))
        window = engine.rootObjects()[0]
        results = window.findChild(QObject, "results")

        def settle():
            for _ in range(200):
                app.processEvents()
                time.sleep(.01)
                if not backend.busy:
                    break
            QTest.qWait(100)
            self.assertFalse(backend.busy)

        def find(item, name):
            if item.objectName() == name and item.isVisible():
                return item
            for child in item.childItems():
                found = find(child, name)
                if found:
                    return found
            return None

        def click(name):
            control = find(window.contentItem(), name)
            self.assertIsNotNone(control, name)
            point = control.mapToScene(QPoint(12, int(control.height()/2))).toPoint()
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
            settle()

        settle()
        search = window.findChild(QObject, "categorySearch")
        tree = window.findChild(QObject, "categoryList")
        panel = window.findChild(QObject, "categoryPanel")
        panel.setProperty("categoryCounts", {"Passives": {"": 1249, "Resistors": 1234}})
        search.setProperty("text", "Resist")
        settle()
        self.assertEqual(tree.property("count"), 3)
        click("star-facet-Resistors")
        self.assertEqual(search.property("text"), "Resist")
        self.assertEqual(tree.property("count"), 3)
        self.assertTrue(panel.property("browsing"))
        self.assertEqual(backend.favoriteCategories, [{"first": "Passives", "second": "Resistors"}])
        self.assertTrue(find(tree, "star-facet-Resistors").property("saved"))
        for name, label in (("Passives", "Passives (1,249)"), ("Resistors", "Resistors (1,234)"),
                            ("Resistors - arrays", "Resistors - arrays")):
            row = find(tree, "facet-" + name)
            self.assertIn(label, [item.property("text") for item in row.property("contentItem").childItems()])
        click("facet-Passives")
        self.assertEqual(search.property("text"), "Resist")
        self.assertEqual(tree.property("count"), 1)
        click("facet-Passives")
        self.assertEqual(search.property("text"), "Resist")
        self.assertEqual(tree.property("count"), 3)
        click("facet-Resistors")
        self.assertEqual(search.property("text"), "")
        self.assertTrue(find(panel, "favoriteCurrent").property("saved"))
        click("favoriteCurrent")
        self.assertFalse(backend.favoriteCategories)
        self.assertEqual(results.property("count"), 4)
        self.check_category_width(window, backend)
        for term in ("packaging_num", "pieces per package"):
            search.setProperty("text", term)
            settle()
            self.assertEqual(tree.property("count"), 1)
            row = find(tree, "facet-packaging_num")
            self.assertIn("Pieces per Package", [i.property("text") for i in row.property("contentItem").childItems()])
        click("facet-packaging_num")
        click("value-500")
        click("applyFacet")
        self.assertEqual(results.property("count"), 1)
        self.assertIn("Pieces per Package · 500", find(window.contentItem(), "remove-packaging_num").property("text"))
        self.assertFalse(any(key.startswith("attributes/") for key in backend._history.allKeys()))
        click("remove-packaging_num")
        self.assertEqual(results.property("count"), 4)
        search.setProperty("text", "Power")
        click("browseCategories")
        self.assertEqual(search.property("text"), "Resist")
        click("facet-Passives")
        search.setProperty("text", "arrays")
        settle()
        self.assertEqual(tree.property("count"), 2)
        search.setProperty("text", "s")
        settle()
        self.assertEqual(tree.property("count"), 6)
        click("facet-Active")
        self.assertEqual(tree.property("count"), 5)
        click("facet-Passives")
        self.assertEqual(tree.property("count"), 2)
        search.setProperty("text", "")
        settle()
        click("facet-Passives")
        self.assertEqual(tree.property("count"), 2)
        click("facet-Passives")
        click("facet-Resistors")
        self.assertEqual(results.property("count"), 4)
        click("facet-Package")
        click("value-0402")
        click("value-0603")
        click("applyFacet")
        self.assertEqual(results.property("count"), 3)
        click("facet-Resistance")
        window.findChild(QObject, "rangeMin").setProperty("text", "10V")
        self.assertFalse(window.findChild(QObject, "applyFacet").isEnabled())
        window.findChild(QObject, "rangeMin").setProperty("text", "10k")
        click("applyFacet")
        self.assertEqual(results.property("count"), 2)
        click("remove-Package")
        click("favoriteCurrent")
        click("clearCategory")
        self.assertEqual(results.property("count"), 0)
        self.assertEqual(tree.indexAt(1, tree.property("contentY") + 1), 0)
        self.assertEqual(find(tree, "favoritesHeader").property("y"), tree.property("originY"))
        self.assertIsNotNone(find(find(tree, "shortcut-Resistors"), "favoritesDivider"))
        click("favoritesHeader")
        self.assertIsNone(find(tree, "shortcut-Resistors"))
        self.assertIsNotNone(find(find(tree, "favoritesHeader"), "favoritesDivider"))
        click("favoritesHeader")
        click("shortcut-Resistors")
        self.assertIsNone(find(window.contentItem(), "remove-Resistance"))
        self.assertEqual(results.property("count"), 4)
        click("facet-Package")
        click("value-0402")
        click("applyFacet")
        self.assertLess(results.property("count"), 4)
        click("browseCategories")
        click("shortcut-Resistors")
        self.assertIsNone(find(window.contentItem(), "remove-Package"))
        self.assertEqual(results.property("count"), 4)

        self.assertTrue(backend.setRememberCategoryFilters(True))
        click("facet-Package")
        click("value-0402")
        click("applyFacet")
        filtered_count = results.property("count")
        self.assertLess(filtered_count, 4)
        click("clearCategory")
        click("shortcut-Resistors")
        self.assertEqual(results.property("count"), filtered_count)
        click("remove-Package")
        self.assertEqual(backend.savedFacets("Passives", "Resistors"), {})
        self.assertTrue(backend.setRememberCategoryFilters(False))
        click("clearCategory")
        click("star-shortcut-Resistors")
        self.assertIsNone(find(tree, "favoritesHeader"))
        self.assertIsNone(find(tree, "favoritesDivider"))
        click("star-facet-Passives")
        click("shortcut-Passives")
        self.assertEqual(panel.property("category"), "Passives")
        self.assertEqual(panel.property("subcategory"), "")
        self.assertEqual(results.property("count"), 5)
        click("favoriteCurrent")
        click("clearCategory")
        groups = {f"Group {i:02}": ["A", "B"] for i in range(80)}
        groups["Group 39 with a long name wrapping onto several lines"] = groups.pop("Group 39")
        panel.setProperty("categories", groups)

        def toggle_in_place(name):
            item = find(tree, name)
            self.assertIsNotNone(item, name)
            offset = item.mapToItem(tree, QPoint(0, 0)).y()
            self.assertTrue(0 < offset < tree.height() - item.height())
            click(name)
            item = find(tree, name)
            self.assertIsNotNone(item, name)
            self.assertAlmostEqual(item.mapToItem(tree, QPoint(0, 0)).y(), offset, delta=1)

        settle()
        tree.setProperty("contentY", 1240)
        settle()
        toggle_in_place("star-facet-Group 40")
        toggle_in_place("star-facet-Group 40")
        toggle_in_place("facet-Group 40")
        toggle_in_place("facet-Group 41")  # Also closes Group 40 above the click.
        toggle_in_place("facet-Group 41")
        search.setProperty("text", "Group")
        settle()
        tree.setProperty("contentY", 1240)
        settle()
        toggle_in_place("facet-Group 10")
        toggle_in_place("facet-Group 10")
        search.setProperty("text", "")
        names = [f"{letter} group {i}" for letter in "ABCDEFGHIJKLM" for i in range(5)]
        panel.setProperty("categories", {name: ["Child"] for name in names})
        settle()
        letter = window.findChild(QObject, "categoryScrollLetter")
        tree.flick(0, -300)
        QTest.qWait(180)
        self.assertFalse(letter.isVisible())
        tree.flick(0, -2200)
        QTest.qWait(280)
        tree.cancelFlick()
        QTest.qWait(50)
        self.assertTrue(letter.isVisible())
        top = tree.indexAt(1, tree.property("contentY") + tree.property("spacing"))
        self.assertGreater(top, 0)
        self.assertEqual(letter.property("text"), names[top][0])
        QTest.qWait(750)
        self.assertFalse(letter.isVisible())
        self.assertFalse(warnings, warnings)
        window.close()
        del window, engine

    def test_window(self):
        self.exercise_window(offline=True)

    @patch("src.qt6.backend.details", return_value={"image": "", "photos": [], "pdf": "", "data": {}})
    @patch("src.importers.importer.EasyedaImporter")
    def test_import_button(self, importer, details):
        instance = importer.return_value
        instance.last_artifacts = {"symbol": True}
        instance.import_part.side_effect = [RuntimeError("Test failure"), (True, "demo"), (True, "demo")]
        self.exercise_window(offline=False)
        self.assertEqual(instance.import_part.call_args_list, [call("C1002")] * 3)
        details.assert_called_with("C1002")

    def check_preview(self, window: "QQuickWindow"):
        photos = [(Path(__file__).parent / "icons" / name).resolve().as_uri()
                  for name in ("chip.svg", "moon.svg", "sun.svg")]
        window.setProperty("images", {
            "C1002": {"url": photos[0], "photos": photos},
            "C1003": {"url": photos[1], "photos": photos[1:2]},
        })
        QTest.qWait(100)
        results = window.findChild(QObject, "results")
        preview = window.findChild(QObject, "photoPreview")
        for field, value in (("MPN", "0402WGF5103TCE"), ("LCSC", "C1002")):
            copy = window.findChild(QObject, "inspectorCopy" + field)
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, copy.mapToScene(QPoint(10, 10)).toPoint())
            self.assertEqual(QGuiApplication.clipboard().text(), value)
        image = window.findChild(QObject, "inspectorPhoto")
        arrow = window.findChild(QObject, "inspector-nextPhoto")
        self.assertTrue(arrow.isVisible())
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, arrow.mapToScene(QPoint(12, 15)).toPoint())
        QTest.qWait(100)
        self.assertEqual(image.property("source").toString(), photos[1])
        QTest.mouseMove(window, image.mapToScene(QPoint(100, 50)).toPoint())
        QTest.qWait(300)
        self.assertTrue(preview.isVisible())
        self.assertEqual(preview.property("photoIndex"), 1)
        self.assertLess(preview.x() + preview.width(), image.mapToScene(QPoint()).x())
        next_button = window.findChild(QObject, "nextPhoto")
        next_point = next_button.mapToScene(QPoint(12, 15)).toPoint()
        QTest.mouseMove(window, next_point)
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, next_point)
        QTest.qWait(80)
        self.assertEqual(image.property("source").toString(), photos[2])
        QTest.mouseMove(window, QPoint(830, 420))
        window.select(1, 0)
        QTest.qWait(60)
        self.assertFalse(arrow.isVisible())
        self.assertFalse(preview.isVisible())
        window.select(0, 0)
        QTest.qWait(60)
        self.assertEqual(image.property("source").toString(), photos[0])
        self.assertEqual(window.property("rowHeight"), 82)
        self.assertEqual(window.property("photoSize"), 76)
        pos = results.mapToScene(QPoint(86, 41)).toPoint()
        QTest.mouseMove(window, pos)
        QTest.qWait(300)
        self.assertTrue(preview.isVisible())
        self.assertEqual(preview.property("code"), "C1002")
        next_photo = window.findChild(QObject, "nextPhoto")
        next_pos = next_photo.mapToScene(QPoint(12, 15)).toPoint()
        QTest.mouseMove(window, next_pos)
        QTest.qWait(280)
        self.assertTrue(preview.isVisible())
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, next_pos)
        self.assertEqual(preview.property("photoIndex"), 1)
        strip = window.findChild(QObject, "photoStrip")
        QTest.mouseMove(window, strip.mapToScene(QPoint(155, 29)).toPoint())
        QTest.qWait(40)
        self.assertEqual(preview.property("photoIndex"), 2)
        QTest.mouseMove(window, pos + QPoint(0, window.property("rowHeight")))
        QTest.qWait(300)
        self.assertTrue(preview.isVisible())
        self.assertEqual(preview.property("code"), "C1003")
        self.assertFalse(next_photo.isVisible())
        self.assertEqual(preview.property("photoIndex"), 0)
        self.assertEqual(window.property("selection").toVariant(), ["C1002"])
        QTest.mouseMove(window, QPoint(830, 420))
        QTest.qWait(300)
        self.assertFalse(preview.isVisible())
        row = results.property("currentItem")
        self.assertFalse(row.findChild(QObject, "placeholder-C1002").isVisible())
        for header_name, item_name in (("photoHeader", "thumbnail-C1002"), ("mpnHeader", "mpnValue")):
            header = window.findChild(QObject, header_name)
            item = row.findChild(QObject, item_name)
            self.assertEqual(header.mapToScene(QPoint(8, 0)).x(), item.mapToScene(QPoint()).x())
        for field, value in (("MPN", "0402WGF5103TCE"), ("LCSC", "C1002")):
            button = row.findChild(QObject, "copy-" + field)
            point = button.mapToScene(QPoint(11, 10)).toPoint()
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
            self.assertEqual(QGuiApplication.clipboard().text(), value)
            self.assertEqual(window.property("selection").toVariant(), ["C1002"])
        menu = window.findChild(QObject, "cellMenu")
        for offset, value in [(17, "0402WGF5103TCE"), (38, "C1002")]:
            point = results.mapToScene(QPoint(155, offset)).toPoint()
            QTest.mouseClick(window, Qt.RightButton, Qt.NoModifier, point)
            self.assertEqual(menu.property("value"), value)
            menu.close()
            QTest.qWait(100)

    def check_category_width(self, window, backend):
        panel = window.findChild(QObject, "categoryPanel")
        divider = window.findChild(QObject, "categoryDivider")
        toggle = window.findChild(QObject, "toggleCategories")
        results = window.findChild(QObject, "results")

        def point():
            return divider.mapToScene(QPoint(5, int(divider.height() / 2))).toPoint()

        def drag(dx):
            start = point()
            end = start + QPoint(dx, 0)
            QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, start)
            QTest.mouseMove(window, start + QPoint(dx // 2, 0), 20)
            QTest.qWait(30)
            QTest.mouseMove(window, end, 20)
            QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, end)
            QTest.qWait(50)

        initial, table = panel.width(), results.width()
        drag(96)
        self.assertEqual(panel.width(), initial + 96)
        self.assertEqual(results.width(), table - 96)
        self.assertEqual(backend.categoryWidth(), initial + 96)
        toggle.clicked.emit()
        QTest.qWait(50)
        self.assertFalse(divider.isVisible())
        toggle.clicked.emit()
        QTest.qWait(50)
        self.assertEqual(panel.width(), initial + 96)
        drag(600)
        self.assertEqual(panel.width(), panel.property("maximumPanelWidth"))
        self.assertGreaterEqual(results.width(), 440)
        drag(-int(panel.width()) + 50)
        self.assertEqual(panel.width(), 216)
        QTest.mouseDClick(window, Qt.LeftButton, Qt.NoModifier, point())
        QTest.qWait(50)
        self.assertEqual(panel.width(), initial)
        self.assertEqual(backend.categoryWidth(), 0)

    def check_log_layout(self, window, backend):
        results = window.findChild(QObject, "results")
        progress = window.findChild(QObject, "jobProgress")
        panel = window.findChild(QObject, "logPanel")
        divider = window.findChild(QObject, "logDivider")
        toggle = window.findChild(QObject, "logButton")

        def geometry():
            return results.height(), progress.mapToScene(QPoint()).y(), progress.height()

        initial = geometry()
        self.assertEqual(initial[2], 4)
        toggle.clicked.emit()
        QTest.qWait(50)
        original = panel.height()
        start = divider.mapToScene(QPoint(100, 4)).toPoint()
        end = start - QPoint(0, 64)
        QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, start)
        QTest.mouseMove(window, end, 20)
        QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, end)
        QTest.qWait(50)
        self.assertEqual(panel.height(), original + 64)
        resized = geometry()
        self.assertEqual(resized[1:], initial[1:])

        backend._busy = "Import"
        backend.busyChanged.emit()
        for value in (0, 42, 100):
            backend.progress.emit(value)
            QTest.qWait(30)
            self.assertEqual(geometry(), resized)
        backend._busy = ""
        backend.busyChanged.emit()
        toggle.clicked.emit()
        backend.result.emit("Import", "Finished\nDetails in log")
        QTest.qWait(50)
        self.assertFalse(panel.isVisible())
        self.assertEqual(geometry(), initial)
        toggle.clicked.emit()
        QTest.qWait(50)
        self.assertEqual(geometry(), resized)
        log = panel.findChild(QObject, "logText")
        close = panel.findChild(QObject, "closeLog")
        clear = panel.findChild(QObject, "clearLog")
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, close.mapToScene(QPoint(12, 12)).toPoint())
        self.assertFalse(panel.isVisible())
        toggle.clicked.emit()
        QTest.qWait(50)
        self.assertIn("Details in log", log.property("text"))
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, clear.mapToScene(QPoint(12, 12)).toPoint())
        self.assertEqual(log.property("text"), "")
        self.assertTrue(panel.isVisible())
        self.assertFalse(clear.isEnabled())
        toggle.clicked.emit()

    def exercise_window(self, offline):
        app = QGuiApplication.instance() or QGuiApplication([])
        directory = TemporaryDirectory(dir=".")
        self.addCleanup(directory.cleanup)
        project = Path(directory.name).resolve()
        self.enterContext(patch.dict(os.environ, JLCPCB_PLUGIN_SETTINGS_PATH=str(project / "plugin-settings")))
        source = project / "Source.kicad_sym"
        source.write_text('(kicad_symbol_lib (symbol "Demo" (property "Value" "Demo")))')
        if offline:
            with ZipFile(project / "Demo.elibz", "w") as library:
                library.writestr("device.json", '{"devices":{"demo":{"product_code":"C1002"}}}')
        (project / "jlcpcb_importer.json").write_text('{"general":{"kicad_symbol_matching_enabled":true}}')
        (project / "Demo Board.kicad_pro").write_text("{}")
        backend = Backend(project, offline)
        self.assertFalse(backend.settings["general"]["kicad_symbol_matching_enabled"])
        backend.library.path = project / "parts-fts5.db"
        _make_database(backend.library.path, "C1002")
        with closing(sqlite3.connect(backend.library.path)) as db:
            if offline:
                db.execute("INSERT INTO parts ([LCSC Part]) VALUES ('C1003')")
            db.execute("UPDATE parts SET [Library Type]='Basic', Price='1-:0.012'")
            db.execute("""UPDATE parts SET [MFR.Part]='0402WGF5103TCE',
                          [Stock]='1885' WHERE [LCSC Part]='C1002'""")
            if offline:
                db.execute("UPDATE parts SET Attributes=? WHERE [LCSC Part]='C1002'",
                           ('{"Last known":"2026-09-10"}',))
            db.commit()
        engine = QQmlApplicationEngine()
        warnings = []
        engine.warnings.connect(lambda errors: warnings.extend(e.toString() for e in errors))
        backend.register_photos(engine)
        engine.setInitialProperties({"backend": backend})
        engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("Main.qml").resolve())))
        self.assertTrue(engine.rootObjects())
        window = engine.rootObjects()[0]

        def settle():
            for _ in range(500):
                app.processEvents()
                if not backend.busy:
                    return
                time.sleep(.01)
            self.fail(backend.busy)

        settle()
        help_dialog = window.findChild(QObject, "helpDialog")
        help_dialog.open()
        tabs = help_dialog.findChild(QObject, "helpTabs")
        self.assertEqual(tabs.property("count"), 4)
        self.assertEqual(tabs.property("currentIndex"), 0)
        QTest.qWait(60)
        version = help_dialog.findChild(QObject, "helpVersion")
        self.assertTrue(version.isVisible())
        tag = (Path(__file__).resolve().parents[2] / "qt-plugin" / "VERSION").read_text().strip()
        self.assertEqual(version.property("text"), "Version " + tag.removeprefix("qt6-"))
        link = help_dialog.findChild(QObject, "helpRepository")
        self.assertEqual(link.isEnabled(), not offline)
        self.assertEqual(link.property("url"), "https://github.com/NikolayMurha/kicad-jlcpcb-importer/tree/qt6")
        donation = help_dialog.findChild(QObject, "helpDonation")
        self.assertEqual(donation.isEnabled(), not offline)
        self.assertEqual(donation.property("url"), "https://u24.gov.ua/donate/")
        for index in (1, 2, 3):
            tabs.setProperty("currentIndex", index)
            QTest.qWait(60)
            self.assertFalse(version.isVisible())
        license_text = help_dialog.findChild(QObject, "helpLicense")
        self.assertTrue(license_text.isVisible())
        self.assertEqual(license_text.property("text"), Path("LICENCE.md").read_text(encoding="utf-8"))
        help_dialog.close()
        help_dialog.open()
        QTest.qWait(60)
        self.assertTrue(version.isVisible())
        help_dialog.close()
        if not offline:
            dialog = window.findChild(QObject, "downloadDialog")
            with patch.object(backend.library, "download", return_value=backend.library.info()) as download:
                for name in ("cancelDownload", "confirmDownload"):
                    dialog.open()
                    QTest.qWait(100)
                    self.assertLess(dialog.property("height"), 220)
                    self.assertGreater(dialog.property("height"), 120)
                    download.assert_not_called()
                    button = dialog.findChild(QObject, name)
                    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, button.mapToScene(QPoint(12, 12)).toPoint())
                    settle()
                    QTest.qWait(100)
                    self.assertFalse(dialog.property("visible"))
                download.assert_called_once()
        destination = window.findChild(QObject, "libraryDestination")
        self.assertEqual(destination.property("text"), "Library: Demo_Board")
        tip = window.findChild(QObject, "libraryPathTip")
        QTest.mouseMove(window, destination.mapToScene(QPoint(12, 8)).toPoint())
        QTest.qWait(350)
        self.assertTrue(tip.property("visible"))
        self.assertEqual(tip.property("text"), str(project / "libraries/Demo_Board/Demo_Board.kicad_sym"))
        QTest.mouseMove(window, QPoint(20, 20))
        appearance = window.findChild(QObject, "appearanceButton")
        self.assertEqual(window.property("appearance"), "system")
        for mode, label in (("light", "Light"), ("dark", "Dark"), ("system", "Auto")):
            appearance.clicked.emit()
            settle()
            self.assertEqual(load_settings(project)["qt6_theme"], mode)
            self.assertEqual(window.property("appearance"), mode)
            self.assertEqual(appearance.property("text"), "Theme · " + label)
            if mode != "system":
                self.assertEqual(window.property("dark"), mode == "dark")
        window.findChild(QObject, "keyword").setProperty("text", "C1002,C1003" if offline else "C1002")
        if offline:
            lcsc_header = window.findChild(QObject, "lcscHeader")
            headers = lcsc_header.parentItem().parentItem().childItems()
            stock_header = next(item for item in headers if item.objectName() == "sort-Stock")
            for descending in (True, False):
                stock_header.clicked.emit()
                settle()
                self.assertEqual(window.property("sortKey"), "Stock")
                self.assertEqual(window.property("descending"), descending)
            lcsc_header.clicked.emit()
            settle()
        window.search()
        settle()
        self.assertEqual(window.findChild(QObject, "results").property("count"), 2 if offline else 1)
        row = window.findChild(QObject, "results").property("currentItem")
        self.assertEqual(row.property("modelData")["cells"][8], "$0.012")
        def children(item):
            for child in item.childItems():
                yield child
                yield from children(child)

        status = next(item for item in children(row) if item.objectName() == "stockStatus-C1002")
        self.assertEqual(status.property("text"), "Last known\n2026-09-10" if offline else "In stock")
        quick = row.findChild(QObject, "rowImport-C1002")
        self.assertEqual(quick.isEnabled(), not offline)
        if offline:
            self.assertEqual(quick.property("status"), "imported")
        else:
            link = row.findChild(QObject, "value-LCSC")
            with patch("src.qt6.backend.QDesktopServices.openUrl") as open_url:
                for control in (link, row.findChild(QObject, "copy-LCSC")):
                    point = control.mapToScene(QPoint(8, 10)).toPoint()
                    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
                open_url.assert_called_once_with(QUrl("https://www.lcsc.com/product-detail/C1002.html"))
                self.assertEqual(QGuiApplication.clipboard().text(), "C1002")
                self.assertEqual(window.property("selection").toVariant(), [])
            self.assertEqual(quick.property("text"), "+ Import")
            self.assertTrue(row.findChild(QObject, "placeholder-C1002").isVisible())
            self.assertFalse(row.findChild(QObject, "photoLoader-C1002").isVisible())
            content = quick.findChild(QObject, "importContent")

            def check_centered():
                QTest.qWait(40)
                left = content.x()
                right = quick.width() - left - content.width()
                self.assertGreaterEqual(min(left, right), 0)
                self.assertAlmostEqual(left, right, delta=1)

            for state in ("importing", "ready"):
                backend.partState.emit("C1002", state, "")
                check_centered()
            states = []
            backend.partState.connect(lambda code, status, error: states.append(status))
            for expected in ("⚠ Failed", "✓ Imported"):
                point = quick.mapToScene(QPoint(40, 10)).toPoint()
                QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
                QTest.mouseMove(window, QPoint(20, 20))
                settle()
                check_centered()
                self.assertEqual(quick.property("text"), expected)
                self.assertEqual(window.property("selection").toVariant(), [])
            self.assertEqual(states, ["importing", "failed", "importing", "imported"])
            QTest.mouseMove(window, point)
            check_centered()
            self.assertEqual(quick.property("text"), "↻ Reimport")
        button = window.findChild(QObject, "importButton")
        self.assertFalse(button.isVisible())
        self.assertEqual(window.findChild(QObject, "statusBar").height(), 26)
        position = row.mapToScene(QPoint())
        window.select(0, 0)
        self.assertEqual(window.property("selection").toVariant(), [])
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, row.mapToScene(QPoint(20, 20)).toPoint())
        self.assertEqual(row.mapToScene(QPoint()), position)
        self.assertEqual(button.isVisible(), not offline)
        if not offline:
            self.assertEqual(button.property("text"), "Import (1)")
            self.assertEqual(button.parentItem(), window.findChild(QObject, "photoHeader"))
        self.assertEqual(window.property("selection").toVariant(), ["C1002"])
        if offline:
            window.select(1, Qt.ControlModifier.value)
            self.assertEqual(window.findChild(QObject, "photoCaption").property("text"), "2 selected")
            self.assertEqual(row.mapToScene(QPoint()), position)
            results = window.findChild(QObject, "results")
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, row.mapToScene(QPoint(80, 41)).toPoint())
            self.assertEqual(results.property("currentIndex"), 0)
            self.assertEqual(window.property("selection").toVariant(), ["C1002", "C1003"])
            QTest.keyClick(window, Qt.Key_Down)
            self.assertEqual(results.property("currentIndex"), 1)
            self.assertEqual(window.property("selection").toVariant(), ["C1002", "C1003"])
            QTest.keyClick(window, Qt.Key_Space)
            self.assertEqual(window.property("selection").toVariant(), ["C1002"])
            window.select(0, 0)
            self.check_preview(window)
            self.check_log_layout(window, backend)
            stats = dict(errors=[], orphan_fps=[project / "libraries/EPC/KiFootprints/D0727m.kicad_mod"],
                         orphan_models=[project / "libraries/Models/Long_part_number_with_extra_details_0402_1234567890_Controller.step"],
                         stale_sym_libs=[("Old symbols", str(project / "Old.kicad_sym"))],
                         stale_fp_libs=[("Old footprints", str(project / "Old.pretty"))])
            stats["model_users"] = {stats["orphan_models"][0].name.lower(): stats["orphan_fps"]}
            with patch.object(backend, "scan_library", return_value=stats), patch.object(
                backend, "clean_library", return_value=("Cleaned", [])
            ) as clean:
                for action in ("cancelCleanup", "confirmCleanup"):
                    backend.action("Scan", {})
                    settle()
                    QTest.qWait(120)
                    dialog = window.findChild(QObject, "cleanupDialog")
                    self.assertTrue(dialog.property("visible"))
                    self.assertEqual(dialog.findChild(QObject, "cleanupRows").property("count"),
                                     4 if action == "cancelCleanup" else 3)
                    rows = dialog.property("scan")["rows"]
                    self.assertEqual(rows[0]["location"], "libraries/EPC/KiFootprints")
                    self.assertFalse(rows[2]["isFile"])
                    self.assertEqual(rows[2]["name"], "Old symbols")
                    self.assertIn("schematics", rows[0]["reason"])
                    self.assertIn("footprints being kept", rows[1]["reason"])
                    self.assertEqual([r["reason"] for r in rows[2:]], ["Library path not found."] * 2)
                    clean.assert_not_called()
                    self.assertFalse(dialog.findChild(QObject, "confirmCleanup").isEnabled())
                    select_all = dialog.findChild(QObject, "chooseAll")
                    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, select_all.mapToScene(QPoint(10, 10)).toPoint())
                    QTest.qWait(60)
                    self.assertTrue(dialog.findChild(QObject, "confirmCleanup").isEnabled())
                    table = dialog.findChild(QObject, "cleanupRows")
                    first_row = table.property("currentItem")
                    lock = first_row.findChild(QObject, "lock-D0727m.kicad_mod")
                    confirm = dialog.findChild(QObject, "confirmCleanup")
                    if action == "cancelCleanup":
                        self.assertEqual(confirm.property("text"), "Clean library (4)")
                        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, lock.mapToScene(QPoint(12, 12)).toPoint())
                        self.assertEqual(load_settings(project)["cleanup_locks"], [rows[0]["key"]])
                    self.assertEqual(confirm.property("text"), "Clean library (2)")
                    btn = dialog.findChild(QObject, action)
                    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, btn.mapToScene(QPoint(12, 12)).toPoint())
                    settle()
                    QTest.qWait(100)
                clean.assert_called_once_with(dict(stats, orphan_fps=[], orphan_models=[]))
                backend.action("Scan", {})
                settle()
                QTest.qWait(120)
                def click_cleanup(item):
                    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, item.mapToScene(QPoint(12, 12)).toPoint())
                    QTest.qWait(70)

                click_cleanup(dialog.findChild(QObject, "cleanupLocked"))
                self.assertEqual(table.property("count"), 1)
                first_row = table.property("currentItem")
                click_cleanup(first_row.findChild(QObject, "lock-D0727m.kicad_mod"))
                self.assertEqual(table.property("count"), 4)
                first_row = table.property("currentItem")
                heading = first_row.findChild(QObject, "libraryHeading")
                self.assertEqual(heading.property("text"), "Library: EPC")
                checkbox = first_row.findChild(QObject, "choose-D0727m.kicad_mod")
                self.assertGreater(checkbox.mapToScene(QPoint()).x(), heading.mapToScene(QPoint()).x())
                click_cleanup(first_row.findChild(QObject, "lockLibrary-EPC"))
                self.assertEqual(load_settings(project)["cleanup_locks"], [rows[0]["libraryKey"]])
                self.assertEqual(table.property("count"), 3)
                click_cleanup(dialog.findChild(QObject, "cancelCleanup"))
                with patch.object(backend, "scan_library", return_value=dict(
                    stats, orphan_fps=[], orphan_models=[], stale_sym_libs=[], stale_fp_libs=[]
                )):
                    backend.action("Scan", {})
                    settle()
                    QTest.qWait(120)
                    self.assertTrue(dialog.property("showLocks"))
                    self.assertEqual(table.property("count"), 1)
                first_row = table.property("currentItem")
                click_cleanup(first_row.findChild(QObject, "lock-EPC"))
                settle()
                QTest.qWait(120)
                self.assertEqual(load_settings(project)["cleanup_locks"], [])
                self.assertEqual(table.property("count"), 4)
                self.assertFalse(confirm.isEnabled())
                click_cleanup(dialog.findChild(QObject, "cancelCleanup"))
                clean.assert_called_once()
        inspector = window.findChild(QObject, "inspectorButton")
        for opened in (False, True):
            inspector.clicked.emit()
            app.processEvents()
            self.assertEqual(window.property("inspectorOpen"), opened)
        settings = window.findChild(QObject, "settings")
        settings.edit()
        QTest.qWait(80)
        self.assertEqual(settings.findChild(QObject, "settingsTabs").property("count"), 2)
        self.assertFalse(backend.matchingAvailable)
        self.assertLessEqual(settings.property("height"), 500)
        settings.save()
        self.assertFalse(backend.settings["general"]["kicad_symbol_matching_enabled"])
        self.assertTrue(load_settings(project)["general"]["kicad_symbol_matching_enabled"])
        libraries = window.findChild(QObject, "libraries")
        with patch("src.core.sym_lib_reader._kicad_dirs", return_value=[]), patch(
            "src.qt6.backend.get_connected_sym_libs", return_value=[("Source", source)]
        ):
            libraries.launch(-1)
            settle()
            self.assertEqual(libraries.property("items")[0]["name"], "Demo")
        libraries.close()
        self.assertEqual(button.property("enabled"), not offline)
        if not offline:
            QTest.qWait(100)
            point = button.mapToScene(QPoint(40, 12)).toPoint()
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
            settle()
            self.assertIn("Symbol ✓", window.property("status"))
        if offline:
            field = window.findChild(QObject, "keyword")
            for query in [f"C{i}" for i in range(1000, 1011)] + [" C1002 ", ""]:
                field.setProperty("text", query)
                window.search()
                settle()
            history = backend.searchHistory
            self.assertEqual(len(history), 10)
            self.assertEqual(history[:2], ["C1002", "C1010"])
            self.assertEqual(len(set(history)), 10)
            button = window.findChild(QObject, "historyButton")
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, button.mapToScene(QPoint(16, 16)).toPoint())
            QTest.qWait(120)
            popup = window.findChild(QObject, "historyPopup")
            self.assertTrue(popup.property("visible"))
            self.assertGreater(popup.property("height"), 320)
            QTest.keyClick(window, Qt.Key_Down)
            QTest.keyClick(window, Qt.Key_Return)
            settle()
            self.assertEqual(field.property("text"), "C1010")
            self.assertEqual(backend.searchHistory[0], "C1010")
            QTest.keyClick(window, Qt.Key_Down)
            QTest.qWait(120)
            QTest.keyClick(window, Qt.Key_Down)
            QTest.keyClick(window, Qt.Key_Return)
            settle()
            self.assertEqual(field.property("text"), "C1002")
            self.assertEqual(window.findChild(QObject, "results").property("count"), 1)
            button.clicked.emit()
            QTest.qWait(120)
            window.findChild(QObject, "clearHistory").clicked.emit()
            self.assertEqual(backend.searchHistory, [])
            self.assertFalse(button.isEnabled())
        if offline:
            self.assertTrue(backend.save({"general": {**backend.settings["general"], "lib_prefix": "My Parts"}}))
            self.assertEqual(destination.property("text"), "Library: My_Parts")
            self.assertEqual(tip.property("text"), str(project / "libraries/My_Parts/My_Parts.kicad_sym"))
        window.openDetails()
        settle()
        app.processEvents()
        window.close()
        self.assertFalse(warnings, warnings)
        del window, engine
