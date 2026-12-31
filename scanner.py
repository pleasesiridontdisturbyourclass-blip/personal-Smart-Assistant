
import os
import json
import subprocess

# Standard Media Folders to search for local files (Movies, Music, etc.)
DEFAULT_MEDIA_PATHS = [
    os.path.expandvars(r"%USERPROFILE%\Desktop"),
    os.path.expandvars(r"%USERPROFILE%\Documents"),
    os.path.expandvars(r"%USERPROFILE%\Videos"),
    os.path.expandvars(r"%USERPROFILE%\Pictures"),
    os.path.expandvars(r"%USERPROFILE%\Music"),
]

def scan_apps():
    apps = {}
    try:
        cmd = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json"
        out = subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                             capture_output=True, encoding="utf-8", timeout=60).stdout
        items = json.loads(out)
        for item in items if isinstance(items, list) else [items]:
            apps[item["Name"].lower()] = "shell:AppsFolder\\" + item["AppID"]
    except Exception:
        pass
    
    folders = [
        os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs"),
        os.path.expandvars(r"%AppData%\Microsoft\Windows\Start Menu\Programs"),
    ]
    for folder in folders:
        try:
            for root, dirs, files in os.walk(folder):
                for f in files:
                    if f.lower().endswith(".lnk"):
                        apps.setdefault(f[:-4].lower(), os.path.join(root, f))
        except Exception:
            pass
            
    return {n: p for n, p in apps.items() if "uninstall" not in n}

def find_files(name, extensions=None, folders=None, limit=5):
    # If extensions or folders aren't provided, search common media directories
    if extensions is None:
        extensions = ["*"]
    else:
        extensions = [ext.lower() for ext in extensions]
        
    if not folders:
        folders = DEFAULT_MEDIA_PATHS + [os.path.expanduser("~")]

    name = name.lower()
    found = []
    
    for folder in folders:
        if not os.path.exists(folder):
            continue
            
        try:
            for root, dirs, files in os.walk(folder):
                for f in files:
                    low = f.lower()
                    
                    # Check if the query matches (partial match or full)
                    if name in low:
                        file_path = os.path.join(root, f)
                        found.append(file_path)
                        
                        if len(found) >= limit:
                            return found
        except Exception:
            continue
            
    return found
