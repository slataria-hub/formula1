/* Local R17 browser rehearsal. Uses only a temporary private copy and synthetic import. */
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');

const playwrightPath = process.env.F1_PLAYWRIGHT_MODULE;
const chromiumPath = process.env.F1_CHROMIUM_PATH;
assert.ok(playwrightPath && chromiumPath, 'Set F1_PLAYWRIGHT_MODULE and F1_CHROMIUM_PATH to existing local tools.');
const { chromium } = require(playwrightPath);
const project = path.resolve(__dirname, '..', '..', '..', '..');
const privateRoot = path.resolve(project, 'private', 'f1009-v05-r17', 'browser-rehearsal');
const candidate = path.resolve(__dirname, '..', 'web', 'preview');
const inputSite = path.resolve(project, 'private', 'f1009-v05-r16', 'candidate', 'site');

function safeFile(root, pathname) {
  const decoded = decodeURIComponent(pathname.split('?')[0]);
  const rel = decoded.replace(/^\/+/, '');
  const target = path.resolve(root, rel || 'index.html');
  assert.ok(target.startsWith(root + path.sep) || target === root, 'Path escapes static fixture');
  return target;
}

async function main() {
  fs.mkdirSync(privateRoot, { recursive: true });
  const site = fs.mkdtempSync(path.join(privateRoot, 'site-'));
  assert.ok(path.resolve(site).startsWith(privateRoot + path.sep), 'Temporary site escaped private rehearsal directory');
  let browser, server;
  const requests = [], external = [], errors = [], statuses = [];
  try {
    fs.cpSync(candidate, site, { recursive: true });
    for (const name of ['official.json', 'visual-media.json', 'operational.json', 'operational-manifest.json']) {
      fs.copyFileSync(path.join(inputSite, name), path.join(site, name));
    }
    const data = JSON.parse(fs.readFileSync(path.join(site, 'official.json'), 'utf8'));
    const maxSeason = Math.max(...data.events.filter(e => e.sessions?.some(s => s.kind === 'race' && s.results?.length >= 2)).map(e => e.season));
    const event = [...data.events].reverse().find(e => e.season === maxSeason && e.sessions?.some(s => s.kind === 'race' && s.results?.length >= 2));
    assert.ok(event, 'Verified historical data lacks a race roster for a private import fixture');
    const race = event.sessions.find(s => s.kind === 'race' && s.results?.length >= 2);
    const finishers = race.results.slice(0, 2);
    const publicFixture = {
      schema: 'f1009-forecast/1', eventId: event.id, sessionId: race.id, phase: 'post-Q',
      createdAtUTC: '2034-12-01T00:00:00Z', cutoffUTC: '2035-01-01T00:00:00Z', modelVersion: 'BROWSER_TEST_ONLY',
      historicalSha256: 'a'.repeat(64), trainingEventIds: Array.from({ length: 8 }, (_, i) => `fixture-train-${i}`),
      validationEventIds: Array.from({ length: 4 }, (_, i) => `fixture-validation-${i}`), validationLogLoss: 0.5,
      sourceEvidence: [{ source: 'F1DB' }, { source: 'jolpica' }],
      rows: finishers.map((r, i) => ({ driverId: r.driverId, constructorId: r.constructorId, winProbability: i ? 0.35 : 0.65 })),
      publicationAuthorized: true
    };
    const publicBytes = Buffer.from(JSON.stringify(publicFixture));
    const publicHash = crypto.createHash('sha256').update(publicBytes).digest('hex');
    fs.writeFileSync(path.join(site, 'forecast.json'), publicBytes);
    fs.writeFileSync(path.join(site, 'release-manifest.json'), JSON.stringify({
      contractVersion: 1, publicationAuthorized: true, releaseId: 'b'.repeat(64),
      sourceTag: data.sources.find(s => s.provider === 'F1DB')?.revision, formedAt: '2034-12-01T00:01:00Z',
      forecastExtension: {
        version: 1, schema: publicFixture.schema, payloadSha256: publicHash, rightsReviewSha256: 'c'.repeat(64),
        historicalSha256: publicFixture.historicalSha256, modelVersion: publicFixture.modelVersion,
        phase: publicFixture.phase, cutoffUTC: publicFixture.cutoffUTC, provenanceSha256: 'd'.repeat(64), publicationAuthorized: true
      }
    }));

    server = http.createServer((req, res) => {
      requests.push({ method: req.method, url: req.url });
      if (req.method !== 'GET' && req.method !== 'HEAD') { res.writeHead(405).end(); return; }
      const file = safeFile(site, new URL(req.url, 'http://127.0.0.1').pathname);
      if (!fs.existsSync(file) || !fs.statSync(file).isFile()) { res.writeHead(404).end(); return; }
      const ext = path.extname(file);
      const mime = ext === '.html' ? 'text/html' : ext === '.mjs' ? 'text/javascript' : ext === '.css' ? 'text/css' : 'application/json';
      res.writeHead(200, { 'content-type': mime + '; charset=utf-8', 'cache-control': 'no-store' });
      if (req.method === 'HEAD') res.end(); else fs.createReadStream(file).pipe(res);
    });
    await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
    const address = server.address();
    browser = await chromium.launch({ headless: true, executablePath: chromiumPath });
    const context = await browser.newContext();
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    page.on('pageerror', e => errors.push(String(e)));
    page.on('response', r => statuses.push({ status: r.status(), url: r.url() }));
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.hostname === '127.0.0.1') return route.continue();
      external.push(url.origin);
      return route.abort();
    });
    await page.goto(`http://127.0.0.1:${address.port}/`, { waitUntil: 'domcontentloaded' });
    await page.locator('.app-sidebar nav [data-tab="forecast"]').waitFor();
    await page.locator('.app-sidebar nav [data-tab="forecast"]').click();
    await page.locator('#fc-message').waitFor();
    await page.locator('.forecast-table tbody tr').first().waitFor();
    assert.equal(await page.locator('.forecast-table tbody tr').count(), 2, 'Authorized forecast fixture did not render');
    assert.match(await page.locator('#fc-message').textContent(), /Публичный baseline/);
    fs.unlinkSync(path.join(site, 'forecast.json'));
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.locator('.app-sidebar nav [data-tab="forecast"]').waitFor();
    await page.locator('.app-sidebar nav [data-tab="forecast"]').click();
    await page.locator('#fc-message').waitFor();
    assert.match(await page.locator('#fc-message').textContent(), /Разрешённый публичный прогноз пока недоступен/);
    assert.ok(statuses.some(r => r.status === 404 && r.url.endsWith('/forecast.json')), 'Missing forecast was not exercised');

    await page.locator('.app-sidebar nav [data-tab="gps"]').click();
    await page.locator('#year').selectOption(String(event.season));
    await page.locator(`[data-event="${event.id}"]`).first().click();
    await page.locator(`[data-forecast-gp="${event.id}"]`).click();
    await page.locator('#fc-private-import').waitFor();
    const storageBefore = await page.evaluate(() => JSON.stringify(Object.fromEntries(Object.keys(localStorage).sort().map(k => [k, localStorage.getItem(k)]))));
    const fixture = { ...publicFixture, publicationAuthorized: false };
    await page.locator('#fc-private-import').setInputFiles({
      name: 'synthetic-private-forecast.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(fixture))
    });
    await page.getByText('Частный файл открыт в памяти.', { exact: false }).waitFor();
    assert.ok(await page.locator('.forecast-table tbody tr').count() === 2, 'Private import did not render the expected rows');
    const storageAfter = await page.evaluate(() => JSON.stringify(Object.fromEntries(Object.keys(localStorage).sort().map(k => [k, localStorage.getItem(k)]))));
    assert.equal(storageAfter, storageBefore, 'Private import changed browser localStorage');
    assert.ok(external.every(origin => origin === 'https://raw.githubusercontent.com'), 'Unexpected external network target');
    assert.ok(requests.every(r => r.method === 'GET' || r.method === 'HEAD'), 'Browser rehearsal sent a write request');
    assert.deepEqual(errors, [], 'Browser page errors occurred');
    console.log(JSON.stringify({ status: 'PASS', public_forecast_release_binding_fixture: 'PASS', forecast_missing: 'graceful', gp_button: 'PASS', private_import: 'PASS', localStorage_unchanged: true, sports_requests: 0, blocked_readonly_github_metadata_requests: external.length, write_requests: 0, page_errors: 0, fixture_classification: 'synthetic local browser test only; not a real forecast or attestation' }, null, 2));
    await context.close();
  } finally {
    if (browser) await browser.close();
    if (server) await new Promise(resolve => server.close(resolve));
    const resolvedRoot = path.resolve(privateRoot) + path.sep;
    const resolvedSite = path.resolve(site) + path.sep;
    assert.ok(resolvedSite.startsWith(resolvedRoot), 'Refusing cleanup outside private rehearsal directory');
    fs.rmSync(site, { recursive: true, force: true });
  }
}

main().catch(e => { console.error(e.stack || String(e)); process.exitCode = 1; });
