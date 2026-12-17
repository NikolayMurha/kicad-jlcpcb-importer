"""Project library operations shared by the wx and Qt windows."""

from __future__ import annotations

from pathlib import Path
import re
import os

from .helpers import PLUGIN_PATH, sanitize_lib_name
from .sym_lib_reader import imported_symbol_blocks, is_imported


def _model_names(content: str) -> set[str]:
    refs = re.findall(r'\(model\s+(?:"([^"]+)"|([^\s()]+))', content)
    return {Path((quoted or bare).replace("\\", "/")).name.lower() for quoted, bare in refs}


class ProjectTools:
    """Uses the host's project_path, settings and thread-safe log callback."""

    def _sync_shared_meta(self, changed_setting: str = ""):
        try:
            general = (self.settings.get("general", {}) or {})
            if str(general.get("library_scope", "project")).strip().lower() != "shared":
                self.log(f"Shared metadata sync skipped: scope={general.get('library_scope', 'project')!r}\n")
                return
            from .lib_paths import resolve_lib_root, resolve_library_base_name
            from .lib_tables import LibTablesManager
            from .shared_lib import (
                ensure_project_legacy_models_link,
                ensure_project_table_links,
                ensure_shared_meta,
            )

            shared_root, shared_uri_prefix = resolve_lib_root(general, Path(self.project_path))
            default_name = resolve_library_base_name(general, project_path=Path(self.project_path))
            override_name = str(general.get("lib_prefix") or "").strip() if changed_setting == "lib_prefix" else None
            self.log(
                "Shared metadata sync: "
                f"changed={changed_setting!r} root={shared_root} uri_prefix={shared_uri_prefix!r} "
                f"default_name={default_name!r} override_name={override_name!r}\n"
            )
            ensure_shared_meta(
                shared_root,
                default_name,
                log=self.log,
                override_library_name=override_name,
            )
            # Keep shared tables in sync and ensure project links exist immediately
            # when user switches to Shared mode (not only after import).
            LibTablesManager(shared_root, log=self.log).ensure_project_lib_tables(
                shared_root,
                use_project_relative=False,
                uri_prefix=shared_uri_prefix,
                lib_format=str(general.get("lib_format", "kicad")).strip().lower(),
            )
            ensure_project_table_links(
                Path(self.project_path),
                shared_root,
                log=self.log,
            )
            ensure_project_legacy_models_link(
                Path(self.project_path),
                shared_root / "3dmodels",
                log=self.log,
            )
        except Exception as exc:
            self.log(f"Shared metadata sync failed: {exc}\n")

    def _library_rename_pairs(self, lib_root: Path, old_name: str, new_name: str) -> list[tuple[Path, Path, str, str]]:
        grouped = False
        try:
            from .lib_paths import resolve_group_by_category
            grouped = resolve_group_by_category(self.settings.get("general", {}) or {}, default=False)
        except Exception:
            grouped = False

        pairs: list[tuple[Path, Path, str, str]] = []
        if grouped:
            prefix = f"{old_name}_"
            try:
                for item in sorted(lib_root.iterdir()):
                    if not item.name.startswith(prefix):
                        continue
                    target_name = f"{new_name}_{item.name[len(prefix):]}"
                    pairs.append((item, lib_root / target_name, item.name, target_name))
            except Exception:
                pass
        else:
            pairs.append((lib_root / old_name, lib_root / new_name, old_name, new_name))
            for suffix in (".elibz", ".kicad_sym", ".pretty"):
                pairs.append((lib_root / f"{old_name}{suffix}", lib_root / f"{new_name}{suffix}", old_name, new_name))

        return [(src, dst, old, new) for src, dst, old, new in pairs if src.exists() and not dst.exists()]

    def _find_previous_library_names(self, lib_root: Path, new_name: str) -> list[str]:
        names: list[str] = []
        seen: set[str] = set()

        def _add(name: str) -> None:
            clean = sanitize_lib_name(str(name or "").strip())
            if not clean or clean == new_name or clean in seen:
                return
            seen.add(clean)
            names.append(clean)

        try:
            from .sym_lib_reader import parse_lib_table, resolve_uri
            table_paths = [lib_root / "sym-lib-table", lib_root / "fp-lib-table"]
            project_table_paths = [
                Path(self.project_path) / "sym-lib-table",
                Path(self.project_path) / "fp-lib-table",
            ]
            for table_path in table_paths + project_table_paths:
                if not table_path.exists():
                    continue
                for _entry_name, _lib_type, uri in parse_lib_table(table_path):
                    resolved = Path(resolve_uri(uri, Path(self.project_path), table_dir=table_path.parent))
                    try:
                        resolved.relative_to(lib_root.resolve())
                    except Exception:
                        continue
                    stem = resolved.stem
                    if stem and not stem.startswith(new_name):
                        _add(stem)
                    parent_name = resolved.parent.name
                    if parent_name and parent_name != lib_root.name and not parent_name.startswith(new_name):
                        _add(parent_name)
        except Exception:
            pass

        try:
            for item in sorted(lib_root.iterdir()):
                if item.name.startswith(new_name):
                    continue
                if item.suffix in (".elibz", ".kicad_sym", ".pretty"):
                    _add(item.stem)
                elif item.is_dir():
                    if (item / f"{item.name}.elibz").exists() or (item / f"{item.name}.kicad_sym").exists() or (item / f"{item.name}.pretty").exists():
                        _add(item.name)
        except Exception:
            pass

        return names

    @staticmethod
    def _rewrite_symbol_library_footprint_refs(sym_path: Path, old_name: str, new_name: str) -> None:
        if not sym_path.exists() or not sym_path.is_file():
            return
        try:
            text = sym_path.read_text(encoding="utf-8", errors="replace")
            patched = text.replace(f'"{old_name}:', f'"{new_name}:')
            if patched != text:
                sym_path.write_text(patched, encoding="utf-8")
        except Exception:
            pass

    def _rename_library_artifact(self, src: Path, dst: Path, old_name: str, new_name: str) -> bool:
        try:
            src.rename(dst)
        except Exception as exc:
            self.log(f"Library rename failed: {src} -> {dst}: {exc}\n")
            return False

        if dst.is_dir():
            for suffix in (".elibz", ".kicad_sym", ".pretty"):
                old_child = dst / f"{old_name}{suffix}"
                new_child = dst / f"{new_name}{suffix}"
                if old_child.exists() and not new_child.exists():
                    try:
                        old_child.rename(new_child)
                    except Exception as exc:
                        self.log(f"Library child rename failed: {old_child} -> {new_child}: {exc}\n")
                if suffix == ".kicad_sym":
                    self._rewrite_symbol_library_footprint_refs(new_child, old_name, new_name)
        elif dst.suffix == ".kicad_sym":
            self._rewrite_symbol_library_footprint_refs(dst, old_name, new_name)

        self.log(f"Renamed library artifact: {src.name} -> {dst.name}\n")
        return True

    def _refresh_library_tables_after_rename(self, lib_root: Path) -> None:
        try:
            from .lib_paths import resolve_lib_root
            from .lib_tables import LibTablesManager

            general = self.settings.get("general", {}) or {}
            scope = str(general.get("library_scope", "project")).strip().lower()
            fmt = str(general.get("lib_format", "kicad")).strip().lower()
            if scope == "shared":
                _root, uri_prefix = resolve_lib_root(general, Path(self.project_path))
                manager = LibTablesManager(lib_root, log=self.log)
                manager.prune_invalid_table_paths(project_path=Path(self.project_path))
                manager.ensure_project_lib_tables(
                    lib_root,
                    use_project_relative=False,
                    uri_prefix=uri_prefix,
                    lib_format=fmt,
                )
            else:
                _root, uri_prefix = resolve_lib_root(general, Path(self.project_path))
                manager = LibTablesManager(Path(self.project_path), log=self.log)
                manager.prune_invalid_table_paths(project_path=Path(self.project_path))
                manager.ensure_project_lib_tables(lib_root, uri_prefix=uri_prefix, lib_format=fmt)
        except Exception as exc:
            self.log(f"Library table refresh after rename failed: {exc}\n")

    def _collect_reimport_rows(self, include_schematic: bool = False, *, quiet: bool = False) -> list[str]:
        """Collect unique LCSC IDs from previously imported libraries."""
        import zipfile
        import json as _json
        from .sym_lib_reader import get_connected_elibz_libs

        log = (lambda _: None) if quiet else self.log
        ids: list[str] = []
        seen: set[str] = set()
        project_path = Path(self.project_path)
        log(f"Re-import: scanning project path: {project_path}\n")

        def _add_lcsc(candidate: str) -> bool:
            lcsc_id = str(candidate or "").strip().upper()
            if not re.match(r"^C\d+$", lcsc_id):
                return False
            if lcsc_id in seen:
                return False
            seen.add(lcsc_id)
            ids.append(lcsc_id)
            return True

        # 1. EasyEDA Pro .elibz libraries — LCSC ID stored as product_code
        elibz_paths: dict = {}
        try:
            for alias, lib_path in get_connected_elibz_libs(project_path, include_user_tables=False):
                elibz_paths[str(lib_path)] = alias
        except Exception:
            pass
        try:
            for elibz_file in project_path.glob("*.elibz"):
                key = str(elibz_file)
                if key not in elibz_paths:
                    elibz_paths[key] = elibz_file.stem
        except Exception:
            pass

        log(f"Re-import: found {len(elibz_paths)} .elibz lib(s)\n")
        for lib_path_str, alias in elibz_paths.items():
            log(f"Re-import:   elibz: {lib_path_str}\n")
            try:
                with zipfile.ZipFile(lib_path_str, "r") as zf:
                    data = _json.loads(zf.read("device.json").decode("utf-8"))
                count_before = len(ids)
                for _uuid, dev in data.get("devices", {}).items():
                    _add_lcsc(str(dev.get("product_code") or "").strip())
                log(f"Re-import:   → {len(ids) - count_before} part(s) found\n")
            except Exception as exc:
                log(f"Re-import:   ERROR reading elibz: {exc}\n")

        # 2. KiCad .kicad_sym — scan only explicit project sym-lib-table entries.
        try:
            from .sym_lib_reader import parse_lib_table, resolve_uri
            table_files: list = []
            proj_tbl = project_path / "sym-lib-table"
            if proj_tbl.exists():
                table_files.append(proj_tbl)
                log(f"Re-import: project sym-lib-table: {proj_tbl}\n")
            else:
                log(f"Re-import: no project sym-lib-table at {proj_tbl}\n")

            kicad_seen: set = set()
            for tbl in table_files:
                entries = list(parse_lib_table(tbl))
                log(f"Re-import: {tbl.name} has {len(entries)} entries\n")
                for name, lib_type, uri in entries:
                    if lib_type not in ("KiCad", "KiCad_Sym") or name in kicad_seen:
                        continue
                    lib_path = Path(resolve_uri(uri, project_path, table_dir=tbl.parent))
                    log(f"Re-import:   kicad_sym [{name}]: {lib_path} exists={lib_path.exists()}\n")
                    if not lib_path.exists():
                        continue
                    kicad_seen.add(name)
                    try:
                        count_before = len(ids)
                        content = lib_path.read_text(encoding="utf-8", errors="replace")
                        # Common property names seen in generated symbols:
                        #   - "LCSC Part"
                        #   - "Supplier Part"
                        # plus LCSC links in Datasheet/URL fields.
                        patterns = [
                            r'\(property\s+"[^"]*LCSC[^"]*"\s+"(C\d+)"',
                            r'\(property\s+"[^"]*Supplier[^"]*Part[^"]*"\s+"(C\d+)"',
                            r'lcsc\.com/[^"\s]*_(C\d+)\.html',
                            r'lcsc\.com/[^"\s]*/(C\d+)\.html',
                        ]
                        for block in imported_symbol_blocks(content):
                            for pattern in patterns:
                                for m in re.finditer(pattern, block, flags=re.IGNORECASE):
                                    _add_lcsc(m.group(1))

                        added = len(ids) - count_before
                        if added:
                            log(f"Re-import:     → {added} symbol-linked LCSC ID(s) found\n")
                    except Exception as exc:
                        log(f"Re-import:   ERROR reading kicad_sym: {exc}\n")
        except Exception as exc:
            log(f"Re-import: kicad_sym scan error: {exc}\n")

        # 3. KiCad schematics — optional, because plain C123-like tokens can also
        # be component references. Keep this limited to supplier/LCSC fields.
        if include_schematic:
            schematic_patterns = [
                r'\(property\s+"[^"]*LCSC[^"]*"\s+"(C\d+)"',
                r'\(property\s+"[^"]*Supplier[^"]*Part[^"]*"\s+"(C\d+)"',
                r'lcsc\.com/[^"\s]*_(C\d+)\.html',
                r'lcsc\.com/[^"\s]*/(C\d+)\.html',
            ]
            try:
                schematic_files = sorted(project_path.rglob("*.kicad_sch"))
                log(f"Re-import: found {len(schematic_files)} schematic file(s)\n")
                for sch_path in schematic_files:
                    try:
                        count_before = len(ids)
                        content = sch_path.read_text(encoding="utf-8", errors="replace")
                        for pattern in schematic_patterns:
                            for m in re.finditer(pattern, content, flags=re.IGNORECASE):
                                _add_lcsc(m.group(1))
                        added = len(ids) - count_before
                        if added:
                            log(f"Re-import:   schematic {sch_path.name}: {added} LCSC ID(s) found\n")
                    except Exception as exc:
                        log(f"Re-import:   ERROR reading schematic {sch_path}: {exc}\n")
            except Exception as exc:
                log(f"Re-import: schematic scan error: {exc}\n")

        log(f"Re-import: total {len(ids)} part(s) collected\n")

        return ids

    # Only the Qt review dialog offers explicit selection of unmarked files.
    review_unmarked = False

    def cleanup_library(self, path, *, directory=False):
        """Group nested libraries by project folder and pair Foo.pretty with Foo.3dshapes."""
        from .lib_paths import resolve_lib_root

        project = Path(self.project_path)
        root, _ = resolve_lib_root(self.settings.get("general", {}), project)
        path = Path(path)
        if path.is_relative_to(root) and path != root:
            relative = path.relative_to(root)
            path = root / relative.parts[0] if directory or len(relative.parts) > 1 or path.suffix in (
                ".pretty", ".kicad_sym", ".3dshapes"
            ) else root
        if path.suffix in (".pretty", ".kicad_sym", ".3dshapes"):
            path = path.with_suffix("")
        return self.cleanup_key("library", path)

    def scan_library(self) -> dict:
        """Collect stats without deleting anything. Returns result dict."""
        locks = set(self.settings.get("cleanup_locks", []))
        library_locks = {key for key in locks if key.startswith("library:")}

        def excluded(path, *, directory=False):
            return bool(library_locks) and self.cleanup_library(path, directory=directory) in library_locks

        def walk_candidates(root):
            for folder, dirs, files in os.walk(root):
                folder = Path(folder)
                dirs[:] = [d for d in dirs if not excluded(folder / d, directory=True) and not (folder / d).is_symlink()]
                yield folder, dirs, files

        def _safe_resolve(path: Path) -> Path:
            try:
                return path.resolve()
            except Exception:
                return path

        def _is_within_any(path: Path, roots: list[Path]) -> bool:
            rp = _safe_resolve(path)
            for root in roots:
                rr = _safe_resolve(root)
                try:
                    if rp == rr or rr in rp.parents:
                        return True
                except Exception:
                    continue
            return False

        result = {
            "stale_sym_libs": [],   # (name, path) missing sym-lib-table entries
            "stale_fp_libs": [],    # (name, path) missing fp-lib-table entries
            "orphan_fps": [],       # Path objects — .kicad_mod not referenced by any symbol
            "orphan_models": [],    # Path objects — 3D models not referenced by any footprint
            "managed_fp_roots": [],
            "managed_model_roots": [],
            "scan_fp_dirs": [],
            "model_users": {},
            "errors": [],
        }
        project_path = Path(self.project_path)
        general = (self.settings.get("general", {}) or {})
        scope = str(general.get("library_scope", "project")).strip().lower()
        project_fp_dirs: list[Path] = []

        # Resolve cleanup roots once and keep scan strictly inside them.
        # This prevents deleting footprints from unrelated/global libraries.
        try:
            from .lib_paths import resolve_lib_root
            from .platform_support import resolve_system_library_root

            if scope == "system":
                base_path = resolve_system_library_root(PLUGIN_PATH)
                plugin_folder = Path(PLUGIN_PATH).resolve().name
                result["managed_fp_roots"] = [
                    str(_safe_resolve(base_path / "footprints" / plugin_folder))
                ]
                result["managed_model_roots"] = [
                    str(_safe_resolve(base_path / "3dmodels" / plugin_folder))
                ]
            else:
                lib_root, _ = resolve_lib_root(general, project_path)
                root = _safe_resolve(lib_root)
                result["managed_fp_roots"] = [str(root)]
                result["managed_model_roots"] = [str(root)]
        except Exception as exc:
            result["errors"].append(f"cleanup root resolve: {exc}")

        # ── Step 1: stale lib-table entries ──
        try:
            from .lib_paths import resolve_lib_root

            table_roots: set[Path] = {project_path}
            if scope in ("project", "shared"):
                try:
                    lib_root, _ = resolve_lib_root(general, project_path)
                    table_roots.add(_safe_resolve(lib_root))
                except Exception:
                    pass

            def _collect_stale(tbl_path):
                from .lib_tables import LibTablesManager
                mgr = LibTablesManager(tbl_path.parent)
                for _, _, block in mgr._iter_lib_blocks(mgr._read(tbl_path)):
                    fields = mgr._parse_lib_fields(block)
                    if fields:
                        name, _, uri = fields
                        path = mgr._resolved_uri_path(uri, tbl_path.parent, project_path)
                        if path is not None and not excluded(path) and not path.exists():
                            yield name, str(path)

            seen_sym: set = set()
            for tbl in {r / "sym-lib-table" for r in table_roots}:
                if tbl.exists():
                    for entry in _collect_stale(tbl):
                        if entry not in seen_sym:
                            seen_sym.add(entry)
                            result["stale_sym_libs"].append(entry)

            seen_fp: set = set()
            for tbl in {r / "fp-lib-table" for r in table_roots}:
                if tbl.exists():
                    for entry in _collect_stale(tbl):
                        if entry not in seen_fp:
                            seen_fp.add(entry)
                            result["stale_fp_libs"].append(entry)

        except Exception as exc:
            result["errors"].append(f"lib-table scan: {exc}")

        # A shared/system library may be referenced by projects that are not
        # discoverable from the current KiCad process. Without a complete
        # cross-project reference index, deleting its files cannot be proven
        # safe. Limit destructive orphan cleanup to project-owned libraries.
        if scope != "project":
            result["errors"].append(
                f"orphan file cleanup skipped for {scope} scope; only stale "
                "current-project lib-table entries are eligible"
            )
            return result

        # ── Step 2: orphan footprints ──
        try:
            from .sym_lib_reader import get_connected_sym_libs, parse_lib_table, resolve_uri
            # Collect footprint names referenced by project/builtin symbols only.
            sym_fps: set = set()
            for _alias, sym_path in get_connected_sym_libs(project_path, include_user_tables=False):
                try:
                    content = sym_path.read_text(encoding="utf-8", errors="replace")
                    for m in re.finditer(r'\(property\s+"Footprint"\s+"([^"]+)"', content):
                        fp_ref = m.group(1).strip()
                        if ":" in fp_ref:
                            sym_fps.add(fp_ref.split(":", 1)[1])
                except Exception:
                    pass

            managed_fp_roots = [Path(p) for p in (result.get("managed_fp_roots") or [])]
            fp_dirs_set: set[Path] = set()
            aliases = set()
            skipped_external = 0

            # Read project/shared fp tables and keep only libs under managed roots.
            table_candidates = [project_path / "fp-lib-table"]
            if scope == "shared":
                for root in managed_fp_roots:
                    table_candidates.append(root / "fp-lib-table")

            for fp_tbl in table_candidates:
                if not fp_tbl.exists():
                    continue
                for _name, lib_type, uri in parse_lib_table(fp_tbl):
                    if lib_type not in ("KiCad", "KiCad_Fp"):
                        continue
                    p = Path(resolve_uri(uri, project_path, table_dir=fp_tbl.parent))
                    aliases.add(_name)
                    if excluded(p, directory=True) or not p.is_dir():
                        continue
                    rp = _safe_resolve(p)
                    if not _is_within_any(rp, managed_fp_roots):
                        skipped_external += 1
                        continue
                    fp_dirs_set.add(rp)

            # Also include all local managed *.pretty directories.
            for root in managed_fp_roots:
                rr = _safe_resolve(root)
                if not rr.is_dir():
                    continue
                for folder, dirs, _ in walk_candidates(rr):
                    fp_dirs_set.update(folder / d for d in dirs if d.endswith(".pretty"))

            project_fp_dirs = sorted(fp_dirs_set)
            result["scan_fp_dirs"] = [p.as_posix() for p in project_fp_dirs]
            if skipped_external:
                result["errors"].append(
                    f"footprint scan: skipped {skipped_external} external fp-lib-table entr{('y' if skipped_external == 1 else 'ies')}"
                )

            # Also protect footprints that are placed on PCBs or schematics
            # even if the symbol library definition no longer references them
            # (e.g. after reimport changed the symbol's footprint property).
            try:
                lib_aliases = aliases
                for fp_dir in project_fp_dirs:
                    stem = fp_dir.name
                    lib_aliases.add(stem[:-len(".pretty")] if stem.endswith(".pretty") else stem)
                pcb_scan_roots: list[Path] = []
                if scope == "shared":
                    for root in managed_fp_roots:
                        parent = _safe_resolve(root).parent
                        if parent.is_dir():
                            pcb_scan_roots.append(parent)
                else:
                    pcb_scan_roots.append(project_path)
                for scan_root in pcb_scan_roots:
                    for pcb_file in scan_root.rglob("*.kicad_pcb"):
                        try:
                            content = pcb_file.read_text(encoding="utf-8", errors="replace")
                            for m in re.finditer(r'\(footprint\s+"([^"]+)"', content):
                                fp_ref = m.group(1).strip()
                                if ":" in fp_ref:
                                    lib_alias, fp_name = fp_ref.split(":", 1)
                                    if lib_alias in lib_aliases:
                                        sym_fps.add(fp_name)
                        except Exception:
                            pass
                    for sch_file in scan_root.rglob("*.kicad_sch"):
                        try:
                            content = sch_file.read_text(encoding="utf-8", errors="replace")
                            for m in re.finditer(r'\(property\s+"Footprint"\s+"([^"]+)"', content):
                                fp_ref = m.group(1).strip()
                                if ":" in fp_ref:
                                    lib_alias, fp_name = fp_ref.split(":", 1)
                                    if lib_alias in lib_aliases:
                                        sym_fps.add(fp_name)
                        except Exception:
                            pass
            except Exception:
                pass

            for fp_dir in project_fp_dirs:
                if excluded(fp_dir, directory=True):
                    continue
                for mod in fp_dir.glob("*.kicad_mod"):
                    if mod.stem in sym_fps or mod.is_symlink() or not _is_within_any(mod, managed_fp_roots):
                        continue
                    if self.review_unmarked or is_imported(mod.read_text(encoding="utf-8")):
                        result["orphan_fps"].append(mod)
        except Exception as exc:
            result["errors"].append(f"footprint scan: {exc}")

        # ── Step 3: orphan 3D models ──
        try:
            model_extensions = {".step", ".stp", ".wrl", ".stl"}
            managed_model_roots = [Path(p) for p in (result.get("managed_model_roots") or [])]
            orphan_fp_paths = {_safe_resolve(p) for p in result["orphan_fps"]}
            # Include retained footprints even in nested, unregistered libraries.
            referenced_models: set = set()
            for root in result["managed_fp_roots"]:
                for mod in Path(root).rglob("*.kicad_mod"):
                    names = _model_names(mod.read_text(encoding="utf-8"))
                    if mod.resolve() in orphan_fp_paths and not mod.is_symlink():
                        for name in names:
                            result["model_users"].setdefault(name, []).append(mod.resolve())
                    else:
                        referenced_models.update(names)
            # Also scan PCB files for models referenced by placed footprints.
            # PCB footprint instances embed model paths directly and may reference
            # models that have no corresponding .kicad_mod template (e.g. after
            # a reimport changed the footprint name but the PCB was not updated yet).
            try:
                pcb_model_roots: list[Path] = []
                if scope == "shared":
                    for root in managed_model_roots:
                        parent = _safe_resolve(root).parent
                        if parent.is_dir():
                            pcb_model_roots.append(parent)
                else:
                    pcb_model_roots.append(project_path)
                for scan_root in pcb_model_roots:
                    for pcb_file in scan_root.rglob("*.kicad_pcb"):
                        try:
                            content = pcb_file.read_text(encoding="utf-8", errors="replace")
                            referenced_models.update(_model_names(content))
                        except Exception:
                            pass
            except Exception:
                pass
            for root in managed_model_roots:
                for folder, _, files in walk_candidates(root):
                    for name in files:
                        model_file = folder / name
                        if (model_file.suffix.lower() in model_extensions and not model_file.is_symlink()
                                and name.lower() not in referenced_models and not excluded(model_file)):
                            result["orphan_models"].append(model_file)
        except Exception as exc:
            result["errors"].append(f"3D model scan: {exc}")

        # Deduplicate by resolved path so counts match preview and deletion list.
        try:
            uniq_fp: dict[str, Path] = {}
            for p in result["orphan_fps"]:
                rp = _safe_resolve(Path(p))
                uniq_fp[str(rp)] = rp
            result["orphan_fps"] = list(uniq_fp.values())
        except Exception:
            pass
        try:
            uniq_models: dict[str, Path] = {}
            for p in result["orphan_models"]:
                rp = _safe_resolve(Path(p))
                uniq_models[str(rp)] = rp
            result["orphan_models"] = list(uniq_models.values())
        except Exception:
            pass

        return result

    def cleanup_key(self, group, item):
        """Use project-relative identities so locks survive moving a project."""
        name, path = item if group.startswith("stale_") else ("", item)
        path = Path(path)
        if path.is_relative_to(self.project_path):
            path = path.relative_to(self.project_path)
        return f"{group}:{len(name)}:{name}:{path.as_posix()}"

    def selected_cleanup(self, stats, selected=None):
        locked = set(self.settings.get("cleanup_locks", []))
        filtered = stats.copy()
        for group in ("orphan_fps", "orphan_models", "stale_sym_libs", "stale_fp_libs"):
            filtered[group] = []
            for item in stats[group]:
                key = self.cleanup_key(group, item)
                path = item[1] if group.startswith("stale_") else item
                if key not in locked and self.cleanup_library(path) not in locked and (selected is None or key in selected):
                    filtered[group].append(item)
        deleting = set(filtered["orphan_fps"])
        filtered["orphan_models"] = [
            path for path in filtered["orphan_models"]
            if all(fp in deleting for fp in stats.get("model_users", {}).get(path.name.lower(), []))
        ]
        return filtered

    def clean_library(self, stats: dict):
        """Apply the reviewed subset and respect persistent project locks."""
        stats = self.selected_cleanup(stats)
        project_path = Path(self.project_path)
        managed_fp_roots = [Path(p) for p in (stats.get("managed_fp_roots") or [])]
        managed_model_roots = [Path(p) for p in (stats.get("managed_model_roots") or [])]
        removed_sym_entries = 0
        removed_fp_entries = 0
        deleted_fp = 0
        deleted_3d = 0
        skipped_fp = 0
        skipped_3d = 0
        clean_errors = 0

        def _safe_resolve(path: Path) -> Path:
            try:
                return path.resolve()
            except Exception:
                return path

        def _is_within_any(path: Path, roots: list[Path]) -> bool:
            rp = _safe_resolve(path)
            for root in roots:
                rr = _safe_resolve(root)
                try:
                    if rp == rr or rr in rp.parents:
                        return True
                except Exception:
                    continue
            return False

        # Prune lib-table entries (project + shared lib_root)
        if stats["stale_sym_libs"] or stats["stale_fp_libs"]:
            try:
                from .lib_tables import LibTablesManager
                from .lib_paths import resolve_lib_root
                general = (self.settings.get("general", {}) or {})
                scope = str(general.get("library_scope", "project")).strip().lower()
                table_roots: set[Path] = {project_path}
                if scope in ("project", "shared"):
                    try:
                        lib_root, _ = resolve_lib_root(general, project_path)
                        table_roots.add(lib_root)
                    except Exception:
                        pass
                total_sym, total_fp = 0, 0
                for root in table_roots:
                    mgr = LibTablesManager(root, log=self.log)
                    s, f = mgr.prune_invalid_table_paths(
                        project_path=project_path,
                        symbols={(name, Path(path).resolve()) for name, path in stats["stale_sym_libs"]},
                        footprints={(name, Path(path).resolve()) for name, path in stats["stale_fp_libs"]},
                    )
                    total_sym += s
                    total_fp += f
                removed_sym_entries = total_sym
                removed_fp_entries = total_fp
                self.log(f"Clean Library: removed {total_sym} stale symbol lib(s), {total_fp} stale footprint lib(s)\n")
            except Exception as exc:
                clean_errors += 1
                self.log(f"Clean Library: lib-table prune error: {exc}\n")

        # A model can only be removed after all of its referencing footprints were deleted.
        removed_paths = set()
        for mod in stats["orphan_fps"]:
            if not _is_within_any(mod, managed_fp_roots):
                skipped_fp += 1
                self.log(
                    f"Clean Library: skipped footprint outside managed roots: {_safe_resolve(mod)}\n"
                )
                continue
            try:
                if mod.is_symlink() or (not self.review_unmarked and not is_imported(mod.read_text(encoding="utf-8"))):
                    skipped_fp += 1
                    continue
                mod.unlink()
                removed_paths.add(mod)
                deleted_fp += 1
                self.log(f"Clean Library: deleted footprint {mod.name}\n")
            except Exception as exc:
                clean_errors += 1
                self.log(f"Clean Library: could not delete {mod.name}: {exc}\n")

        # Delete orphan 3D models
        for model_file in stats["orphan_models"]:
            users = stats.get("model_users", {}).get(model_file.name.lower(), [])
            if model_file.is_symlink() or any(mod not in removed_paths for mod in users):
                skipped_3d += 1
                continue
            if not _is_within_any(model_file, managed_model_roots):
                skipped_3d += 1
                self.log(
                    f"Clean Library: skipped 3D model outside managed roots: {_safe_resolve(model_file)}\n"
                )
                continue
            try:
                model_file.unlink()
                deleted_3d += 1
                self.log(f"Clean Library: deleted 3D model {model_file.name}\n")
            except Exception as exc:
                clean_errors += 1
                self.log(f"Clean Library: could not delete {model_file.name}: {exc}\n")

        self.log("Clean Library: done.\n")
        summary = (
            "Clean Library completed.\n\n"
            f"Removed stale entries: {removed_sym_entries} symbol, {removed_fp_entries} footprint\n"
            f"Deleted files: {deleted_fp} footprint, {deleted_3d} 3D model"
        )
        if skipped_fp or skipped_3d:
            summary += f"\nSkipped (protected or outside managed roots): {skipped_fp} footprint, {skipped_3d} 3D model"
        if clean_errors:
            summary += f"\nErrors: {clean_errors} (see console log)"
        return summary, clean_errors
