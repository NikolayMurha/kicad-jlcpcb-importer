# JLCPCB Importer QT for KiCad

<!-- markdownlint-disable MD013 -->

Search the JLCPCB parts catalog by LCSC code, manufacturer part number or
description. Check the package, datasheet and photos, then import the symbol,
footprint and available 3D model into your KiCad project.

## 🇺🇦 Stand with Ukraine

We condemn Russia’s invasion of Ukraine and support Ukraine’s sovereignty
and territorial integrity. You can support Ukraine through [UNITED24](https://u24.gov.ua/donate/).

## Qt 6 beta

**Beta 4 fixes symbol lookup in multiline KiCad library tables.** The PySide6 and QML interface runs
[as a KiCad IPC plugin](#use-the-qt-plugin-in-kicad-10) or
[as a standalone window](#run-the-standalone-app). The existing
[Classic plugin](https://github.com/NikolayMurha/kicad-jlcpcb-importer/tree/main)
uses wxPython. Classic and Qt have separate PCM packages and can run side by side.

![Dark theme with seven catalog results, an STM32F103C8T6 selected and its photos and specifications in the component panel](docs/qt6/search.png)

## Use the QT plugin in KiCad 10

### Install the beta ZIP

Download the **JLCPCB-Importer-QT** ZIP from the
[Qt beta release](https://github.com/NikolayMurha/kicad-jlcpcb-importer/releases/tag/qt6-2026.12.21-beta.4).
Extract the included `kicad-jlcpcb-importer-QT` folder into the KiCad 10
plugins directory for your platform.

- macOS — `~/Documents/KiCad/10.0/plugins`
- Linux — `~/.local/share/kicad/10.0/plugins`
- Windows — `%APPDATA%\kicad\10.0\plugins`

Check that `kicad-jlcpcb-importer-QT/plugin.json` sits directly under
the plugins directory. If you already use the development symlink,
keep only one copy of the Qt plugin. Classic can stay installed.

Enable the IPC API in **Preferences → Preferences → Plugins** and restart
KiCad. Allow it to install dependencies, open a board or a schematic in KiCad 10.0.9 and select
**Tools → External Plugins → JLCPCB Importer QT**. This beta shares
project files with Classic. Back up the project before using cleanup
and finish each import before switching between plugins.

### Run from a development checkout

1. Keep a checkout of this branch in a permanent location. The
   [KiCad 10.0 launcher](qt-plugin-10/) shares the [Qt launcher](qt-plugin/)
   and [application code](src/) with KiCad 10.99.
2. Enable the IPC API in **Preferences → Preferences → Plugins**.
3. From the checkout root, link **only** `qt-plugin-10` into KiCad 10.0's IPC plugins
   directory. Choose the command for your platform below.
4. Restart KiCad and allow it to set up the QT plugin's
   [Python dependencies](qt-plugin-10/requirements.txt). Open a board or
   schematic and click **JLCPCB Importer QT** on the toolbar.

In KiCad 10.0.9, both editors open the same search and import interface.
The Schematic Editor action uses the project manager's active directory
even when the PCB is closed. If the editor is running on its own and
KiCad cannot supply the directory, choose the project's `.kicad_pro` file
or its root `.kicad_sch` file. **Import** writes to the libraries and leaves
the schematic unchanged. Use KiCad's **Add Symbol** tool to place the part.
Finish an import in one window before starting another.

### macOS

```sh
plugins="$HOME/Documents/KiCad/10.0/plugins"
mkdir -p "$plugins"
ln -s "$PWD/qt-plugin-10" "$plugins/kicad-jlcpcb-importer-QT"
```

### Linux

```sh
plugins="$HOME/.local/share/kicad/10.0/plugins"
mkdir -p "$plugins"
ln -s "$PWD/qt-plugin-10" "$plugins/kicad-jlcpcb-importer-QT"
```

### Windows PowerShell

```powershell
$plugins = Join-Path $env:APPDATA 'kicad\10.0\plugins'
New-Item -ItemType Directory -Force -Path $plugins
New-Item -ItemType Junction -Path (Join-Path $plugins 'kicad-jlcpcb-importer-QT') -Target (Resolve-Path '.\qt-plugin-10').Path
```

If the KiCad 10.0 link still points to `qt-plugin`, retarget it to `qt-plugin-10`.
Reopen the QT window after Python or QML edits. Restart KiCad after changes
to the plugin manifest or dependencies.

### Place symbols in the Schematic Editor (development checkout)

For KiCad 11 RC1 or 10.99, link `qt-plugin` under `11.0/plugins` or `10.99/plugins`, respectively, to enable both the
PCB and schematic actions. Allow KiCad to install the pinned
`kicad-python-nightly` dependency. This feature is not in the beta ZIP above.

1. Open a saved project in the Schematic Editor and launch **JLCPCB Importer QT**.
2. Use a project or shared library with **KiCad** output. Click **Import & Place**
   on a single result, or **Place** for an existing symbol.
3. The importer minimizes after insertion. Press **M** to move the selected
   symbol to its final position. Check connections and annotate any reference
   ending in `?` before updating the PCB.

To place a symbol near your work, select one or more objects in KiCad first.
The importer finds the nearest clear 50 mil grid point to the center of the
selection, or to the active sheet center if nothing is selected. It leaves the
view and zoom unchanged. Clearance is estimated from anchors, pins, wires and
sheet rectangles. Check for overlapping graphics and labels. If the editor has not loaded a new
library yet, the importer reads the definition using a temporary headless
KiCad instance. Reopen the project to refresh the library browser if needed.
KiCad handles undo and saving. Batch import, the PCB Editor and standalone
mode continue to import files without placing symbols.

## Run the standalone app

Use a Python environment with SQLite FTS5 and the trigram tokenizer. Run these
commands from the checkout root, replacing `./my-project` with an existing
project directory. On Windows, use `python` if that is your interpreter name.

```sh
python3 -m pip install -r requirements-qt6.txt
python3 -m src.qt6 ./my-project
```

The app works without the KiCad GUI. **KiCad output requires a compatible
`kicad-cli`** for EasyEDA conversion. If discovery fails, set `KICAD_CLI` to
the executable's full path. You can also choose EasyEDA Pro output in Settings.

If you omit the project argument, the app uses the current directory.
Check the **Library** header before importing. Hover over it to see the
destination file.

## Find and import parts

On first launch, choose **Download** to install the local catalog. Allow several
GB of free disk space. **Update database** replaces the local catalog. Search, filtering and sorting
use the local catalog with fresh cached quotes applied before the result limit. Qt checks JLCPCB for the selected part immediately and
refreshes visible rows in the background after scrolling stops. Stock and price
tiers are cached for 24 hours across restarts. A blocked, incomplete or failed
request leaves the displayed values unchanged. Offline mode uses cached data
and the local catalog only.

1. Press **Ctrl+K** or **⌘K** to focus search. Try `STM32F103C8T6`, `10k 0402`
   or a list such as `C8734, C14663, C25804`. The dropdown recalls the last
   ten distinct searches for this project.
2. Choose a category in **Categories**, or use **Filters** to narrow results by
   manufacturer, package, library type or availability. Select a row to inspect its specifications.
   Click the LCSC code to open the product page or use the adjacent copy icon
   to copy the code. **PDF** opens the datasheet when available.
3. Click **Import** in a row for one component. For multiple parts, check the
   rows and click **Import (N)** in the table header. **Load BOM** reads LCSC
   codes from CSV, TSV, delimited TXT or XLSX files and selects matching rows
   for review.
4. Check the status bar for the import result. Open **Log** for details.
   If new libraries are missing in KiCad, reopen the project or restart KiCad
   to reload its library tables.

### Search by category and attributes

Open **Categories**, expand **Resistors** and choose **Chip Resistor - Surface Mount**.
You can leave the search box empty or combine keywords with the selected category.
The sidebar now lists attributes found in that category. Choose **Package**,
check `0402` and `0603`, then click **Apply**. Select **Resistance** and enter
`10k` in both range fields to find 10 kΩ parts in either package.

- Click the star beside a category, subcategory or the current filter title
  to pin it to **Favorites** at the top of the tree. Clear the category search
  to see the shortcuts. Click a filled star to unpin. Favorites are shared
  across projects in the same Qt profile.
- Values within an attribute are alternatives. Different attributes must all match.
  The count beside each value reflects the other active filters.
- Numeric ranges include both endpoints and accept SI prefixes such as `50mW`
  or `100nF`. Composite values such as `3V~30V` are available as exact choices.
- Click a filter chip to remove it. **Clear filters** resets the attributes for
  the current category. By default, Qt restores filters for each project and
  category, including favorites. To open categories without saved filters,
  turn off **Settings → Plugin → Remember category filters**.
- When the database includes a compatible attribute index, Qt reads it directly.
  Older catalogs build a local index on the first visit to each category. Large
  categories may take several seconds. Updating the catalog invalidates this cache.
  Filtering and sorting cover the entire category before the table displays up
  to 1,000 rows.

![Light theme with filters open and three checked components ready for batch import](docs/qt6/batch.png)

### Photos and component details

Hover over a thumbnail to enlarge it. Use the arrows or point at a gallery
thumbnail to change the view. The component panel on the right also has an
inline gallery. Press **Escape** to dismiss the enlarged preview.

![Enlarged STM32F103C8T6 photo with four gallery views](docs/qt6/gallery.png)

The toolbar buttons at the top right toggle the component panel and cycle
through **Light**, **Dark** and **Auto**. Auto follows the system theme.
The screenshots use a sample project and product photos from JLCPCB.

## Settings and storage

In **Settings → Plugin**, use **A−** or **A+** to preview text sizes from Small
to Extra large. **Reset** restores the default size. **Save** applies the size
across projects in this Qt profile. **Cancel** undoes the preview.

![Plugin settings with a category preview, text size controls and image cache](docs/qt6/settings.png)

In **Settings → Project**, choose where to store imported libraries.

| Storage | Where imports go |
| --- | --- |
| Project | A library folder inside the project. With default settings, a project named SensorHub uses `libraries/SensorHub/SensorHub.kicad_sym`. |
| Shared | A library directory shared by projects. Changes can affect every project linked to it. |
| System | KiCad's third-party library folders for symbols, footprints and 3D models. |

**Name / prefix** overrides the automatic library name. The app reads
[settings.default.json](settings.default.json) and saves project preferences
in `jlcpcb_importer.json`. KiCad output uses EasyEDA conversion. Automatic
matching against built-in KiCad libraries is disabled in QT.

**Settings → Plugin → Image cache** shows the disk usage and image count. The default limit is
500 MB across projects in the same QT installation. Save a smaller limit to
evict the least recently used photos first. **Clear cache** immediately removes
cached photos and leaves the parts database and search history intact.

### Offline use

```sh
python3 -m src.qt6 --offline ./my-project
```

Offline mode supports local search, BOM review, cached photos and local
library operations. Downloads, external links and LCSC imports are disabled.
The app reuses a catalog in `jlcpcb/parts-fts5.db` when present. KiCad can
also store the catalog in its plugin settings directory. If the standalone
app cannot see an existing catalog, check which location each launch uses.

## Review and maintain libraries

- **Tools → Library manager** browses symbols and footprints and copies selected
  items into the destination library.
- **Tools → Re-import all** collects LCSC codes from connected libraries.
  You can include schematic fields. Review the list before confirming because
  re-import can overwrite existing parts.
- **Tools → Clean library** lists candidates with a reason and a proposed
  action. Nothing is selected initially. Check only the items you want to
  remove. File deletion is permanent.

**Candidates** groups files by library. It includes unreferenced project
footprints even if they were added manually or imported before the
`JLCPCB Imported By` marker was introduced. Check the location before
selecting a group of files.

Click the **padlock** beside a name to protect one item or an entire
library. For example, locking `EPC` excludes the files under
`libraries/EPC/` from future cleanup lists. A matching pair such as
`Demo.pretty` and `Demo.3dshapes` shares a library lock.

Open **Locked** to review or remove locks. Unlocking a library rescans
the project and clears the selection. Locks are saved immediately for
this project, even if you cancel. They apply only to cleanup.
The scanner still checks references from retained footprints and boards
to protect 3D models used across libraries.

In shared and system storage, cleanup only checks for stale library entries.

## Command line

The [CLI](src/cli.py) runs without PySide6. Search uses the local database.
Use `--dry-run` to check IDs and the destination without downloading parts or
writing libraries. A dry run cannot verify that a supplier has CAD data.

```sh
python3 -m src.cli search C8734
python3 -m src.cli search "ferrite bead" --package 0603 --stock --limit 5
python3 -m src.cli import C8734 C14663 --project ./my-project --dry-run
python3 -m src.cli import C8734 C14663 --project ./my-project --scope project --format kicad
python3 -m src.cli import --bom parts.csv --project ./my-project --format easyeda_pro
python3 -m src.cli import --help
```

The CLI writes JSON to stdout and logs to stderr. Exit code `0` means success,
`1` means at least one import failed, and `2` indicates invalid input or a
setup error. CLI overrides apply only to the current invocation.

## Development

Run the Qt window, IPC launcher, cache, cleanup and CLI tests from the
checkout root. The window tests use Qt's offscreen platform and local fixtures.

```sh
QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software QT_QUICK_CONTROLS_STYLE=Fusion \
  python3 -m unittest src.qt6.test_window src.qt6.test_parametric src.qt6.test_ipc src.qt6.test_photo_cache src.qt6.test_quotes src.core.test_cleanup src.test_cli
```

Build the Qt ZIP from a clean checkout with `python3 PCM/create_qt_archive.py`.
It combines the shared launcher with the [KiCad 10 manifest and dependencies](qt-plugin-10/).
The [Qt PCM workflow](.github/workflows/qt-pcm.yml) packages this ZIP when a
`qt6-` release is published. [Classic packaging](.github/workflows/kicad-pcm.yml) runs separately.

The [catalog builder](https://github.com/NikolayMurha/kicad-jlcpcb-importer/tree/catalog)
is shared by Classic and Qt. Both use the same daily database releases.

## License

The [Territorial Use License 1.0](LICENCE.md) is based on MIT with a territorial
restriction. Use is prohibited in Russia, Belarus, North Korea and Iran,
regardless of citizenship. See the license for the full terms.
Earlier releases retain their original terms.

## Credits

Inspired by [Bouni's KiCad repository](https://github.com/Bouni/bouni-kicad-repository).
Toolbar icons include [Material Design Icons](https://materialdesignicons.com/).
