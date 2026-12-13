// Open an exported HTML screen first, emulate 360×780 or 1440×900, then:
// chrome-devtools-axi run < tests/measure_ux_browser.js
const root = await page.eval(() => new URL('../', location.href).href);
if (!root.startsWith('file:') || !root.endsWith('/data/ux-review/')) throw Error('Open a synthetic UX export first');
// Every screen each export lists in its screens.json; prepend `const PHASES = [...]` to pick other exports.
for (const phase of (typeof PHASES === 'undefined' ? ['baseline', 'final'] : PHASES)) {
  await page.open(root + phase + '/screens.json');
  const names = JSON.parse(await page.eval(() => document.body.innerText));
  for (const name of names) {
    await page.open(root + phase + '/' + name + '.html');
    const metrics = await page.eval(() => {
      if (!((innerWidth === 360 && innerHeight === 780) || (innerWidth === 1440 && innerHeight === 900))) throw Error('Wrong viewport');
      const visible = e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden'
        && !e.classList.contains('visually-hidden');
      const controls = [...document.querySelectorAll('a,button,input,select,textarea,summary')].filter(visible).filter(e => !e.classList.contains('skip'));
      return {
        width: innerWidth, height: innerHeight,
        screens: Math.round(document.documentElement.scrollHeight / innerHeight * 10) / 10,
        filled: [...document.querySelectorAll('main .p')].filter(visible).length,
        small: controls.filter(e => { const r = (e.matches('input[type=checkbox],input[type=radio]') && e.closest('label') || e).getBoundingClientRect(); return r.width < 43.9 || r.height < 43.9; }).length,
        overflow: document.documentElement.scrollWidth > innerWidth,
      };
    });
    console.log(JSON.stringify({phase, name, ...metrics}));
  }
}
