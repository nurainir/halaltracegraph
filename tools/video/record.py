"""Record the HalalTrace Graph demo following the 2-minute script. Output: rec.webm + offset.txt"""
import asyncio, math, subprocess, sys, time, glob, os
from playwright.async_api import async_playwright

W, H = 1600, 800
OUT = "/home/claude/video/raw"
os.makedirs(OUT, exist_ok=True)
for f in glob.glob(OUT + "/*"): os.remove(f)

CURSOR_JS = """
document.addEventListener('DOMContentLoaded', () => {
  const st = document.createElement('style');
  st.textContent = `#fc{position:fixed;z-index:99999;left:-60px;top:-60px;width:26px;height:26px;pointer-events:none;
    filter:drop-shadow(0 2px 3px rgba(0,0,0,.45));transition:transform .08s}
   #fc.down{transform:scale(.85)}
   .rip{position:fixed;z-index:99998;width:14px;height:14px;margin:-7px 0 0 -7px;border-radius:50%;pointer-events:none;
    border:3px solid #1456d6;animation:rip .55s ease-out forwards}
   @keyframes rip{to{transform:scale(4);opacity:0}}`;
  document.head.append(st);
  const c = document.createElement('div'); c.id = 'fc';
  c.innerHTML = '<svg viewBox="0 0 24 24" width="26" height="26"><path d="M3 2l7 19 2.6-7.6L20 11z" fill="#111" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
  document.body.append(c);
  addEventListener('mousemove', e => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px'; }, true);
  addEventListener('mousedown', e => { c.classList.add('down');
    const r = document.createElement('div'); r.className = 'rip'; r.style.left = e.clientX + 'px'; r.style.top = e.clientY + 'px'; document.body.append(r); setTimeout(() => r.remove(), 600); }, true);
  addEventListener('mouseup', () => c.classList.remove('down'), true);
});
"""

async def main():
    srv = subprocess.Popen([sys.executable, "-m", "http.server", "8770", "-d", "/home/claude/halaltrace/web"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    await asyncio.sleep(1)
    async with async_playwright() as p:
        br = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        ctx = await br.new_context(viewport={"width": W, "height": H}, record_video_dir=OUT,
                                   record_video_size={"width": W, "height": H})
        await ctx.add_init_script(CURSOR_JS)
        pg = await ctx.new_page()
        t_ctx = time.time()
        await pg.goto("http://localhost:8770/index.html")
        await pg.wait_for_selector("body[data-ready='1']", timeout=60000)
        await pg.wait_for_selector("img.its-logo")
        await asyncio.sleep(0.6)
        t0 = time.time()
        offset = t0 - t_ctx
        print("offset", offset)
        pos = {"x": 800, "y": 120}
        await pg.mouse.move(pos["x"], pos["y"])

        async def at(t):
            d = t0 + t - time.time()
            if d > 0: await asyncio.sleep(d)

        async def glide(x, y, dur=0.9):
            sx, sy = pos["x"], pos["y"]
            n = max(int(dur * 60), 1)
            for i in range(1, n + 1):
                k = i / n; e = k * k * (3 - 2 * k)
                await pg.mouse.move(sx + (x - sx) * e, sy + (y - sy) * e)
                await asyncio.sleep(dur / n)
            pos["x"], pos["y"] = x, y

        async def center(sel):
            bb = await pg.locator(sel).first.bounding_box()
            return bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2

        async def goto_el(sel, dur=0.9):
            x, y = await center(sel); await glide(x, y, dur)

        async def click_el(sel, dur=0.9):
            await goto_el(sel, dur); await asyncio.sleep(0.12); await pg.mouse.down(); await asyncio.sleep(0.08); await pg.mouse.up()

        async def scroll(y):
            await pg.evaluate(f"window.scrollTo({{top:{y},behavior:'smooth'}})")

        # ---- Scene 1 (0-14): overview ----
        await at(1.5);  await goto_el("#engine-badge", 1.2)
        await at(6.0);  await goto_el(".node[data-id='p']", 1.4)
        await at(10.0); await goto_el("#products li[aria-selected='true']", 1.2)

        # ---- Scene 2 (14-30): E471 ----
        await at(14.5); await click_el(".node[data-id='i:e471']", 1.2)
        await at(19.0); await goto_el("#verdict-card .chip", 1.2)
        await at(24.0); await goto_el(".node[data-id='o:e471']", 1.2)
        await at(27.0); await goto_el(".node[data-id='i:e471']", 0.9)

        # ---- Scene 3 (30-42): vector search ----
        await at(30.5); await click_el("#find-q", 1.0)
        await pg.keyboard.type("mono dan digliserida asam lemak", delay=45)
        await at(35.5); await click_el("#find-form button", 0.8)
        await at(38.0); await goto_el("#find-results li:first-child", 1.0)

        # ---- Scene 4 (42-62): chicken nuggets ----
        await at(42.0); await click_el("#product-filter", 1.0)
        await pg.keyboard.type("nugget", delay=70)
        await at(44.8); await click_el("#products li:has-text('Frozen Chicken Nuggets')", 0.9)
        await at(48.0); await goto_el(".node[data-id='i:chicken-breast']", 1.0)
        await at(51.0); await goto_el(".node[data-id='s:Mitra Poultry Slaughterhouse']", 1.0)
        await at(54.0); await goto_el(".node[data-id='c:Mitra Poultry Slaughterhouse']", 0.9)
        await at(56.5); await goto_el(".node[data-id='s:Golden Wheat Milling']", 0.9)
        await at(58.5); await goto_el(".node[data-id='s:Nusantara Salt Works']", 0.8)
        await at(60.3); await goto_el(".node[data-id='s:Bumbu Rasa Seasonings']", 0.8)

        # ---- Scene 5 (62-84): revoke poultry certificate ----
        await at(62.5); await goto_el("#btn-revoke-poultry", 1.3)
        await at(65.5); await pg.mouse.down(); await asyncio.sleep(0.08); await pg.mouse.up()
        await at(70.0); await goto_el("#verdict-card .chip", 1.2)
        await at(76.0); await goto_el("#verdict-card ul", 1.0)
        await at(80.0); await goto_el(".node[data-id='c:Mitra Poultry Slaughterhouse']", 1.2)

        # ---- Scene 6 (84-104): audit trail + log ----
        await at(84.5); await goto_el("#audit-card h2", 1.2)
        await at(88.0); await goto_el("#audit-card li.current", 1.0)
        await at(93.0); await goto_el("#audit-card li:not(.current)", 1.0)
        await at(97.0); await scroll(900)
        await at(98.5); await goto_el("#panel-log tbody tr:first-child", 1.0)
        await at(102.0); await scroll(0)

        # ---- Scene 7 (104-114): error ----
        await at(104.5); await click_el("#btn-error", 1.2)
        await at(108.0); await scroll(900)
        await at(109.0); await goto_el("#panel-log tbody tr:first-child", 1.0)
        await at(113.0); await scroll(0)

        # ---- Scene 8 (114-120): close ----
        await at(115.0); await goto_el("#engine-badge", 1.2)
        await at(120.5)
        vid = await pg.video.path()
        await ctx.close(); await br.close()
        open(OUT + "/offset.txt", "w").write(str(offset))
        print("video", vid)
    srv.terminate()

asyncio.run(main())
