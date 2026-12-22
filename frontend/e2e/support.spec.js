import { test, expect } from '@playwright/test';
import { installAppFixture, openProofWithPanel } from './app.fixture.js';
import { KOFI_URL, SITE_URL, TIP_LINES } from '../src/lib/support.js';

test('opens from Tip in the top bar, reaches nothing until a link is pressed, and steps aside', async ({ page }) => {
  const fixture = await installAppFixture(page);
  const outside = [];
  page.on('request', (request) => {
    if (new URL(request.url()).hostname !== '127.0.0.1') outside.push(request.url());
  });
  await page.goto('/#media');
  const button = page.locator('header.topbar').getByRole('button', { name: 'Tip', exact: true });
  await expect(button).toBeVisible();
  await expect(button).toHaveAttribute('title', 'Support & feedback');

  await button.click();
  const dialog = page.getByRole('dialog', { name: 'Support & feedback' });
  await expect(dialog).toBeVisible();
  const tip = dialog.getByRole('link', { name: 'Tip on Ko-fi' });
  await expect(tip).toHaveAttribute('href', KOFI_URL);
  await expect(tip).toHaveAttribute('target', '_blank');
  await expect(tip).toHaveAttribute('rel', 'noreferrer');

  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(button).toBeFocused();
  expect(outside).toEqual([]);
  fixture.expectNoUnexpectedRequests();
});

test('turns its line on a press without ever moving the tip under the cursor', async ({ page }) => {
  await installAppFixture(page);
  await page.goto('/#media');
  await page.locator('header.topbar').getByRole('button', { name: 'Tip', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Support & feedback' });
  const words = dialog.locator('.words');
  const tip = dialog.getByRole('link', { name: 'Tip on Ko-fi' });
  // measured once the dialog has finished coming in, which grows it the last few pixels
  await expect(dialog).toBeVisible();
  await page.evaluate(() => Promise.all(document.getAnimations()
    .filter((one) => Number.isFinite(one.effect?.getComputedTiming().endTime))
    .map((one) => one.finished.catch(() => {}))));
  const firstTip = await tip.boundingBox();
  const firstWords = await words.boundingBox();
  // the tip takes its whole line, and the foot says who makes Azimut
  expect(Math.abs(firstTip.width - firstWords.width)).toBeLessThan(1);
  await expect(dialog.locator('.made').getByRole('link')).toHaveAttribute('href', SITE_URL);

  const seen = new Set();
  for (let press = 0; press < 400 && seen.size < TIP_LINES.length; press += 1) {
    const line = (await words.textContent()).trim();
    expect(TIP_LINES).toContain(line);
    seen.add(line);
    expect(await tip.boundingBox()).toEqual(firstTip);
    expect((await words.boundingBox()).height).toBe(firstWords.height);
    await words.click();
    await expect(words).not.toHaveText(line);
  }
  expect(seen.size).toBe(TIP_LINES.length);
});

test('beats the heart every ten minutes in sight, until Support is opened', async ({ page }) => {
  await page.clock.install();
  await installAppFixture(page);
  await page.goto('/#media');
  const support = page.locator('header.topbar').getByRole('button', { name: 'Tip', exact: true });
  const heart = support.locator('.heart');
  await expect(heart).toBeVisible();
  await expect(heart).not.toHaveClass(/beat/);
  // grey like the marks beside it between beats
  const colour = (locator) => locator.evaluate((node) => getComputedStyle(node).color);
  expect(await colour(heart)).toBe(await colour(support.locator('span').last()));
  await page.clock.fastForward('09:00');
  await expect(heart).not.toHaveClass(/beat/);
  await page.clock.fastForward('01:00');
  await expect(heart).toHaveClass(/beat/);

  await support.click();
  await page.keyboard.press('Escape');
  const still = await heart.elementHandle();
  for (let i = 0; i < 3; i += 1) await page.clock.fastForward('10:00');
  expect(await still.evaluate((node) => node.isConnected)).toBe(true);
});

for (const [why, setUp] of [
  ['with the switch off', (page) => installAppFixture(page, { settings: { support_heartbeat: false } })],
  ['under reduced motion', async (page) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await installAppFixture(page);
  }],
]) {
  test(`keeps the heart still ${why}`, async ({ page }) => {
    await page.clock.install();
    await setUp(page);
    await page.goto('/#media');
    const heart = page.locator('header.topbar .tip-btn .heart');
    await expect(heart).toBeVisible();
    for (let i = 0; i < 3; i += 1) await page.clock.fastForward('10:00');
    await expect(heart).not.toHaveClass(/beat/);
  });
}

test('takes a problem to the report in Settings', async ({ page }) => {
  await installAppFixture(page);
  await page.goto('/#media');
  await page.locator('header.topbar').getByRole('button', { name: 'Tip', exact: true }).click();
  await page.getByRole('dialog', { name: 'Support & feedback' }).getByRole('button', { name: 'Report a problem' }).click();
  await expect(page.getByRole('dialog', { name: 'Support & feedback' })).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Report an issue' })).toBeVisible();
});

test('keeps the theme switch alone at the foot of the rail', async ({ page }) => {
  await installAppFixture(page);
  await page.goto('/#media');
  const rail = page.locator('.rail');
  await expect(rail.getByRole('button', { name: 'Tip', exact: true })).toHaveCount(0);
  const theme = await rail.getByRole('button', { name: /^(Light|Dark)$/ }).boundingBox();
  const box = await rail.boundingBox();
  expect(theme.y + theme.height).toBeGreaterThan(box.y + box.height - 24);
});

test('leaves the last entry of the rail within reach in a short window', async ({ page }) => {
  await installAppFixture(page);
  await page.goto('/#media');
  await page.setViewportSize({ width: 1000, height: 420 });
  const theme = page.locator('.rail').getByRole('button', { name: /^(Light|Dark)$/ });
  await theme.scrollIntoViewIfNeeded();
  await expect(theme).toBeInViewport({ ratio: 1 });
});

test('leaves a quiet link in the foot of Home', async ({ page }) => {
  await installAppFixture(page);
  await page.goto('/#overview');
  const link = page.locator('.foot').getByRole('link', { name: 'Support Azimut on Ko-fi' });
  await link.scrollIntoViewIfNeeded();
  await expect(link).toHaveAttribute('href', KOFI_URL);
  await expect(link).toHaveAttribute('rel', 'noreferrer');
});

// The tip card's memory, past its first days and never asked (lib/supportAsk.js).
const USED = { days: 3, last_day: '2000-01-01', asked: '', asked_day: '', quiet_day: '', quiet_until: '' };
const CARD = 'Has Azimut helped you?';

async function saveProof(page, fixture) {
  const n = fixture.proofSaves.length;
  await page.getByRole('button', { name: 'Save proof', exact: true }).click();
  await expect.poll(() => fixture.proofSaves.length).toBe(n + 1);
}

test('asks once a version from under Tip, a moment after a proof is saved', async ({ page }) => {
  const fixture = await installAppFixture(page, { settings: { support_ask: { ...USED } } });
  const outside = [];
  page.on('request', (request) => {
    if (new URL(request.url()).hostname !== '127.0.0.1') outside.push(request.url());
  });
  await openProofWithPanel(page);
  // today is a day of use, counted once the settings are read
  await expect.poll(() => fixture.settings.support_ask.days).toBe(4);
  await saveProof(page, fixture);
  await expect(page.getByText(/^Proof saved/)).toBeVisible();
  const card = page.getByRole('dialog', { name: CARD });
  await expect(card).toBeVisible();
  expect(fixture.settings.support_ask).toMatchObject({ asked: fixture.settings.version });
  // it hangs from Tip, takes no focus and blocks nothing
  const tip = await page.locator('header.topbar .tip-btn').boundingBox();
  const box = await card.boundingBox();
  expect(box.y).toBeGreaterThan(tip.y + tip.height);
  expect(Math.abs(box.x + box.width - (tip.x + tip.width))).toBeLessThan(40);
  await expect(card.getByRole('button', { name: 'Later' })).not.toBeFocused();
  const support = card.getByRole('link', { name: 'Support' });
  await expect(support).toHaveAttribute('href', KOFI_URL);
  await expect(support).toHaveAttribute('target', '_blank');
  await expect(support).toHaveAttribute('rel', 'noreferrer');

  await page.keyboard.press('Escape');
  await expect(card).toHaveCount(0);
  // another save this version asks nothing, and the save is whole
  await saveProof(page, fixture);
  await page.waitForTimeout(2500);
  await expect(card).toHaveCount(0);
  expect(outside).toEqual([]);
  fixture.expectNoUnexpectedRequests();
});

test('thanks on Support and keeps away for a year', async ({ page, context }) => {
  const fixture = await installAppFixture(page, { settings: { support_ask: { ...USED } } });
  // the tab Ko-fi would open, answered here so nothing leaves the machine
  await context.route('https://ko-fi.com/**', (route) => route.fulfill({ contentType: 'text/html', body: '<p>Ko-fi</p>' }));
  await openProofWithPanel(page);
  await saveProof(page, fixture);
  const card = page.getByRole('dialog', { name: CARD });
  const opened = context.waitForEvent('page');
  await card.getByRole('link', { name: 'Support' }).click();
  await (await opened).close();
  await expect(page.getByRole('dialog', { name: 'Thank you.' })).toBeVisible();
  await expect(page.getByRole('dialog', { name: 'Thank you.' })).toHaveCount(0, { timeout: 5000 });
  const until = fixture.settings.support_ask.quiet_until;
  expect(until > fixture.settings.support_ask.asked_day).toBe(true);
});

test('stays away from a newcomer, whose save goes on as before', async ({ page }) => {
  const fixture = await installAppFixture(page, { settings: { support_ask: { ...USED, days: 0, last_day: '' } } });
  await openProofWithPanel(page);
  await saveProof(page, fixture);
  await expect(page.getByText(/^Proof saved/)).toBeVisible();
  await page.waitForTimeout(2500);
  await expect(page.getByRole('dialog', { name: CARD })).toHaveCount(0);
  expect(fixture.settings.support_ask.days).toBe(1);
});

test('a save that fails says so and brings no card', async ({ page }) => {
  const fixture = await installAppFixture(page, { settings: { support_ask: { ...USED } } });
  await openProofWithPanel(page);
  let refused = 0;
  await page.route('**/api/cases/*/proofs', (route) => {
    if (route.request().method() !== 'POST') return route.fallback();
    refused += 1;
    return route.fulfill({ status: 500, contentType: 'application/json', body: '{"detail":"disk full"}' });
  });
  await page.getByRole('button', { name: 'Save proof', exact: true }).click();
  await expect(page.getByText(/^Save failed/)).toBeVisible();
  await page.waitForTimeout(2500);
  expect(refused).toBe(1);
  await expect(page.getByRole('dialog', { name: CARD })).toHaveCount(0);
  expect(fixture.settings.support_ask.asked).toBe('');
});

test("keeps away on the day What's new showed", async ({ page }) => {
  const fixture = await installAppFixture(page, {
    settings: { support_ask: { ...USED }, version: '0.3.5', whats_new_seen: '0.3.4' },
  });
  await page.goto('/');
  await expect.poll(() => fixture.settings.support_ask.quiet_day).not.toBe('');
  expect(fixture.settings.support_ask).toMatchObject({ days: 4, asked: '' });
});

test('Tip pressed under the card opens the dialog, and the card does not come back after it', async ({ page }) => {
  const fixture = await installAppFixture(page, { settings: { support_ask: { ...USED } } });
  await openProofWithPanel(page);
  await saveProof(page, fixture);
  const card = page.getByRole('dialog', { name: CARD });
  await expect(card).toBeVisible();
  await page.locator('header.topbar .tip-btn').click();
  await expect(card).toHaveCount(0);
  await expect(page.locator('[aria-modal="true"]')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.locator('[aria-modal="true"]')).toHaveCount(0);
  await expect(card).toHaveCount(0);
});
