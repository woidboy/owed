# Owed

Keeps track of the items and money you have lent or borrowed, and reminds you
when something has not been given back. Made for GNOME on phones with GTK 4 and
libadwaita; it adapts to the desktop as well.

## Build and run

### Flatpak (recommended)

Download `owed-<version>-aarch64.flatpak` for phones from the
[Releases](https://github.com/woidboy/owed/releases) page and install it with

    flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
    flatpak install --user owed-0.1.0-aarch64.flatpak

Every push also builds a bundle: open the run under *Actions* and download
`owed-aarch64.flatpak` from its *Artifacts*.

To build it yourself, on the phone or a PC:

    flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
    flatpak-builder --user --install --install-deps-from=flathub --force-clean flatpak-build build-aux/flatpak/io.github.woidboy.Owed.yml
    flatpak run io.github.woidboy.Owed

You can also open the folder in GNOME Builder and press Run.

### Directly on the system

Needs Python 3.9+, PyGObject, libadwaita 1.5+, Meson and gettext.

    meson setup build --prefix=/usr
    meson test -C build
    sudo meson install -C build

## How reminders work

- A reminder is sent at the chosen time of day (9:00 by default), on the day
  itself or some days before. An early reminder is followed by one on the day.
- Overdue entries repeat every week; this can be changed in the preferences.
- For reminders to arrive with the window closed, the app keeps running and
  starts at login, but only while some entry has a reminder. This can be
  switched off in the preferences.
- After an update, the copy running in the background switches to the new
  version by itself, or once its window is closed if one is open.
- The app does not wake a sleeping phone. A reminder that came due during
  sleep is sent within a minute of use after waking up.

## Export and import

*Export* in the main menu saves all entries, including the history, to a JSON
file. *Import* reads such a file and either adds the entries you do not have
yet or replaces everything. Files are only written where you choose, and they
are not encrypted. Preferences are not part of the file.

## Code

| File                  | Purpose                                         |
|-----------------------|-------------------------------------------------|
| `src/application.py`  | Process lifetime, sending reminders             |
| `src/reminders.py`    | When a reminder is due                          |
| `src/background.py`   | Starting at login                               |
| `src/store.py`        | SQLite database                                 |
| `src/backup.py`       | Export and import files                         |
| `src/window.py`       | Lists, search, history                          |
| `src/entry_dialog.py` | Form for adding and editing                     |
| `src/money.py`        | Parsing and formatting amounts                  |
| `src/texts.py`        | Wording shared by lists and notifications       |

The data is in `owed/owed.db` below `~/.local/share`, or below
`~/.var/app/io.github.woidboy.Owed/data` for the Flatpak.

## Making a release

1. Set the new version in `meson.build` and add a `<release>` with its notes
   at the top of `data/owed.metainfo.xml.in.in`. Commit and push.
2. Tag the commit and push the tag:

       git tag -a v0.1.0 -m "Owed 0.1.0"
       git push origin v0.1.0

The workflow builds the Flatpak, checks that the tag matches the version in
`meson.build`, and publishes a release with the bundle and the notes from the
metainfo file.

## Before publishing

- The homepage in `data/owed.metainfo.xml.in.in` assumes the repository is
  `github.com/woidboy/owed`; change it if not, and add screenshots there.

## Translating

Run `meson compile -C build owed-pot`, create `po/<language>.po` from
`po/owed.pot`, and add the language to `po/LINGUAS`.

## Credits

Owed was developed with the help of [Claude](https://claude.ai), an AI
assistant by [Anthropic](https://www.anthropic.com): from the first version and
the Flatpak packaging to the reminders, the export and import, and the app icon.
