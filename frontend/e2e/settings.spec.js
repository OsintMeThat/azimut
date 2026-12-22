import { test, expect } from '@playwright/test';
import { installAppFixture } from './app.fixture.js';

test('keeps app settings in focused sections', async ({ page }) => {
  const fixture = await installAppFixture(page);

  await page.goto('/#settings');
  // the top bar's gear, not the guide's beside the page title
  await expect(page.locator('header.topbar [data-guide="start.settings"]')).toHaveClass(/topbar-active/);

  const rail = page.getByRole('navigation', { name: 'Settings sections' });
  await expect(rail.getByRole('button')).toHaveText([
    'General',
    'Publishing',
    'Website',
    'Imagery',
    'Templates',
    'Icons',
    'Fonts',
    'Capture extension',
    'Plugins',
    'Storage',
    'System',
  ]);

  await expect(page.getByRole('heading', { name: 'Coordinates' })).toBeVisible();
  await rail.getByRole('button', { name: 'Publishing' }).click();
  await expect(page.getByRole('heading', { name: 'Post', exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'In reports' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'On proofs' })).toBeVisible();

  await rail.getByRole('button', { name: 'Storage' }).click();
  await expect(page.getByRole('heading', { name: 'Export folders' })).toBeVisible();
  await expect(page.getByText('Note PDFs')).toBeVisible();
  await expect(page.getByText('Media copies')).toBeVisible();
  await expect(page.getByText('Proof PNGs')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Export backup' }))
    .toHaveAttribute('href', '/api/settings/export');
  await expect(page.getByRole('button', { name: 'Import backup' })).toBeVisible();
  await expect(page.getByText('keep this backup private')).toBeVisible();

  await rail.getByRole('button', { name: 'System' }).click();
  await expect(page.getByRole('heading', { name: 'Updates' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Report an issue' })).toBeVisible();

  fixture.expectNoUnexpectedRequests();
});

test('chooses a real export folder and uses it from Media Library', async ({ page }) => {
  const root = '/fixture/Documents';
  const entity = {
    id: 'media-1',
    type: 'media',
    label: 'Panel',
    attrs: { path: 'media/panel.svg' },
    provenance: { by: 'user', at: '2026-08-02T00:00:00Z', status: 'confirmed' },
  };
  const fixture = await installAppFixture(page, {
    folderRoots: [{ label: 'Documents', path: root }],
    folderViews: {
      [root]: {
        path: root,
        name: 'Documents',
        parent: '/fixture',
        crumbs: [{ name: 'Documents', path: root }],
        folders: [],
        truncated: false,
        writable: true,
      },
    },
    lookupEntities: { 'media/panel.svg': entity },
    chains: {
      'media-1': {
        entity,
        sources: [],
        lost: [],
        dependents: [],
        relations: [],
        empty: true,
      },
    },
  });

  await page.goto('/#settings');
  await page.getByRole('navigation', { name: 'Settings sections' })
    .getByRole('button', { name: 'Storage' }).click();
  const mediaRow = page.locator('.row').filter({ hasText: 'Media copies' });
  await mediaRow.getByRole('button', { name: 'Change…' }).click();
  const picker = page.getByRole('dialog', { name: 'Export destination' });
  await picker.getByRole('button', { name: 'New folder' }).click();
  await picker.getByRole('textbox', { name: 'New folder name' }).fill('Field reports');
  await picker.getByRole('button', { name: 'Create' }).click();
  await picker.getByRole('button', { name: 'Use this folder' }).click();

  expect(fixture.folderWrites).toEqual([
    { parent: root, name: 'Field reports', path: `${root}/Field reports` },
  ]);
  expect(fixture.settingsWrites.at(-1)).toEqual({
    export_dirs: { media: `${root}/Field reports` },
  });

  await page.goto('/#media');
  await page.reload();
  await page.getByTitle('Info / Edit notes').click();
  await page.getByRole('dialog', { name: 'Details' })
    .getByRole('button', { name: 'Export', exact: true }).click();

  expect(fixture.exportWrites).toEqual([{ path: 'media/panel.svg' }]);
  await expect(page.getByText('panel.svg copied to Field reports')).toBeVisible();
  fixture.expectNoUnexpectedRequests();
});

// The template preview hangs its commits off transformend, the same way the
// composer does, so a release the page never sees left the signature resizing
// under a bare pointer and never wrote the size back into the template.
test('a signature resize whose release the window never sees still lands, and stops there', async ({ page }) => {
  const fixture = await installAppFixture(page);
  await page.goto('/#settings');
  const rail = page.getByRole('navigation', { name: 'Settings sections' });
  await rail.getByRole('button', { name: 'Templates' }).click();
  await page.getByRole('button', { name: 'New proof template' }).click();
  await page.locator('.pts-card[data-starter="blank"]').click();

  await page.getByRole('checkbox', { name: 'Logo', exact: true }).check();
  const size = page.getByRole('slider', { name: 'Size', exact: true });
  const before = await size.inputValue();
  const canvas = page.locator('.pte-canvas canvas').first();
  await expect(canvas).toBeVisible();

  // Select the logo, then take its frame's corner. Both live on the canvas,
  // where there is no DOM handle to aim at; ask the stage where it put them.
  const preview = () => page.evaluate(() => {
    const stage = window.Konva.stages[window.Konva.stages.length - 1];
    const k = stage.scaleX();
    const tr = stage.find('Transformer')[0];
    const logo = stage.find((n) => n.draggable())[0];
    const r = logo.getClientRect({ relativeTo: stage });
    return {
      logo: { x: (r.x + r.width / 2) * k, y: (r.y + r.height / 2) * k },
      anchor: tr ? { x: tr.x() + tr.width(), y: tr.y() + tr.height() } : null,
    };
  });

  const box = await canvas.boundingBox();
  const { logo } = await preview();
  await page.mouse.click(box.x + logo.x, box.y + logo.y);
  const { anchor } = await preview();
  expect(anchor).not.toBeNull();

  const ax = box.x + anchor.x;
  const ay = box.y + anchor.y;
  await page.mouse.move(ax, ay);
  await page.mouse.down();
  await page.mouse.move(ax + 14, ay + 9, { steps: 6 });
  await page.evaluate(() => window.dispatchEvent(new Event('blur'))); // the release that never arrives

  await expect(size).not.toHaveValue(before);
  const committed = await size.inputValue();

  // The pointer wanders on with no button held. Nothing may follow it.
  await page.mouse.move(ax + 120, ay + 90, { steps: 10 });
  await page.evaluate(() => new Promise((resolve) => setTimeout(resolve, 100)));
  await expect(size).toHaveValue(committed);

  await page.mouse.up();
  fixture.expectNoUnexpectedRequests();
});

test('a video thread template lays its posts out in any order, with the arrows or by dragging', async ({ page }) => {
  const fixture = await installAppFixture(page);
  await page.goto('/#settings');
  await page.getByRole('navigation', { name: 'Settings sections' })
    .getByRole('button', { name: 'Templates' }).click();
  await page.getByRole('button', { name: 'New post template' }).click();
  await page.locator('.float-menu[aria-label="New post template"]').getByRole('button', { name: 'Recap first' }).click();

  const editor = page.locator('.tpl-modal');
  const rows = editor.locator('.blocks .block-name');
  const labels = editor.locator('.pv-post .pv-num');
  await expect(rows).toHaveText(['Recap', 'Video', 'Each place']);

  // the video at the very end, and the source in the first post
  await editor.getByRole('button', { name: 'Move Video down' }).click();
  await expect(rows).toHaveText(['Recap', 'Each place', 'Video']);
  await expect(labels).toHaveText(['1 · Recap', '2 · Road bridge', '3 · Port gate', '4 · Hilltop village', '5 · Video']);
  await editor.locator('.block[data-block="recap"] textarea').fill('#video\n\n#scenes\n\n#mention\n\nSource: #source');
  await expect(editor.locator('.pv-post pre').first()).toContainText('Source: ');

  // the places carried to the top by their head
  const from = await editor.locator('.block[data-block="places"] .block-head').boundingBox();
  const to = await editor.locator('.block[data-block="recap"]').boundingBox();
  await page.mouse.move(from.x + 60, from.y + from.height / 2);
  await page.mouse.down();
  await page.mouse.move(from.x + 60, from.y - 6, { steps: 4 });
  await page.mouse.move(to.x + 60, to.y + 12, { steps: 8 });
  await page.mouse.up();
  await expect(rows).toHaveText(['Each place', 'Recap', 'Video']);
  await expect(labels.first()).toHaveText('1 · Road bridge');

  fixture.expectNoUnexpectedRequests();
});

test('a new post template starts from a layout, counts each platform and mends a misspelled token', async ({ page }) => {
  const fixture = await installAppFixture(page);
  await page.goto('/#settings');
  await page.getByRole('navigation', { name: 'Settings sections' })
    .getByRole('button', { name: 'Templates' }).click();
  await page.getByRole('button', { name: 'New post template' }).click();
  // a kind first, then one of its layouts: Geolocation's Classic is where it always started
  await page.locator('.float-menu[aria-label="New post template"]').getByRole('button', { name: 'Classic' }).click();

  const editor = page.locator('.tpl-modal');
  const body = editor.locator('textarea.body');
  const preview = editor.locator('.pe-preview pre');

  await editor.getByRole('group', { name: 'Start from' }).getByRole('button', { name: 'With date' }).click();
  await expect(body).toHaveValue(/Filmed: #date/);
  await expect(preview).toContainText('Filmed: 2025-10-24 14:30 UTC+3');
  await expect(editor.locator('.counters')).toContainText(/X \d+\/280 · Bluesky \d+\/300/);

  // no post is open in the composer, so only the sample can be previewed
  const open = editor.getByRole('button', { name: 'Open post' });
  await expect(open).toBeDisabled();
  await expect(open).toHaveAttribute('title', 'No post is open in the composer');

  await body.fill('#place\n#coordinate\n#coordinate');
  await expect(editor.locator('.misspelled'))
    .toContainText('#coordinate is not a token. Did you mean #coordinates?');
  await editor.locator('.misspelled').getByRole('button', { name: 'Fix' }).click();
  await expect(body).toHaveValue('#place\n#coordinates\n#coordinates');
  await expect(editor.locator('.misspelled')).toHaveCount(0);

  await body.fill('a'.repeat(290));
  await expect(editor.locator('.counter').first()).toHaveClass(/over/);
  await expect(editor.locator('.counter').nth(1)).not.toHaveClass(/over/);

  fixture.expectNoUnexpectedRequests();
});
