configure_file(
  input: 'owed.in',
  output: 'owed',
  configuration: conf,
  install: true,
  install_dir: get_option('bindir'),
  install_mode: 'rwxr-xr-x',
)

install_data(
  '__init__.py',
  'application.py',
  'background.py',
  'backup.py',
  'entry_dialog.py',
  'money.py',
  'preferences.py',
  'reminders.py',
  'store.py',
  'texts.py',
  'window.py',
  install_dir: pkgdatadir / 'owed',
)
