"""KiCad schematic action. Keep schematic-only dependencies out of the PCB path."""

from __future__ import annotations

from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from .kicad_ipc import KicadIpcProvider, ProjectContext
from .kicad_lifecycle import local_ipc_path
from .sym_lib_reader import list_symbols_kicad_lcsc_ids, parse_lib_table, resolve_uri


def _libraries(project: Path):
    table = project / "sym-lib-table"
    for alias, kind, uri in parse_lib_table(table):
        if kind not in ("KiCad", "KiCad_Sym"):
            continue
        yield alias, Path(resolve_uri(uri, project, table.parent))


def project_symbols(project: Path):
    """Yield the LCSC ID, KiCad library identifier and source file for each project symbol."""
    for alias, path in _libraries(project):
        for name, part in list_symbols_kicad_lcsc_ids(path):
            yield part, f"{alias}:{name}", path


def project_symbol(project: Path, code: str, target: Path) -> tuple[str, Path] | None:
    """Prefer the configured library if the part exists in several libraries."""
    target = target.resolve()
    libraries = [(alias, path, path.resolve() == target) for alias, path in _libraries(project)]
    for preferred in (True, False):
        matches = [(f"{alias}:{name}", path) for alias, path, selected in libraries if selected == preferred
                   for name, part in list_symbols_kicad_lcsc_ids(path) if part == code]
        if len(matches) > 1:
            raise ValueError(f"Multiple symbols match {code}. Select the correct library in Settings.")
        if matches:
            return matches[0]
    return None


@contextmanager
def _stage_client(cli, root, timeout_ms):
    """Keep the helper socket short enough for macOS even with a long TMPDIR."""
    from kipy import KiCad
    from kipy.server import KiCadServer

    with ExitStack() as stack:
        socket = root / "api"
        if os.name == "posix" and len(os.fsencode(socket)) > 103:
            editor = local_ipc_path(os.environ.get("KICAD_API_SOCKET", ""))
            if not editor or not editor.is_absolute():
                raise RuntimeError("KiCad IPC path too long. Use a shorter temporary directory.")
            folder = stack.enter_context(TemporaryDirectory(dir=editor.parent, prefix="jlc-"))
            socket = Path(folder) / "api"
            if len(os.fsencode(socket)) > 103:
                raise RuntimeError("KiCad IPC path too long. Use a shorter temporary directory.")
        server = KiCadServer(cli, socket_path=str(socket))
        stack.callback(server.stop)
        server.start()
        server.wait_for_ready(timeout_s=8)
        with KiCad(socket_path=server.socket_url, kicad_token="", timeout_ms=timeout_ms) as client:
            yield client


_GRID = 1_270_000  # 50 mil in KiCad IPC nanometres
_PAGE_MM = {
    "PS_A5": (210, 148), "PS_A4": (297, 210), "PS_A3": (420, 297),
    "PS_A2": (594, 420), "PS_A1": (841, 594), "PS_A0": (1189, 841),
    "PS_ANSI_A": (279.4, 215.9), "PS_ANSI_B": (431.8, 279.4),
    "PS_ANSI_C": (558.8, 431.8), "PS_ANSI_D": (863.6, 558.8), "PS_ANSI_E": (1117.6, 863.6),
    "PS_US_LETTER": (279.4, 215.9), "PS_US_LEGAL": (355.6, 215.9), "PS_US_LEDGER": (431.8, 279.4),
}


def _page_size(page):
    from kipy.common_types import PageOrientation, PageSize

    if page.page_size == PageSize.PS_USER:
        return page.user_page_size.x, page.user_page_size.y
    size = _PAGE_MM.get(PageSize.Name(page.page_size))
    if not size:
        raise ValueError("Unknown schematic page size. Place the imported symbol manually.")
    w, h = (round(mm * 1e6) for mm in size)
    return (h, w) if page.orientation == PageOrientation.PO_PORTRAIT else (w, h)


def _pin_extents(definition):
    dx = dy = 0
    for pin in getattr(definition, "pins", ()):
        point = pin.position
        dx, dy = max(dx, abs(point.x)), max(dy, abs(point.y))
    return dx, dy


def _bounds(item):
    start = getattr(item, "position", None)
    if start is None:
        start = getattr(item, "start", None)
    if not hasattr(start, "x") or not hasattr(start, "y"):
        return None
    x, y = start.x, start.y
    end = getattr(item, "end", None)
    if hasattr(end, "x") and hasattr(end, "y"):
        return min(x, end.x), min(y, end.y), max(x, end.x), max(y, end.y)
    size = getattr(item, "size", None)
    if hasattr(size, "x") and hasattr(size, "y"):
        return x, y, x + size.x, y + size.y
    dx, dy = _pin_extents(getattr(item, "definition", None))
    if hasattr(item, "transform"):
        from kipy.schematic_types import SchematicSymbolOrientation as Orientation

        if item.transform.orientation in (Orientation.SSO_90, Orientation.SSO_270):
            dx, dy = dy, dx
    return x - dx, y - dy, x + dx, y + dy


def placement_point(items, selection, page_size, definition=None):
    """Return the closest clear 50 mil grid point in mm, without changing the view."""
    width, height = page_size
    cx, cy = width / 2, height / 2
    selected = [box for item in selection if (box := _bounds(item))]
    if selected:
        left, top, right, bottom = zip(*selected)
        cx, cy = (min(left) + max(right)) / 2, (min(top) + max(bottom)) / 2

    dx, dy = _pin_extents(definition)
    # Leave space for fields and the page border even on small symbols.
    mx, my = max(10 * _GRID, dx + 4 * _GRID), max(10 * _GRID, dy + 4 * _GRID)
    first = (mx + _GRID - 1) // _GRID
    last = (width - mx) // _GRID
    boxes = [box for item in items if (box := _bounds(item))]
    best = None
    # Check rows and columns from the target outwards. Only the closest
    # available column on each row can improve the result.
    columns = sorted(range(first, last + 1), key=lambda c: abs(c * _GRID - cx))
    rows = range((my + _GRID - 1) // _GRID, (height - my) // _GRID + 1)
    for row in sorted(rows, key=lambda r: abs(r * _GRID - cy)):
        y = row * _GRID
        if best and (y - cy) ** 2 > best[0]:
            break
        blocked = bytearray(max(0, last + 1))
        for left, top, right, bottom in boxes:
            if top - my <= y <= bottom + my:
                lo = max(first, (left - mx + _GRID - 1) // _GRID)
                hi = min(last, (right + mx) // _GRID)
                if lo <= hi:
                    blocked[lo:hi + 1] = b"\x01" * (hi + 1 - lo)
        for col in columns:
            if blocked[col]:
                continue
            x = col * _GRID
            candidate = ((x - cx) ** 2 + (y - cy) ** 2, y, x)
            if best is None or candidate < best:
                best = candidate
            break
    if best is None:
        raise ValueError("No clear placement point found. Place the imported symbol manually.")
    return best[2] / 1e6, best[1] / 1e6


class SchematicIpcProvider(KicadIpcProvider):
    # The first symbol insertion can load the editor's library cache.
    timeout_ms = 15000

    @classmethod
    def for_launch(cls, identifier):
        """Return the import directory and, only on supported editors, a placement provider."""
        from kipy.errors import ApiError
        from kipy.proto.common.envelope_pb2 import AS_UNHANDLED

        try:
            provider = cls.connect(identifier)
            placement = provider.get_version()[:2] >= (10, 99)
            if not placement:
                provider._context = provider._manager_project()
                if provider._context is None:
                    os.environ["JLCPCB_PLUGIN_SETTINGS_PATH"] = str(provider.get_plugin_settings_path())
                    return None, None
        except ApiError as exc:
            if exc.code != AS_UNHANDLED:
                raise
            # Standalone Eeschema 10 lacks the common IPC handlers, even Ping.
            # The returned schematic basename alone cannot identify a project.
            from .sym_lib_reader import get_user_settings_path

            settings = get_user_settings_path()
            if settings:
                os.environ["JLCPCB_PLUGIN_SETTINGS_PATH"] = str(settings / "plugins" / identifier)
            return None, None

        provider.prepare_environment()
        project = provider.get_project_context().project_path
        if not project.is_dir():
            raise RuntimeError(f"KiCad project directory is unavailable: {project}")
        return project, provider if placement else None

    def _manager_project(self):
        """KiCad 10.0 can expand KIPRJMOD without an open PCB."""
        from kipy.kicad import DocumentSpecifier, DocumentType

        document = DocumentSpecifier(type=DocumentType.DOCTYPE_SCHEMATIC)
        values = self.client.get_project(document).expand_text_variables(
            ["${KIPRJMOD}", "${PROJECTNAME}"], expand_env_vars=True
        )
        if len(values) != 2:
            return None
        directory, name = values
        path = Path(directory)
        if not path.is_absolute() or not name or not (path / f"{name}.kicad_pro").is_file():
            return None
        return ProjectContext(path, "", f"{name}.kicad_sch")

    def _active_document(self):
        from kipy.kicad import DocumentType

        documents = self.client.get_open_documents(DocumentType.DOCTYPE_SCHEMATIC)
        if len(documents) != 1:
            raise RuntimeError("Open a single saved schematic in this KiCad instance.")
        return documents[0]

    @staticmethod
    def _context_for(document):
        project = document.project
        path = Path(project.path)
        if not path.is_absolute() or not project.name:
            raise RuntimeError("Save the schematic project before opening the importer.")
        if path.suffix.lower() in (".kicad_pro", ".pro", ".kicad_sch"):
            path = path.parent
        return ProjectContext(path, "", f"{project.name}.kicad_sch")

    def get_project_context(self) -> ProjectContext:
        if self._context is None:
            self._context = self._context_for(self._active_document())
        return self._context

    def check_project(self):
        document = self._active_document()
        if self._context_for(document) != self.get_project_context():
            raise RuntimeError("The active project changed. Reopen the importer from the schematic.")
        return document

    def _stage_symbol(self, ref, path, position_for):
        """A new sym-lib-table row is invisible to an already open 10.99 editor.

        Let the matching KiCad CLI read that library into an isolated sheet.
        Only the resulting instance and its definition go to the real editor.
        """
        from kipy.kicad import DocumentType
        from kipy.proto.common.types.library_types_pb2 import LT_SYMBOL, LTS_PROJECT

        alias = ref.split(":", 1)[0]
        uri = json.dumps(path.resolve().as_posix(), ensure_ascii=False)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Stage.kicad_pro").write_text("{}", encoding="utf8")
            (root / "sym-lib-table").write_text(
                f'(sym_lib_table (version 7) (lib (name {json.dumps(alias, ensure_ascii=False)})(type "KiCad")'
                f'(uri {uri})(options "")(descr "")))',
                encoding="utf8",
            )
            with _stage_client(self.get_kicad_cli_path(), root, self.timeout_ms) as temp:
                temp.create_document(str(root / "Stage.kicad_sch"), DocumentType.DOCTYPE_SCHEMATIC)
                # The 10.99 CLI doesn't implement ReloadLibrary.
                temp.load_all_libraries(LT_SYMBOL)
                temp.wait_for_libraries(LT_SYMBOL, scope=LTS_PROJECT, timeout_s=10, interval_ms=100)
                # Force enumeration before lookup on builds returning LLS_INVALID during loading.
                if not any(str(item) == ref for item in temp.get_library_symbols([alias])):
                    raise RuntimeError(f"KiCad could not read {ref} from {path.name}.")
                stage = temp.get_schematic()
                position = position_for(temp.get_library_symbol(ref, stage.document))
                symbol = stage.place_symbol_from_library(ref, position)
                symbol.proto.ClearField("path")
                return symbol

    def _editor_has_symbol(self, ref, refresh):
        from kipy.proto.common.types.library_types_pb2 import LT_SYMBOL, LTS_PROJECT, LLS_LOADED, LLS_LOADING

        alias = ref.split(":", 1)[0]
        client = self.client

        def library():
            rows = client.get_library_statuses(LT_SYMBOL, scope=LTS_PROJECT)
            return next((row for row in rows if row.nickname == alias), None)

        def contains_symbol():
            return any(str(item) == ref for item in client.get_library_symbols([alias]))

        row = library()
        if row is None:
            return False
        if not refresh and row.status == LLS_LOADED and contains_symbol():
            return True
        client.reload_library(LT_SYMBOL, LTS_PROJECT, [alias])
        # Unrelated project libraries may still be loading.
        deadline = monotonic() + 10
        row = library()
        while row and row.status == LLS_LOADING:
            if monotonic() >= deadline:
                raise TimeoutError(f"KiCad timed out loading {alias}. No symbol was placed.")
            sleep(0.1)
            row = library()
        return row is not None and contains_symbol()

    def place(self, ref, path, document, code, *, refresh, report):
        from kipy.common_types import SheetPath
        from kipy.errors import ConnectionError as KiCadConnectionError
        from kipy.geometry import Vector2

        client = self.client
        report(f"Loading {ref} in KiCad…")
        sheet = client.get_schematic()
        if document.HasField("sheet_path"):
            sheet = sheet.for_sheet(SheetPath(document.sheet_path))
        loaded = self._editor_has_symbol(ref, refresh)

        def position_for(definition):
            size = _page_size(sheet.get_page_settings())
            point = placement_point(sheet.get_items(), sheet.get_selection(), size, definition)
            return Vector2.from_xy_mm(*point)

        if loaded:
            definition = client.get_library_symbol(ref, document)
            fields = definition.fields
            position = position_for(definition)
        else:
            report(f"Preparing {ref} with KiCad CLI…")
            staged = self._stage_symbol(ref, path, position_for)
            position = staged.position
            fields = staged.user_fields
        if not any(field.text.value.strip().upper() == code for field in fields):
            raise RuntimeError(f"KiCad's definition of {ref} does not match {code}. Reopen the project.")
        if self.check_project() != document:
            raise RuntimeError("The active sheet changed. Return to the intended sheet and click Place.")
        x, y = position.x / 1e6, position.y / 1e6
        report(f"Placing {ref} on the schematic…")
        # Never retry a failed insertion. A lost response could otherwise duplicate a symbol.
        try:
            symbol = (sheet.place_symbol_from_library(ref, position) if loaded
                      else sheet.create_items([staged])[0])
        except KiCadConnectionError as exc:
            raise RuntimeError(
                f"KiCad did not confirm placement of {ref}. Check ({x:g}, {y:g}) mm before retrying."
            ) from exc
        message = f"Placed {ref} at ({x:g}, {y:g}) mm"
        if symbol.reference.endswith("?"):
            message += " · Annotation required"
        report(f"Placed {ref} · Selecting symbol…")
        try:
            sheet.clear_selection()
            selected = sheet.add_to_selection([symbol])
            if any(item.id == symbol.id for item in selected):
                return message + " · Press M in the schematic to move"
        except Exception as exc:
            return f"{message} · Selection unavailable ({exc})"
        return message
