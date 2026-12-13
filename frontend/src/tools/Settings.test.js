import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';

const read = (name) => readFileSync(new URL(name, import.meta.url), 'utf8');

const shell = read('./Settings.svelte');
const storage = read('./settings/StorageTab.svelte');
const system = read('./settings/SystemTab.svelte');
const general = read('./settings/GeneralTab.svelte');

// The tabs are seven components rendering into one pane, so an assertion about a
// section reads that section's file. Assertions about the load/save side read the
// shell, which still owns every request.
const family = [shell, storage, system, general].join('\n');

describe('Report an issue', () => {
  it('lets the user say what happened, bug or request', () => {
    expect(shell).toContain("let reportKind = $state('bug')");
    expect(system).toContain('bind:value={reportSummary}');
    expect(system).toContain('maxlength="2000"');
    expect(system).toContain('Something is broken');
    expect(system).toContain('Something is missing');
  });

  it('asks the server for the report and debounces typing', () => {
    expect(shell).toContain("api.get(`/api/settings/diagnostics?${params}`)");
    expect(shell).toContain('clearTimeout(reportTimer)');
    expect(shell).toContain('setTimeout(loadReport, 400)');
    expect(shell).toContain("if (tab === 'system' && !report) loadReport()");
  });

  it('files through a real anchor, so no popup blocker sees a deferred open', () => {
    expect(system).toContain('href={report?.url || `${REPO_URL}/issues/new`}');
    expect(family).not.toContain('window.open(report');
  });

  it('shows the exact report before it is filed, and can copy it whole', () => {
    expect(system).toContain('<summary>What gets sent</summary>');
    expect(system).toContain('<pre class="mono">{report.report}</pre>');
    expect(shell).toContain('navigator.clipboard.writeText(report.report)');
  });

  it('names both update hosts and the home map wherever the network is described', () => {
    expect(system).toContain('(GitHub and PyPI)');
    expect(system).toContain("home map's tiles");
    expect(system).not.toContain('automatic GitHub update check');
  });

  it('links the bundled ffmpeg licence notice', () => {
    expect(system).toContain('{#if ffmpeg.notice}');
    expect(system).toContain('href="/api/settings/ffmpeg/notice"');
  });

  it('warns that the tracker is public', () => {
    expect(system).toContain('public GitHub tracker; anyone can read it');
  });
});

describe('Backup', () => {
  it('posts the bundle as-is, and wraps a pre-bundle settings file', () => {
    expect(shell).toContain('const bundle = parsed.settings ? parsed : { settings: parsed }');
    expect(shell).toContain("api.post('/api/settings/import', bundle)");
  });

  it('reloads what a restore can change, logo included', () => {
    expect(shell).toContain('await loadTemplates()');
    expect(shell).toContain('prefs.picturesRev += 1; // the logo and the signature changed on disk');
    // the libraries a backup brings, so their tabs and menus list them without a reload
    expect(shell).toContain('if (r.icons) iconLibrary.load(true);');
    expect(shell).toContain('if (r.fonts) fontLibrary.load(true);');
  });

  it('says what the file holds, and what it leaves behind', () => {
    expect(storage).toContain('settings, keys, templates, your icons and fonts, your logo and your signature');
    expect(storage).toContain('export folders and');
    expect(storage).toContain('download logins stay here');
    expect(storage).toContain('keep this backup private');
    expect(storage).toContain('Export backup');
    expect(storage).toContain('Import backup');
  });

  it('keeps the download and import controls wired after moving to Storage', () => {
    expect(shell).toContain("{#if tab === 'storage'}");
    expect(storage).toContain('href="/api/settings/export" download');
    expect(storage).toContain('onchange={importSettings}');
  });
});

describe('Workspace folder', () => {
  it('keeps workspace management in Storage', () => {
    expect(shell).toContain("{#if tab === 'storage'}");
    expect(storage).toContain(
      '<WorkspaceFolder onchange={(status) => (about.workspace_root = status.root)} />'
    );
  });
});

describe('Settings sections', () => {
  it('separates workflow preferences from app maintenance', () => {
    for (const id of ['general', 'publishing', 'website', 'imagery', 'templates', 'extension', 'storage', 'system']) {
      expect(shell).toContain(`id: '${id}'`);
    }
    expect(shell).toContain("let tab = $state('general')");
  });

  it('gives each section its own file, and renders every one of them', () => {
    for (const [id, component] of [
      ['general', 'GeneralTab'],
      ['publishing', 'PublishingTab'],
      ['website', 'WebsiteTab'],
      ['imagery', 'ImageryTab'],
      ['templates', 'TemplatesTab'],
      ['extension', 'ExtensionTab'],
      ['storage', 'StorageTab'],
      ['system', 'SystemTab'],
      ['icons', 'IconsTab'],
      ['fonts', 'FontsTab'],
      ['plugins', 'PluginsTab'],
    ]) {
      expect(shell).toContain(`import ${component} from './settings/${component}.svelte'`);
      expect(shell).toContain(`{#if tab === '${id}'}`);
      expect(shell).toContain(`<${component}`);
    }
  });

  it('keeps old direct links useful while callers migrate', () => {
    expect(shell).toContain("const aliases = { preferences: 'general', about: 'system' }");
  });

  it('asks nothing about a proof\'s point, which is always filed', () => {
    // the place is how the footage behind a proof stands on the map
    expect(general).not.toContain('proof_place_auto');
    expect(shell).not.toContain('proofPlaceAuto');
  });

  it('switches the reverse-search hand-off from General, checked by default', () => {
    expect(general).toContain('reverse_prefill: reversePrefill');
    expect(shell).toContain('reversePrefill = s.reverse_prefill ?? true');
    expect(general).toContain('Let the extension open the engine with the image');
    expect(general).toContain('so it\n        searches straight away');
  });

  it('switches the Support heartbeat from General, checked by default, with a hover', () => {
    expect(general).toContain('support_heartbeat: supportHeartbeat');
    expect(shell).toContain('supportHeartbeat = s.support_heartbeat ?? true');
    expect(shell).toContain('bind:supportHeartbeat');
    expect(general).toContain('Let the heart beat');
    expect(general).toMatch(/<span title=\{HEARTBEAT_TITLE\}>Let the heart beat/);
    expect(general).toMatch(/title=\{HEARTBEAT_TITLE\}\s+aria-label="Let the heart on Tip beat"/);
  });

  it('switches the shared map view from General, checked by default', () => {
    expect(general).toContain('map_sync: mapSync');
    expect(shell).toContain('mapSync = s.map_sync ?? true');
    expect(shell).toContain('bind:mapSync');
    expect(general).toContain('Share one view');
  });

  it('manages all three export folders from Storage', () => {
    expect(shell).toContain("{ id: 'notes', label: 'Note PDFs' }");
    expect(shell).toContain("{ id: 'media', label: 'Media copies' }");
    expect(shell).toContain("{ id: 'proofs', label: 'Proof PNGs' }");
    expect(shell).toContain('<ExportFolderPicker');
    expect(shell).toContain("await saveDestination(kind, '')");
  });
});
