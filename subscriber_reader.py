#!/usr/bin/env python3
"""
Prenumerantläsare – körs på StorErik via GitHubs self-hosted runner (var 5:e minut).

Läser Flow Gods prenumerantinlägg ("Subscribers") med en OSYNLIG webbläsare som har
en egen X-profil (helt skild från din vanliga Chrome), låter Claude tolka dem med samma
regler som agent.py och skriver resultatet till docs/subscriber.json.

Engångsinloggning:  python subscriber_reader.py --login
Miljövariabler:     ANTHROPIC_API_KEY (GitHub Secret), FLOW_PROFILE_DIR (valfri),
                    FLOW_WINDOW_MINUTES (hur gamla inlägg som tas med, standard 30)
"""
from __future__ import annotations

import base64
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import agent  # samma prompt, tolkning och hjälpfunktioner som GitHub-agenten

ROOT = Path(__file__).resolve().parent
SUB_FILE = ROOT / "docs" / "subscriber.json"
PUB_FILE = ROOT / "docs" / "signals.json"
PROFILE_DIR = os.environ.get("FLOW_PROFILE_DIR") or str(Path(os.environ.get("LOCALAPPDATA", Path.home())) / "flow-runner" / "xprofile")
WINDOW_MIN = int(os.environ.get("FLOW_WINDOW_MINUTES", "30"))
HANDLE = agent.X_USERNAME  # FL0WG0D (två nollor)

# Läser ut alla inlägg som syns på sidan. Körs i webbläsaren.
EXTRACT_JS = r"""
(handle) => [...document.querySelectorAll('article')].map(a => {
  const t = a.querySelector('time');
  const link = t && t.closest('a') ? t.closest('a').getAttribute('href') : '';
  const texts = [...a.querySelectorAll('[data-testid="tweetText"]')].map(e => e.innerText);
  const imgs = [...a.querySelectorAll('img')].map(i => i.src).filter(s => s.includes('pbs.twimg.com/media/'));
  return {
    link, time: t ? t.getAttribute('datetime') : null,
    own: link.toLowerCase().startsWith('/' + handle.toLowerCase() + '/status/'),
    subscriber: /\bSubscribers\b/.test(a.innerText),
    text: texts[0] || '', quoted: texts.slice(1).join('\n'), images: imgs.slice(0, 4),
  };
})
"""


def log(msg: str) -> None:
    agent.log(msg)


def login() -> int:
    """Öppnar ett SYNLIGT fönster med runnerns egen profil så att du kan logga in på X en gång."""
    from playwright.sync_api import sync_playwright
    Path(PROFILE_DIR).mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(PROFILE_DIR, headless=False, viewport={"width": 1100, "height": 900})
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://x.com/login")
        print("\nLogga in på X i fönstret som öppnades. Stäng sedan fönstret, så sparas inloggningen.\n")
        try:
            page.wait_for_event("close", timeout=0)
        except Exception:
            pass
        ctx.close()
    print("Inloggningen sparad i", PROFILE_DIR)
    return 0


def collect(page) -> list[dict]:
    posts: dict[str, dict] = {}
    for url in (f"https://x.com/{HANDLE}", f"https://x.com/{HANDLE}/with_replies"):
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        try:
            page.wait_for_selector("article", timeout=20000)
        except Exception:
            if "login" in page.url or page.locator('a[href="/login"]').count():
                raise RuntimeError("Inte inloggad på X – kör: python subscriber_reader.py --login")
            raise
        for _ in range(2):  # scrolla lite så att den senaste halvtimmen säkert laddas
            page.mouse.wheel(0, 2500)
            page.wait_for_timeout(1200)
        for item in page.evaluate(EXTRACT_JS, HANDLE):
            if item["own"] and item["time"]:
                pid = item["link"].rstrip("/").split("/")[-1].split("?")[0]
                if pid.isdigit():
                    posts.setdefault(pid, {**item, "id": pid})
    return sorted(posts.values(), key=lambda p: int(p["id"]))  # äldst först


def image_block(ctx, url: str) -> dict | None:
    big = url.split("?")[0] + "?format=jpg&name=large"
    try:
        r = ctx.request.get(big, timeout=30000)
        if r.ok:
            ctype = (r.headers.get("content-type") or "image/jpeg").split(";")[0]
            if ctype not in ("image/jpeg", "image/png", "image/webp", "image/gif"):
                ctype = "image/jpeg"
            return {"type": "image", "source": {"type": "base64", "media_type": ctype,
                                                 "data": base64.b64encode(r.body()).decode()}}
    except Exception as e:
        log(f"  kunde inte hämta bild: {e}")
    return None


def analyze(ctx, post: dict, prev: str, recent: str) -> list[dict]:
    content = [b for b in (image_block(ctx, u) for u in post["images"]) if b]
    text = f"Inläggets text:\n{post['text']}\n\nPublicerat: {post['time']}"
    if post["quoted"]:
        text += f"\n\nFlow God svarar på/citerar detta inlägg:\n{post['quoted']}"
    if recent:
        text += f"\n\nSenaste signalerna (sammanhang):\n{recent}"
    if prev:
        text += f"\n\nTidigare heatmap-nivåer (senaste 24 h):\n{prev}"
    content.append({"type": "text", "text": text})
    resp = agent.http_json(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        data={"model": agent.CLAUDE_MODEL, "max_tokens": 1500, "system": agent.SYSTEM_PROMPT,
              "messages": [{"role": "user", "content": content}]},
        timeout=180,
    )
    out = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
    return agent.parse_response(out)


def main() -> int:
    if "--login" in sys.argv:
        return login()
    from playwright.sync_api import sync_playwright

    sub = agent.load_json(SUB_FILE, {"updated_at": None, "signals": []})
    pub = agent.load_json(PUB_FILE, {"signals": []})
    known = {s["post_id"] for s in sub["signals"] + pub["signals"]}
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=WINDOW_MIN)

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(PROFILE_DIR, headless=True, viewport={"width": 1200, "height": 2000})
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            posts = collect(page)
            fresh = [x for x in posts if x["subscriber"] and x["id"] not in known
                     and datetime.fromisoformat(x["time"].replace("Z", "+00:00")) >= cutoff
                     and agent.worth_analyzing({"images": x["images"], "text": x["text"]})]
            log(f"{len(posts)} egna inlägg på sidan, {len(fresh)} nya prenumerantinlägg att tolka")
            new = []
            for post in fresh:
                so_far = list(reversed(new)) + sub["signals"] + pub["signals"]
                try:
                    results = analyze(ctx, post, agent.previous_levels_text(so_far), agent.recent_signals_text(so_far))
                except Exception as e:
                    log(f"Analys misslyckades för {post['id']}: {e}")
                    continue
                log(f"{post['id']}: " + (", ".join(f"{r['type']} {r['ticker']}" for r in results) or "brus"))
                for r in results:
                    r.update({"source": "subscriber", "post_id": post["id"],
                              "post_url": f"https://x.com/{HANDLE}/status/{post['id']}", "posted_at": post["time"]})
                    new.append(r)
                    agent.notify(r)
        finally:
            ctx.close()

    if new:
        sub["signals"] = (list(reversed(new)) + sub["signals"])[:agent.MAX_SIGNALS]
        sub["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        agent.save_json(SUB_FILE, sub)
    log(f"Klart: {len(new)} nya prenumerantsignaler")
    return 0


if __name__ == "__main__":
    sys.exit(main())
