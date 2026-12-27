"""Starts the app at login so reminders arrive without opening it.

In a Flatpak this goes through the Background portal, which may ask the user.
Outside of a sandbox it is an ordinary autostart file."""

import logging
from gettext import gettext as _
from pathlib import Path

from gi.repository import Gio, GLib

PORTAL = "org.freedesktop.portal.Desktop"
log = logging.getLogger(__name__)


def in_flatpak():
    return Path("/.flatpak-info").exists()


def set_autostart(app_id, command, enabled, callback):
    """Calls callback(success) when done."""
    if in_flatpak():
        _request_portal(command, enabled, callback)
        return
    path = Path(GLib.get_user_config_dir(), "autostart", f"{app_id}.desktop")
    try:
        if enabled:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=Owed\n"
                f'Exec="{command}" --gapplication-service\n'
                f"Icon={app_id}\n"
                "NoDisplay=true\n"
                "X-GNOME-UsesNotifications=true\n",
                encoding="utf-8",
            )
        else:
            path.unlink(missing_ok=True)
    except OSError as error:
        log.warning("Could not change autostart: %s", error)
        callback(False)
    else:
        callback(True)


def _request_portal(command, enabled, callback):
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    token = f"owed{GLib.random_int()}"
    sender = bus.get_unique_name()[1:].replace(".", "_")
    subscription = 0

    def finish(success):
        bus.signal_unsubscribe(subscription)
        callback(success)

    def on_response(_bus, _sender, _path, _interface, _signal, parameters):
        response, results = parameters.unpack()
        finish(response == 0 and results.get("autostart", False) == enabled)

    # Subscribe before calling, so that a fast answer is not missed
    subscription = bus.signal_subscribe(
        PORTAL,
        "org.freedesktop.portal.Request",
        "Response",
        f"/org/freedesktop/portal/desktop/request/{sender}/{token}",
        None,
        Gio.DBusSignalFlags.NONE,
        on_response,
    )

    def on_called(source, result):
        try:
            source.call_finish(result)
        except GLib.Error as error:
            log.warning("Background portal: %s", error.message)
            finish(False)

    options = {
        "handle_token": GLib.Variant("s", token),
        "reason": GLib.Variant("s", _("Remind you about things to give back")),
        "autostart": GLib.Variant("b", enabled),
        "commandline": GLib.Variant(
            "as", [Path(command).name, "--gapplication-service"]
        ),
    }
    bus.call(
        PORTAL,
        "/org/freedesktop/portal/desktop",
        "org.freedesktop.portal.Background",
        "RequestBackground",
        GLib.Variant("(sa{sv})", ("", options)),
        GLib.VariantType("(o)"),
        Gio.DBusCallFlags.NONE,
        -1,
        None,
        on_called,
    )


# Updates

FLATPAK_PORTAL = "org.freedesktop.portal.Flatpak"
FLATPAK_PATH = "/org/freedesktop/portal/Flatpak"
SPAWN_LATEST_VERSION = 2
# Time for this process to end and give up its name on the bus before the
# new version starts; otherwise the new one would hand over to the old one.
RESTART_DELAY = 3


def watch_updates(callback):
    """Call callback() once a newer version of the Flatpak is installed.
    A running process keeps the files it started with, so without this an
    app that stays in the background would run the old version until the
    next login."""
    if not in_flatpak():
        return
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    bus.signal_subscribe(
        FLATPAK_PORTAL,
        "org.freedesktop.portal.Flatpak.UpdateMonitor",
        "UpdateAvailable",
        None,  # subscribed before the monitor exists, so nothing is missed
        None,
        Gio.DBusSignalFlags.NONE,
        lambda *_args: callback(),
    )

    def on_created(source, result):
        try:
            source.call_finish(result)
        except GLib.Error as error:
            log.warning("Cannot watch for updates: %s", error.message)

    bus.call(
        FLATPAK_PORTAL, FLATPAK_PATH, "org.freedesktop.portal.Flatpak",
        "CreateUpdateMonitor", GLib.Variant("(a{sv})", ({},)),
        GLib.VariantType("(o)"), Gio.DBusCallFlags.NONE, -1, None, on_created,
    )


def start_latest_version(command):
    """Start the newest installed version of the app in the background, a
    few seconds from now. Returns whether that worked; the caller then has
    to quit."""
    script = f"sleep {RESTART_DELAY}; exec {command} --gapplication-service"
    try:
        Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(
            FLATPAK_PORTAL, FLATPAK_PATH, "org.freedesktop.portal.Flatpak",
            "Spawn",
            GLib.Variant("(ayaaya{uh}a{ss}ua{sv})", (
                b"/\0",
                [b"/bin/sh\0", b"-c\0", script.encode() + b"\0"],
                {}, {}, SPAWN_LATEST_VERSION, {},
            )),
            GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, -1, None,
        )
    except GLib.Error as error:
        log.warning("Cannot start the new version: %s", error.message)
        return False
    return True
