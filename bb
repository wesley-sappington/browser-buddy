#!/usr/bin/env python3
"""BrowserBuddy CLI - send commands to the browser automation server.

Uses only stdlib so it works without the venv.

Usage:
    bb navigate <url>
    bb click <selector>
    bb type <selector> <text>
    bb screenshot [name]
    bb text [selector]
    bb html [selector]
    bb read
    bb find <selector>
    bb js <code>
    bb scroll <up|down|top|bottom> [pixels]
    bb hover <selector>
    bb keys [selector] <combo>       e.g. "ctrl+a" or "enter"
    bb select <selector> <value>
    bb attr <selector> <attribute>
    bb wait <selector> [timeout]
    bb wait_visible <selector> [timeout]
    bb wait_gone <selector> [timeout]
    bb save [name]                   save page HTML to pages/
    bb archive                       archive screenshots+pages to zip now
    bb fill <selector> <text>
    bb submit <selector>
    bb tabs
    bb tab <index>
    bb newtab [url]
    bb closetab
    bb back
    bb forward
    bb refresh
    bb resize [width] [height]
    bb info
    bb status
    bb quit
"""

import json
import sys
import urllib.request
import urllib.error
import textwrap

SERVER = "http://127.0.0.1:9557"


def send(action, params=None):
    data = json.dumps({"action": action, "params": params or {}}).encode()
    req = urllib.request.Request(
        SERVER, data=data,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read())
    except urllib.error.URLError as e:
        print(f"Error: Cannot connect to BrowserBuddy server at {SERVER}", file=sys.stderr)
        print(f"  Is the server running?  .venv/bin/python server.py", file=sys.stderr)
        sys.exit(1)


def fmt(result, raw=False):
    """Format result for terminal output."""
    if raw:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    if not result.get("ok"):
        print(f"ERROR: {result.get('error', 'unknown error')}", file=sys.stderr)
        sys.exit(1)
    # Remove the ok field for display
    display = {k: v for k, v in result.items() if k != "ok"}
    if not display:
        print("OK")
        return
    # Special formatting for common responses
    if "path" in display and len(display) == 1:
        print(display["path"])
        return
    if "path" in display and "title" in display:
        print(f"Saved: {display['path']}")
        print(f"  {display.get('title', '')} — {display.get('url', '')}")
        return
    if "archive" in display:
        if display["archive"]:
            print(f"Archived: {display['archive']}")
        else:
            print(display.get("message", "Nothing to archive"))
        return
    if "text" in display and len(display) == 1:
        print(display["text"])
        return
    if "url" in display and "title" in display and len(display) <= 3:
        print(f"{display['title']}")
        print(f"  {display['url']}")
        if "tabs" in display:
            print(f"  ({display['tabs']} tab{'s' if display['tabs'] != 1 else ''})")
        return
    if "tabs" in display and isinstance(display["tabs"], list):
        for t in display["tabs"]:
            marker = " *" if t.get("active") else "  "
            print(f"{marker}[{t['index']}] {t['title']}")
            print(f"       {t['url']}")
        return
    if "elements" in display:
        print(f"Found {display['count']} element(s)" +
              (f" (showing {display['shown']})" if display['shown'] < display['count'] else ""))
        for el in display["elements"]:
            vis = "+" if el.get("visible") else "-"
            ident = el.get("id") or el.get("name") or el.get("class", "").split()[0] if el.get("class") else ""
            desc = f"<{el['tag']}"
            if ident:
                desc += f" #{ident}" if el.get("id") else f" .{ident}"
            desc += ">"
            text = el.get("text", "")
            if text:
                text = f' "{text}"'
            print(f"  {vis}[{el['index']}] {desc}{text}")
        return
    if "interactive_elements" in display:
        print(f"{display.get('title', '')}")
        print(f"  {display.get('url', '')}")
        print()
        text = display.get("text", "")
        if text:
            # Show first ~3000 chars of page text
            print(text[:3000])
            if len(text) > 3000:
                print("... (truncated, use 'bb text' for full text)")
        print()
        ies = display.get("interactive_elements", [])
        if ies:
            print(f"--- Interactive elements ({len(ies)}) ---")
            for el in ies:
                parts = [f"<{el['tag']}"]
                for attr in ("id", "name", "type", "placeholder", "aria-label"):
                    if attr in el:
                        parts.append(f'{attr}="{el[attr]}"')
                if "href" in el:
                    href = el["href"]
                    if len(href) > 60:
                        href = href[:57] + "..."
                    parts.append(f'href="{href}"')
                parts.append(">")
                text = el.get("text", "")
                line = " ".join(parts)
                if text:
                    line += f' "{text}"'
                print(f"  {line}")
        return
    # Fallback: print as JSON
    print(json.dumps(display, indent=2, ensure_ascii=False))


def parse_and_run(argv):
    if not argv:
        print(__doc__.strip())
        return

    cmd = argv[0]
    args = argv[1:]
    raw = "--raw" in args or "--json" in args
    args = [a for a in args if a not in ("--raw", "--json")]

    # Commands that take no arguments
    if cmd in ("info", "status", "quit", "back", "forward", "refresh",
               "tabs", "closetab", "archive"):
        fmt(send(cmd), raw)
        return

    # save [name]
    if cmd == "save":
        params = {}
        if args:
            params["name"] = args[0]
        fmt(send("save", params), raw)
        return

    # navigate <url>
    if cmd == "navigate":
        if not args:
            print("Usage: bb navigate <url>", file=sys.stderr); sys.exit(1)
        fmt(send("navigate", {"url": args[0]}), raw)
        return

    # click <selector>
    if cmd == "click":
        if not args:
            print("Usage: bb click <selector>", file=sys.stderr); sys.exit(1)
        fmt(send("click", {"selector": " ".join(args)}), raw)
        return

    # type <selector> <text>
    if cmd == "type":
        if len(args) < 2:
            print("Usage: bb type <selector> <text>", file=sys.stderr); sys.exit(1)
        fmt(send("type", {"selector": args[0], "text": " ".join(args[1:])}), raw)
        return

    # fill <selector> <text>
    if cmd == "fill":
        if len(args) < 2:
            print("Usage: bb fill <selector> <text>", file=sys.stderr); sys.exit(1)
        fmt(send("fill", {"selector": args[0], "text": " ".join(args[1:])}), raw)
        return

    # screenshot [name]
    if cmd == "screenshot":
        params = {}
        if args:
            params["name"] = args[0]
        fmt(send("screenshot", params), raw)
        return

    # text [selector]
    if cmd == "text":
        params = {}
        if args:
            params["selector"] = " ".join(args)
        fmt(send("text", params), raw)
        return

    # html [selector]
    if cmd == "html":
        params = {}
        if args:
            params["selector"] = " ".join(args)
        fmt(send("html", params), raw)
        return

    # read
    if cmd == "read":
        params = {}
        if args:
            try:
                params["limit"] = int(args[0])
            except ValueError:
                pass
        fmt(send("read", params), raw)
        return

    # find <selector>
    if cmd == "find":
        if not args:
            print("Usage: bb find <selector>", file=sys.stderr); sys.exit(1)
        fmt(send("find", {"selector": " ".join(args)}), raw)
        return

    # js <code>
    if cmd == "js":
        if not args:
            print("Usage: bb js <javascript_code>", file=sys.stderr); sys.exit(1)
        fmt(send("js", {"code": " ".join(args)}), raw)
        return

    # scroll <direction> [amount]
    if cmd == "scroll":
        if not args:
            print("Usage: bb scroll <up|down|top|bottom> [pixels]", file=sys.stderr); sys.exit(1)
        params = {"direction": args[0]}
        if len(args) > 1:
            try:
                params["amount"] = int(args[1])
            except ValueError:
                pass
        fmt(send("scroll", params), raw)
        return

    # hover <selector>
    if cmd == "hover":
        if not args:
            print("Usage: bb hover <selector>", file=sys.stderr); sys.exit(1)
        fmt(send("hover", {"selector": " ".join(args)}), raw)
        return

    # keys [selector] <combo>
    if cmd == "keys":
        if not args:
            print("Usage: bb keys [selector] <key_combo>", file=sys.stderr); sys.exit(1)
        if len(args) == 1:
            fmt(send("keys", {"keys": args[0]}), raw)
        else:
            fmt(send("keys", {"selector": args[0], "keys": args[1]}), raw)
        return

    # select <selector> <value>
    if cmd == "select":
        if len(args) < 2:
            print("Usage: bb select <selector> <value>", file=sys.stderr); sys.exit(1)
        fmt(send("select", {"selector": args[0], "value": " ".join(args[1:])}), raw)
        return

    # attr <selector> <attribute>
    if cmd == "attr":
        if len(args) < 2:
            print("Usage: bb attr <selector> <attribute>", file=sys.stderr); sys.exit(1)
        fmt(send("attr", {"selector": args[0], "attribute": args[1]}), raw)
        return

    # wait <selector> [timeout]
    if cmd == "wait":
        if not args:
            print("Usage: bb wait <selector> [timeout]", file=sys.stderr); sys.exit(1)
        params = {"selector": args[0]}
        if len(args) > 1:
            try:
                params["timeout"] = int(args[1])
            except ValueError:
                pass
        fmt(send("wait", params), raw)
        return

    # wait_visible <selector> [timeout]
    if cmd == "wait_visible":
        if not args:
            print("Usage: bb wait_visible <selector> [timeout]", file=sys.stderr); sys.exit(1)
        params = {"selector": args[0]}
        if len(args) > 1:
            try:
                params["timeout"] = int(args[1])
            except ValueError:
                pass
        fmt(send("wait_visible", params), raw)
        return

    # wait_gone <selector> [timeout]
    if cmd == "wait_gone":
        if not args:
            print("Usage: bb wait_gone <selector> [timeout]", file=sys.stderr); sys.exit(1)
        params = {"selector": args[0]}
        if len(args) > 1:
            try:
                params["timeout"] = int(args[1])
            except ValueError:
                pass
        fmt(send("wait_gone", params), raw)
        return

    # submit <selector>
    if cmd == "submit":
        if not args:
            print("Usage: bb submit <selector>", file=sys.stderr); sys.exit(1)
        fmt(send("submit", {"selector": " ".join(args)}), raw)
        return

    # tab <index>
    if cmd == "tab":
        if not args:
            print("Usage: bb tab <index>", file=sys.stderr); sys.exit(1)
        fmt(send("tab", {"index": int(args[0])}), raw)
        return

    # newtab [url]
    if cmd == "newtab":
        params = {}
        if args:
            params["url"] = args[0]
        fmt(send("newtab", params), raw)
        return

    # resize [width] [height]
    if cmd == "resize":
        params = {}
        if len(args) >= 2:
            params["width"] = int(args[0])
            params["height"] = int(args[1])
        elif len(args) == 1:
            params["width"] = int(args[0])
        fmt(send("resize", params), raw)
        return

    print(f"Unknown command: {cmd}", file=sys.stderr)
    print("Run 'bb' with no arguments for usage.", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    parse_and_run(sys.argv[1:])
