"""Windows UI Automation helpers for Avelo.

Primary path: Windows UI Automation client assemblies through PowerShell.
Fallback path: Win32 window/control enumeration through ctypes.

The fallback is intentionally honest: it sees HWND controls, not the full
UI Automation tree inside modern XAML/Electron/canvas apps.
"""
from __future__ import annotations

import base64
import hashlib
import json
import platform
import subprocess
import time
from typing import Any, Callable, Optional

IS_WINDOWS = platform.system() == "Windows"

def hidden_subprocess_kwargs(is_windows: bool | None = None) -> dict:
    """Kwargs agar PowerShell UIA tidak memunculkan jendela console."""
    if is_windows is None:
        is_windows = IS_WINDOWS
    if not is_windows:
        return {}
    kwargs = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
    startupinfo_type = getattr(subprocess, "STARTUPINFO", None)
    if startupinfo_type is not None:
        startupinfo = startupinfo_type()
        startupinfo.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 0x00000001)
        startupinfo.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
        kwargs["startupinfo"] = startupinfo
    return kwargs



def _element_id(seed: str, index: int) -> str:
    digest = hashlib.sha256(seed.encode("utf-8", "replace")).hexdigest()[:16]
    return f"el-{index}-{digest}"


def normalize_element(raw: dict[str, Any], index: int = 0) -> dict[str, Any]:
    rect = raw.get("rect") or {}
    left = int(rect.get("left", raw.get("left", 0)) or 0)
    top = int(rect.get("top", raw.get("top", 0)) or 0)
    right = int(rect.get("right", raw.get("right", left)) or left)
    bottom = int(rect.get("bottom", raw.get("bottom", top)) or top)
    width = max(0, right - left)
    height = max(0, bottom - top)
    name = str(raw.get("name") or "")
    role = str(raw.get("role") or raw.get("control_type") or raw.get("class_name") or "")
    automation_id = str(raw.get("automation_id") or "")
    hwnd = raw.get("hwnd")
    runtime_id = str(raw.get("runtime_id") or "")
    seed = "|".join(str(x) for x in (runtime_id, hwnd, automation_id, role, name, left, top, right, bottom))
    value = raw.get("value")
    # Never return password-like values. UIA IsPassword is passed through when known.
    if raw.get("is_password"):
        value = None
    return {
        "id": str(raw.get("id") or _element_id(seed, index)),
        "name": name,
        "role": role,
        "class_name": str(raw.get("class_name") or ""),
        "automation_id": automation_id,
        "runtime_id": runtime_id,
        "hwnd": int(hwnd) if isinstance(hwnd, int) or str(hwnd or "").isdigit() else None,
        "rect": {"left": left, "top": top, "right": right, "bottom": bottom, "width": width, "height": height},
        "center": {"x": left + width // 2, "y": top + height // 2},
        "enabled": bool(raw.get("enabled", True)),
        "visible": bool(raw.get("visible", width > 0 and height > 0)),
        "value": value if isinstance(value, (str, int, float, bool)) or value is None else str(value),
        "depth": int(raw.get("depth") or 0),
        "window_title": str(raw.get("window_title") or ""),
        "source": str(raw.get("source") or "uia"),
    }


def match_elements(elements: list[dict[str, Any]], query: dict[str, Any]) -> list[dict[str, Any]]:
    """Pure matcher used by API and tests."""
    name = str(query.get("name") or query.get("element_name") or "").strip().lower()
    name_contains = str(query.get("name_contains") or query.get("element_name_contains") or "").strip().lower()
    automation_id = str(query.get("automation_id") or query.get("element_automation_id") or "").strip().lower()
    role = str(query.get("role") or query.get("control_type") or "").strip().lower()
    class_name = str(query.get("class_name") or "").strip().lower()
    element_id = str(query.get("id") or query.get("element_id") or "").strip()
    window_title = str(query.get("window_title") or "").strip().lower()
    exact = bool(query.get("exact"))
    out = []
    for element in elements:
        if element_id and element.get("id") != element_id:
            continue
        ename = str(element.get("name") or "").lower()
        if name and ((ename != name) if exact else (name not in ename)):
            continue
        if name_contains and name_contains not in ename:
            continue
        if automation_id and str(element.get("automation_id") or "").lower() != automation_id:
            continue
        if role and role not in str(element.get("role") or "").lower():
            continue
        if class_name and class_name not in str(element.get("class_name") or "").lower():
            continue
        if window_title and window_title not in str(element.get("window_title") or "").lower():
            continue
        out.append(element)
    return out


def _powershell_json(script: str, timeout: int = 20) -> Any:
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
        capture_output=True,
        text=True,
        timeout=timeout,
        **hidden_subprocess_kwargs(),
    )
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout or "PowerShell UIA gagal").strip()[:1000])
    text = result.stdout.strip()
    if not text:
        return None
    return json.loads(text)


_UIA_PREAMBLE = r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
function Convert-Element($el,$depth,$windowTitle){
  $r=$el.Current.BoundingRectangle
  $value=$null
  try{
    $vp=$null
    if($el.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern,[ref]$vp)){
      if(-not $el.Current.IsPassword){$value=$vp.Current.Value}
    }
  }catch{}
  $runtime=''
  try{$runtime=($el.GetRuntimeId() -join '.')}catch{}
  [pscustomobject]@{
    name=[string]$el.Current.Name
    role=[string]$el.Current.ControlType.ProgrammaticName
    class_name=[string]$el.Current.ClassName
    automation_id=[string]$el.Current.AutomationId
    runtime_id=$runtime
    hwnd=[int]$el.Current.NativeWindowHandle
    rect=@{left=[int]$r.Left;top=[int]$r.Top;right=[int]$r.Right;bottom=[int]$r.Bottom}
    enabled=[bool]$el.Current.IsEnabled
    visible=(-not [bool]$el.Current.IsOffscreen)
    is_password=[bool]$el.Current.IsPassword
    value=$value
    depth=[int]$depth
    window_title=[string]$windowTitle
    source='uia'
  }
}
function Walk-Element($el,$depth,$maxDepth,$maxElements,$windowTitle,$list){
  if($list.Count -ge $maxElements){return}
  $title=$windowTitle
  if($depth -eq 1 -and $el.Current.Name){$title=[string]$el.Current.Name}
  [void]$list.Add((Convert-Element $el $depth $title))
  if($depth -ge $maxDepth){return}
  $walker=[System.Windows.Automation.TreeWalker]::RawViewWalker
  $child=$walker.GetFirstChild($el)
  while($null -ne $child -and $list.Count -lt $maxElements){
    Walk-Element $child ($depth+1) $maxDepth $maxElements $title $list
    $child=$walker.GetNextSibling($child)
  }
}
"""


def uia_tree(max_depth: int = 6, max_elements: int = 500, window_title: str = "") -> list[dict[str, Any]]:
    if not IS_WINDOWS:
        raise RuntimeError("UI Automation hanya tersedia di Windows.")
    max_depth = max(1, min(12, int(max_depth)))
    max_elements = max(1, min(2000, int(max_elements)))
    title_json = json.dumps(window_title or "")
    script = _UIA_PREAMBLE + f"""
$maxDepth={max_depth}; $maxElements={max_elements}; $wanted={title_json}
$root=[System.Windows.Automation.AutomationElement]::RootElement
$list=New-Object System.Collections.ArrayList
if($wanted){{
  $walker=[System.Windows.Automation.TreeWalker]::RawViewWalker
  $child=$walker.GetFirstChild($root)
  while($null -ne $child -and $list.Count -lt $maxElements){{
    if(([string]$child.Current.Name).ToLower().Contains($wanted.ToLower())){{
      Walk-Element $child 1 $maxDepth $maxElements ([string]$child.Current.Name) $list
    }}
    $child=$walker.GetNextSibling($child)
  }}
}}else{{
  Walk-Element $root 0 $maxDepth $maxElements '' $list
}}
@($list) | ConvertTo-Json -Depth 6 -Compress
"""
    data = _powershell_json(script, timeout=30)
    if data is None:
        return []
    if isinstance(data, dict):
        data = [data]
    return [normalize_element(item, i) for i, item in enumerate(data)]


def _uia_action(query: dict[str, Any], action: str, value: str = "") -> dict[str, Any]:
    if not IS_WINDOWS:
        raise RuntimeError("UI Automation hanya tersedia di Windows.")
    payload = json.dumps({"query": query, "action": action, "value": value})
    script = _UIA_PREAMBLE + f"""
$payload={json.dumps(payload)} | ConvertFrom-Json
$q=$payload.query
$root=[System.Windows.Automation.AutomationElement]::RootElement
$conditions=New-Object System.Collections.ArrayList
if($q.automation_id){{[void]$conditions.Add((New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::AutomationIdProperty,[string]$q.automation_id)))}}
if($q.name){{[void]$conditions.Add((New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::NameProperty,[string]$q.name)))}}
$el=$null
if($conditions.Count -eq 1){{$cond=$conditions[0]}}
elseif($conditions.Count -gt 1){{$cond=New-Object System.Windows.Automation.AndCondition(,$conditions.ToArray([System.Windows.Automation.Condition]))}}
else{{$cond=[System.Windows.Automation.Condition]::TrueCondition}}
$found=$root.FindAll([System.Windows.Automation.TreeScope]::Descendants,$cond)
foreach($candidate in $found){{
  $ok=$true
  if($q.name_contains -and -not ([string]$candidate.Current.Name).ToLower().Contains(([string]$q.name_contains).ToLower())){{$ok=$false}}
  if($q.role -and -not ([string]$candidate.Current.ControlType.ProgrammaticName).ToLower().Contains(([string]$q.role).ToLower())){{$ok=$false}}
  if($ok){{$el=$candidate;break}}
}}
if($null -eq $el){{throw 'Element tidak ditemukan'}}
$before=Convert-Element $el 0 ''
if($payload.action -eq 'invoke'){{
  $pattern=$null
  if($el.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern,[ref]$pattern)){{$pattern.Invoke()}}
  elseif($el.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern,[ref]$pattern)){{$pattern.Select()}}
  elseif($el.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern,[ref]$pattern)){{$pattern.Toggle()}}
  else{{throw 'Element tidak mendukung InvokePattern'}}
}}elseif($payload.action -eq 'set_value'){{
  $pattern=$null
  if($el.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern,[ref]$pattern)){{$pattern.SetValue([string]$payload.value)}}
  else{{throw 'Element tidak mendukung ValuePattern'}}
}}elseif($payload.action -eq 'focus'){{
  $el.SetFocus()
}}
[pscustomobject]@{{ok=$true;action=[string]$payload.action;element=$before}} | ConvertTo-Json -Depth 6 -Compress
"""
    data = _powershell_json(script, timeout=30)
    if isinstance(data, dict) and isinstance(data.get("element"), dict):
        data["element"] = normalize_element(data["element"], 0)
    return data or {"ok": False}


def win32_tree(max_depth: int = 6, max_elements: int = 500, window_title: str = "") -> list[dict[str, Any]]:
    if not IS_WINDOWS:
        raise RuntimeError("Win32 fallback hanya tersedia di Windows.")
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    elements: list[dict[str, Any]] = []
    wanted = (window_title or "").lower()

    def text_of(hwnd: int) -> str:
        length = user32.GetWindowTextLengthW(hwnd)
        buffer = ctypes.create_unicode_buffer(max(1, length + 1))
        user32.GetWindowTextW(hwnd, buffer, len(buffer))
        return buffer.value

    def class_of(hwnd: int) -> str:
        buffer = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, buffer, len(buffer))
        return buffer.value

    def add(hwnd: int, depth: int, title: str) -> None:
        if len(elements) >= max_elements:
            return
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        name = text_of(hwnd)
        elements.append(normalize_element({
            "name": name,
            "role": class_of(hwnd),
            "class_name": class_of(hwnd),
            "automation_id": str(user32.GetDlgCtrlID(hwnd) or ""),
            "hwnd": int(hwnd),
            "rect": {"left": rect.left, "top": rect.top, "right": rect.right, "bottom": rect.bottom},
            "enabled": bool(user32.IsWindowEnabled(hwnd)),
            "visible": bool(user32.IsWindowVisible(hwnd)),
            "depth": depth,
            "window_title": title or name,
            "source": "win32",
        }, len(elements)))

    def walk_children(parent: int, depth: int, title: str) -> None:
        if depth > max_depth or len(elements) >= max_elements:
            return
        children: list[int] = []
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def callback(hwnd, _lparam):
            children.append(int(hwnd))
            return True

        user32.EnumChildWindows(parent, callback_type(callback), 0)
        for child in children:
            add(child, depth, title)
            walk_children(child, depth + 1, title)

    top: list[int] = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def top_callback(hwnd, _lparam):
        top.append(int(hwnd))
        return True

    user32.EnumWindows(callback_type(top_callback), 0)
    for hwnd in top:
        title = text_of(hwnd)
        if wanted and wanted not in title.lower():
            continue
        if not title and not wanted:
            continue
        add(hwnd, 1, title)
        walk_children(hwnd, 2, title)
        if len(elements) >= max_elements:
            break
    return elements


BROWSER_MARKERS = ("chrome", "edge", "firefox", "brave", "opera", "vivaldi")
PAGE_ROLES = ("button", "link", "checkbox", "radiobutton", "edit", "combobox",
              "tabitem", "menuitem", "document", "hyperlink")


def _has_page_elements(elements: list[dict[str, Any]]) -> bool:
    return any(any(role in str(el.get("role") or "").lower() for role in PAGE_ROLES)
               and el.get("depth", 0) >= 3 for el in elements)


def ui_status() -> dict[str, Any]:
    """Cek UI Automation siap tanpa membaca seluruh layar."""
    if not IS_WINDOWS:
        return {"available": False, "source": "uia",
                "reason": "Hanya tersedia di Windows."}
    script = r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$root=[System.Windows.Automation.AutomationElement]::RootElement
[pscustomobject]@{available=($null -ne $root)} | ConvertTo-Json -Compress
"""
    try:
        data = _powershell_json(script, timeout=20)
    except Exception as exc:
        return {"available": False, "source": "uia", "reason": str(exc)[:500]}
    available = bool(isinstance(data, dict) and data.get("available"))
    return {"available": available, "source": "uia",
            "reason": "" if available else "Root element UI Automation kosong."}


def get_tree(max_depth: int = 6, max_elements: int = 500, window_title: str = "") -> dict[str, Any]:
    errors = []
    # Browser mengekspos elemen halaman dalam di tree. Judul browser
    # atau tree dangkal tanpa elemen halaman dicoba lebih dalam dulu
    # sebelum jatuh ke Win32 yang hanya melihat HWND.
    title_lower = (window_title or "").lower()
    browser_hint = any(marker in title_lower for marker in BROWSER_MARKERS)
    depth = max(max_depth, 12) if browser_hint else max_depth
    limit = max(max_elements, 2000) if browser_hint else max_elements
    try:
        elements = uia_tree(depth, limit, window_title)
        if elements and (browser_hint or _has_page_elements(elements)
                         or depth >= 12):
            return {"ok": True, "source": "uia", "elements": elements,
                    "count": len(elements), "max_depth": depth}
        if elements:
            deeper = uia_tree(12, 2000, window_title)
            if len(deeper) > len(elements):
                return {"ok": True, "source": "uia", "elements": deeper,
                        "count": len(deeper), "max_depth": 12}
            return {"ok": True, "source": "uia", "elements": elements,
                    "count": len(elements), "max_depth": depth}
        errors.append("UIA mengembalikan tree kosong")
    except Exception as exc:
        errors.append(f"UIA: {exc}")
    elements = win32_tree(max_depth, max_elements, window_title)
    return {"ok": True, "source": "win32", "elements": elements, "count": len(elements), "fallback_reason": "; ".join(errors)}


def find_elements(query: dict[str, Any], max_depth: int = 12, max_elements: int = 2000) -> dict[str, Any]:
    window_title = str(query.get("window_title") or "")
    tree = get_tree(max_depth=max_depth, max_elements=max_elements, window_title=window_title)
    matches = match_elements(tree["elements"], query)
    return {"ok": bool(matches), "source": tree["source"], "matches": matches, "count": len(matches)}


def invoke_element(query: dict[str, Any]) -> dict[str, Any]:
    try:
        return _uia_action(query, "invoke")
    except Exception:
        found = find_elements(query)
        if not found["matches"]:
            raise
        element = found["matches"][0]
        hwnd = element.get("hwnd")
        if IS_WINDOWS and hwnd:
            import ctypes
            # BM_CLICK = 0x00F5. Works for classic Win32 buttons.
            ctypes.windll.user32.SendMessageW(int(hwnd), 0x00F5, 0, 0)
            return {"ok": True, "action": "invoke", "source": "win32", "element": element}
        raise


def set_element_value(query: dict[str, Any], value: str) -> dict[str, Any]:
    try:
        return _uia_action(query, "set_value", value)
    except Exception:
        found = find_elements(query)
        if not found["matches"]:
            raise
        element = found["matches"][0]
        hwnd = element.get("hwnd")
        if IS_WINDOWS and hwnd:
            import ctypes
            # WM_SETTEXT = 0x000C. Works for classic edit controls.
            ctypes.windll.user32.SendMessageW(int(hwnd), 0x000C, 0, value)
            return {"ok": True, "action": "set_value", "source": "win32", "element": element}
        raise


def wait_for_ui(
    condition: dict[str, Any],
    timeout_ms: int = 10000,
    poll_ms: int = 250,
    tree_provider: Optional[Callable[[], list[dict[str, Any]]]] = None,
    frame_hash_provider: Optional[Callable[[], str]] = None,
) -> dict[str, Any]:
    """Poll locally until a UI condition is true or timeout expires."""
    timeout_ms = max(0, min(120000, int(timeout_ms)))
    poll_ms = max(50, min(5000, int(poll_ms)))
    deadline = time.monotonic() + timeout_ms / 1000.0
    stable_ms = int(condition.get("screen_stable_ms") or 0)
    last_hash = None
    stable_since = None
    attempts = 0
    while True:
        attempts += 1
        matched = []
        needs_tree = any(condition.get(k) for k in (
            "window_title_contains", "element_name_contains", "element_automation_id",
            "name_contains", "automation_id", "window_title",
        ))
        if needs_tree:
            if tree_provider is not None:
                elements = tree_provider()
            else:
                elements = get_tree(max_depth=8, max_elements=1000)["elements"]
            query = {
                "name_contains": condition.get("element_name_contains") or condition.get("name_contains"),
                "automation_id": condition.get("element_automation_id") or condition.get("automation_id"),
                "window_title": condition.get("window_title_contains") or condition.get("window_title"),
            }
            # Window title alone can match the window element itself.
            if query["window_title"] and not query["name_contains"] and not query["automation_id"]:
                query = {"name_contains": query["window_title"]}
            matched = match_elements(elements, query)
            if not matched and time.monotonic() < deadline:
                time.sleep(poll_ms / 1000.0)
                continue
            if not matched:
                return {"ok": False, "timeout": True, "attempts": attempts, "condition": _safe_condition(condition)}
        if stable_ms > 0:
            if frame_hash_provider is None:
                return {"ok": False, "timeout": False, "attempts": attempts,
                        "error": "screen_stable_ms butuh frame hash provider"}
            current = frame_hash_provider()
            now = time.monotonic()
            if current != last_hash:
                last_hash = current
                stable_since = now
            elif stable_since is not None and (now - stable_since) * 1000 >= stable_ms:
                return {"ok": True, "attempts": attempts, "matches": matched[:5],
                        "screen_stable_ms": stable_ms}
            if now >= deadline:
                return {"ok": False, "timeout": True, "attempts": attempts, "condition": _safe_condition(condition)}
            time.sleep(poll_ms / 1000.0)
            continue
        return {"ok": True, "attempts": attempts, "matches": matched[:5]}


def _safe_condition(condition: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in condition.items() if k not in {"value", "text"}}
