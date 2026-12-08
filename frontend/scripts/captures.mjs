// Captures d'écran de l'interface pour la démo (serveur lancé sur le port 8765).
// Usage : node scripts/captures.mjs ../demo/captures
import { chromium } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';

const out = process.argv[2] ?? '../demo/captures';
mkdirSync(out, { recursive: true });
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 2 });
const shot = (name) => page.screenshot({ path: join(out, name) });

await page.goto('http://127.0.0.1:8765/');
const opt = await page.locator('select.collection option', { hasText: 'photoshoot-studio' }).getAttribute('value');
await page.locator('select.collection').selectOption(opt);
await page.locator('figure.cell img').first().waitFor();
await page.waitForTimeout(1500);
await shot('ui-01-bibliotheque.png');

await page.locator('figure.cell', { hasText: 'IMG_0164.png' }).dblclick();
await page.locator('img.after').waitFor();
await page.waitForTimeout(2000);
await shot('ui-02-retouche-rideau.png');

await page.getByRole('button', { name: 'Côte à côte' }).click();
await page.waitForTimeout(2000);
await shot('ui-03-cote-a-cote.png');

await page.getByRole('button', { name: 'Recadrer' }).click();
await page.waitForTimeout(2000);
await shot('ui-04-recadrage.png');
await page.getByRole('button', { name: 'Valider le cadre' }).click();

await page.getByRole('button', { name: 'Synchroniser…' }).click();
await page.waitForTimeout(500);
await shot('ui-05-synchronisation.png');
await page.keyboard.press('Escape');

await page.getByRole('button', { name: 'Exporter…' }).click();
await page.waitForTimeout(500);
await shot('ui-06-export.png');

await browser.close();
console.log('captures écrites dans', out);
