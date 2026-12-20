"""Qt boundary for catalog, project and library operations."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import sqlite3
from pathlib import Path
from threading import Event, Thread
from time import monotonic

from PySide6.QtCore import QObject, Property, QSettings, Signal, Slot, QUrl
from PySide6.QtGui import QGuiApplication, QDesktopServices

from ..core.bom_parser import parse_bom_lcsc_ids
from ..core.helpers import sanitize_lib_name
from ..core.lcsc_api import LCSC_API
from ..core.lib_paths import resolve_lib_root, resolve_library_base_name, resolve_target_library_name
from ..core.library_browser import LibraryBrowser
from ..core.library_vendor import LibraryVendorService
from ..core.part_search import parse_lcsc_ids
from ..core.platform_support import resolve_system_library_root
from ..core.plugin_paths import PLUGIN_PATH, get_plugin_cache_path, get_plugin_data_path, get_plugin_settings_path
from ..core.project_tools import ProjectTools
from ..core.sym_lib_reader import get_connected_elibz_libs, get_connected_fp_libs, get_connected_sym_libs
from ..core.catalog import Catalog
from ..core.standalone import load_settings, import_parts
from .photo_cache import PhotoCache, PhotoProvider
from .quotes import PartCache, quote
from .parametric import CategoryIndex, attribute_labels, bounds


def details(code):
    api = LCSC_API()
    response = api.get_part_data(code)
    if not response["success"] or response["data"].get("success") is False:
        raise ValueError(response.get("msg", "Details unavailable"))
    data = response["data"]["data"]
    photos = api.resolve_part_gallery(data)
    image = api.normalize_external_url(api.resolve_part_image_url(data, "320x320"))
    return dict(image=image or (photos[0] if photos else ""), photos=photos,
                pdf=api.resolve_datasheet_url(data), data=data)


class Browser(LibraryBrowser):
    def __init__(self, parent, picker):
        self.parent = parent
        self._fp_model_cache = {}
        project = parent.project_path
        flags = dict(include_project_tables=not picker, include_user_tables=False)
        symbols = list(get_connected_sym_libs(project, **flags))
        if not picker:
            symbols.extend(get_connected_elibz_libs(project, include_user_tables=False))
        self._fp_libs = list(get_connected_fp_libs(project, **flags))
        self.sources = [[(alias, path) for alias, path in libs
                         if not self._is_current_library_path(path)]
                        for libs in (symbols, self._fp_libs)]

    def items(self, mode, index, custom):
        sources = self.sources[mode]
        if custom:
            path = Path(custom)
            if self._is_current_library_path(path):
                raise ValueError("Choose a source outside the destination library")
            sources = [(path.stem, path)]
        elif index:
            sources = [sources[index - 1]]
        read = self._list_footprints if mode else self._list_symbols
        return [dict(name=name, description=desc, alias=alias, path=str(path), fp=fp, model3d=model)
                for alias, path in sources for name, desc, fp, model in read(path)]

    def copy(self, mode, items):
        service = LibraryVendorService(self.parent.project_path, self._general_settings(), self._fp_libs)
        success = 0
        for item in items:
            path = Path(item["path"])
            category = self._category_hint_from_source(path)
            if mode:
                ok, msg = service.import_footprint(item["name"], path, item["alias"], category)
            else:
                ok, msg = service.import_symbol(item["name"], path, category)
            success += int(ok)
            self.parent.log(f"{item['name']} · {msg}")
        return f"Copied {success}/{len(items)} library items"


class Backend(QObject, ProjectTools):
    review_unmarked = True
    result = Signal(str, "QVariant")
    message = Signal(str)
    progress = Signal(float)
    placementStage = Signal(str)
    indexing = Signal(int)
    partState = Signal(str, str, str)
    quoteReady = Signal(str, "QVariantMap")
    picture = Signal(str, str, "QStringList")
    _completed = Signal(str, object, str)
    busyChanged = Signal()
    settingsChanged = Signal()
    libraryNameChanged = Signal()
    historyChanged = Signal()
    favoritesChanged = Signal()
    rememberCategoryFiltersChanged = Signal()
    textSizeChanged = Signal()
    cacheChanged = Signal()
    cacheCleared = Signal()

    def __init__(self, project, offline=False, *, schematic=None):
        super().__init__()
        self.schematic = schematic
        self.project_path = project
        self.offline = offline
        self.library = Catalog(get_plugin_data_path() / "parts-fts5.db")
        self.config = project / "jlcpcb_importer.json"
        self.config_error = ""
        try:
            self.settings = load_settings(project)
        except (OSError, ValueError, AttributeError) as exc:
            self.settings = load_settings(None)
            self.config_error = f"Cannot read {self.config.name}: {exc}"
        # Keep recent searches independent of the project config rewritten by both plugins.
        history_file = get_plugin_settings_path() / "qt6-search-history.ini"
        self._history = QSettings(str(history_file), QSettings.IniFormat)
        self._history_key = sha256(str(project.resolve()).encode()).hexdigest()
        legacy = self.settings.get("qt6_search_history", [])
        if not self._history.contains(self._history_key) and isinstance(legacy, list) and legacy:
            self._write_history([q for q in legacy if isinstance(q, str) and q.strip()][:10])
        # The original plugin shares this file. Keep its matching preference on disk.
        general = self.settings["general"]
        self._saved_matching = general.get("kicad_symbol_matching_enabled", False)
        general["kicad_symbol_matching_enabled"] = False
        self._busy = ""
        self._completed.connect(self._finish)
        self._closing = Event()
        try:
            self.photos = PhotoCache(get_plugin_cache_path())
        except (OSError, sqlite3.Error):
            self.photos = None
        self._facets = CategoryIndex(get_plugin_cache_path())
        self._counts = {}
        self._parts = PartCache(get_plugin_cache_path())
        self._selected = ThreadPoolExecutor(max_workers=1)
        self._images = ThreadPoolExecutor(max_workers=4)
        self._pending_images = set()
        self.picture.connect(self._image_done)
        self._query = None
        self._cancel_search = Event()
        self._cleanup = None
        self._renames = []

    @Property("QStringList", notify=historyChanged)
    def searchHistory(self):
        return self._history.value(self._history_key, [], type=list)

    @Property(int, notify=textSizeChanged)
    def textSizeLevel(self):
        try:
            level = int(self._history.value("appearance/textSizeLevel", 0))
        except (TypeError, ValueError):
            return 0
        return max(-1, min(2, level))

    @Slot(int, result=bool)
    def saveTextSize(self, level):
        if not -1 <= level <= 2:
            return False
        self._history.setValue("appearance/textSizeLevel", level)
        self._history.sync()
        if self._history.status() != QSettings.NoError:
            self.result.emit("Error", "Could not save the plugin text size.")
            return False
        self.textSizeChanged.emit()
        return True

    @Property("QVariantList", notify=favoritesChanged)
    def favoriteCategories(self):
        try:
            items = json.loads(self._history.value("categories/favorites", "[]"))
        except (TypeError, ValueError):
            return []
        if not isinstance(items, list):
            return []
        return [item for item in items if isinstance(item, dict)
                and isinstance(item.get("first"), str) and item["first"]
                and isinstance(item.get("second"), str)]

    @Slot(str, str, bool)
    def setCategoryFavorite(self, first, second, enabled):
        if not first:
            return
        # The schematic and board windows can be open at the same time.
        self._history.sync()
        item = dict(first=first, second=second)
        favorites = self.favoriteCategories
        if enabled and item not in favorites:
            favorites.append(item)
        elif not enabled:
            favorites = [old for old in favorites if old != item]
        self._history.setValue("categories/favorites", json.dumps(favorites))
        self._history.sync()
        if self._history.status() != QSettings.NoError:
            self.log("Could not save category favorites to " + self._history.fileName())
        self.favoritesChanged.emit()

    @Slot(result=int)
    def categoryWidth(self):
        return self._history.value(f"layout/{self._history_key}/categoryWidth", 0, type=int)

    @Slot(int)
    def saveCategoryWidth(self, width):
        self._history.setValue(f"layout/{self._history_key}/categoryWidth", width)
        self._history.sync()

    def _write_history(self, queries):
        self._history.setValue(self._history_key, queries)
        self._history.sync()
        if self._history.status() != QSettings.NoError:
            self.log("Could not save search history to " + self._history.fileName())
        self.historyChanged.emit()

    @Slot(str)
    def rememberSearch(self, query):
        query = query.strip()
        history = self.searchHistory
        if query and history[:1] != [query]:
            previous = [q for q in history if q.casefold() != query.casefold()]
            self._write_history([query, *previous[:9]])

    @Slot()
    def clearHistory(self):
        # Keep an explicit empty list so legacy searches aren't restored on restart.
        self._write_history([])

    @Property(str, notify=libraryNameChanged)
    def libraryName(self):
        return resolve_target_library_name(
            self.settings["general"], "", sanitize_lib_name, project_path=self.project_path
        )

    @Property(str, notify=libraryNameChanged)
    def libraryPath(self):
        general = self.settings["general"]
        name = self.libraryName
        if general["library_scope"] == "system":
            folder = resolve_system_library_root(PLUGIN_PATH) / "symbols" / PLUGIN_PATH.resolve().name
        else:
            root, _ = resolve_lib_root(general, self.project_path)
            folder = root / name
        suffix = ".kicad_sym" if general["lib_format"] == "kicad" else ".elibz"
        return str(folder / (name + suffix))

    @Property(bool, constant=True)
    def matchingAvailable(self):
        return False

    @Property(str, constant=True)
    def licenseText(self):
        try:
            return (PLUGIN_PATH / "LICENCE.md").read_text(encoding="utf-8")
        except OSError:
            return "License file unavailable. See the project repository."

    @Property(str, constant=True)
    def qtVersion(self):
        # Source checkouts have both Classic and Qt version files.
        path = PLUGIN_PATH / "qt-plugin" / "VERSION"
        if not path.is_file():
            path = PLUGIN_PATH / "VERSION"
        try:
            tag = path.read_text(encoding="utf-8").strip()
        except OSError:
            return "Development build"
        return tag.removeprefix("qt6-") if tag.startswith("qt6-") else "Development build"

    @Property(str, constant=True)
    def project(self):
        return str(self.project_path)

    @Property(bool, constant=True)
    def online(self):
        return not self.offline

    @Property(str, notify=settingsChanged)
    def placementUnavailable(self):
        if self.schematic is None:
            return "Open the importer from the Schematic Editor to place symbols."
        if not hasattr(self.schematic.client, "get_schematic"):
            return "Recreate the Qt plugin environment in KiCad to enable schematic placement."
        general = self.settings["general"]
        if general["lib_format"] != "kicad" or general["library_scope"] == "system":
            return "Placement requires a project or shared library in KiCad format."
        return ""

    @Property(bool, constant=True)
    def schematicMode(self):
        return self.schematic is not None

    @Property(str, notify=busyChanged)
    def busy(self):
        return self._busy

    @Property("QVariantMap", notify=settingsChanged)
    def options(self):
        return self.settings

    @Property("QVariantList", notify=settingsChanged)
    def cleanupLocks(self):
        # Decode persistent keys even when the locked file is no longer a candidate.
        kinds = {"library": "Library", "orphan_fps": "Footprint", "orphan_models": "3D model",
                 "stale_sym_libs": "Symbol library", "stale_fp_libs": "Footprint library"}
        rows = []
        for key in self.settings.get("cleanup_locks", []):
            group, _, tail = key.partition(":")
            length, _, value = tail.partition(":")
            if group not in kinds or not length.isdecimal():
                continue
            size = int(length)
            path = Path(value[size + 1:])
            library = group == "library"
            rows.append(dict(key=key, kind=kinds[group], name=value[:size] or path.name,
                             location=str(path if library else path.parent), path=str(self.project_path / path),
                             reason="Excluded from cleanup scans." if library else "Protected from deletion.",
                             dependencies=[], isFile=False, isLibrary=library))
        return sorted(rows, key=lambda r: (not r["isLibrary"], r["location"], r["name"]))

    def log(self, text):
        self.message.emit(str(text).rstrip())

    @Slot(QUrl, result=str)
    def localPath(self, url):
        return url.toLocalFile()

    @Slot(str)
    def copy(self, text):
        QGuiApplication.clipboard().setText(text)

    @Slot(str)
    def openUrl(self, url):
        if self.online and QUrl(url).scheme() in ("http", "https"):
            QDesktopServices.openUrl(QUrl(url))

    def register_photos(self, engine):
        if self.photos:
            engine.addImageProvider("parts", PhotoProvider(self.photos, self.offline, self.cacheChanged))

    @Property("QVariantMap", notify=cacheChanged)
    def cacheInfo(self):
        return self.photos.info() if self.photos else {}

    @Slot(int, result=bool)
    def setCacheLimit(self, mb):
        try:
            if self.photos and self.photos.info()["limit"] != mb:
                self.photos.resize(mb)
                self.cacheChanged.emit()
            return True
        except (sqlite3.Error, ValueError) as exc:
            self.result.emit("Error", str(exc))
            return False

    @Slot()
    def clearPhotoCache(self):
        if self.photos:
            try:
                self.photos.clear()
                self.cacheCleared.emit()
                self.cacheChanged.emit()
            except sqlite3.Error as exc:
                self.result.emit("Error", str(exc))

    @Slot()
    def shutdown(self):
        self._closing.set()
        self._selected.shutdown(wait=False, cancel_futures=True)
        self._images.shutdown(wait=False, cancel_futures=True)

    def _part(self, code):
        try:
            return self._parts.get(code, details, self.offline) or {}
        except Exception:
            # A blocked or malformed response must leave the local catalog usable.
            return {}

    @Slot(str, bool)
    def refreshQuote(self, code, selected):
        if self._closing.is_set() or parse_lcsc_ids(code) != [code]:
            return

        def load():
            part = self._part(code)
            update = quote(code, part.get("data", {}))
            if update and not self._closing.is_set():
                self.quoteReady.emit(code, update)

        (self._selected if selected else self._images).submit(load)

    @Slot(str, result=bool)
    def thumbnail(self, code):
        if self._closing.is_set() or (self.offline and not self.photos) or parse_lcsc_ids(code) != [code]:
            return False
        if code in self._pending_images:
            return True
        self._pending_images.add(code)

        def load():
            try:
                if self.photos:
                    image, photos = self.photos.gallery(code, self.offline, self._part)
                else:
                    part = self._part(code)
                    image, photos = part["image"], part["photos"]
            except Exception:
                image, photos = "", []
            if not self._closing.is_set():
                self.picture.emit(code, image, photos)
        self._images.submit(load)
        return True

    @Slot(str)
    def _image_done(self, code):
        self._pending_images.discard(code)

    @Property(bool, notify=rememberCategoryFiltersChanged)
    def rememberCategoryFilters(self):
        return self._history.value("categories/rememberFilters", False, type=bool)

    @Slot(bool, result=bool)
    def setRememberCategoryFilters(self, enabled):
        self._history.setValue("categories/rememberFilters", enabled)
        self._history.sync()
        if self._history.status() != QSettings.NoError:
            self.result.emit("Error", "Could not save the category filter preference.")
            return False
        self.rememberCategoryFiltersChanged.emit()
        return True

    def _facet_key(self, first, second):
        key = sha256(json.dumps([first, second]).encode()).hexdigest()
        return f"attributes/{self._history_key}/{key}"

    @Slot(str, str, "QVariantMap")
    def saveFacets(self, first, second, filters):
        if not first or not self.rememberCategoryFilters:
            return
        key = self._facet_key(first, second)
        if filters:
            self._history.setValue(key, json.dumps(filters))
        else:
            self._history.remove(key)
        self._history.sync()

    @Slot(str, str, result="QVariantMap")
    def savedFacets(self, first, second):
        if not first or not self.rememberCategoryFilters:
            return {}
        try:
            saved = json.loads(self._history.value(self._facet_key(first, second), "{}"))
            return saved if isinstance(saved, dict) else {}
        except (TypeError, ValueError):
            return {}

    @Slot(str, str, str, result=str)
    def rangeError(self, low, high, unit):
        try:
            bounds(low, high, unit)
        except ValueError as exc:
            return str(exc)
        return ""

    @Slot("QVariantList", result="QVariantMap")
    def attributeLabels(self, names):
        return attribute_labels(names)

    @Slot(str, result="QVariantList")
    def facetValues(self, name):
        if name not in self._counts:
            return []
        column, counts = self._counts[name]
        return [dict(label=v, count=n) for v, n in column.options(counts)]

    @Slot("QVariantMap")
    def search(self, params):
        self._cancel_search.set()
        self._query = params
        if not self._busy:
            self._start_search()

    def _start_search(self):
        self._cancel_search = Event()
        params = self._query
        self._query = None

        def run():
            start = monotonic()
            quotes = self._parts.snapshot()
            if params.get("category") and self.library.ready:
                data = self._facets.search(self.library, params, quotes, self._cancel_search, self.indexing.emit)
            else:
                rows = self.library.search(params, self._cancel_search, quotes=quotes)
                data = dict(rows=rows, limited=len(rows) == 1000 and not parse_lcsc_ids(params["keyword"]))
            return dict(data, keyword=params["keyword"].strip(), elapsed=round((monotonic() - start) * 1000))
        self._run("Search", run)

    def _run(self, name, work):
        self._busy = name
        self.busyChanged.emit()
        self.progress.emit(0)

        def worker():
            try:
                data = work()
            except Exception as exc:
                self._completed.emit(name, None, str(exc) or type(exc).__name__)
            else:
                self._completed.emit(name, data, "")
        Thread(target=worker, daemon=True).start()

    @Slot(str, object, str)
    def _finish(self, name, data, error):
        if name == "Search":
            self.indexing.emit(-1)
            if data is not None and self._query is None:
                self._counts = data.pop("_counts", {})
        self._busy = ""
        self.busyChanged.emit()
        if name != "Search" or self._query is None:
            if error:
                self.log(f"{name}: {error}")
                self.result.emit("Error", error)
            else:
                self.result.emit(name, data)
        if self._query is not None and not self._busy:
            self._start_search()

    @Slot(str, "QVariantMap")
    def action(self, name, args):
        if self._busy:
            return
        if self.offline and name in ("Download", "Import", "Details", "Save PDF"):
            self.result.emit("Error", "Online action disabled in offline mode")
            return
        self._run(name, lambda: self._perform(name, args))

    def _perform(self, name, args):
        if name == "Catalog":
            if self.config_error:
                self.log(self.config_error)
            info = self.library.info()
            if self.schematicMode and not self.placementUnavailable:
                from ..core.schematic_ipc import project_symbols

                info["imported"] = {code: True for code, _, _ in project_symbols(self.project_path)}
            else:
                info["imported"] = dict.fromkeys(self._collect_reimport_rows(quiet=True), True)
            return info
        if name == "Download":
            return self.library.download(self.progress.emit)
        if name == "BOM":
            ids = parse_bom_lcsc_ids(args["path"])
            if not ids:
                raise ValueError("No LCSC IDs found in this BOM")
            return ids
        if name == "Details":
            return self._part(args["code"])
        if name == "Save PDF":
            if QUrl(args["url"]).scheme() not in ("http", "https"):
                raise ValueError("Invalid datasheet link")
            response = LCSC_API().download_datasheet(args["url"], Path(args["path"]))
            if not response["success"]:
                raise ValueError(response["msg"])
            return response["msg"]
        if name == "Re-import":
            return self._collect_reimport_rows(args["schematic"])
        if name == "Import":
            return self._import(args["ids"])
        if name == "Place":
            return self._place(args["code"], args["importMissing"])
        if name == "Scan":
            stats = self.scan_library()
            for warning in stats["errors"]:
                self.log(warning)
            rows = []

            def add(group, kind, name, path, is_file, reason):
                key = self.cleanup_key(group, path if is_file else (name, path))
                path = Path(path)
                location = path.parent if is_file else path
                if location.is_relative_to(self.project_path):
                    location = location.relative_to(self.project_path)
                users = stats.get("model_users", {}).get(path.name.lower(), []) if group == "orphan_models" else []
                library = self.cleanup_library(path)
                rows.append(dict(key=key, libraryKey=library, library=Path(library.split(":", 3)[3]).name,
                                 dependencies=[self.cleanup_key("orphan_fps", fp) for fp in users],
                                 kind=kind, name=name, location=str(location),
                                 path=str(path), isFile=is_file, reason=reason))

            for key, kind, reason in (
                ("orphan_fps", "Footprint", "No reference found in symbols, schematics or boards."),
                ("orphan_models", "3D model", "No reference found in boards or footprints being kept."),
            ):
                for path in stats[key]:
                    add(key, kind, path.name, path, True, reason)
            files = len(rows)
            for key, kind in (("stale_sym_libs", "Symbol library"), ("stale_fp_libs", "Footprint library")):
                for name, path in stats[key]:
                    add(key, kind, name, path, False, "Library path not found.")
            self._cleanup = {row["key"] for row in rows}
            return dict(rows=rows, files=files, warnings=stats["errors"])
        if name == "Clean" and self._cleanup is not None:
            selected = self._cleanup.intersection(args.get("selected", []))
            self._cleanup = None
            if not selected:
                return "Nothing selected"
            # Recheck references in case the board changed during review.
            return self.clean_library(self.selected_cleanup(self.scan_library(), selected))[0]
        if name == "Libraries":
            self.browser = Browser(self, args["picker"])
            return [[alias for alias, path in items] for items in self.browser.sources]
        if name == "Browse":
            return self.browser.items(args["mode"], args["index"], args["path"])
        if name == "Copy":
            return self.browser.copy(args["mode"], args["items"])
        if name == "Rename":
            count = sum(self._rename_library_artifact(*pair) for pair in self._renames)
            if count:
                self._refresh_library_tables_after_rename(self._renames[0][0].parent)
            self._renames = []
            return f"Renamed {count} library items"
        raise ValueError(f"Unknown action {name}")

    def _place(self, code, import_missing):
        from ..core.schematic_ipc import project_symbol

        if self.placementUnavailable:
            raise RuntimeError(self.placementUnavailable)
        if parse_lcsc_ids(code) != [code]:
            raise ValueError("Choose a single LCSC part.")
        report = self.placementStage.emit
        report(f"Checking project for {code}…")
        document = self.schematic.check_project()
        target = Path(self.libraryPath)
        found = project_symbol(self.project_path, code, target)
        importing = not found and import_missing and self.online
        if importing:
            report(f"Importing {code}…")
            result = self._import_results([code])[0]
            if not result["ok"]:
                raise RuntimeError(result["error"])
            report(f"Imported {code} · Reading symbol library…")
            found = project_symbol(self.project_path, code, target)
        if not found:
            error = f"No project symbol found for {code}. Check the library table and import settings."
            self.partState.emit(code, "failed", error)
            raise RuntimeError(error)
        ref, path = found
        self.partState.emit(code, "imported", "")
        return self.schematic.place(ref, path, document, code, refresh=importing, report=report)

    def _import_results(self, codes):
        if self.schematic is not None:
            self.schematic.check_project()
        try:
            return import_parts(self, codes, self.progress.emit, on_state=self.partState.emit)
        except Exception as exc:
            for code in codes:
                self.partState.emit(code, "failed", str(exc))
            raise

    def _import(self, codes):
        results = self._import_results(codes)
        success = sum(item["ok"] for item in results)
        if len(results) == 1 and success:
            artifacts = results[0]["artifacts"]
            labels = {"symbol": "Symbol", "footprint": "Footprint", "model_3d": "3D model"}
            return "  ·  ".join(f"{label} {'✓' if artifacts.get(key) else '—'}" for key, label in labels.items())
        return f"Imported {success}/{len(results)} parts"

    @Slot("QVariantMap", result=bool)
    def save(self, patch):
        if self._busy or self.config_error:
            self.result.emit("Error", self.config_error or "Wait for the current operation")
            return False
        try:
            updated = {**self.settings, **patch}
            old, new = self.settings["general"], updated["general"]
            new["kicad_symbol_matching_enabled"] = False
            persisted = {**updated, "general": {**new, "kicad_symbol_matching_enabled": self._saved_matching}}
            tmp = self.config.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(persisted, indent=2, ensure_ascii=False) + "\n", "utf8")
            tmp.replace(self.config)
            self.settings = updated
            self.settingsChanged.emit()
            if old != new:
                changed = old.get("lib_prefix") != new.get("lib_prefix")
                before = resolve_library_base_name(old, project_path=self.project_path)
                self._sync_shared_meta("lib_prefix" if changed else "")
                self.libraryNameChanged.emit()
                if changed and new["library_scope"] != "system":
                    root, _ = resolve_lib_root(new, self.project_path)
                    after = resolve_library_base_name(new, project_path=self.project_path)
                    before, after = sanitize_lib_name(before), sanitize_lib_name(after)
                    if before in (".", "..") or after in (".", ".."):
                        return True
                    self._renames = self._library_rename_pairs(root, before, after)
                    if self._renames:
                        self.result.emit("Confirm rename", [f"{a.name} → {b.name}" for a,b,*_ in self._renames])
            return True
        except (OSError, ValueError) as exc:
            self.result.emit("Error", str(exc))
            return False
