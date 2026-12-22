from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from . import APP_ID, APP_NAME  # noqa: E402
from .window import Window  # noqa: E402


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_OPEN)

    def do_startup(self):
        Adw.Application.do_startup(self)
        css = Gtk.CssProvider()
        css.load_from_path(str(Path(__file__).with_name("style.css")))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        Gtk.Window.set_default_icon_name(APP_ID)

    def do_activate(self):
        (self.props.active_window or Window(self)).present()

    def do_open(self, files, _count, _hint):
        self.do_activate()
        self.props.active_window.open_folder(files[0].get_path())


def main(argv):
    GLib.set_application_name(APP_NAME)
    GLib.set_prgname(APP_ID)
    return App().run(argv)
