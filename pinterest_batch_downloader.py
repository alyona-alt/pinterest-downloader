#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pinterest Batch Downloader
- Takes links from links.txt (same folder), one per line.
- Logs in once (if EMAIL/PASSWORD set), then processes all links.
- Saves into ./output/<PATH_AFTER_USERNAME>:
    e.g. /prayforsmth/broken-glass/     -> output/broken-glass
         /prayforsmth/clipart/mirror/   -> output/clipart/mirror

Install (once):
  pip install selenium webdriver-manager requests

Run:
  python pinterest_batch_downloader.py
"""
import os
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager

# =====================
# CONFIG — EDIT HERE
# =====================
EMAIL = "email@email.com"   # set or leave ""
PASSWORD = "password"         # set or leave ""
LIMIT = 180                                  # 0 => no numeric target
HEADLESS = False                             
MAX_SCROLLS = 220                            
STAGNATION_STOP = 10                         

# =====================
# INTERNALS
# =====================
PINIMG_HOST = "i.pinimg.com"

SCRIPT_DIR = Path(__file__).resolve().parent
LINKS_FILE = SCRIPT_DIR / "links.txt"
OUTPUT_ROOT = SCRIPT_DIR / "output"

def debug(msg: str):
    print(msg, flush=True)

def upgrade_to_originals(url: str) -> str:
    return re.sub(r"/\d+x(?:\d+)?/", "/originals/", url)

def extract_urls_from_dom(driver) -> set[str]:
    urls: set[str] = set()

    # IMG tags (src + srcset)
    imgs = driver.find_elements(By.TAG_NAME, "img")
    for img in imgs:
        for attr in ("src", "data-src", "data-pin-src", "data-lazy-src"):
            u = img.get_attribute(attr)
            if u and u.startswith("http") and PINIMG_HOST in u:
                urls.add(u)
        srcset = img.get_attribute("srcset")
        if srcset:
            for part in srcset.split(","):
                u = part.strip().split(" ")[0]
                if u and PINIMG_HOST in u:
                    urls.add(u)

    # background-image urls in style attributes
    elems = driver.find_elements(By.CSS_SELECTOR, "*[style*='background']")
    for el in elems:
        style = el.get_attribute("style") or ""
        m = re.search(r'url\(["\']?(https?://i\.pinimg\.com/[^"\'\)]+)["\']?\)', style, flags=re.I)
        if m:
            urls.add(m.group(1))

    # inline scripts sometimes carry asset urls
    scripts = driver.find_elements(By.TAG_NAME, "script")
    for s in scripts:
        txt = s.get_attribute("innerHTML") or ""
        for m in re.findall(r"https?://i\.pinimg\.com/[^\s\"')<>]+", txt, flags=re.I):
            urls.add(m.strip('.,);]"\' '))

    # only image extensions
    urls = {u for u in urls if re.search(r"\.(jpg|jpeg|png|gif|webp)(?:[\?#].*)?$", u, flags=re.I)}
    return urls

def download_all(urls: list[str], dest: Path, tries: int=3, pause: float=0.2) -> tuple[int,int]:
    dest.mkdir(parents=True, exist_ok=True)
    ok=failed=0
    headers={"User-Agent":"Mozilla/5.0 (PinterestBatch/1.0)"}
    for u in urls:
        cand = [upgrade_to_originals(u), u]
        fname = os.path.basename(u.split("?")[0])
        out = dest / fname
        if out.exists():
            debug(f"✅ Skip (exists): {fname}")
            continue
        success=False
        for cu in cand:
            for attempt in range(1, tries+1):
                try:
                    with requests.get(cu, headers=headers, timeout=30, stream=True) as r:
                        if r.status_code == 200:
                            with open(out, "wb") as f:
                                for chunk in r.iter_content(8192):
                                    if chunk:
                                        f.write(chunk)
                            debug(f"⬇️  {fname}")
                            ok+=1
                            success=True
                            break
                        else:
                            debug(f"⚠️ HTTP {r.status_code}: {cu} (try {attempt}/{tries})")
                except Exception as e:
                    debug(f"⚠️ {e} for {cu} (try {attempt}/{tries})")
                time.sleep(pause)
            if success:
                break
        if not success:
            failed+=1
            debug(f"❌ Failed: {u}")
    return ok, failed

def create_driver() -> webdriver.Chrome:
    chrome_opts = ChromeOptions()
    if HEADLESS:
        chrome_opts.add_argument("--headless=new")
    chrome_opts.add_argument("--disable-gpu")
    chrome_opts.add_argument("--no-sandbox")
    chrome_opts.add_argument("--window-size=1280,2000")
    chrome_opts.add_argument("--no-first-run")
    chrome_opts.add_argument("--no-default-browser-check")
    driver = webdriver.Chrome(service=ChromeService(ChromeDriverManager().install()), options=chrome_opts)
    return driver


def perform_login(driver, base_origin: str, email: str, password: str, timeout: int=25):
    def dump_debug(stage: str):
        try:
            outdir = (SCRIPT_DIR / "output" / "_debug")
            outdir.mkdir(parents=True, exist_ok=True)
            driver.save_screenshot(str(outdir / f"{stage}.png"))
            with open(outdir / f"{stage}.html", "w", encoding="utf-8") as f:
                f.write(driver.page_source)
            debug(f"🧪 Saved debug snapshot: {outdir}/{stage}.png + .html")
        except Exception as e:
            debug(f"⚠️ Could not write debug snapshot: {e}")

    def safe_click(el):
        try:
            driver.execute_script("arguments[0].scrollIntoView({block:'center'})", el)
        except Exception:
            pass
        try:
            el.click()
            return True
        except Exception:
            try:
                driver.execute_script("arguments[0].click()", el)
                return True
            except Exception:
                return False

    if not email or not password:
        debug("EMAIL/PASSWORD not set — skipping login step.")
        return

    debug("Opening Pinterest home for login...")
    driver.get(base_origin)

    wait = WebDriverWait(driver, timeout)

    # 0) Handle consent / GDPR banners (OneTrust etc.)
    try:
        time.sleep(1.5)
        # common ids / texts for consent buttons
        consent_selectors = [
            '#onetrust-accept-btn-handler',
            'button#onetrust-accept-btn-handler',
            'button[aria-label="Accept all"]',
            'button[aria-label="Alle akzeptieren"]',
            'button:has(span:contains("Accept all"))',  # may not be supported
        ]
        texts = [
            "Accept all", "Alle akzeptieren", "Zustimmen", "I agree", "Agree", "Accept", "Akzeptieren"
        ]
        # Try known ids first
        try:
            btn = driver.find_element(By.CSS_SELECTOR, '#onetrust-accept-btn-handler')
            if safe_click(btn):
                debug("Clicked GDPR: onetrust-accept-btn-handler")
        except Exception:
            # Try by text
            for t in texts:
                try:
                    btn = driver.find_element(By.XPATH, f'//button[.//text()[contains(translate(., "ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÜ", "abcdefghijklmnopqrstuvwxyzäöü"), "{t.lower()}")] or contains(translate(normalize-space(.), "ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÜ", "abcdefghijklmnopqrstuvwxyzäöü"), "{t.lower()}")]')
                    if safe_click(btn):
                        debug(f"Clicked GDPR text button: {t}")
                        break
                except Exception:
                    pass
    except Exception:
        pass

    # 1) Try to open the login dropdown/modal
    login_opened = False
    try:
        # data-test-id first
        el = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, '[data-test-id="login-button"] button, [data-test-id="login-button"]')))
        if safe_click(el):
            login_opened = True
            debug("Clicked login-button via data-test-id.")
    except Exception:
        # Try by visible text in multiple languages
        login_texts = ["Log in", "Anmelden", "Einloggen", "Sign in", "Einloggen", "Accedi", "Se connecter"]
        for t in login_texts:
            try:
                el = wait.until(EC.element_to_be_clickable((By.XPATH, f'//button[.//div[text()="{t}"] or normalize-space()="{t}" or .//span[normalize-space()="{t}"]]')))
                if safe_click(el):
                    login_opened = True
                    debug(f"Clicked login button by text: {t}")
                    break
            except Exception:
                continue

    # 2) If still not opened, go directly to /login/
    if not login_opened:
        try:
            login_url = base_origin.rstrip('/') + "/login/"
            debug(f"Could not click login button; navigating directly to {login_url}")
            driver.get(login_url)
            login_opened = True
        except Exception as e:
            debug(f"⚠️ Direct /login/ navigation failed: {e}")
            dump_debug("login_open_fail_nav")
            return

    # 3) Fill form
    try:
        email_input = WebDriverWait(driver, timeout).until(EC.presence_of_element_located((By.CSS_SELECTOR, '#email, [data-test-id="emailInputField"]')))
        pwd_input = WebDriverWait(driver, timeout).until(EC.presence_of_element_located((By.CSS_SELECTOR, '#password, [data-test-id="passwordInputField"]')))
        email_input.clear()
        email_input.send_keys(email)
        time.sleep(0.2)
        pwd_input.clear()
        pwd_input.send_keys(password)
    except Exception as e:
        debug(f"⚠️ Could not find login form fields: {e}")
        dump_debug("login_form_missing")
        return

    # 4) Submit
    submitted = False
    try:
        submit_btn = driver.find_element(By.CSS_SELECTOR, '[data-test-id="registerFormSubmitButton"] button, [data-test-id="registerFormSubmitButton"]')
        if safe_click(submit_btn):
            submitted = True
    except Exception:
        # fallback submit by Enter key
        try:
            pwd_input.send_keys("\n")
            submitted = True
        except Exception:
            pass

    if not submitted:
        try:
            submit_btn = driver.find_element(By.XPATH, '//button[.//div[text()="Log in"] or normalize-space()="Log in"]')
            if safe_click(submit_btn):
                submitted = True
        except Exception:
            pass

    if not submitted:
        debug("⚠️ Could not submit the login form.")
        dump_debug("login_submit_fail")
        return

    # 5) Wait for login confirmation; detect recaptcha
    logged_in = False
    captcha_detected = False
    for _ in range(60):  # ~30s
        try:
            if driver.execute_script("return document.cookie.includes('_pinterest_sess=')"):
                logged_in = True
                break
        except Exception:
            pass
        # signs of logged-in UI
        try:
            driver.find_element(By.CSS_SELECTOR, '[data-test-id="header-profile"], [data-test-id="settings-button"], [aria-label="Setting"]')
            logged_in = True
            break
        except Exception:
            pass
        # reCAPTCHA iframe
        try:
            if driver.find_elements(By.CSS_SELECTOR, 'iframe[src*="recaptcha"], iframe[title*="challenge"], div.g-recaptcha'):
                captcha_detected = True
        except Exception:
            pass
        time.sleep(0.5)

    if logged_in:
        debug("✅ Login appears successful.")
    else:
        if captcha_detected:
            debug("⚠️ CAPTCHA likely present; please solve it in the window, then re-run or set cookies.json next time.")
        else:
            debug("⚠️ Login not confirmed; continuing anyway.")
        dump_debug("login_not_confirmed")
def sanitize_segment(seg: str) -> str:
    # keep folder separators logic; sanitize per segment only
    seg = seg.strip().strip('/')
    seg = re.sub(r'[^a-zA-Z0-9._-]+', '_', seg)
    return seg or "pinterest_pins"

def output_subpath_from_url(u: str) -> Path:
    """
    Build output subpath as <PATH_AFTER_USERNAME>:
      https://.../prayforsmth/broken-glass/   -> 'broken-glass'
      https://.../prayforsmth/clipart/mirror/ -> 'clipart/mirror'
    """
    p = urlparse(u)
    parts = [x for x in p.path.split('/') if x]
    # skip the username part (parts[0]) if present
    sub_parts = parts[1:] if len(parts) >= 1 else []
    if not sub_parts:
        sub_parts = ["pinterest_pins"]
    # sanitize each segment independently
    clean_parts = [sanitize_segment(s) for s in sub_parts]
    return Path(*clean_parts)

def collect_and_download(driver, target_url: str, out_dir: Path, limit: int, max_scrolls: int, stagnation_stop: int):
    debug(f"Opening: {target_url}")
    driver.get(target_url)

    # wait for images
    WebDriverWait(driver, 25).until(lambda d: len(d.find_elements(By.TAG_NAME, "img")) > 0)

    seen: set[str] = set()
    stagnation = 0
    last_count = 0

    effective_limit = limit if (isinstance(limit, int) and limit > 0) else 10**9

    for i in range(max_scrolls):
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(1.0 + (i%5)*0.18)

        current = extract_urls_from_dom(driver)
        seen |= current

        debug(f"Scroll {i+1}: collected {len(seen)} unique images")
        if len(seen) >= effective_limit:
            debug(f"Reached limit ({limit}).")
            break

        if len(seen) == last_count:
            stagnation += 1
        else:
            stagnation = 0
            last_count = len(seen)

        if stagnation >= stagnation_stop:
            debug("No new content detected — stopping.")
            break

    # dedup on upgraded
    dedup = []
    seen_up = set()
    for u in sorted(seen):
        up = upgrade_to_originals(u)
        if up not in seen_up:
            seen_up.add(up)
            dedup.append(up)

    debug(f"Total collected: {len(dedup)} (after upgrading to /originals/)")
    out_dir.mkdir(parents=True, exist_ok=True)
    ok, failed = download_all(dedup, out_dir)
    debug(f"Done. Downloaded: {ok}, Failed: {failed}")

def main():
    if not LINKS_FILE.exists():
        raise SystemExit(f"links.txt not found at: {LINKS_FILE}")

    urls = [ln.strip() for ln in LINKS_FILE.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if not urls:
        raise SystemExit("links.txt is empty. Put one Pinterest URL per line.")

    driver = create_driver()

    # Determine base origin from the first link (for login)
    first = urls[0]
    parsed = urlparse(first)
    base_origin = f"{parsed.scheme}://{parsed.netloc}" if "pinterest." in parsed.netloc else "https://www.pinterest.com"

    # Login once (if creds set)
    try:
        perform_login(driver, base_origin, EMAIL, PASSWORD, timeout=25)
    except Exception as e:
        debug(f"⚠️ Login flow failed: {e}")

    # Process each link
    for idx, u in enumerate(urls, 1):
        subpath = output_subpath_from_url(u)    # e.g., 'broken-glass' or 'clipart/mirror'
        out_dir = OUTPUT_ROOT / subpath
        debug(f"\n=== [{idx}/{len(urls)}] {u} -> {out_dir}")
        try:
            collect_and_download(driver, u, out_dir, LIMIT, MAX_SCROLLS, STAGNATION_STOP)
        except Exception as e:
            debug(f"⚠️ Failed to process {u}: {e}")

    driver.quit()
    debug("\nAll done.")

if __name__ == "__main__":
    main()
