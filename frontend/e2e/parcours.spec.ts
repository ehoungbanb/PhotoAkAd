import { Page, expect, test } from '@playwright/test';
import { createHash } from 'node:crypto';
import { existsSync, readdirSync, readFileSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { E2E_EXPORT, E2E_PHOTOS } from '../playwright.config';

function hashes(dir: string): Record<string, string> {
  return Object.fromEntries(
    readdirSync(dir).map((f) => [f, createHash('sha256').update(readFileSync(join(dir, f))).digest('hex')]),
  );
}

/** Un <input type="range"> se règle par script, comme le ferait un glissement. */
async function setSlider(page: Page, label: string, value: number): Promise<void> {
  await page.getByLabel(label, { exact: true }).evaluate((el, v) => {
    const input = el as HTMLInputElement;
    input.value = String(v);
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
  }, value);
}

async function afterRatio(page: Page): Promise<number> {
  const img = page.locator('img.after');
  await expect(img).toBeVisible();
  return img.evaluate((el) => (el as HTMLImageElement).naturalWidth / (el as HTMLImageElement).naturalHeight);
}

test('import, retouche, preset, synchro et export sans toucher aux originaux', async ({ page }) => {
  rmSync(E2E_EXPORT, { recursive: true, force: true });
  const avant = hashes(E2E_PHOTOS);

  // 1. Import
  await page.goto('/');
  await expect(page.getByText('Aucun dossier importé')).toBeVisible();
  await page.getByRole('button', { name: 'Importer un dossier' }).first().click();
  await page.getByLabel('Chemin du dossier').fill(E2E_PHOTOS);
  await page.getByRole('button', { name: 'Importer', exact: true }).click();
  const cells = page.locator('figure.cell img');
  await expect(cells).toHaveCount(3, { timeout: 30_000 });

  // 2. Retouche de la photo de référence
  await page.locator('figure.cell', { hasText: 'seance_01.jpg' }).dblclick();
  await expect(page.locator('.filename')).toHaveText('seance_01.jpg');
  await expect(page.locator('.tag', { hasText: 'Avant' })).toBeVisible();
  await expect(page.locator('.tag', { hasText: 'Après' })).toBeVisible();
  await setSlider(page, 'Exposition', 40);
  await setSlider(page, 'Température', 25);
  await expect(page.locator('.history li')).toHaveCount(3);
  await expect(page.locator('.history li.on')).toHaveText('Température');

  // 3. Format 4:5 : l'aperçu passe au bon rapport
  await page.getByRole('group', { name: 'Format' }).getByRole('button', { name: '4:5' }).click();
  await expect.poll(() => afterRatio(page), { timeout: 10_000 }).toBeCloseTo(0.8, 2);

  // 4. Annuler / rétablir
  await page.keyboard.press('Meta+z');
  await expect(page.locator('.history li.on')).toHaveText('Température');
  await expect.poll(() => afterRatio(page)).toBeCloseTo(0.75, 2);
  await page.keyboard.press('Meta+Shift+z');
  await expect(page.locator('.history li.on')).toHaveText('Format 4:5');

  // 5. Preset « Studio chaud » (réglages de base seulement)
  await page.getByRole('button', { name: 'Enregistrer…' }).click();
  await page.getByLabel('Nom').fill('Studio chaud');
  await page.locator('.modal').getByRole('button', { name: 'Enregistrer' }).click();
  await expect(page.locator('.list li', { hasText: 'Studio chaud' })).toBeVisible();

  // 6. Synchronisation du cadrage sur tout le lot
  await page.getByRole('button', { name: 'Synchroniser…' }).click();
  const modal = page.locator('.modal');
  await modal.getByLabel('Réglages de base').uncheck();
  await modal.getByLabel('Recadrage et rotation').check();
  await modal.getByLabel(/Tout le lot/).check();
  await modal.getByRole('button', { name: 'Synchroniser' }).click();
  await expect(page.locator('.toast')).toContainText('synchronisés sur 2');

  // la photo suivante a reçu le cadre 4:5 mais pas l'exposition
  await page.keyboard.press('ArrowRight');
  await expect(page.locator('.filename')).toHaveText('seance_02.png');
  await expect(page.getByLabel('Exposition', { exact: true })).toHaveValue('0');
  await expect.poll(() => afterRatio(page), { timeout: 10_000 }).toBeCloseTo(0.8, 2);

  // 7. Export de tout le lot, format Instagram 4:5
  await page.getByRole('button', { name: 'Exporter…' }).click();
  const exp = page.locator('.modal');
  await exp.getByLabel('Chemin du dossier').fill(E2E_EXPORT);
  await exp.getByLabel('Photos').selectOption('tout');
  await exp.getByLabel('Format réseaux').selectOption('4:5');
  await exp.getByRole('button', { name: 'Exporter' }).click();
  await expect(page.locator('.toast')).toContainText('3 photo(s) exportée(s)', { timeout: 30_000 });
  expect(readdirSync(E2E_EXPORT).sort()).toEqual(['seance_01.jpg', 'seance_02.jpg', 'seance_03.jpg']);

  // 8. Les originaux n'ont pas bougé
  expect(hashes(E2E_PHOTOS)).toEqual(avant);
  expect(existsSync(join(E2E_PHOTOS, 'seance_01.jpg'))).toBe(true);
});
