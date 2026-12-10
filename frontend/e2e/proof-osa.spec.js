import { readFile } from 'node:fs/promises';
import { test, expect } from '@playwright/test';
import { CASE_ID, installAppFixture, openProofWithPanel } from './app.fixture.js';

/**
 * Export OSA from Geo Proof: the saved proof leaves as an OSA document, signed with the
 * account handle, saved from the one answer under the name the server gave it. Without a
 * handle the dialog names where it is set rather than exporting.
 */

/** What the server answers for the proof: one event and its source, as `api/osa.py` writes them. */
const DOCUMENT = {
  $schema: 'https://open-geolocation.org/osa/schemas/0.5.0/document.schema.json',
  producer: { tool: 'azimut', version: '0.3.4' },
  created_at: '2026-12-04T10:00:00Z',
  events: [{
    id: '3d0c2f4e-5b6a-5c7d-8e9f-0a1b2c3d4e5f',
    title: 'browser-proof',
    location: { lat: 48.8584, lng: 2.2945 },
    sources: [{ id: '9b2d7e1a-3c4f-5a5b-8c6d-7e8f9a0b1c2d' }],
    authors: [{ name: '@analyst' }],
    updated_at: '2026-12-04T09:58:00Z',
    origin: { tool: 'azimut' },
  }],
  sources: [{
    id: '9b2d7e1a-3c4f-5a5b-8c6d-7e8f9a0b1c2d',
    media: { sha256: 'a'.repeat(64), mime: 'image/svg+xml', filename: 'panel.svg' },
    origin: { tool: 'azimut' },
  }],
};

async function saveProof(page, fixture) {
  await openProofWithPanel(page);
  await page.getByRole('button', { name: 'Save proof', exact: true }).click();
  await expect.poll(() => fixture.proofSaves.length).toBe(1);
}

async function openExport(page) {
  await page.getByRole('button', { name: 'More for this proof' }).click();
  await page.getByRole('button', { name: 'Export OSA…' }).click();
  return page.getByRole('dialog', { name: 'Export OSA' });
}

test('Geo Proof exports the saved proof as an OSA document', async ({ page }) => {
  const fixture = await installAppFixture(page, {
    lookupEntities: { 'proofs/.meta/browser-proof.json': { id: 'browser-proof-entity' } },
    settings: { signature_handle: '@analyst' },
  });
  const asked = [];
  await page.route(`**/api/cases/${CASE_ID}/osa**`, (route) => {
    asked.push(new URL(route.request().url()).pathname + new URL(route.request().url()).search);
    return route.fulfill({
      status: 200,
      contentType: 'application/vnd.osa+json',
      // a name the proof's own would never give, so the saved file shows which one named it
      headers: { 'Content-Disposition': "attachment; filename*=UTF-8''Quay%20at%20dusk.osa.json" },
      body: JSON.stringify(DOCUMENT),
    });
  });
  await saveProof(page, fixture);

  const dialog = await openExport(page);
  await expect(dialog).toContainText('Signed @analyst');
  await expect(dialog).toContainText('This proof as an OSA event');
  await expect(dialog).not.toContainText('Files can carry metadata about who filmed them.');

  const download = page.waitForEvent('download');
  await dialog.getByRole('button', { name: 'Export', exact: true }).click();
  const file = await download;
  expect(file.suggestedFilename()).toBe('Quay at dusk.osa.json');
  const saved = JSON.parse(await readFile(await file.path(), 'utf8'));
  expect(saved.events[0].authors).toEqual([{ name: '@analyst' }]);
  await expect(dialog).toHaveCount(0);
  // asked once, the proof by its name, and saved from that answer
  expect(asked).toEqual(['/api/cases/browser-test/osa?proof=browser-proof']);
  fixture.expectNoUnexpectedRequests();
});

test('with no handle, the dialog names where it is set and exports nothing', async ({ page }) => {
  const fixture = await installAppFixture(page, {
    lookupEntities: { 'proofs/.meta/browser-proof.json': { id: 'browser-proof-entity' } },
    settings: { signature_handle: '' },
  });
  let asked = 0;
  await page.route(`**/api/cases/${CASE_ID}/osa**`, (route) => {
    asked += 1;
    return route.fulfill({ status: 500, body: '' });
  });
  await saveProof(page, fixture);

  const dialog = await openExport(page);
  await expect(dialog.locator('.osa-path li')).toHaveText(['Settings', 'Publishing', 'On proofs', 'Your account handle']);
  await expect(dialog.getByRole('button', { name: 'Export', exact: true })).toBeDisabled();
  await dialog.getByRole('button', { name: 'Open Settings › Publishing' }).click();
  await expect(page.getByRole('heading', { name: 'On proofs' })).toBeVisible();
  expect(asked).toBe(0);
});
