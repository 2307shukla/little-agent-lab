// README screenshots through Edge's DevTools protocol: light and dark (desktop) and phone.
// Run scripts/screenshots.ps1 (starts a headless Edge and calls this). Usage: node screenshots.mjs <debug-port> <output-folder>
import { writeFileSync } from "node:fs";
import { join } from "node:path";

const [port = "9334", out = "."] = process.argv.slice(2);
const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
const page = targets.find((t) => t.type === "page");
const ws = new WebSocket(page.webSocketDebuggerUrl);
let id = 0;
const pending = new Map();
ws.onmessage = (m) => { const msg = JSON.parse(m.data); if (pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); } };
await new Promise((r) => (ws.onopen = r));
const send = (method, params = {}) => new Promise((r) => { const n = ++id; pending.set(n, r); ws.send(JSON.stringify({ id: n, method, params })); });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
await send("Page.enable");

async function shot(name, { width, height, scale = 1, mobile = false, dark = false }) {
  await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: scale, mobile });
  await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: dark ? "dark" : "light" }] });
  if (mobile) await send("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
  await send("Page.navigate", { url: "http://localhost:3000/" });
  await sleep(7000);  // documents, chats and the latest chat load
  const shotResult = await send("Page.captureScreenshot", { format: "png" });
  writeFileSync(join(out, `${name}.png`), Buffer.from(shotResult.result.data, "base64"));
  console.log(`${name}.png ${width}x${height}${dark ? " dark" : ""}${mobile ? " phone" : ""}`);
}

await shot("light", { width: 1280, height: 800 });
await shot("dark", { width: 1280, height: 800, dark: true });
await shot("phone", { width: 390, height: 844, scale: 2, mobile: true });
ws.close();
