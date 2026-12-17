"""Read symbols and footprint links without a UI dependency."""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional, Tuple

from .helpers import sanitize_lib_name
from .lib_paths import resolve_group_by_category, resolve_lib_root, resolve_library_base_name
from .sym_lib_reader import list_symbols_elibz_meta, list_symbols_kicad_meta


class LibraryBrowser:
    def _general_settings(self) -> dict:
        settings = getattr(self.parent, "settings", {}) or {}
        return settings.get("general", {}) or {}

    def _current_lib_root(self) -> Optional[Path]:
        try:
            lib_dir, _uri_prefix = resolve_lib_root(
                self._general_settings(),
                Path(self.parent.project_path),
            )
            return lib_dir.resolve()
        except Exception:
            return None

    def _is_current_library_path(self, path: Path) -> bool:
        root = self._current_lib_root()
        if root is None:
            return False
        try:
            p = path.resolve()
        except Exception:
            p = path
        try:
            return p == root or root in p.parents
        except Exception:
            return False

    def _category_hint_from_source(self, src_path: Path) -> str:
        raw = sanitize_lib_name(src_path.stem or "Misc")
        general = self._general_settings()
        if not resolve_group_by_category(general, default=False):
            return raw

        base = sanitize_lib_name(
            resolve_library_base_name(
                general,
                project_path=Path(self.parent.project_path),
            )
        )
        prefix = f"{base}_"
        if raw.startswith(prefix):
            trimmed = sanitize_lib_name(raw[len(prefix):])
            return trimmed or "Misc"
        if raw == base:
            return "Misc"
        return raw

    @staticmethod
    def _to_yes_no(value: bool) -> str:
        return "yes" if value else "no"

    def _list_symbols(self, path: Path) -> List[Tuple[str, str, str, str]]:
        if path.suffix.lower() == ".elibz":
            return self._list_symbols_elibz_with_links(path)
        return self._list_symbols_kicad_with_links(path)

    def _list_symbols_kicad_with_links(self, path: Path) -> List[Tuple[str, str, str, str]]:
        rows: List[Tuple[str, str, str, str]] = []
        src_fp_libs = self._source_fp_libs(path)
        for name, desc, fp_ref in list_symbols_kicad_meta(path):
            fp_exists = False
            has_3d = False
            if fp_ref and ":" in fp_ref:
                fp_mod = self._resolve_footprint_mod_path(fp_ref, src_fp_libs)
                if fp_mod is not None:
                    fp_exists = True
                    has_3d = self._footprint_has_3d(fp_mod)
            rows.append((name, desc, self._to_yes_no(fp_exists), self._to_yes_no(has_3d if fp_exists else False)))
        return rows

    def _list_symbols_elibz_with_links(self, path: Path) -> List[Tuple[str, str, str, str]]:
        rows: List[Tuple[str, str, str, str]] = []
        for name, desc, fp, has_3d in list_symbols_elibz_meta(path):
            fp_exists = bool(fp)
            rows.append((name, desc, self._to_yes_no(fp_exists), self._to_yes_no(has_3d if fp_exists else False)))
        return rows

    def _list_footprints(self, path: Path) -> List[Tuple[str, str, str, str]]:
        if not path.is_dir():
            return []
        out: List[Tuple[str, str, str, str]] = []
        for mod in sorted(path.glob("*.kicad_mod")):
            desc = ""
            try:
                text = mod.read_text(encoding="utf-8", errors="replace")
                m = re.search(r'\(descr\s+"([^"]*)"', text)
                if m:
                    desc = m.group(1).strip()
            except Exception:
                pass
            out.append((mod.stem, desc, "yes", self._to_yes_no(self._footprint_has_3d(mod))))
        return out

    def _resolve_footprint_mod_path(
        self,
        fp_ref: str,
        src_fp_libs: List[Tuple[str, Path]],
    ) -> Optional[Path]:
        if ":" not in fp_ref:
            return None
        lib_name, fp_name = fp_ref.split(":", 1)
        for alias, pretty in src_fp_libs:
            if alias != lib_name:
                continue
            mod = pretty / f"{fp_name}.kicad_mod"
            if mod.exists():
                return mod
        return None

    def _footprint_has_3d(self, kicad_mod: Path) -> bool:
        key = str(kicad_mod.resolve())
        if key in self._fp_model_cache:
            return self._fp_model_cache[key]
        has_3d = False
        try:
            content = kicad_mod.read_text(encoding="utf-8", errors="replace")
            has_3d = bool(re.search(r'\(model\s+"[^"]+"', content))
        except Exception:
            has_3d = False
        self._fp_model_cache[key] = has_3d
        return has_3d

    def _source_fp_libs(self, src_sym_path: Path) -> List[Tuple[str, Path]]:
        libs = list(self._fp_libs)
        if src_sym_path.suffix.lower() == ".kicad_sym":
            sibling = src_sym_path.with_suffix(".pretty")
            if sibling.is_dir():
                alias = src_sym_path.stem
                if not any(name == alias and p.resolve() == sibling.resolve() for name, p in libs):
                    libs.append((alias, sibling))
        return libs
