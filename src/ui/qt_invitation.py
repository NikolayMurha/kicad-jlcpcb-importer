"""One-time, opt-in link to the separate Qt beta, shared across projects."""

import logging
import webbrowser

import wx

from ..core.plugin_paths import get_plugin_settings_path


BETA_URL = "https://github.com/NikolayMurha/kicad-jlcpcb-importer/releases/tag/qt6-2026.12.18-beta.2"


def show_qt_invitation(parent):
    marker = get_plugin_settings_path() / "qt6-beta-seen"
    try:
        if marker.exists():
            return
        with wx.Dialog(parent, title="JLCPCB Importer") as dialog:
            layout = wx.BoxSizer(wx.VERTICAL)
            heading = wx.StaticText(dialog, label="Try JLCPCB Importer Qt 6 (Beta)")
            heading.SetFont(heading.GetFont().Bold().Larger())
            layout.Add(heading, 0, wx.ALL, 20)
            body = wx.StaticText(dialog, label=(
                "Explore the new interface with photo galleries and light and dark themes. "
                "You can install it alongside Classic.\n\n"
                "This is a beta and may contain bugs. Back up your project before trying it."
            ))
            body.Wrap(dialog.FromDIP(400))
            layout.Add(body, 0, wx.LEFT | wx.RIGHT, 20)
            buttons = wx.BoxSizer(wx.HORIZONTAL)
            buttons.AddStretchSpacer()
            keep = wx.Button(dialog, wx.ID_CANCEL, "Continue with Classic")
            view = wx.Button(dialog, wx.ID_OK, "View beta on GitHub")
            buttons.Add(keep, 0, wx.RIGHT, 8)
            buttons.Add(view)
            layout.Add(buttons, 0, wx.ALL | wx.EXPAND, 20)
            dialog.SetSizerAndFit(layout)
            dialog.SetEscapeId(wx.ID_CANCEL)
            keep.SetDefault()
            keep.SetFocus()
            dialog.CentreOnScreen()
            marker.parent.mkdir(parents=True, exist_ok=True)
            try:
                marker.touch(exist_ok=False)
            except FileExistsError:
                return
            if dialog.ShowModal() == wx.ID_OK:
                webbrowser.open(BETA_URL)
    except Exception:
        logging.exception("Could not show the optional Qt beta invitation")
