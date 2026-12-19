"""KiCad schematic action. Keep schematic-only dependencies out of the PCB path."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .kicad_ipc import KicadIpcProvider, ProjectContext
from .sym_lib_reader import list_symbols_kicad_lcsc_ids, parse_lib_table, resolve_uri


def project_symbols(project: Path):
    """Yield the LCSC ID, KiCad library identifier and source file for each project symbol."""
    table = project / "sym-lib-table"
    for alias, kind, uri in parse_lib_table(table):
        if kind not in ("KiCad", "KiCad_Sym"):
            continue
        path = Path(resolve_uri(uri, project, table.parent))
        for name, part in list_symbols_kicad_lcsc_ids(path):
            yield part, f"{alias}:{name}", path


def project_symbol(project: Path, code: str, target: Path) -> tuple[str, Path] | None:
    """Prefer the configured library if the part exists in several libraries."""
    matches = [(ref, path) for part, ref, path in project_symbols(project) if part == code]
    preferred = [item for item in matches if item[1].resolve() == target.resolve()] or matches
    if len(preferred) > 1:
        raise ValueError(f"Multiple symbols match {code}. Select the correct library in Settings.")
    return preferred[0] if preferred else None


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
        from kipy import KiCad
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
            with KiCad(headless=True, kicad_token="", kicad_cli_path=self.get_kicad_cli_path(),
                       timeout_ms=self.timeout_ms) as temp:
                temp.create_document(str(root / "Stage.kicad_sch"), DocumentType.DOCTYPE_SCHEMATIC)
                temp.load_all_libraries(LT_SYMBOL)
                temp.wait_for_libraries(LT_SYMBOL, scope=LTS_PROJECT, timeout_s=10)
                # Force enumeration before lookup on builds returning LLS_INVALID during loading.
                if not any(str(item) == ref for item in temp.get_library_symbols([alias])):
                    raise RuntimeError(f"KiCad could not read {ref} from {path.name}.")
                symbol = temp.get_schematic().place_symbol_from_library(ref, position)
                symbol.proto.ClearField("path")
                return symbol

    def place(self, ref, path, document, code):
        from kipy.common_types import SheetPath
        from kipy.errors import ConnectionError as KiCadConnectionError
        from kipy.geometry import Vector2
        from kipy.proto.common.types.library_types_pb2 import LT_SYMBOL, LTS_PROJECT

        client = self.client
        sheet = client.get_schematic()
        if document.HasField("sheet_path"):
            sheet = sheet.for_sheet(SheetPath(document.sheet_path))
        alias = ref.split(":", 1)[0]
        loaded = any(row.nickname == alias for row in client.get_library_statuses(LT_SYMBOL, scope=LTS_PROJECT))
        if loaded:
            client.reload_library(LT_SYMBOL, LTS_PROJECT, [alias])
            client.wait_for_libraries(LT_SYMBOL, scope=LTS_PROJECT, timeout_s=10)
            loaded = any(str(item) == ref for item in client.get_library_symbols([alias]))
        x, y = placement_point(sheet.get_items())
        position = Vector2.from_xy_mm(x, y)
        staged = None if loaded else self._stage_symbol(ref, path, position)
        fields = client.get_library_symbol(ref, document).fields if loaded else staged.user_fields
        if not any(field.text.value.strip().upper() == code for field in fields):
            raise RuntimeError(f"KiCad's definition of {ref} does not match {code}. Reopen the project.")
        if self.check_project() != document:
            raise RuntimeError("The active sheet changed. Return to the intended sheet and click Place.")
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
        try:
            sheet.clear_selection()
            selected = sheet.add_to_selection([symbol])
            if any(item.id == symbol.id for item in selected):
                return message + " · Press M in the schematic to move"
        except Exception as exc:
            return f"{message} · Selection unavailable ({exc})"
        return message
