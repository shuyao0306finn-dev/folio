"""Native directory selection for requests from the local desktop only."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading

_gate = threading.Lock()
_MAC = """
on run argv
    try
        set startHere to POSIX file (item 1 of argv) as alias
        activate
        set selectedFolder to choose folder with prompt (item 2 of argv) default location startHere
        return POSIX path of selectedFolder
    on error number -128
        return ""
    end try
end run
"""
_WINDOWS = """
Add-Type -AssemblyName System.Windows.Forms
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$d = New-Object System.Windows.Forms.FolderBrowserDialog
$d.Description = $env:FOLIO_PICK_LABEL
$d.SelectedPath = $env:FOLIO_PICK_START
if ($d.ShowDialog() -eq 'OK') { [Console]::WriteLine($d.SelectedPath) }
$d.Dispose()
"""


def _native(start, label):
    env = None
    if sys.platform == 'darwin':
        cmd = ['/usr/bin/osascript', '-e', _MAC, str(start), label]
    elif sys.platform == 'win32':
        env = dict(os.environ, FOLIO_PICK_START=str(start), FOLIO_PICK_LABEL=label)
        cmd = ['powershell.exe', '-NoProfile', '-STA', '-Command', _WINDOWS]
    elif shutil.which('zenity'):
        cmd = ['zenity', '--file-selection', '--directory', '--title', label, '--filename', str(start) + '/']
    elif shutil.which('kdialog'):
        cmd = ['kdialog', '--title', label, '--getexistingdirectory', str(start)]
    else:
        raise RuntimeError('系统没有可用的文件夹选择器，请直接输入路径')
    result = subprocess.run(cmd, capture_output=True, encoding='utf-8', timeout=300, env=env)
    if result.returncode == 1 and cmd[0] in ('zenity', 'kdialog'):
        return ''
    result.check_returncode()
    return result.stdout.rstrip('\r\n')


def choose(data):
    field = data.get('field')
    labels = {'setRoot': '选择文献库目录', 'setVault': '选择 Obsidian 库', 'setObsRoot': '选择库内目录'}
    if not isinstance(field, str) or field not in labels:
        raise ValueError('请指定路径类型')
    vault = None
    raw = str(data.get('current') or '').strip()
    start = Path(raw).expanduser() if raw else Path.home()
    if field == 'setObsRoot':
        base = str(data.get('vault') or '').strip()
        if not base or not Path(base).expanduser().is_dir():
            raise ValueError('请先选择有效的 Obsidian 库')
        vault = Path(base).expanduser().resolve()
        start = (vault / raw).resolve()
        if not start.is_relative_to(vault) or not start.is_dir():
            start = vault
    if not start.is_absolute() or not start.is_dir():
        start = Path.home()
    if not _gate.acquire(blocking=False):
        raise ValueError('已有选择窗口，请先完成上一次选择')
    try:
        selected = _native(start, labels[field])
    finally:
        _gate.release()
    if not selected:
        return {'cancelled': True}
    folder = Path(selected)
    if not folder.is_absolute() or not folder.is_dir():
        raise ValueError('目录不可用，请重新选择')
    if vault:
        folder = folder.resolve()
        if not folder.is_relative_to(vault):
            raise ValueError('请选择当前 Obsidian 库内的目录')
        folder = folder.relative_to(vault)
    return {'path': str(folder)}
