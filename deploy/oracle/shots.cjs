// CI only: opens the app as a signed-in Tailscale user and saves what it looks like.
const { createRequire } = require('module');
const { chromium } = createRequire(process.cwd() + '/')('playwright');

(async () => {
  const browser = await chromium.launch();
  for (const [device, viewport] of Object.entries({
    desktop: { width: 1280, height: 850 },
    phone: { width: 390, height: 844 },
  })) {
    const context = await browser.newContext({
      viewport,
      extraHTTPHeaders: { 'Tailscale-User-Login': 'tester@example.com' },
    });
    const page = await context.newPage();
    page.on('pageerror', (error) => console.log('page error:', error.message));
    await page.goto('http://localhost:8080/login');
    await page.waitForURL(/dashboard|onboarding/, { timeout: 60000 });
    console.log(device, 'signed in, landed on', new URL(page.url()).pathname);
    for (const path of ['wardrobe', 'suggest', 'settings', 'outfits']) {
      await page.goto('http://localhost:8080/dashboard/' + path);
      await page.waitForTimeout(4000);
      await page.screenshot({ path: `${device}-${path}.png`, fullPage: path === 'settings' });
    }
    await context.close();
  }
  await browser.close();
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
