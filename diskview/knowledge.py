"""What well-known files and folders are, and which ones Windows or an app will simply make again.

Rule for this file: say nothing unless it is certain. An unknown item gets no explanation instead of a guess.
"""
import os

TEMP_DAYS = 7


def _places():
    e = os.environ
    home = e.get("USERPROFILE", "")
    return {"{win}": e.get("SystemRoot", r"C:\Windows"), "{sys}": e.get("SystemDrive", "C:"), "{home}": home,
            "{local}": e.get("LOCALAPPDATA", home + r"\AppData\Local"), "{roam}": e.get("APPDATA", home + r"\AppData\Roaming"),
            "{pd}": e.get("ProgramData", r"C:\ProgramData")}


def _fill(p, places):
    for k, v in places.items():
        p = p.replace(k, v)
    return p


# (where, name, what it is, how to clear it, only count files older than N days)
CLEARABLE = [
    (r"{local}\Temp", "Old temp files", "Leftovers from apps. Only files untouched for 7 days are counted; newer ones may be in use.",
     "Settings > System > Storage > Temporary files", TEMP_DAYS),
    (r"{win}\Temp", "Old Windows temp files", "Leftovers from installers and Windows. Only files untouched for 7 days are counted.",
     "Settings > System > Storage > Temporary files", TEMP_DAYS),
    (r"{win}\SoftwareDistribution\Download", "Windows Update downloads", "Update files Windows has downloaded. It fetches them again if needed.",
     "Settings > System > Storage > Temporary files", 0),
    (r"{sys}\Windows.old", "Previous Windows", "Your old Windows, kept so you can go back. Clearing it removes that option.",
     "Settings > System > Storage > Temporary files", 0),
    (r"{win}\MEMORY.DMP", "Windows crash dump", "A memory copy from a blue screen. Only useful for investigating that crash.",
     "Settings > System > Storage > Temporary files", 0),
    (r"{local}\CrashDumps", "App crash dumps", "Memory copies from crashed apps. Only useful for investigating those crashes.",
     "Delete the files inside", 0),
    (r"{local}\pip\cache", "pip cache", "Downloaded Python packages. pip fetches them again when needed.", "Run: pip cache purge", 0),
    (r"{local}\uv\cache", "uv cache", "Downloaded Python packages. uv fetches them again when needed.", "Run: uv cache clean", 0),
    (r"{local}\npm-cache", "npm cache", "Downloaded Node packages. npm fetches them again when needed.", "Run: npm cache clean --force", 0),
    (r"{local}\Yarn\Cache", "Yarn cache", "Downloaded Node packages. Yarn fetches them again when needed.", "Run: yarn cache clean", 0),
    (r"{home}\.gradle\caches", "Gradle cache", "Libraries for Android and Java builds. The next build downloads them again, so it will be slow and needs internet.",
     "Close Android Studio, then delete the folder", 0),
    (r"{home}\.nuget\packages", "NuGet packages", "Libraries for .NET projects. The next build downloads them again.", "Run: dotnet nuget locals all --clear", 0),
    (r"{local}\D3DSCache", "Graphics shader cache", "Built by games and apps. Rebuilt automatically; the first launch may stutter.",
     "Settings > System > Storage > Temporary files", 0),
    (r"{local}\NVIDIA\DXCache", "NVIDIA shader cache", "Built by games. Rebuilt automatically; the first launch may stutter.", "Close your games, then delete the files inside", 0),
]
BROWSERS = [(r"{local}\Microsoft\Edge\User Data", "Edge"), (r"{local}\Google\Chrome\User Data", "Chrome"),
            (r"{local}\BraveSoftware\Brave-Browser\User Data", "Brave")]

EXACT = [
    (r"{sys}\hiberfil.sys", "Holds your memory while the PC hibernates. Don't delete it. To remove it safely, run \"powercfg /h off\" as admin; this also turns off hibernation and fast startup."),
    (r"{sys}\pagefile.sys", "Windows uses this as extra memory. Windows manages its size; leave it alone."),
    (r"{sys}\swapfile.sys", "Extra memory for Store apps. Windows manages it; leave it alone."),
    (r"{sys}\$MFT", "Windows' own index of every file on this drive. It can't be removed."),
    (r"{sys}\$LogFile", "Keeps the drive safe from damage after a power cut. It can't be removed."),
    (r"{sys}\$Extend", "Records the drive keeps about itself. Leave it alone."),
    (r"{win}", "Windows itself. Never delete anything here by hand."),
    (r"{win}\WinSxS", "Windows' store of system parts, needed for updates and repairs. Many files are shared with System32 and are counted there. Never delete it by hand."),
    (r"{win}\Installer", "Needed to update or uninstall your programs. Deleting files here breaks that."),
    (r"{win}\System32", "The core of Windows. Leave it alone."),
    (r"{win}\System32\DriverStore", "Drivers for your hardware. Leave it alone."),
    (r"{sys}\Program Files", "Installed programs. Remove them in Settings > Apps, not by deleting folders."),
    (r"{sys}\Program Files (x86)", "Installed programs. Remove them in Settings > Apps, not by deleting folders."),
    (r"{pd}", "Data that installed programs share between users. Deleting parts can break programs."),
    (r"{pd}\Package Cache", "Installers kept for repairing or uninstalling programs. Deleting it can break uninstalling."),
    (r"{home}\AppData", "Settings and data of your apps. Don't delete it as a whole; look inside."),
    (r"{home}\.ollama", "AI models downloaded by Ollama. See them with \"ollama list\", remove one with \"ollama rm <name>\"."),
    (r"{home}\.android\avd", "Android emulator phones. Remove ones you don't use in Android Studio > Device Manager."),
    (r"{local}\Android\Sdk", "Android development tools. Remove old versions in Android Studio > SDK Manager."),
]
ANYWHERE = {  # folder names that mean the same thing wherever they are
    "node_modules": "Packages of a Node project. \"npm install\" in that project brings them back.",
    "__pycache__": "Compiled Python files. Python makes them again.",
    "$recycle.bin": "The Recycle Bin. These files still take space until you empty it.",
    "system volume information": "Restore points and drive data kept by Windows. Manage it in System Protection.",
    "steamapps": "Games installed by Steam. Remove them in Steam, not by deleting folders.",
    ".pnpm-store": "Packages shared by your pnpm projects. \"pnpm store prune\" removes the unused ones.",
}
KINDS = {  # file types
    ".vhdx": "A virtual disk (WSL, Docker or Hyper-V). Manage it in the app that made it.",
    ".vhd": "A virtual disk. Manage it in the app that made it.",
    ".vmdk": "Part of a VMware or VirtualBox virtual machine. Deleting one part breaks that machine.",
    ".vdi": "The disk of a VirtualBox virtual machine.",
    ".qcow2": "The disk of an emulator or virtual machine.",
    ".iso": "A disc image, often a downloaded installer.",
    ".gguf": "An AI model file.",
    ".dmp": "A memory copy from a crash.",
}


SYSTEM_TOP = [[n] for n in ("system volume information", "$mft", "$mftmirr", "$logfile", "$volume", "$attrdef", "$bitmap", "$boot",
                            "$badclus", "$secure", "$upcase", "$extend")]


class Knowledge:
    def __init__(self, places=None):
        self.places = places or _places()
        self.exact = {_fill(p, self.places).lower(): t for p, t in EXACT}
        for p, _, what, how, days in CLEARABLE:
            if not days:
                self.exact.setdefault(_fill(p, self.places).lower(), what)
        self.system = [_fill(p, self.places).lower() for p in
                       (r"{win}", r"{sys}\hiberfil.sys", r"{sys}\pagefile.sys", r"{sys}\swapfile.sys", r"{sys}\Recovery")]

    def explain(self, tree, i):
        path, name = tree.path(i).lower(), tree.names[i].lower()
        if path in self.exact:
            return self.exact[path]
        if tree.is_dir(i):
            return ANYWHERE.get(name, "")
        return KINDS.get(os.path.splitext(name)[1], "")

    def is_system(self, tree, i):
        p = tree.path(i).lower()
        return any(p == s or p.startswith(s + "\\") for s in self.system) or \
            p.split("\\")[1:2] in SYSTEM_TOP

    def clearable(self, tree, now):
        """[(entry, name, size, what, how)], never one inside another, biggest first."""
        found = []

        def add(i, name, what, how, days=0):
            if i:
                size = tree.old_sizes((int(now) // 86400 - days) * 86400)[i] if days else tree.size[i]
                if size > 0:
                    found.append((i, name, size, what, how))
        for p, name, what, how, days in CLEARABLE:
            add(tree.find(_fill(p, self.places)), name, what, how, days)
        for p, app in BROWSERS:
            base = tree.find(_fill(p, self.places))
            for profile in tree.children(base) if base else ():
                for c in tree.children(profile):
                    if tree.names[c] in ("Cache", "Code Cache"):
                        add(c, f"{app} cache" + ("" if tree.names[profile] == "Default" else f", {tree.names[profile]}"),
                            "Saved copies of websites. Your passwords and history are not in here.",
                            f"{app} > Settings > Clear browsing data > Cached images and files")
        for c in tree.children(0):
            if tree.names[c].lower() == "$recycle.bin":
                add(c, "Recycle Bin", "Files you already deleted. Check it before emptying.", "Right-click the Recycle Bin > Empty")
        found = [f for f in found if not any(g[0] != f[0] and tree.inside(f[0], g[0]) for g in found)]
        return sorted(found, key=lambda f: -f[2])
