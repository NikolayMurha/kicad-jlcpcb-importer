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


def placement_point(items):
    """Pick a staging point on the 50 mil grid, away from existing anchors and wires."""
    occupied = []
    for item in items:
        start = getattr(item, "position", None)
        if start is None:
            start = getattr(item, "start", None)
        if not hasattr(start, "x") or not hasattr(start, "y"):
            continue
        end = getattr(item, "end", start)
        if not hasattr(end, "x") or not hasattr(end, "y"):
            end = start
        x1, x2 = sorted((start.x, end.x))
        y1, y2 = sorted((start.y, end.y))
        margin = 12_700_000
        occupied.append((x1 - margin, x2 + margin, y1 - margin, y2 + margin))
    for row in range(1, 7):
        for col in range(1, 8):
            x, y = col * 25_400_000, row * 25_400_000
            if not any(left <= x <= right and top <= y <= bottom for left, right, top, bottom in occupied):
                return x / 1e6, y / 1e6
    raise ValueError("No clear placement point found. Place the imported symbol manually.")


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

    def _stage_symbol(self, ref, path, position):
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
                symbol = temp.get_schematic().place_symbol_from_library(ref, position)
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
        x, y = placement_point(sheet.get_items())
        position = Vector2.from_xy_mm(x, y)
        if loaded:
            fields = client.get_library_symbol(ref, document).fields
        else:
            report(f"Preparing {ref} with KiCad CLI…")
            staged = self._stage_symbol(ref, path, position)
            fields = staged.user_fields
        if not any(field.text.value.strip().upper() == code for field in fields):
            raise RuntimeError(f"KiCad's definition of {ref} does not match {code}. Reopen the project.")
        if self.check_project() != document:
            raise RuntimeError("The active sheet changed. Return to the intended sheet and click Place.")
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
