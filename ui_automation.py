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
    out = {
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
    for key in ("is_password", "focused", "checked", "selected",
                "elevated", "occluded", "patterns", "process"):
        if raw.get(key) is not None:
            out[key] = raw[key]
    if out.get("is_password"):
        out["value"] = None
    return out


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
$script:ProcessCache=@{}
$script:SkipOffscreen=$false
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
  $patterns=@()
  foreach($pair in @(
    @('click',[System.Windows.Automation.InvokePattern]::Pattern),
    @('set_text',[System.Windows.Automation.ValuePattern]::Pattern),
    @('toggle',[System.Windows.Automation.TogglePattern]::Pattern),
    @('select',[System.Windows.Automation.SelectionItemPattern]::Pattern),
    @('expand',[System.Windows.Automation.ExpandCollapsePattern]::Pattern),
    @('scroll_to',[System.Windows.Automation.ScrollItemPattern]::Pattern))){
    try{$pat=$null; if($el.TryGetCurrentPattern($pair[1],[ref]$pat)){$patterns+=$pair[0]}}catch{}
  }
  $checked=$null
  try{$tp=$null; if($el.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern,[ref]$tp)){$checked=($tp.Current.ToggleState -eq [System.Windows.Automation.ToggleState]::On)}}catch{}
  $selected=$null
  try{$sp=$null; if($el.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern,[ref]$sp)){$selected=[bool]$sp.Current.IsSelected}}catch{}
  $process=''
  $pidKey=[string]$el.Current.ProcessId
  if($script:ProcessCache.ContainsKey($pidKey)){$process=$script:ProcessCache[$pidKey]}
  else{try{$process=[string](Get-Process -Id $el.Current.ProcessId -ErrorAction Stop).ProcessName}catch{}; $script:ProcessCache[$pidKey]=$process}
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
    focused=[bool]$el.Current.HasKeyboardFocus
    patterns=@($patterns)
    checked=$checked
    selected=$selected
    process=$process
  }
}
function Walk-Element($el,$depth,$maxDepth,$maxElements,$windowTitle,$list){
  if($list.Count -ge $maxElements){return}
  if($script:SkipOffscreen -and $depth -gt 1){
    try{if([bool]$el.Current.IsOffscreen){return}}catch{}
    try{$br=$el.Current.BoundingRectangle; if($br.Width -le 0 -or $br.Height -le 0){return}}catch{}
  }
  $title=$windowTitle
  if($depth -eq 1 -and $el.Current.Name){$title=[string]$el.Current.Name}
  [void]$list.Add((Convert-Element $el $depth $title))
  if($depth -ge $maxDepth){return}
  $walker=[System.Windows.Automation.TreeWalker]::ControlViewWalker
  $child=$walker.GetFirstChild($el)
  while($null -ne $child -and $list.Count -lt $maxElements){
    Walk-Element $child ($depth+1) $maxDepth $maxElements $title $list
    $child=$walker.GetNextSibling($child)
  }
}
"""


def uia_tree(max_depth: int = 6, max_elements: int = 500, window_title: str = "", timeout: int = 20) -> list[dict[str, Any]]:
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
  $walker=[System.Windows.Automation.TreeWalker]::ControlViewWalker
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
    data = _powershell_json(script, timeout=max(1, min(int(timeout), 60)))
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
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class AveloFgAction {{
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
}}
"@
$conditions=New-Object System.Collections.ArrayList
# Runtime id adalah identitas elemen. Kalau ada, jangan ikat
# pencarian ke nama atau automation id yang bisa berubah,
# itu yang membuat baca balik set_text tidak menemukan elemen.
if(-not $q.runtime_id){{
  if($q.automation_id){{[void]$conditions.Add((New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::AutomationIdProperty,[string]$q.automation_id)))}}
  if($q.name){{[void]$conditions.Add((New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::NameProperty,[string]$q.name)))}}
}}
$el=$null
if($conditions.Count -eq 1){{$cond=$conditions[0]}}
elseif($conditions.Count -gt 1){{$cond=New-Object System.Windows.Automation.AndCondition(,$conditions.ToArray([System.Windows.Automation.Condition]))}}
else{{$cond=[System.Windows.Automation.Condition]::TrueCondition}}
# Cari di jendela foreground dulu, jauh lebih cepat dan tepat
# daripada seluruh desktop. Root hanya cadangan bila kosong.
$scope=$root
try{{
  $fgHwnd=[AveloFgAction]::GetForegroundWindow()
  if($fgHwnd -ne [IntPtr]::Zero){{
    $fgEl=[System.Windows.Automation.AutomationElement]::FromHandle($fgHwnd)
    if($null -ne $fgEl){{$scope=$fgEl}}
  }}
}}catch{{}}
$candidates=New-Object System.Collections.ArrayList
[void]$candidates.Add($scope)
foreach($item in $scope.FindAll([System.Windows.Automation.TreeScope]::Descendants,$cond)){{[void]$candidates.Add($item)}}
if($candidates.Count -le 1 -and $scope -ne $root){{
  foreach($item in $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,$cond)){{[void]$candidates.Add($item)}}
}}
foreach($candidate in $candidates){{
  $ok=$true
  if($q.runtime_id){{
    try{{if((($candidate.GetRuntimeId()) -join '.') -ne [string]$q.runtime_id){{$ok=$false}}}}catch{{$ok=$false}}
  }}else{{
    if($q.name_contains -and -not ([string]$candidate.Current.Name).ToLower().Contains(([string]$q.name_contains).ToLower())){{$ok=$false}}
    if($q.role -and -not ([string]$candidate.Current.ControlType.ProgrammaticName).ToLower().Contains(([string]$q.role).ToLower())){{$ok=$false}}
    if($q.bounds){{
      try{{
        $br=$candidate.Current.BoundingRectangle
        $cx=$br.Left + $br.Width/2; $cy=$br.Top + $br.Height/2
        if($cx -lt ([double]$q.bounds.x - 8) -or $cx -gt ([double]$q.bounds.x + [double]$q.bounds.w + 8) -or $cy -lt ([double]$q.bounds.y - 8) -or $cy -gt ([double]$q.bounds.y + [double]$q.bounds.h + 8)){{$ok=$false}}
      }}catch{{$ok=$false}}
    }}
  }}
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
}}elseif($payload.action -eq 'read_value'){{
  # Baca saja, tanpa aksi. Nilai diambil Convert-Element di bawah,
  # password tetap tidak pernah dibaca.
}}elseif($payload.action -eq 'focus'){{
  $el.SetFocus()
}}elseif($payload.action -eq 'toggle'){{
  $pattern=$null
  if($el.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern,[ref]$pattern)){{$pattern.Toggle()}}
  else{{throw 'Element tidak mendukung TogglePattern'}}
}}elseif($payload.action -eq 'select'){{
  $pattern=$null
  if($el.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern,[ref]$pattern)){{$pattern.Select()}}
  else{{throw 'Element tidak mendukung SelectionItemPattern'}}
}}elseif($payload.action -eq 'scroll_to'){{
  $pattern=$null
  if($el.TryGetCurrentPattern([System.Windows.Automation.ScrollItemPattern]::Pattern,[ref]$pattern)){{$pattern.ScrollIntoView()}}
  else{{throw 'Element tidak mendukung ScrollItemPattern'}}
}}elseif($payload.action -eq 'expand'){{
  $pattern=$null
  if($el.TryGetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern,[ref]$pattern)){{$pattern.Expand()}}
  else{{throw 'Element tidak mendukung ExpandCollapsePattern'}}
}}
$after=Convert-Element $el 0 ''
[pscustomobject]@{{ok=$true;action=[string]$payload.action;element=$after;value=$after.value}} | ConvertTo-Json -Depth 6 -Compress
"""
    data = _powershell_json(script, timeout=30)
    if isinstance(data, dict) and isinstance(data.get("element"), dict):
        data["element"] = normalize_element(data["element"], 0)
    return data or {"ok": False}


def win32_tree(max_depth: int = 6, max_elements: int = 500, window_title: str = "", foreground: bool = False) -> list[dict[str, Any]]:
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

    if foreground:
        fg = int(user32.GetForegroundWindow() or 0)
        top = [fg] if fg else []
    else:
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


def element_action(query: dict[str, Any], action: str,
                   value: str = "") -> dict[str, Any]:
    """Aksi pola UIA: invoke, set_value, focus, toggle, select,
    scroll_to, expand. Nilai password tidak pernah dikembalikan."""
    return _uia_action(query, action, value)


def read_element_value(query: dict[str, Any]) -> dict[str, Any]:
    """Baca nilai elemen UIA tanpa mengubah apa pun.

    Untuk verifikasi set_text sama persis. Password tidak dibaca.
    """
    return _uia_action(query, "read_value")


def _role_key(role) -> str:
    text = str(role or "").strip().lower()
    return text.split(".", 1)[1] if text.startswith("controltype.") \
        else text


def _rect_of(element) -> dict:
    rect = element.get("rect") or element.get("bounds") or {}
    if "left" in rect:
        return {"x": int(rect.get("left") or 0),
                "y": int(rect.get("top") or 0),
                "w": int(rect.get("width") or 0),
                "h": int(rect.get("height") or 0)}
    return {"x": int(rect.get("x") or 0), "y": int(rect.get("y") or 0),
            "w": int(rect.get("w") or 0), "h": int(rect.get("h") or 0)}


def match_readback_element(elements, element):
    """Elemen yang sama di pohon segar untuk baca balik set_text.

    Runtime id lebih dulu, itu identitas elemen. Cadangan sidik
    jari nama, peran, bounds, dan judul jendela. Query exact
    nama+runtime sekaligus rapuh: satu berubah, elemen hilang
    dan verifikasi palsu. Itu bug Windows 15 Des 2026.
    Kandidat ambigu berarti None, tidak ditebak.
    """
    elements = list(elements or [])
    runtime_id = str(element.get("runtime_id") or "")
    if runtime_id:
        hits = [e for e in elements
                if str(e.get("runtime_id") or "") == runtime_id]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            return None
    automation_id = str(element.get("automation_id") or "")
    if automation_id:
        hits = [e for e in elements
                if str(e.get("automation_id") or "") == automation_id
                and _role_key(e.get("role")) ==
                _role_key(element.get("role"))]
        if len(hits) == 1:
            return hits[0]
    name = str(element.get("name") or "").strip().lower()
    role = _role_key(element.get("role"))
    bounds = _rect_of(element)
    title = str(element.get("window_title") or "").strip().lower()
    hits = []
    for cand in elements:
        if str(cand.get("name") or "").strip().lower() != name:
            continue
        if _role_key(cand.get("role")) != role:
            continue
        cand_title = str(cand.get("window_title") or "").strip().lower()
        if title and cand_title and title != cand_title:
            continue
        rect = _rect_of(cand)
        if bounds["w"] and bounds["h"] and rect["w"] and rect["h"]:
            cx = rect["x"] + rect["w"] // 2
            cy = rect["y"] + rect["h"] // 2
            pad = 8
            if not (bounds["x"] - pad <= cx <=
                    bounds["x"] + bounds["w"] + pad and
                    bounds["y"] - pad <= cy <=
                    bounds["y"] + bounds["h"] + pad):
                continue
        hits.append(cand)
    return hits[0] if len(hits) == 1 else None


JUNK_WINDOW_NAMES = {
    "syn zoom window", "program manager", "default ime",
    "msctfime ui", "windows input experience",
}
JUNK_CLASS_NAMES = {"tooltips_class32", "ime", "msctfime ui"}


def clean_live_elements(elements):
    """Saring jendela sampah, tak terlihat, dan ukuran nol."""
    out = []
    for element in elements or []:
        name = str(element.get("name") or "").strip().lower()
        klass = str(element.get("class_name") or "").strip().lower()
        rect = element.get("rect") or {}
        width = int(rect.get("width") or 0)
        height = int(rect.get("height") or 0)
        if name in JUNK_WINDOW_NAMES or klass in JUNK_CLASS_NAMES:
            continue
        if not element.get("visible", True) \
                and not element.get("focused"):
            continue
        if (not width or not height) and not element.get("focused"):
            continue
        out.append(element)
    return out


def _uia_foreground_tree(max_depth, max_elements, timeout=20):
    """Pohon UIA jendela foreground saja, bukan semua jendela.

    Jalan dari root semua jendela lambat, timeout, lalu jatuh ke
    daftar win32. Itu bug uji Windows 15 Des 2026.
    """
    script = _UIA_PREAMBLE + f"""
$script:SkipOffscreen=$true
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class AveloFg {{
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
}}
"@
$hwnd=[AveloFg]::GetForegroundWindow()
if($hwnd -eq [IntPtr]::Zero){{throw 'Tidak ada jendela foreground'}}
$fg=[System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
if($null -eq $fg){{throw 'Foreground tidak terbaca UIA'}}
$list=New-Object System.Collections.ArrayList
Walk-Element $fg 1 {int(max_depth)} {int(max_elements)} ([string]$fg.Current.Name) $list
@($list) | ConvertTo-Json -Depth 6 -Compress
"""
    data = _powershell_json(script, timeout=max(1, min(int(timeout), 60)))
    if data is None:
        return []
    if isinstance(data, dict):
        data = [data]
    return [normalize_element(item, i) for i, item in enumerate(data)]


def live_tree(max_depth: int = 8, max_elements: int = 140,
              timeout: int = 20) -> dict[str, Any]:
    """Elemen jendela aktif untuk live state, timeout jelas.

    Sumber utama pohon UI Automation jendela foreground.
    Fallback win32 juga hanya jendela foreground dan anaknya,
    bukan daftar semua jendela. Di luar Windows gagal jujur.
    """
    if not IS_WINDOWS:
        raise RuntimeError(
            "Live state UI Automation hanya tersedia di Windows.")
    errors = []
    try:
        elements = clean_live_elements(_uia_foreground_tree(
            max_depth, max_elements, timeout=timeout))
        source = "uia"
        if not elements:
            raise RuntimeError("Pohon UIA foreground kosong")
    except Exception as exc:
        errors.append(str(exc)[:300])
        elements = clean_live_elements(win32_tree(
            max_depth, max_elements, "", foreground=True))
        source = "win32"
    window_el = next((e for e in elements if e.get("depth") == 1),
                     elements[0] if elements else {})
    window = {
        "title": window_el.get("window_title")
        or window_el.get("name") or "",
        "process": window_el.get("process") or "",
        "bounds": window_el.get("rect") or {},
    }
    result = {"ok": True, "source": source, "window": window,
              "elements": elements, "count": len(elements)}
    if errors:
        result["fallback_reason"] = "; ".join(errors)
    return result


def targeted_matches(elements, target, window_title=""):
    """Kandidat revalidasi targeted dari pohon foreground UIA.

    Regresi Windows 17 Des 2026: targeted lama memakai
    find_elements/get_tree(window_title) yang berjalan dari root
    semua jendela, gagal melihat tombol XAML Calculator, lalu
    jatuh ke Win32 HWND. Snapshot memakai pohon foreground.
    Targeted sekarang memakai pohon yang sama.

    Identitas berjenjang dan ketat: runtime_id persis, atau
    automation_id+role+name+bounds persis, atau name+role+bounds
    persis. Lebih dari satu kandidat dikembalikan apa adanya
    supaya engine jatuh ke snapshot penuh, tidak ditebak.
    """
    expected = str(window_title or target.get("_window_title")
                   or target.get("window_title") or "").strip()
    pool = []
    for element in elements or []:
        if str(element.get("source") or "uia") != "uia":
            continue
        title = str(element.get("window_title") or "").strip()
        if expected and title and title.lower() != expected.lower():
            continue
        pool.append(element)
    if not pool:
        return []
    bounds = _rect_of(target)
    def same_bounds(element):
        rect = _rect_of(element)
        return rect == bounds and bool(bounds["w"] and bounds["h"])
    def same_name_role(element):
        return (str(element.get("name") or "").strip().lower()
                == str(target.get("name") or "").strip().lower()
                and _role_key(element.get("role"))
                == _role_key(target.get("role")))
    runtime_id = str(target.get("runtime_id") or "")
    if runtime_id:
        hits = [e for e in pool
                if str(e.get("runtime_id") or "") == runtime_id]
        if hits:
            return hits
    automation_id = str(target.get("automation_id") or "")
    if automation_id:
        hits = [e for e in pool
                if str(e.get("automation_id") or "").lower()
                == automation_id.lower()
                and same_name_role(e) and same_bounds(e)]
        if hits:
            return hits
    return [e for e in pool if same_name_role(e) and same_bounds(e)]
