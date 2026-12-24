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
  update: 'Downloads the new version and installs it over this one',
  bubble: 'Pressed, it installs Scout or switches it on',
};

/** What Scout's bubble says on hover before Scout is on (components/ScoutBubble.svelte). */
export const SCOUT_HELP = {
  install: 'Downloads Scout, installs it and switches it on',
  settings: 'Where plugins are installed, replaced and removed',
  hide: 'Settings › Plugins shows it again',
};

/** Said before an install, the one time a plugin's code is let in, and the one place that
 *  says who can make one: Azimut refuses any plugin its maintainer did not sign. */
export const INSTALL_WARNING = 'A plugin runs code on this computer. Azimut installs only plugins signed by its maintainer.';

/** Said beside the newer version of a plugin Azimut does not fetch itself: the full Scout,
 *  which its maker hands out and the public one would replace. */
export const FULL_HOW = 'Yours is the full edition: ask whoever sent it for the new .zip. Your code stays valid.';
