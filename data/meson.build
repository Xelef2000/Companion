desktop_file = i18n.merge_file(
        input: 'dev.niederer.Companion.desktop.in',
       output: 'dev.niederer.Companion.desktop',
         type: 'desktop',
       po_dir: '../po',
      install: true,
  install_dir: get_option('datadir') / 'applications'
)

desktop_utils = find_program('desktop-file-validate', required: false)
if desktop_utils.found()
  test('Validate desktop file', desktop_utils, args: [desktop_file])
endif

appstream_file = i18n.merge_file(
        input: 'dev.niederer.Companion.metainfo.xml.in',
       output: 'dev.niederer.Companion.metainfo.xml',
       po_dir: '../po',
      install: true,
  install_dir: get_option('datadir') / 'metainfo'
)

appstreamcli = find_program('appstreamcli', required: false, disabler: true)
test('Validate appstream file', appstreamcli,
     args: ['validate', '--no-net', '--explain', appstream_file])

schema_conf = configuration_data()
schema_conf.set(
  'DRY_RUN_DEFAULT',
  get_option('buildtype') == 'release' ? 'false' : 'true'
)
schema_file = configure_file(
  input: 'dev.niederer.Companion.gschema.xml.in',
  output: 'dev.niederer.Companion.gschema.xml',
  configuration: schema_conf
)

install_data(schema_file,
  install_dir: get_option('datadir') / 'glib-2.0' / 'schemas'
)

compile_schemas = find_program('glib-compile-schemas', required: false, disabler: true)
test('Validate schema file',
     compile_schemas,
     args: ['--strict', '--dry-run', meson.current_build_dir()])


service_conf = configuration_data()
service_conf.set('bindir', get_option('prefix') / get_option('bindir'))
configure_file(
  input: 'dev.niederer.Companion.service.in',
  output: 'dev.niederer.Companion.service',
  configuration: service_conf,
  install_dir: get_option('datadir') / 'dbus-1' / 'services'
)

subdir('icons')
