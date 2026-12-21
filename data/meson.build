desktop = i18n.merge_file(
  input: configure_file(
    input: 'owed.desktop.in.in',
    output: 'owed.desktop.in',
    configuration: conf,
  ),
  output: app_id + '.desktop',
  type: 'desktop',
  po_dir: '../po',
  install: true,
  install_dir: get_option('datadir') / 'applications',
)

metainfo = i18n.merge_file(
  input: configure_file(
    input: 'owed.metainfo.xml.in.in',
    output: 'owed.metainfo.xml.in',
    configuration: conf,
  ),
  output: app_id + '.metainfo.xml',
  po_dir: '../po',
  install: true,
  install_dir: get_option('datadir') / 'metainfo',
)

configure_file(
  input: 'owed.gschema.xml.in',
  output: app_id + '.gschema.xml',
  configuration: conf,
  install: true,
  install_dir: get_option('datadir') / 'glib-2.0' / 'schemas',
)

# Lets notifications start the app when it is not running
configure_file(
  input: 'owed.service.in',
  output: app_id + '.service',
  configuration: conf,
  install: true,
  install_dir: get_option('datadir') / 'dbus-1' / 'services',
)

icons = get_option('datadir') / 'icons' / 'hicolor'
install_data('icons/owed.svg',
  rename: app_id + '.svg',
  install_dir: icons / 'scalable' / 'apps',
)
install_data('icons/owed-symbolic.svg',
  rename: app_id + '-symbolic.svg',
  install_dir: icons / 'symbolic' / 'apps',
)

desktop_file_validate = find_program('desktop-file-validate', required: false)
if desktop_file_validate.found()
  test('desktop file', desktop_file_validate, args: desktop)
endif
