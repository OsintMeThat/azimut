/**
 * What Settings › Plugins says on hover, one clause each, and the one sentence an
 * install asks under. `pluginHelp.test.js` holds every hover to a control.
 */
export const PLUGIN_HELP = {
  install: 'A plugin packed as a .zip',
  enable: 'Loads it now and each time Azimut starts',
  pip: 'Installed with pip, and removed with pip uninstall',
  page: 'Where the plugin is presented',
  remove: 'Delete this plugin from this computer',
};

/** Said before an install, the one time a plugin's code is let in, and the one place that
 *  says who can make one: Azimut refuses any plugin its maintainer did not sign. */
export const INSTALL_WARNING = 'A plugin runs code on this computer. Azimut installs only plugins signed by its maintainer.';

/** Said beside a plugin's newer version. */
export const NEWER_HOW = 'Install its new .zip above to replace this one.';
