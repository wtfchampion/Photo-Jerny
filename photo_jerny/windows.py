from __future__ import annotations

import base64
import sys
from pathlib import Path

APP = "Photo Jerny"
PROGID = "PhotoJerny.Project"
EXT = ".pjerny"
CLASSES = r"Software\Classes"
CAPABILITIES = r"Software\PhotoJerny\Capabilities"
REGISTERED = r"Software\RegisteredApplications"


def packaged_windows() -> bool:
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def setup_taskbar_identity() -> None:
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PhotoJerny.Editor")


def command() -> str:
    return f'"{Path(sys.executable).resolve()}" "%1"'


def already_registered() -> bool:
    if not packaged_windows():
        return False
    import winreg as reg
    try:
        with reg.OpenKey(reg.HKEY_LOCAL_MACHINE, REGISTERED) as key:
            caps, _ = reg.QueryValueEx(key, APP)
        return (caps == CAPABILITIES and
                reg.QueryValue(reg.HKEY_LOCAL_MACHINE, rf"{CLASSES}\{PROGID}\shell\open\command") == command())
    except OSError:
        return False


def registration_script(executable: Path) -> str:
    # Pass the user-supplied install path as data, never as PowerShell syntax.
    path_data = base64.b64encode(str(executable).encode("utf-16-le")).decode("ascii")
    return rf"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
try {{
    $exe = [Text.Encoding]::Unicode.GetString([Convert]::FromBase64String('{path_data}'))
    $hklm = [Microsoft.Win32.Registry]::LocalMachine
    function Write-Value($keyPath, $name, $value) {{
        $key = $hklm.CreateSubKey($keyPath)
        try {{ $key.SetValue($name, $value, [Microsoft.Win32.RegistryValueKind]::String) }}
        finally {{ $key.Dispose() }}
    }}
    $project = '{CLASSES}\{PROGID}'
    $extension = '{CLASSES}\{EXT}'
    $capabilities = '{CAPABILITIES}'
    Write-Value $project '' 'Photo Jerny Project'
    Write-Value ($project + '\DefaultIcon') '' ('"' + $exe + '",0')
    Write-Value ($project + '\shell\open\command') '' ('"' + $exe + '" "%1"')
    Write-Value ($extension + '\OpenWithProgids') '{PROGID}' ''
    $existing = [Microsoft.Win32.Registry]::GetValue('HKEY_CLASSES_ROOT\{EXT}', '', '')
    if ([string]::IsNullOrEmpty($existing)) {{ Write-Value $extension '' '{PROGID}' }}
    Write-Value $capabilities 'ApplicationName' '{APP}'
    Write-Value $capabilities 'ApplicationDescription' 'Open and edit layered Photo Jerny projects'
    Write-Value ($capabilities + '\FileAssociations') '{EXT}' '{PROGID}'
    Write-Value '{REGISTERED}' '{APP}' '{CAPABILITIES}'

    try {{
        Add-Type -Name Shell -Namespace PhotoJerny -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("shell32.dll")]
public static extern void SHChangeNotify(int ev, uint flags, System.IntPtr a, System.IntPtr b);
'@
        [PhotoJerny.Shell]::SHChangeNotify(0x08000000, 0, [IntPtr]::Zero, [IntPtr]::Zero)
    }} catch {{}}
    [void][System.Windows.Forms.MessageBox]::Show('Registered .pjerny. If another app is the default, change it in Windows Settings > Apps > Default apps.', '{APP}')
}} catch {{
    [void][System.Windows.Forms.MessageBox]::Show(('Could not register .pjerny: ' + $_.Exception.Message), '{APP}')
    exit 1
}}
"""


def request_elevation(window_handle: int) -> None:
    if not packaged_windows():
        raise OSError("Windows project registration requires a packaged Photo Jerny executable.")
    import ctypes
    from ctypes import wintypes

    # Elevate the system's registry-writing helper, not the PyInstaller app extracted to a temp directory.
    system_dir = ctypes.create_unicode_buffer(32768)
    if not 0 < ctypes.windll.kernel32.GetSystemDirectoryW(system_dir, len(system_dir)) < len(system_dir):
        raise OSError("Cannot locate the Windows system directory.")
    host = Path(system_dir.value) / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    encoded = base64.b64encode(registration_script(Path(sys.executable).resolve()).encode("utf-16-le")).decode("ascii")
    parameters = "-NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -EncodedCommand " + encoded
    shell = ctypes.windll.shell32.ShellExecuteW
    shell.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_int]
    shell.restype = wintypes.HINSTANCE
    code = shell(window_handle, "runas", str(host), parameters, None, 0)
    if (code or 0) <= 32:
        raise OSError("Registration did not start. Administrator approval is required; you may retry from Help.")
