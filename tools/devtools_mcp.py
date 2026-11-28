"""
Chrome DevTools MCP integration for reading live Excalidraw diagrams.

Connects to Chrome via the DevTools Protocol (CDP) on port 9222,
reads the excalidraw localStorage data, and captures a screenshot.
"""

import json
import base64
import requests
from config import CHROME_DEBUG_URL


def _get_excalidraw_tab() -> dict | None:
    """Find the Excalidraw tab among open Chrome tabs."""
    try:
        tabs = requests.get(f"{CHROME_DEBUG_URL}/json", timeout=5).json()
    except requests.ConnectionError:
        raise ConnectionError(
            "Cannot connect to Chrome DevTools. "
            "Launch Chrome with: chrome.exe --remote-debugging-port=9222"
        )
    for tab in tabs:
        if "excalidraw" in tab.get("url", "").lower():
            return tab
    return None


def _send_cdp_command(ws_url: str, method: str, params: dict | None = None) -> dict:
    """Send a CDP command over HTTP (using the /json/protocol endpoint fallback).
    
    Uses the REST-based evaluate endpoint for simplicity — no websocket needed.
    """
    # We use the target's id to send commands via HTTP
    import websocket
    ws = websocket.create_connection(ws_url, timeout=10)
    
    msg = {"id": 1, "method": method, "params": params or {}}
    ws.send(json.dumps(msg))
    
    response = json.loads(ws.recv())
    ws.close()
    return response


def read_diagram() -> dict:
    """
    Read the live Excalidraw diagram from Chrome.
    
    Returns:
        dict with keys:
            - 'elements': parsed JSON of excalidraw elements
            - 'screenshot_b64': base64-encoded PNG screenshot
            - 'raw_json': raw JSON string of the diagram
    """
    tab = _get_excalidraw_tab()
    if not tab:
        raise RuntimeError(
            "No Excalidraw tab found. Open excalidraw.com in Chrome "
            "(launched with --remote-debugging-port=9222)."
        )
    
    ws_url = tab["webSocketDebuggerUrl"]
    
    # Read localStorage for excalidraw elements
    result = _send_cdp_command(ws_url, "Runtime.evaluate", {
        "expression": "localStorage.getItem('excalidraw')",
        "returnByValue": True
    })
    
    raw_json = result.get("result", {}).get("result", {}).get("value", "[]")
    try:
        elements = json.loads(raw_json)
    except json.JSONDecodeError:
        elements = []
    
    # Take a CDP screenshot
    screenshot_result = _send_cdp_command(ws_url, "Page.captureScreenshot", {
        "format": "png"
    })
    screenshot_b64 = screenshot_result.get("result", {}).get("data", "")
    
    return {
        "elements": elements,
        "screenshot_b64": screenshot_b64,
        "raw_json": raw_json
    }


def get_diagram_summary(elements: list) -> str:
    """Create a text summary of diagram elements for the LLM prompt."""
    if not elements:
        return "No diagram elements found."
    
    component_types = {}
    for el in elements:
        el_type = el.get("type", "unknown")
        component_types[el_type] = component_types.get(el_type, 0) + 1
    
    text_elements = []
    for el in elements:
        if el.get("type") == "text" and el.get("text"):
            text_elements.append(el["text"])
    
    lines = [f"Diagram contains {len(elements)} elements:"]
    for t, count in sorted(component_types.items()):
        lines.append(f"  - {count} {t}(s)")
    
    if text_elements:
        lines.append(f"\nText labels found: {', '.join(text_elements[:50])}")
    
    return "\n".join(lines)
