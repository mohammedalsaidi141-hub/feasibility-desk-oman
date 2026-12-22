# -*- coding: utf-8 -*-
"""Browser check for UI v3: desktop 1440 and mobile 390 (plus 360 / 430 overflow checks), dark default and light pages.

    python app/shoot.py [--url http://127.0.0.1:8000] [--out app/screenshots] [--ai] [--light] [--prefix ui-v3]

Per viewport it: waits for the answer and the map, screenshots §01 (map hero) and every section §02-§05, clicks every
site pin on the map, checks there is no product switch (ammonia only), drags the plant-size slider and a cost slider,
toggles depreciation and the O2 credit, and checks for console errors and horizontal overflow.
--ai also writes the report (uses the LLM if it is on: 1 cheap call). --chat "question" asks the Desk assistant
(slide-over) and screenshots the streamed answer; the mechanical-design panel is checked against the engine result.
--light uses the "light pages" theme (the dark look is the default whatever the system scheme is).
"""
import argparse
import os

from playwright.sync_api import sync_playwright

ap = argparse.ArgumentParser()
ap.add_argument("--url", default="http://127.0.0.1:8000")
ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "screenshots"))
ap.add_argument("--prefix", default="ui-v3")
ap.add_argument("--ai", action="store_true")
ap.add_argument("--light", action="store_true")
ap.add_argument("--chat", action="append", default=[], help="question to ask the Desk assistant (repeatable; one LLM call each when the AI is on)")
ap.add_argument("--chat-mobile", action="append", default=[], help="different question(s) for the 390 px run")
ap.add_argument("--scheme", default="light", choices=["light", "dark"], help="the browser's system colour scheme")
args = ap.parse_args()
os.makedirs(args.out, exist_ok=True)

errors, notes = [], []


def wait_answer(pg, timeout=120000):
    pg.wait_for_function("() => !document.querySelector('#answer').hasAttribute('data-busy') && !document.querySelector('#answer').hasAttribute('data-loading')", timeout=timeout)


def wait_idle(pg, ms=400):
    wait_answer(pg)
    pg.wait_for_timeout(ms)
    wait_answer(pg)


def overflow(pg, name, width):
    sw = pg.evaluate("document.documentElement.scrollWidth")
    if sw > width:
        wide = pg.evaluate("""(w) => Array.from(document.querySelectorAll('body *')).filter(e => {
            const r = e.getBoundingClientRect(); return r.right > w + 1 && r.width > 0 && getComputedStyle(e).position !== 'fixed'
          }).slice(0, 6).map(e => e.tagName + '#' + e.id + '.' + String(e.className).slice(0, 40) + ' ' + Math.round(e.getBoundingClientRect().right))""", width)
        errors.append(f"{name}: horizontal overflow, scrollWidth {sw} > {width}: {wide}")


def go(pg, n):
    sel = "#stepper a" if pg.viewport_size["width"] > 1180 else "#mobsteps a"
    pg.click(f"{sel}[data-view='{n}']")
    pg.wait_for_timeout(500)


with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
    sfx = "-light" if args.light else ""
    for name, vp, mobile in (("desktop", {"width": 1440, "height": 1000}, False), ("mobile", {"width": 390, "height": 844}, True)):
        ctx = b.new_context(viewport=vp, device_scale_factor=2 if mobile else 1, is_mobile=mobile, has_touch=mobile, color_scheme=args.scheme)
        if args.light:
            ctx.add_init_script("try { localStorage.setItem('fdesk-theme', 'light') } catch (e) {}")
        pg = ctx.new_page()
        pg.on("console", lambda m, n=name: m.type == "error" and errors.append(f"{n}: console: {m.text}"))
        pg.on("pageerror", lambda e, n=name: errors.append(f"{n}: pageerror: {e}"))
        pg.on("response", lambda r, n=name: r.status >= 400 and errors.append(f"{n}: HTTP {r.status} {r.url} {(r.request.post_data or '')[:200]} -> {r.text()[:200]}"))
        tag = f"{args.prefix}-{name}{sfx}"
        pg.goto(args.url)
        pg.wait_for_selector(".tile .tv:not(:has(.skeleton))", timeout=120000)
        wait_answer(pg)
        pg.wait_for_function("() => document.querySelectorAll('#sites .srow span:not(.na)').length >= 6", timeout=240000)
        try:
            pg.wait_for_function("() => window.__mapReady === true", timeout=45000)
        except Exception:
            notes.append(f"{name}: map not ready in 45 s")
        pg.wait_for_timeout(2500)
        mode = pg.evaluate("document.querySelector('.mk-pin') ? 'gl' : document.querySelector('.om-pin') ? 'three' : 'none'")
        notes.append(f"{name}: map mode {mode}")
        pg.screenshot(path=os.path.join(args.out, f"{tag}-s1.png"))
        overflow(pg, name + " s1", vp["width"])

        # every site pin (falls back to the list rows when the map has no pins)
        lede0 = pg.inner_text("#ansLine")
        pins = pg.locator(".mk-pin, .om-pin")
        n = pins.count()
        visited = []
        for i in range(n):
            site = pins.nth(i).get_attribute("data-site")
            pg.evaluate("(s) => { const e = document.querySelector(`.mk-pin[data-site=\"${s}\"], .om-pin[data-site=\"${s}\"]`); e.click(); }", site)
            pg.wait_for_timeout(300)
            wait_idle(pg)
            lede = pg.inner_text("#ansLine")
            if site.split(" (")[0].replace(" Island", "") not in lede:
                errors.append(f"{name}: after clicking pin {site} the answer says: {lede[:80]}")
            visited.append(site.split(" (")[0])
        notes.append(f"{name}: clicked {n} pins: {', '.join(visited)}")
        if n:
            pg.wait_for_timeout(2600)
            pg.screenshot(path=os.path.join(args.out, f"{tag}-s1-flown.png"))
        pg.click("#mapOver")
        # back to Duqm via the list
        pg.click("#sites .srow[data-site^='Duqm']")
        wait_idle(pg)

        # plant size slider: drag on the range input
        before = pg.inner_text(".tile:nth-child(5) .tv")
        pg.eval_on_selector("#capRange", "(e) => { e.value = 700; e.dispatchEvent(new Event('input', {bubbles: true})); }")
        wait_idle(pg, 700)
        after = pg.inner_text(".tile:nth-child(5) .tv")
        if before == after:
            errors.append(f"{name}: plant-size slider did not change the cost to build ({before})")
        if "kt" not in pg.inner_text("#ansCase") and "Mt" not in pg.inner_text("#ansCase"):
            errors.append(f"{name}: answer case line missing size")
        # price: type one
        pg.fill("#price", "1500")
        wait_idle(pg, 600)
        if "makes money" not in pg.inner_text("#ansLine") and "loses money" not in pg.inner_text("#ansLine"):
            errors.append(f"{name}: price change did not update the sentence")
        pg.click("#resetAll")
        wait_idle(pg, 600)

        # ammonia only: no product switch in the UI
        if pg.locator("#procSeg, [data-proc='green_hydrogen']").count():
            errors.append(f"{name}: a product switch / hydrogen option is still on the page")
        if pg.locator("#prodTag").is_visible() and "ammonia" not in pg.inner_text("#prodTag").lower():
            errors.append(f"{name}: product label is not green ammonia")

        # sections
        for v in (2, 3, 4, 5):
            go(pg, v)
            wait_idle(pg, 600)
            if v == 3:
                pg.click("#depMode [data-dep='macrs7']")
                wait_idle(pg, 800)
                pg.click("#o2Mode [data-o2='on']")
                wait_idle(pg, 800)
                if pg.locator("#cftPanel").is_hidden():
                    errors.append(f"{name}: cash-flow table panel hidden")
                pg.wait_for_timeout(300)
            if v == 4:
                pg.wait_for_selector("#sitecmp svg", timeout=240000)
                pg.wait_for_selector("#scenarios table", timeout=240000)
                pg.wait_for_selector("#smTable table", timeout=240000)
                r = pg.locator("#keyInputs .slider-row input[type=range]").first
                r.evaluate("(e) => { e.value = e.min; e.dispatchEvent(new Event('input', {bubbles: true})); }")
                wait_idle(pg, 700)
                if not pg.locator("#slim .pill").count():
                    errors.append(f"{name}: slim answer bar empty on section 4")
            if v == 5:
                pg.wait_for_selector("#consTable table", timeout=240000)
                if args.ai:
                    pg.click("#genReport")
                    pg.wait_for_selector(".rep-headline", timeout=90000)
            pg.wait_for_timeout(400)
            pg.screenshot(path=os.path.join(args.out, f"{tag}-s{v}.png"), full_page=True)
            overflow(pg, f"{name} s{v}", vp["width"])
        # mechanical design panel: hidden when the engine has no mech_design block, rendered when it has one
        go(pg, 2)
        has_md = pg.evaluate("fetch('api/evaluate', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'}).then(r => r.json()).then(r => !!r.mech_design)")
        if has_md != pg.locator("#mechPanel").is_visible():
            errors.append(f"{name}: mech panel visible={pg.locator('#mechPanel').is_visible()} but engine mech_design={has_md}")
        notes.append(f"{name}: engine mech_design present: {has_md}")
        if has_md:
            pg.locator("#mechPanel").scroll_into_view_if_needed()
            pg.wait_for_timeout(300)
            pg.locator("#mechPanel").screenshot(path=os.path.join(args.out, f"{tag}-mech.png"))
        # Desk assistant: open from the header on any section, ask, wait for the streamed answer to finish
        go(pg, 3)
        pg.click("#askBtn")
        pg.wait_for_selector("#asst.in", timeout=5000)
        pg.wait_for_selector("#asstLog .starters button", timeout=10000)
        pg.wait_for_timeout(300)
        pg.screenshot(path=os.path.join(args.out, f"{tag}-asst-empty.png"))
        overflow(pg, name + " assistant empty", vp["width"])
        qs = args.chat_mobile if (mobile and args.chat_mobile) else args.chat
        for q in qs:
            pg.fill("#asstInput", q)
            pg.press("#asstInput", "Enter")
            pg.wait_for_selector("#asstLog .amsg.bot", timeout=15000)
            pg.wait_for_function("() => { const b = document.querySelectorAll('#asstLog .amsg.bot'); return b.length && !b[b.length - 1].classList.contains('streaming'); }", timeout=150000)
            pg.wait_for_timeout(400)
        if qs:
            last = pg.locator("#asstLog .amsg.bot").last
            body = last.inner_text()
            notes.append(f"{name}: assistant reply ({len(body)} chars): {body[:200]!r}")
            if last.locator(".cite").count() == 0:
                errors.append(f"{name}: assistant reply has no citation tags")
            if not last.locator(".srcs").count():
                errors.append(f"{name}: assistant reply has no sources list")
            cite = last.locator(".md .cite").first
            if cite.count() and cite.get_attribute("data-tag")[0] != "W":
                cite.click()
                pg.wait_for_timeout(400)
            pg.screenshot(path=os.path.join(args.out, f"{tag}-asst-chat.png"))
            overflow(pg, name + " assistant chat", vp["width"])
            if last.locator("[data-use]").count():
                last.locator("[data-use]").first.click()
                wait_idle(pg, 600)
        pg.click("#asstClose")
        pg.wait_for_timeout(300)
        go(pg, 1)
        wait_idle(pg, 1500)
        overflow(pg, name + " s1 end", vp["width"])
        if mobile:
            for wdt in (360, 430):
                pg.set_viewport_size({"width": wdt, "height": 800})
                pg.wait_for_timeout(600)
                for v in (1, 2, 3, 4, 5):
                    go(pg, v)
                    pg.wait_for_timeout(500)
                    overflow(pg, f"mobile{wdt} s{v}", wdt)
        ctx.close()
    b.close()
print("\n".join(notes))
print("\n".join(errors) if errors else "no console errors, no horizontal overflow, every check passed")
print("saved to", args.out)
