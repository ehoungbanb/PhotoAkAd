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

/** Saisie de la valeur au clavier (clic sur la valeur affichée, puis Entrée). */
async function setSlider(page: Page, label: string, value: string): Promise<void> {
  await page.getByRole('button', { name: `Valeur ${label}`, exact: true }).click();
  const box = page.getByRole('textbox', { name: `Valeur ${label}`, exact: true });
  await box.fill(value);
  await box.press('Enter');
}

function slider(page: Page, label: string) {
  return page.getByRole('slider', { name: label, exact: true });
}

async function afterRatio(page: Page): Promise<number> {
  const img = page.locator('img.after');
  await expect(img).toBeVisible();
  return img.evaluate((el) => (el as HTMLImageElement).naturalWidth / (el as HTMLImageElement).naturalHeight);
}

test('import, retouche, preset, synchro et export sans toucher aux originaux', async ({ page }) => {
  test.setTimeout(120_000);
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
  await expect(page.getByRole('button', { name: /Annuler/ }).first()).toBeDisabled();
  await setSlider(page, 'Exposition', '0,4');
  await expect(slider(page, 'Exposition')).toHaveAttribute('aria-valuenow', '0.4');
  await setSlider(page, 'Température', '25');
  await expect(page.locator('.history li')).toHaveCount(3);
  await expect(page.locator('.history li.on')).toHaveText('Température');
  await expect(page.locator('.undo').first()).toBeEnabled();

  // curseur bipolaire rempli depuis le centre ; glissement relatif ; double-clic = 0
  const fill = await slider(page, 'Température').locator('.fill').evaluate((el) => (el as HTMLElement).style.left);
  expect(fill).toBe('50%');
  const box = (await slider(page, 'Contraste').boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 + 10, box.y + box.height / 2, { steps: 4 });
  await page.mouse.up();
  const contrast = Number(await slider(page, 'Contraste').getAttribute('aria-valuenow'));
  expect(contrast).toBeGreaterThan(0);
  expect(contrast).toBeLessThan(10); // 10 px ne font pas un bond de +50
  await slider(page, 'Contraste').dblclick();
  await expect(slider(page, 'Contraste')).toHaveAttribute('aria-valuenow', '0');
  await expect(page.locator('.history li.on')).toHaveText('Contraste');

  // côte à côte : l'« Avant » est la photo d'origine entière
  await page.getByRole('button', { name: 'Côte à côte' }).click();
  await expect(page.locator('.tag', { hasText: 'original entier' })).toBeVisible();
  await page.getByRole('button', { name: 'Rideau' }).click();

  // 3. Format 4:5 : l'aperçu passe au bon rapport (section repliée par défaut)
  await page.getByRole('button', { name: 'Recadrage et rotation' }).click();
  await page.getByRole('group', { name: 'Format' }).getByRole('button', { name: '4:5' }).click();
  await expect.poll(() => afterRatio(page), { timeout: 10_000 }).toBeCloseTo(0.8, 2);

  // côte à côte : « Avant » garde le cadre d'origine (3:4) alors que l'« Après » est en 4:5
  await page.getByRole('button', { name: 'Côte à côte' }).click();
  await expect
    .poll(() =>
      page.locator('img[alt="Avant"]').evaluate((el) => (el as HTMLImageElement).naturalWidth / (el as HTMLImageElement).naturalHeight),
    )
    .toBeCloseTo(0.75, 2);
  await page.getByRole('button', { name: 'Rideau' }).click();

  // 4. Annuler / rétablir
  await page.keyboard.press('Meta+z');
  await expect(page.locator('.history li.on')).toHaveText('Contraste'); // le glissement, avant la remise à zéro
  await expect.poll(() => afterRatio(page)).toBeCloseTo(0.75, 2);
  await page.keyboard.press('Meta+Shift+z');
  await expect(page.locator('.history li.on')).toHaveText('Format 4:5');

  // 5. Preset « Studio chaud »
  await page.getByRole('button', { name: 'Enregistrer…' }).click();
  await page.getByLabel('Nom').fill('Studio chaud');
  await page.locator('.modal').getByRole('button', { name: 'Enregistrer' }).click();
  await expect(page.locator('.list li', { hasText: 'Studio chaud' })).toBeVisible();

  // 6. Synchronisation du cadrage sur tout le lot
  await page.getByRole('button', { name: 'Synchroniser…' }).click();
  const modal = page.locator('.modal');
  await expect(modal.getByLabel('Lumière')).toBeChecked(); // par défaut : tous les modules couleur
  for (const cb of await modal.locator('fieldset.modules input[type=checkbox]').all()) await cb.uncheck();
  await modal.getByLabel('Recadrage et rotation').check();
  await modal.getByLabel(/Tout le lot/).check();
  await modal.getByRole('button', { name: 'Synchroniser' }).click();
  await expect(page.locator('.toast')).toContainText('synchronisés sur 2');

  // la photo suivante a reçu le cadre 4:5 mais pas l'exposition
  await page.keyboard.press('ArrowRight');
  await expect(page.locator('.filename')).toHaveText('seance_02.png');
  await expect(slider(page, 'Exposition')).toHaveAttribute('aria-valuenow', '0');
  await expect.poll(() => afterRatio(page), { timeout: 10_000 }).toBeCloseTo(0.8, 2);

  // 6 bis. Preset fourni « Blanc cassé chaud studio » puis harmonisation du lot
  await page.locator('.list li', { hasText: 'Blanc cassé chaud studio' }).getByRole('button', { name: 'Appliquer' }).click();
  await expect(page.locator('.history li.on')).toHaveText('Preset « Blanc cassé chaud studio »');
  await page.getByRole('button', { name: 'Harmoniser…' }).click();
  const harmo = page.locator('.modal');
  await harmo.getByLabel(/Tout le lot/).check();
  await harmo.getByRole('button', { name: 'Harmoniser' }).click();
  await expect(harmo.locator('table.results tbody tr')).toHaveCount(2, { timeout: 30_000 });
  await harmo.getByRole('button', { name: 'Fermer' }).click();

  // 6 ter. Retouche (Phase 3) : panneau visage, puis un trait de pinceau d'effacement
  await page.getByRole('button', { name: 'Retouche du visage' }).click();
  await expect(page.getByText(/Aucun visage trouvé|visage\(s\) trouvé/)).toBeVisible({ timeout: 15_000 });
  await page.getByRole('button', { name: 'Effacement', exact: true }).click();
  await page.getByRole('button', { name: 'Pinceau', exact: true }).click();
  const layer = page.locator('svg.brush-layer');
  await expect(layer).toBeVisible();
  const lb = (await layer.boundingBox())!;
  await page.mouse.move(lb.x + lb.width * 0.4, lb.y + lb.height * 0.5);
  await page.mouse.down();
  await page.mouse.move(lb.x + lb.width * 0.6, lb.y + lb.height * 0.5, { steps: 6 });
  await page.mouse.up();
  await expect(page.locator('.history li.on')).toHaveText('Effacement');
  await expect(page.getByText('1 trait(s).', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: 'Terminer', exact: true }).click();
  await expect(layer).toHaveCount(0);

  // 7. Export de tout le lot, format Instagram 4:5 (dossier proposé : Exports/<collection>)
  await page.getByRole('button', { name: 'Exporter…' }).click();
  const exp = page.locator('.modal');
  await expect(exp.getByLabel('Chemin du dossier')).toHaveValue(/Exports\/originaux$/);
  await exp.getByLabel('Chemin du dossier').fill(E2E_EXPORT);
  await exp.getByRole('combobox', { name: 'Photos' }).selectOption('tout');
  await exp.getByLabel('Format réseaux').selectOption('4:5');
  await exp.getByRole('button', { name: 'Exporter' }).click();
  await expect(page.locator('.toast')).toContainText('3 photo(s) exportée(s)', { timeout: 30_000 });
  expect(readdirSync(E2E_EXPORT).sort()).toEqual(['seance_01.jpg', 'seance_02.jpg', 'seance_03.jpg']);

  // 7 bis. Tri automatique (Phase 4) : propose, ne change rien tant qu'on n'applique pas
  await page.getByRole('button', { name: /Bibliothèque/ }).first().click();
  await page.getByRole('button', { name: 'Trier…' }).click();
  const tri = page.locator('.modal');
  await tri.getByRole('button', { name: 'Lancer le tri' }).click();
  await expect(tri.locator('.cull-list figure')).toHaveCount(3, { timeout: 30_000 });
  await tri.getByRole('button', { name: 'Fermer' }).click();
  await expect(page.locator('figure.cell.rejected')).toHaveCount(0);

  // 8. Les originaux n'ont pas bougé
  expect(hashes(E2E_PHOTOS)).toEqual(avant);
  expect(existsSync(join(E2E_PHOTOS, 'seance_01.jpg'))).toBe(true);
});
