#!/usr/bin/env python3
"""BrowserBuddy server - launches Firefox and accepts automation commands over HTTP."""

import argparse
import configparser
import json
import os
import shutil
import signal
import sys
import tempfile
import time
import traceback
import zipfile
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from threading import Event

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.support.ui import WebDriverWait, Select
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    NoSuchElementException,
    TimeoutException,
    WebDriverException,
    StaleElementReferenceException,
)

try:
    from webdriver_manager.firefox import GeckoDriverManager
except ImportError:
    GeckoDriverManager = None

PORT = 9557
HOST = "127.0.0.1"
PROJECT_DIR = Path(__file__).parent
SCREENSHOT_DIR = PROJECT_DIR / "screenshots"
PAGES_DIR = PROJECT_DIR / "pages"
ARCHIVE_DIR = PROJECT_DIR / "archives"
FIREFOX_DIR = Path.home() / ".mozilla" / "firefox"

shutdown_event = Event()


# ---------------------------------------------------------------------------
# Firefox profile helpers
# ---------------------------------------------------------------------------

def find_profiles():
    """Return dict of {name: absolute_path} for all Firefox profiles."""
    ini = FIREFOX_DIR / "profiles.ini"
    if not ini.exists():
        return {}
    cfg = configparser.ConfigParser()
    cfg.read(ini)
    profiles = {}
    for section in cfg.sections():
        if not section.startswith("Profile"):
            continue
        name = cfg.get(section, "Name", fallback=None)
        path = cfg.get(section, "Path", fallback=None)
        is_relative = cfg.getboolean(section, "IsRelative", fallback=True)
        if name and path:
            full = FIREFOX_DIR / path if is_relative else Path(path)
            profiles[name] = str(full)
    return profiles


def find_default_profile():
    """Return the path of the default Firefox profile."""
    ini = FIREFOX_DIR / "profiles.ini"
    if not ini.exists():
        return None
    cfg = configparser.ConfigParser()
    cfg.read(ini)
    # Check Install section for default
    for section in cfg.sections():
        if section.startswith("Install"):
            default = cfg.get(section, "Default", fallback=None)
            if default:
                return str(FIREFOX_DIR / default)
    # Fallback: first profile
    profiles = find_profiles()
    if profiles:
        return next(iter(profiles.values()))
    return None


def copy_profile(src, dst):
    """Copy a Firefox profile, skipping caches."""
    shutil.copytree(
        src, dst,
        ignore=shutil.ignore_patterns(
            "cache2", "startupCache", "shader-cache",
            "safebrowsing", "thumbnails", "*.tmp",
            "lock", ".parentlock",
        ),
        copy_function=shutil.copy2,
        symlinks=False,
    )


# ---------------------------------------------------------------------------
# Session archiving
# ---------------------------------------------------------------------------

def archive_session():
    """Archive screenshots/ and pages/ into a timestamped zip, then clear them."""
    has_screenshots = SCREENSHOT_DIR.exists() and any(SCREENSHOT_DIR.iterdir())
    has_pages = PAGES_DIR.exists() and any(PAGES_DIR.iterdir())
    if not has_screenshots and not has_pages:
        return None

    ARCHIVE_DIR.mkdir(exist_ok=True)
    stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
    zip_path = ARCHIVE_DIR / f"session_{stamp}.zip"

    file_count = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for src_dir in (SCREENSHOT_DIR, PAGES_DIR):
            if not src_dir.exists():
                continue
            for f in sorted(src_dir.iterdir()):
                if f.is_file():
                    zf.write(f, f"{src_dir.name}/{f.name}")
                    file_count += 1

    # Clear the source directories
    for src_dir in (SCREENSHOT_DIR, PAGES_DIR):
        if src_dir.exists():
            shutil.rmtree(src_dir)
            src_dir.mkdir()

    print(f"Archived {file_count} file(s) → {zip_path}")
    return str(zip_path)


# ---------------------------------------------------------------------------
# Key name mapping
# ---------------------------------------------------------------------------

SPECIAL_KEYS = {
    "enter": Keys.ENTER, "return": Keys.RETURN, "tab": Keys.TAB,
    "escape": Keys.ESCAPE, "esc": Keys.ESCAPE,
    "backspace": Keys.BACKSPACE, "delete": Keys.DELETE,
    "up": Keys.ARROW_UP, "down": Keys.ARROW_DOWN,
    "left": Keys.ARROW_LEFT, "right": Keys.ARROW_RIGHT,
    "home": Keys.HOME, "end": Keys.END,
    "pageup": Keys.PAGE_UP, "pagedown": Keys.PAGE_DOWN,
    "f1": Keys.F1, "f2": Keys.F2, "f3": Keys.F3, "f4": Keys.F4,
    "f5": Keys.F5, "f6": Keys.F6, "f7": Keys.F7, "f8": Keys.F8,
    "f9": Keys.F9, "f10": Keys.F10, "f11": Keys.F11, "f12": Keys.F12,
    "ctrl": Keys.CONTROL, "control": Keys.CONTROL,
    "alt": Keys.ALT, "shift": Keys.SHIFT, "meta": Keys.META,
    "space": Keys.SPACE,
}


# ---------------------------------------------------------------------------
# Browser wrapper
# ---------------------------------------------------------------------------

class BrowserBuddy:
    def __init__(self, profile_path, copy=False):
        self.original_profile = profile_path
        self.temp_dir = None

        if copy:
            self.temp_dir = tempfile.mkdtemp(prefix="bb_profile_")
            dest = os.path.join(self.temp_dir, "profile")
            print(f"Copying profile to {dest} ...")
            copy_profile(profile_path, dest)
            use_profile = dest
        else:
            use_profile = profile_path

        options = Options()
        options.add_argument("-profile")
        options.add_argument(use_profile)

        # Find geckodriver
        service = self._get_service()

        print(f"Launching Firefox (profile: {use_profile}) ...")
        self.driver = webdriver.Firefox(service=service, options=options)
        self.driver.implicitly_wait(2)
        print("Firefox is running.")

    def _get_service(self):
        # Try system geckodriver first
        for path in ["/usr/bin/geckodriver", "/usr/local/bin/geckodriver"]:
            if os.path.isfile(path):
                print(f"Using system geckodriver: {path}")
                return Service(path)
        # Try webdriver-manager
        if GeckoDriverManager:
            print("Downloading geckodriver via webdriver-manager ...")
            path = GeckoDriverManager().install()
            return Service(path)
        raise RuntimeError(
            "geckodriver not found. Install it with: sudo pacman -S geckodriver"
        )

    def cleanup(self):
        try:
            self.driver.quit()
        except Exception:
            pass
        if self.temp_dir:
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    # -- Command dispatch ------------------------------------------------

    def execute(self, action, params):
        handler = getattr(self, f"cmd_{action}", None)
        if not handler:
            return {"ok": False, "error": f"Unknown command: {action}"}
        try:
            return {"ok": True, **handler(params)}
        except NoSuchElementException as e:
            return {"ok": False, "error": f"Element not found: {e.msg}"}
        except TimeoutException:
            return {"ok": False, "error": "Timed out waiting for element"}
        except StaleElementReferenceException:
            return {"ok": False, "error": "Element is stale (page may have changed)"}
        except WebDriverException as e:
            return {"ok": False, "error": str(e.msg or e)}
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    # -- Commands --------------------------------------------------------

    def cmd_navigate(self, p):
        url = p["url"]
        if not url.startswith(("http://", "https://", "about:", "file://")):
            url = "https://" + url
        self.driver.get(url)
        return {"url": self.driver.current_url, "title": self.driver.title}

    def cmd_back(self, p):
        self.driver.back()
        return {"url": self.driver.current_url, "title": self.driver.title}

    def cmd_forward(self, p):
        self.driver.forward()
        return {"url": self.driver.current_url, "title": self.driver.title}

    def cmd_refresh(self, p):
        self.driver.refresh()
        return {"url": self.driver.current_url, "title": self.driver.title}

    def cmd_info(self, p):
        return {
            "url": self.driver.current_url,
            "title": self.driver.title,
            "tabs": len(self.driver.window_handles),
        }

    def cmd_screenshot(self, p):
        SCREENSHOT_DIR.mkdir(exist_ok=True)
        name = p.get("name") or time.strftime("%Y-%m-%d_%H-%M-%S")
        if not name.endswith(".png"):
            name += ".png"
        path = SCREENSHOT_DIR / name
        self.driver.save_screenshot(str(path))
        return {"path": str(path)}

    def cmd_click(self, p):
        el = self._find(p["selector"])
        el.click()
        return {"clicked": p["selector"]}

    def cmd_type(self, p):
        el = self._find(p["selector"])
        text = p["text"]
        if p.get("clear", True):
            el.clear()
        el.send_keys(text)
        return {"typed": text, "into": p["selector"]}

    def cmd_fill(self, p):
        """Clear field and type text."""
        el = self._find(p["selector"])
        el.clear()
        el.send_keys(p["text"])
        return {"filled": p["selector"], "text": p["text"]}

    def cmd_submit(self, p):
        el = self._find(p["selector"])
        el.submit()
        return {"submitted": p["selector"]}

    def cmd_text(self, p):
        selector = p.get("selector")
        if not selector or selector == "body":
            text = self.driver.find_element(By.TAG_NAME, "body").text
        else:
            text = self._find(selector).text
        return {"text": text}

    def cmd_html(self, p):
        selector = p.get("selector")
        if not selector or selector == "body":
            html = self.driver.page_source
        else:
            html = self._find(selector).get_attribute("innerHTML")
        # Truncate to avoid huge responses
        limit = p.get("limit", 50000)
        if len(html) > limit:
            html = html[:limit] + f"\n... (truncated at {limit} chars)"
        return {"html": html}

    def cmd_attr(self, p):
        el = self._find(p["selector"])
        val = el.get_attribute(p["attribute"])
        return {"attribute": p["attribute"], "value": val}

    def cmd_js(self, p):
        result = self.driver.execute_script(p["code"])
        # Serialize result
        try:
            json.dumps(result)
        except (TypeError, ValueError):
            result = str(result)
        return {"result": result}

    def cmd_find(self, p):
        selector = p["selector"]
        by, value = self._parse_selector(selector)
        elements = self.driver.find_elements(by, value)
        limit = p.get("limit", 30)
        items = []
        for i, el in enumerate(elements[:limit]):
            try:
                items.append({
                    "index": i,
                    "tag": el.tag_name,
                    "text": (el.text or "")[:120],
                    "id": el.get_attribute("id") or "",
                    "class": el.get_attribute("class") or "",
                    "href": el.get_attribute("href") or "",
                    "type": el.get_attribute("type") or "",
                    "name": el.get_attribute("name") or "",
                    "visible": el.is_displayed(),
                })
            except StaleElementReferenceException:
                continue
        return {"count": len(elements), "shown": len(items), "elements": items}

    def cmd_scroll(self, p):
        direction = p.get("direction", "down")
        amount = p.get("amount", 500)
        if direction == "down":
            self.driver.execute_script(f"window.scrollBy(0, {amount})")
        elif direction == "up":
            self.driver.execute_script(f"window.scrollBy(0, -{amount})")
        elif direction == "top":
            self.driver.execute_script("window.scrollTo(0, 0)")
        elif direction == "bottom":
            self.driver.execute_script(
                "window.scrollTo(0, document.body.scrollHeight)"
            )
        return {"scrolled": direction}

    def cmd_hover(self, p):
        el = self._find(p["selector"])
        ActionChains(self.driver).move_to_element(el).perform()
        return {"hovered": p["selector"]}

    def cmd_keys(self, p):
        """Send key sequence. Supports special keys like 'ctrl+a', 'enter'."""
        target = p.get("selector")
        combo = p["keys"]
        el = self._find(target) if target else self.driver.find_element(By.TAG_NAME, "body")
        parts = combo.split("+")
        modifiers = []
        final_key = None
        for part in parts:
            key = SPECIAL_KEYS.get(part.lower().strip())
            if key and part.lower().strip() in (
                "ctrl", "control", "alt", "shift", "meta"
            ):
                modifiers.append(key)
            elif key:
                final_key = key
            else:
                final_key = part
        chain = ActionChains(self.driver)
        for m in modifiers:
            chain.key_down(m, el)
        if final_key:
            chain.send_keys_to_element(el, final_key)
        for m in reversed(modifiers):
            chain.key_up(m, el)
        chain.perform()
        return {"keys_sent": combo}

    def cmd_select(self, p):
        el = self._find(p["selector"])
        sel = Select(el)
        value = p.get("value")
        by_text = p.get("text")
        if by_text:
            sel.select_by_visible_text(by_text)
        elif value:
            sel.select_by_value(value)
        return {"selected": value or by_text, "in": p["selector"]}

    def cmd_wait(self, p):
        selector = p["selector"]
        timeout = p.get("timeout", 10)
        by, value = self._parse_selector(selector)
        WebDriverWait(self.driver, timeout).until(
            EC.presence_of_element_located((by, value))
        )
        return {"found": selector}

    def cmd_wait_gone(self, p):
        selector = p["selector"]
        timeout = p.get("timeout", 10)
        by, value = self._parse_selector(selector)
        WebDriverWait(self.driver, timeout).until_not(
            EC.presence_of_element_located((by, value))
        )
        return {"gone": selector}

    def cmd_wait_visible(self, p):
        selector = p["selector"]
        timeout = p.get("timeout", 10)
        by, value = self._parse_selector(selector)
        WebDriverWait(self.driver, timeout).until(
            EC.visibility_of_element_located((by, value))
        )
        return {"visible": selector}

    def cmd_tabs(self, p):
        handles = self.driver.window_handles
        current = self.driver.current_window_handle
        tabs = []
        for i, h in enumerate(handles):
            self.driver.switch_to.window(h)
            tabs.append({
                "index": i,
                "title": self.driver.title,
                "url": self.driver.current_url,
                "active": h == current,
            })
        # Switch back to the original
        self.driver.switch_to.window(current)
        return {"tabs": tabs}

    def cmd_tab(self, p):
        idx = int(p["index"])
        handles = self.driver.window_handles
        if idx < 0 or idx >= len(handles):
            return {"ok": False, "error": f"Tab index {idx} out of range (0-{len(handles)-1})"}
        self.driver.switch_to.window(handles[idx])
        return {"switched_to": idx, "title": self.driver.title, "url": self.driver.current_url}

    def cmd_newtab(self, p):
        url = p.get("url", "about:blank")
        if url != "about:blank" and not url.startswith(("http://", "https://", "about:", "file://")):
            url = "https://" + url
        self.driver.execute_script(f"window.open('{url}')")
        self.driver.switch_to.window(self.driver.window_handles[-1])
        return {"opened": url, "tab_count": len(self.driver.window_handles)}

    def cmd_closetab(self, p):
        if len(self.driver.window_handles) <= 1:
            return {"ok": False, "error": "Cannot close the last tab"}
        self.driver.close()
        self.driver.switch_to.window(self.driver.window_handles[-1])
        return {"closed": True, "remaining": len(self.driver.window_handles)}

    def cmd_read(self, p):
        """Return a structured summary of the current page."""
        title = self.driver.title
        url = self.driver.current_url
        body_text = self.driver.find_element(By.TAG_NAME, "body").text
        # Truncate body
        limit = p.get("limit", 8000)
        if len(body_text) > limit:
            body_text = body_text[:limit] + "\n... (truncated)"
        # Collect interactive elements
        interactives = []
        for tag, by in [
            ("a[href]", By.CSS_SELECTOR),
            ("button", By.TAG_NAME),
            ("input", By.TAG_NAME),
            ("select", By.TAG_NAME),
            ("textarea", By.TAG_NAME),
        ]:
            try:
                for el in self.driver.find_elements(by, tag)[:20]:
                    try:
                        if not el.is_displayed():
                            continue
                        info = {"tag": el.tag_name}
                        text = (el.text or el.get_attribute("value") or "")[:80]
                        if text:
                            info["text"] = text
                        for attr in ("id", "name", "href", "type", "placeholder", "aria-label"):
                            v = el.get_attribute(attr)
                            if v:
                                info[attr] = v[:120]
                        interactives.append(info)
                    except StaleElementReferenceException:
                        continue
            except Exception:
                continue
        return {
            "title": title,
            "url": url,
            "text": body_text,
            "interactive_elements": interactives[:60],
        }

    def cmd_save(self, p):
        """Save current page HTML to pages/ directory."""
        PAGES_DIR.mkdir(exist_ok=True)
        name = p.get("name") or time.strftime("%Y-%m-%d_%H-%M-%S")
        if not name.endswith(".html"):
            name += ".html"
        path = PAGES_DIR / name
        html = self.driver.page_source
        path.write_text(html, encoding="utf-8")
        return {"path": str(path), "title": self.driver.title, "url": self.driver.current_url}

    def cmd_archive(self, p):
        """Manually archive screenshots and pages into a zip."""
        result = archive_session()
        if result:
            return {"archive": result}
        return {"archive": None, "message": "Nothing to archive"}

    def cmd_status(self, p):
        return {
            "running": True,
            "url": self.driver.current_url,
            "title": self.driver.title,
            "tabs": len(self.driver.window_handles),
            "profile": self.original_profile,
        }

    def cmd_resize(self, p):
        w = p.get("width", 1280)
        h = p.get("height", 900)
        self.driver.set_window_size(w, h)
        return {"resized": f"{w}x{h}"}

    def cmd_quit(self, p):
        shutdown_event.set()
        return {"quitting": True}

    # -- Helpers ---------------------------------------------------------

    def _parse_selector(self, selector):
        """Determine By strategy from selector string."""
        if selector.startswith("//") or selector.startswith("(//"):
            return By.XPATH, selector
        if selector.startswith("id="):
            return By.ID, selector[3:]
        if selector.startswith("name="):
            return By.NAME, selector[5:]
        if selector.startswith("tag="):
            return By.TAG_NAME, selector[4:]
        if selector.startswith("link="):
            return By.LINK_TEXT, selector[5:]
        if selector.startswith("plink="):
            return By.PARTIAL_LINK_TEXT, selector[6:]
        if selector.startswith("xpath="):
            return By.XPATH, selector[6:]
        return By.CSS_SELECTOR, selector

    def _find(self, selector):
        by, value = self._parse_selector(selector)
        return self.driver.find_element(by, value)


# ---------------------------------------------------------------------------
# HTTP server
# ---------------------------------------------------------------------------

class CommandHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length)) if length else {}
        action = body.get("action", "")
        params = body.get("params", {})
        result = self.server.browser.execute(action, params)
        payload = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", len(payload))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        """Health check."""
        payload = json.dumps({"ok": True, "service": "BrowserBuddy"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", len(payload))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, fmt, *args):
        # Quiet logging
        pass


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="BrowserBuddy server")
    parser.add_argument(
        "--profile", "-p",
        help="Firefox profile name or path (default: auto-detect default profile)",
    )
    parser.add_argument(
        "--copy", action="store_true",
        help="Copy the profile instead of using it in-place (allows Firefox to stay open)",
    )
    parser.add_argument(
        "--port", type=int, default=PORT,
        help=f"HTTP server port (default: {PORT})",
    )
    parser.add_argument(
        "--list-profiles", action="store_true",
        help="List available Firefox profiles and exit",
    )
    args = parser.parse_args()

    if args.list_profiles:
        profiles = find_profiles()
        if not profiles:
            print("No Firefox profiles found.")
        else:
            default = find_default_profile()
            for name, path in profiles.items():
                marker = " (default)" if path == default else ""
                print(f"  {name}{marker}: {path}")
        return

    # Resolve profile path
    if args.profile:
        profiles = find_profiles()
        if args.profile in profiles:
            profile_path = profiles[args.profile]
        elif os.path.isdir(args.profile):
            profile_path = args.profile
        else:
            print(f"Error: Profile '{args.profile}' not found.")
            print("Available profiles:")
            for name in profiles:
                print(f"  {name}")
            sys.exit(1)
    else:
        profile_path = find_default_profile()
        if not profile_path:
            print("Error: No Firefox profile found.")
            sys.exit(1)

    print(f"Profile: {profile_path}")
    print(f"Mode: {'copy' if args.copy else 'in-place (close Firefox first)'}")

    browser = BrowserBuddy(profile_path, copy=args.copy)

    httpd = HTTPServer((HOST, args.port), CommandHandler)
    httpd.browser = browser

    def handle_signal(sig, frame):
        print("\nShutting down ...")
        shutdown_event.set()

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    print(f"Server listening on {HOST}:{args.port}")
    print("Ready for commands.")

    httpd.timeout = 1.0
    while not shutdown_event.is_set():
        httpd.handle_request()

    print("Archiving session ...")
    archive_session()
    print("Cleaning up ...")
    browser.cleanup()
    print("Done.")


if __name__ == "__main__":
    main()
