"""Built-in EasyEDA Pro to KiCad import orchestrator for LCSC parts."""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Tuple
import zipfile
from ...core.elibz_native import load_elibz_payload, pick_device

from ...core.helpers import PLUGIN_PATH, sanitize_lib_name, as_bool
from ...core.lib_paths import resolve_lib_root, resolve_library_base_name, resolve_target_library_name
from ...core.platform_support import resolve_system_library_root
from ...core.lib_tables import LibTablesManager
from ...core.shared_lib import (
    ensure_project_legacy_models_link,
    ensure_project_table_links,
    ensure_shared_meta,
)
from .component_loader import CadDataUnavailableError, ComponentLoader, getUuidFirstPart


class EasyedaProImporter:
    """Importer backed by the bundled EasyEDA Pro (.elibz) converter."""

    def __init__(
        self,
        project_path: Path | str,
        python_exe: str,
        parent_window: Optional[object] = None,
        scope: str = "project",
    ) -> None:
        self.project_path = Path(project_path)
        self.python_exe = python_exe
        # support both names for clarity
        self.parent_window = parent_window
        self.scope = str(scope).lower()
        self.last_error: Optional[Exception] = None
        self.last_artifacts = {
            "symbol": False,
            "footprint": False,
            "model_3d": False,
        }

    def _compute_outputs(self) -> Tuple[Path, Path, Path, str, Path]:

        # Resolve generation settings from parent (with defaults)
        try:
            settings = getattr(self.parent_window, "settings", {}) or {}
            general = settings.get("general", {}) or {}
        except Exception:
            general = {}
        target_output_name = resolve_target_library_name(
            general,
            "",
            sanitize=sanitize_lib_name,
            project_path=self.project_path,
        )

        if self.is_system_scope:
            base_path = resolve_system_library_root(PLUGIN_PATH)

            plugin_folder = Path(PLUGIN_PATH).resolve().name
            symbols_path = base_path / "symbols" / plugin_folder
            footprints_path = base_path / "footprints" / plugin_folder
            models_3d_path = base_path / "3dmodels" / plugin_folder

            for folder in ("symbols", "footprints", "3dmodels"):
                (base_path / folder / plugin_folder).mkdir(parents=True, exist_ok=True)
            lib_root = base_path / "symbols" / plugin_folder

        else:
            lib_root, _ = resolve_lib_root(general, self.project_path)
            lib_root.mkdir(parents=True, exist_ok=True)
            lib_artifacts_root = lib_root / target_output_name
            lib_artifacts_root.mkdir(parents=True, exist_ok=True)
            symbols_path = footprints_path = lib_artifacts_root
            models_3d_path = lib_artifacts_root / "3dmodels"

        return symbols_path, footprints_path, models_3d_path, target_output_name, lib_root

    def _component_loader_progress(self, current: int, total: int) -> None:
        """Bridge progress updates into the UI gauge when available."""
        try:
            if self.parent_window is not None:
                # Batch import drives gauge by item count (20/40/60/...).
                # Suppress per-item loader progress to avoid jitter.
                if bool(getattr(self.parent_window, "_batch_import_running", False)):
                    return
                gauge = getattr(self.parent_window, "gauge", None)
                if gauge is not None:
                    import wx
                    wx.CallAfter(gauge.SetRange, max(1, int(total)))
                    wx.CallAfter(gauge.SetValue, int(current))
        except Exception:
            # Keep progress best-effort; ignore UI errors
            pass

    def import_part(
        self,
        lcsc_id: str,
        output_elibz_path: Optional[Path | str] = None,
        update_tables: bool = True,
        log_saved_path: bool = True,
        skip_models: bool = False,
    ) -> Tuple[bool, Path]:
        self.last_error = None
        self.last_artifacts = {
            "symbol": False,
            "footprint": False,
            "model_3d": False,
        }
        symbols_path, _footprints_path, models_3d_path, target_name, lib_root = self._compute_outputs()
        target_path = symbols_path
        elibz_path = target_path / f"{target_name}.elibz"
        if output_elibz_path is not None:
            elibz_path = Path(output_elibz_path)
            if elibz_path.suffix.lower() != ".elibz":
                elibz_path = elibz_path.with_suffix(".elibz")
            target_path = elibz_path.parent
            target_name = elibz_path.stem

        try:
            self.log(f"Launching ComponentLoader for {lcsc_id} into {target_path}\n")
            try:
                general = (getattr(self.parent_window, "settings", {}) or {}).get("general", {}) or {}
            except Exception:
                general = {}
            debug_log = as_bool(general.get("debug_log"), False)
            loader = ComponentLoader(
                kiprjmod=str(self.project_path),
                target_path=str(target_path),
                target_name=target_name,
                progress=self._component_loader_progress,
                models_dir=str(models_3d_path),
                debug_log=debug_log,
            )
            loader.downloadAll([lcsc_id], skip_models=skip_models)
            if not elibz_path.is_file():
                raise RuntimeError(
                    f"ComponentLoader completed without creating {elibz_path.name}"
                )
            if update_tables and (not self.is_system_scope):
                try:
                    general = (getattr(self.parent_window, "settings", {}) or {}).get("general", {}) or {}
                    if self.is_shared_scope:
                        default_name = resolve_library_base_name(
                            general,
                            project_path=self.project_path,
                        )
                        _shared_root, shared_uri_prefix = resolve_lib_root(general, self.project_path)
                        ensure_shared_meta(lib_root, default_name, log=self.log)
                        LibTablesManager(lib_root, log=self.log).ensure_project_lib_tables(
                            lib_root,
                            use_project_relative=False,
                            uri_prefix=shared_uri_prefix,
                            lib_format="easyeda_pro",
                        )
                        ensure_project_table_links(self.project_path, lib_root, log=self.log)
                    else:
                        _, uri_prefix = resolve_lib_root(general, self.project_path)
                        LibTablesManager(self.project_path, log=self.log).ensure_project_lib_tables(
                            lib_root,
                            uri_prefix=uri_prefix,
                            lib_format="easyeda_pro",
                        )
                    ensure_project_legacy_models_link(
                        self.project_path,
                        models_3d_path,
                        log=self.log,
                    )
                except Exception as exc:
                    self.log(f"Library table update failed: {exc}\n")
            if log_saved_path:
                self.log(f"ComponentLoader saved library: {elibz_path}\n")
            self.last_artifacts = self._detect_import_artifacts(
                lcsc_id=lcsc_id,
                elibz_path=elibz_path,
                models_dir=models_3d_path,
            )
            return True, elibz_path
        except CadDataUnavailableError as exc:
            self.last_error = exc
            self.log(f"No EasyEDA CAD data for {lcsc_id}: {exc}\n")
            return False, elibz_path
        except Exception as exc:
            self.last_error = exc
            self.log(f"ComponentLoader import failed: {exc}\n")
            return False, elibz_path

    @staticmethod
    def _detect_import_artifacts(
        lcsc_id: str,
        elibz_path: Path,
        models_dir: Path,
    ) -> dict[str, bool]:
        """Report artifacts actually present for one device in an ELIBZ library."""

        result = {"symbol": False, "footprint": False, "model_3d": False}
        try:
            payload = load_elibz_payload(elibz_path)
            device = pick_device(payload, lcsc_id=lcsc_id)
            if not device:
                return result
            attrs = device.get("attributes", {}) or {}
            symbol_uuid = str(getUuidFirstPart(attrs.get("Symbol")) or "").strip()
            footprint_uuid = str(getUuidFirstPart(attrs.get("Footprint")) or "").strip()
            with zipfile.ZipFile(elibz_path, "r") as archive:
                names = set(archive.namelist())
            result["symbol"] = bool(
                symbol_uuid and f"SYMBOL/{symbol_uuid}.esym" in names
            )
            result["footprint"] = bool(
                footprint_uuid and f"FOOTPRINT/{footprint_uuid}.efoo" in names
            )
            model_title = str(attrs.get("3D Model Title") or "").strip()
            result["model_3d"] = bool(
                model_title and (models_dir / f"{model_title}.step").is_file()
            )
        except Exception:
            # Artifact reporting must never turn an otherwise successful import
            # into a failure.
            pass
        return result

    @property
    def is_system_scope(self) -> bool:
        return self.scope == "system"

    @property
    def is_shared_scope(self) -> bool:
        return self.scope == "shared"

    def log(self, msg: str) -> None:
        try:
            if self.parent_window is not None:
                self.parent_window.log(msg)
        except Exception as e:
            try:
                print(f"UI log dispatch failed: {e}. Message: {msg}")
            except Exception:
                # Last resort: swallow
                ...
