# BrowserBuddy

Browser automation toolkit for Claude Code. Launches a real Firefox instance with your existing profile (fully authenticated), exposes an HTTP command server, and provides a `bb` CLI for controlling everything from the terminal.

You see every action happen live in the Firefox window.

## Architecture

```
                HTTP/JSON
  ./bb CLI  ──────────────>  server.py (:9557)  ──── Selenium ────>  Firefox (headed)
            <──────────────                     <────              
```

- **server.py** — Launches Firefox via Selenium using your real Firefox profile. Runs an HTTP server on `127.0.0.1:9557` that accepts JSON commands. Archives screenshots and saved pages on shutdown.
- **bb** — Lightweight CLI client (stdlib only, no venv needed). Sends commands to the server and formats the output.
- **Firefox** — Your actual browser, running headed so you watch everything in real-time.

## Setup

```bash
# One-time setup: creates venv, installs selenium + webdriver-manager
./setup.sh
```

Requirements: Python 3.10+, Firefox. GeckoDriver is auto-downloaded by `webdriver-manager` if not found on the system.

## Starting the Server

```bash
# If Firefox is currently running (copies your profile so both can coexist):
.venv/bin/python server.py --copy

# If Firefox is NOT running (uses profile directly, faster start):
.venv/bin/python server.py

# Use a specific profile:
.venv/bin/python server.py --profile "Work & School" --copy

# List available Firefox profiles:
.venv/bin/python server.py --list-profiles

# Custom port:
.venv/bin/python server.py --port 8888 --copy
```

### Profile Modes

| Flag | Behavior | When to use |
|------|----------|-------------|
| (default) | Uses profile in-place | Firefox is closed, want fastest start |
| `--copy` | Copies profile to temp dir | Firefox is open, or you want an isolated session |

## CLI Reference

All commands go through `./bb <command> [args...]`. Append `--raw` or `--json` to any command for raw JSON output.

### Navigation

| Command | Description |
|---------|-------------|
| `bb navigate <url>` | Go to URL (auto-prepends `https://` if needed) |
| `bb back` | Browser back |
| `bb forward` | Browser forward |
| `bb refresh` | Reload page |

### Interacting with Elements

Selectors default to CSS. Prefix with `//` or `xpath=` for XPath, `id=` for ID, `name=` for name, `link=` for link text, `plink=` for partial link text.

| Command | Description |
|---------|-------------|
| `bb click <selector>` | Click an element |
| `bb type <selector> <text>` | Clear field and type text |
| `bb fill <selector> <text>` | Same as type (clear + type) |
| `bb submit <selector>` | Submit a form |
| `bb hover <selector>` | Hover over an element |
| `bb select <selector> <value>` | Select a dropdown option by value |
| `bb keys [selector] <combo>` | Send key combo (e.g. `ctrl+a`, `enter`, `shift+tab`) |

### Reading the Page

| Command | Description |
|---------|-------------|
| `bb screenshot [name]` | Save screenshot to `screenshots/`. Returns the file path. |
| `bb read [limit]` | Structured page summary: title, URL, text content, interactive elements |
| `bb text [selector]` | Get text content of an element (default: full page body) |
| `bb html [selector]` | Get HTML of an element or full page source |
| `bb find <selector>` | List elements matching a selector with metadata |
| `bb attr <selector> <attribute>` | Get an element's attribute value |
| `bb info` | Current page title, URL, tab count |
| `bb js <code>` | Execute JavaScript and return the result |

### Waiting

| Command | Description |
|---------|-------------|
| `bb wait <selector> [timeout]` | Wait for element to exist (default 10s) |
| `bb wait_visible <selector> [timeout]` | Wait for element to be visible |
| `bb wait_gone <selector> [timeout]` | Wait for element to disappear |

### Scrolling

| Command | Description |
|---------|-------------|
| `bb scroll down [pixels]` | Scroll down (default 500px) |
| `bb scroll up [pixels]` | Scroll up |
| `bb scroll top` | Scroll to top of page |
| `bb scroll bottom` | Scroll to bottom of page |

### Tabs

| Command | Description |
|---------|-------------|
| `bb tabs` | List all open tabs with titles and URLs |
| `bb tab <index>` | Switch to tab by index |
| `bb newtab [url]` | Open a new tab (optionally with URL) |
| `bb closetab` | Close current tab |

### Saving & Archiving

| Command | Description |
|---------|-------------|
| `bb save [name]` | Save current page HTML to `pages/` |
| `bb screenshot [name]` | Save screenshot to `screenshots/` |
| `bb archive` | Manually archive `screenshots/` + `pages/` into a timestamped zip in `archives/` and clear the source dirs |

On server shutdown (`bb quit`, Ctrl+C, or SIGTERM), archiving runs automatically — all screenshots and saved pages from the session are bundled into `archives/session_YYYY-MM-DD_HH-MM-SS.zip` and the working directories are cleared.

### Window & Session

| Command | Description |
|---------|-------------|
| `bb resize [width] [height]` | Resize browser window (default 1280x900) |
| `bb status` | Server status: URL, title, tabs, profile path |
| `bb quit` | Archive session, close Firefox, stop server |

## Selector Syntax

The `bb` CLI uses CSS selectors by default. Other strategies:

| Prefix | Strategy | Example |
|--------|----------|---------|
| (none) | CSS Selector | `bb click "#submit-btn"` |
| `//` | XPath | `bb click "//button[text()='Login']"` |
| `id=` | Element ID | `bb click "id=submit"` |
| `name=` | Name attribute | `bb type "name=email" "user@example.com"` |
| `link=` | Exact link text | `bb click "link=Sign In"` |
| `plink=` | Partial link text | `bb click "plink=Sign"` |
| `xpath=` | XPath (explicit) | `bb click "xpath=//div[@class='menu']"` |

## Typical Workflow (Claude Code)

This is how Claude Code uses BrowserBuddy in practice:

```bash
# 1. Navigate somewhere
./bb navigate "https://mail.google.com"

# 2. Take a screenshot to see the page (Claude reads the image)
./bb screenshot
# → screenshots/2026-05-01_15-40-12.png

# 3. Read page structure to find elements
./bb read

# 4. Interact with the page
./bb click ".zA:first-child"
./bb type "name=q" "search query"
./bb keys "name=q" "enter"

# 5. Save important pages
./bb save "search-results"

# 6. When done, quit (auto-archives everything)
./bb quit
```

## File Structure

```
BrowserBuddy/
  server.py          # Browser automation server
  bb                 # CLI client (executable, stdlib-only)
  setup.sh           # One-time setup script
  requirements.txt   # Python dependencies
  screenshots/       # Screenshots from current session (cleared on archive)
  pages/             # Saved page HTML from current session (cleared on archive)
  archives/          # Timestamped session zips
    session_2026-05-01_15-40-00.zip
    session_2026-05-02_10-30-00.zip
  .venv/             # Python virtual environment
```

## Notes

- The server binds to `127.0.0.1` only — not exposed to the network.
- The `bb` CLI uses only Python stdlib (`urllib`, `json`) so it works without activating the venv.
- `--copy` mode copies the full profile minus caches (~500MB-1GB). First start takes a few seconds.
- Screenshots are full-page PNGs. Claude Code can view them directly with the `Read` tool.
- The `read` command returns a text summary + interactive elements list — useful for understanding page layout without a screenshot.
- Session archiving runs automatically on shutdown. Use `bb archive` to archive mid-session without stopping.
- Firefox profiles detected from `~/.mozilla/firefox/profiles.ini`.
