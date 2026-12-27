project('owed',
  version: '0.1.0',
  license: 'GPL-3.0-or-later',
  meson_version: '>= 1.0.0',
)

# The one place to change the app's ID (besides the Flatpak manifest)
app_id = 'io.github.woidboy.Owed'

gnome = import('gnome')
i18n = import('i18n')
python = import('python').find_installation('python3', modules: ['gi'])

prefix = get_option('prefix')
pkgdatadir = prefix / get_option('datadir') / 'owed'

conf = configuration_data({
  'APP_ID': app_id,
  'APP_PATH': '/' + '/'.join(app_id.split('.')) + '/',
  'VERSION': meson.project_version(),
  'PYTHON': python.full_path(),
  'BINDIR': prefix / get_option('bindir'),
  'PKGDATADIR': pkgdatadir,
  'LOCALEDIR': prefix / get_option('localedir'),
})

subdir('src')
subdir('data')
subdir('po')

test('logic', python, args: files('tests/test_logic.py'))

gnome.post_install(
  glib_compile_schemas: true,
  gtk_update_icon_cache: true,
  update_desktop_database: true,
)
