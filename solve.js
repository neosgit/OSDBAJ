// Solves the JS anti-bot challenge page: runs the obfuscated script in jsdom,
// intercepts the form submit, and prints the GET URL that must be requested to
// receive the pass-cookie.
const fs = require('fs');
const { JSDOM, VirtualConsole } = require('jsdom');

const html = fs.readFileSync(process.argv[2], 'utf8');
const pageUrl = process.argv[3] || 'https://opensourcedbajobs.com/';

const vc = new VirtualConsole(); // swallow jsdom nav warnings

const dom = new JSDOM(html, {
  url: pageUrl,
  runScripts: 'dangerously',
  pretendToBeVisual: true,
  virtualConsole: vc,
  beforeParse(window) {
    window.HTMLFormElement.prototype.submit = function () {
      const u = new URL(this.action, pageUrl);
      for (const el of this.elements) {
        if (el.name) u.searchParams.set(el.name, el.value);
      }
      window.__submitURL = u.toString();
    };
    // capture XHR fallback path (only used for real bots)
    const XO = window.XMLHttpRequest.prototype.open;
    window.XMLHttpRequest.prototype.open = function (m, u) {
      window.__submitURL = new URL(u, pageUrl).toString();
      return XO.apply(this, arguments);
    };
  },
});

setTimeout(() => {
  const url = dom.window.__submitURL;
  if (url) { console.log(url); process.exit(0); }
  console.error('NO_SUBMIT_URL');
  process.exit(1);
}, 2500);
