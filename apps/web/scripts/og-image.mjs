/** Draws public/og.png, the picture shown when a link to the app is shared.
 *  Run after a design change: npm run og */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";

const root = new URL("..", import.meta.url);
const theme = readFileSync(new URL("src/index.css", root), "utf-8");
const colour = (name) => theme.match(new RegExp(`--color-${name}: (#[0-9a-f]{6})`))[1];
const font = (family, file) => {
  const data = readFileSync(new URL(`node_modules/@fontsource-variable/${family}/files/${file}`, root));
  return `url(data:font/woff2;base64,${data.toString("base64")}) format("woff2")`;
};

const sheet = (x, y, turn, fill, sealed) => `
  <g transform="translate(${x} ${y}) rotate(${turn})">
    <rect width="230" height="320" rx="18" fill="${fill}"/>
    ${[180, 146, 166, 118, 160, 98]
      .map((width, line) =>
        sealed.includes(line)
          ? `<rect x="20" y="${66 + line * 38}" width="${width + 8}" height="24" rx="6" fill="${colour(line % 2 ? "ember" : "crimson")}"/>`
          : `<rect x="24" y="${73 + line * 38}" width="${width}" height="9" rx="4.5" fill="${colour("muted")}" opacity="0.55"/>`,
      )
      .join("")}
  </g>`;

const html = `<!doctype html><meta charset="utf-8"><style>
  @font-face { font-family: Display; src: ${font("bricolage-grotesque", "bricolage-grotesque-latin-wght-normal.woff2")}; font-weight: 200 800; }
  @font-face { font-family: Body; src: ${font("instrument-sans", "instrument-sans-latin-wght-normal.woff2")}; font-weight: 400 700; }
  body { margin: 0; width: 1200px; height: 630px; overflow: hidden; background: ${colour("ink")}; color: ${colour("paper")}; }
  h1 { position: absolute; left: 80px; top: 170px; width: 600px; margin: 0; font: 800 68px/1.07 Display; letter-spacing: -0.02em; }
  p { position: absolute; left: 80px; bottom: 70px; margin: 0; font: 500 28px Body; }
  b { position: absolute; left: 80px; top: 70px; font: 700 34px Display; }
  svg { position: absolute; right: 30px; top: 90px; }
</style>
<b>TraceVault</b>
<h1>Ask your company anything. See only what is yours.</h1>
<p>Cited answers, only from documents you may read.</p>
<svg width="450" height="450" viewBox="0 0 450 450">
  ${sheet(20, 80, -14, colour("shade-deep"), [0, 1, 2, 3, 4, 5])}
  ${sheet(100, 45, -3, colour("shade-mid"), [1, 3, 4])}
  ${sheet(190, 68, 9, colour("paper"), [3])}
</svg>`;

const browser = await chromium.launch({ channel: "msedge" });
const page = await browser.newPage({ viewport: { width: 1200, height: 630 } });
await page.setContent(html);
await page.evaluate(() => document.fonts.ready);
await page.screenshot({ path: fileURLToPath(new URL("public/og.png", root)) });
await browser.close();
