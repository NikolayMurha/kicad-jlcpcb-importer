"""Classic help and locally available release information."""

import wx
import wx.adv

from ..core.plugin_paths import PLUGIN_PATH


def create_help_dialog(parent):
    dialog = wx.Dialog(parent, title="JLCPCB Importer Classic",
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    layout = wx.BoxSizer(wx.VERTICAL)
    tabs = wx.Notebook(dialog)
    layout.Add(tabs, 1, wx.EXPAND | wx.ALL, 14)

    def page(title):
        panel = wx.Panel(tabs)
        panel.SetSizer(wx.BoxSizer(wx.VERTICAL))
        tabs.AddPage(panel, title)
        return panel

    def paragraph(panel, text, bold=False):
        label = wx.StaticText(panel, label=text)
        if bold:
            label.SetFont(label.GetFont().Bold())
        label.Wrap(panel.FromDIP(490))
        panel.GetSizer().Add(label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 14)

    about = page("About")
    version = (PLUGIN_PATH / "VERSION").read_text(encoding="utf-8").strip()
    paragraph(about, f"JLCPCB Importer Classic   ·   {version}", True)
    paragraph(about, "Search the JLCPCB catalog and import symbols, footprints and 3D models into KiCad.")
    heading = wx.BoxSizer(wx.HORIZONTAL)
    flag = wx.BoxSizer(wx.VERTICAL)
    for color in ("#0057B7", "#FFDD00"):
        stripe = wx.Panel(about, size=about.FromDIP((30, 10)))
        stripe.SetBackgroundColour(color)
        flag.Add(stripe)
    heading.Add(flag, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)
    title = wx.StaticText(about, label="Stand with Ukraine")
    title.SetFont(title.GetFont().Bold())
    heading.Add(title, 0, wx.ALIGN_CENTER_VERTICAL)
    about.GetSizer().Add(heading, 0, wx.ALL & ~wx.BOTTOM, 14)
    paragraph(about, "We condemn Russia’s invasion of Ukraine. You can support Ukraine through UNITED24.")
    for name, url in (("Donate via UNITED24", "https://u24.gov.ua/donate/"),
                      ("GitHub repository", "https://github.com/NikolayMurha/kicad-jlcpcb-importer")):
        about.GetSizer().Add(wx.adv.HyperlinkCtrl(about, wx.ID_ANY, name, url), 0, wx.LEFT | wx.TOP, 14)

    start = page("Quick start")
    paragraph(start, "Search the parts catalog", True)
    paragraph(start, "Enter a keyword and press Enter or click Search. The keyword field searches "
              "LCSC part numbers, descriptions, manufacturer part numbers, packages and manufacturers.")
    paragraph(start, "Use % as a wildcard. DS24% matches DS2411, and %QFP% matches LQFP-64 and TQFP-32. "
              "The keyword field adds wildcards at both ends automatically.")
    paragraph(start, "The table shows up to 1,000 results.")
    history = page("Version history")
    paragraph(history, "2026.12.20", True)
    paragraph(history, "Added tabbed Help, a link to UNITED24 and the Territorial Use License 1.0.")
    paragraph(history, "2026.12.19", True)
    paragraph(history, "Added a one-time invitation to try the separate Qt 6 beta.")
    paragraph(history, "2026.12.18", True)
    paragraph(history, "Fixed read-only combo box hints on Windows and documented KiCad IPC setup.")

    license_page = page("License")
    terms = (PLUGIN_PATH / "LICENCE.md").read_text(encoding="utf-8")
    view = wx.TextCtrl(license_page, value=terms, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_WORDWRAP)
    view.ShowPosition(0)
    license_page.GetSizer().Add(view, 1, wx.EXPAND | wx.ALL, 10)
    close = wx.Button(dialog, wx.ID_CANCEL, "Close")
    layout.Add(close, 0, wx.ALIGN_RIGHT | wx.RIGHT | wx.BOTTOM, 14)
    dialog.SetSizer(layout)
    dialog.SetMinSize(dialog.FromDIP((570, 430)))
    dialog.SetSize(dialog.FromDIP((620, 480)))
    dialog.CentreOnParent()
    return dialog
