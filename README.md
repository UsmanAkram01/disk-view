# Disk View

An offline Windows app that shows what fills a drive as a 3D star field. Every star stands for the same amount of data,
so a bigger cluster means a bigger folder. Click a folder to fly into it.

![A drive shown as clusters of stars, with the same items listed by size on the left](docs/screenshots/drive.jpg)

*All screenshots show the real app on a made-up drive.*

## What it does

- Shows the names and sizes of the biggest items without hovering, next to a list with exact sizes.
- Lets you type how many items to show, from 1 to 200. The rest is grouped into one grey cluster, so nothing is hidden.
- Explains well-known Windows files and folders when you point at them.
- Shows space that Windows doesn't let apps see, instead of leaving it out of the total.
- Searches by name, copies paths and opens items in Explorer.
- Compares up to 2,000 random files with Windows' own figures after a scan, and shows the result.
- Remembers the last scan of each drive, so it opens straight away next time.

Click the last word of "Show the 8 biggest **items**" to switch views:

| View | Shows |
|---|---|
| items | Files and folders in the current folder |
| files | The biggest files anywhere inside it |
| old items | Things unchanged for 6 months |
| leftovers | Caches, old temp files and other things that can probably go |
| increases | What grew since an earlier scan |

## Use cases

- **A full drive:** find out which folders take the space, and go down to the exact file.
- **Cleaning up:** look through caches and leftovers, with a note on what each one is and what happens if it goes.
- **Forgotten files:** find big things you haven't changed in months, such as old videos, installers or virtual machines.
- **A drive that keeps filling up:** scan again later and see what grew.
- **"Can I delete this?":** check what `hiberfil.sys` or `WinSxS` is before touching it.

## Screenshots

**Inside a folder**

![The contents of a user folder, with a Back button and the folder path at the top](docs/screenshots/folder.jpg)

**Leftovers, with an explanation of the item you point at**

![The leftovers view with the Gradle cache highlighted and explained](docs/screenshots/leftovers.jpg)

**Settings**

![Settings with the fast scan and Recycle Bin switches, both off](docs/screenshots/settings.jpg)

**Shortcuts you can change**

![The list of keyboard shortcuts](docs/screenshots/shortcuts.jpg)

**Colour palettes**

![The Ember palette, with the list of palettes](docs/screenshots/colours.jpg)

## Normal and fast scan

| | Normal scan | Fast scan |
|---|---|---|
| How it works | Lists every folder | Reads the drive's own index |
| Administrator prompt | No | Yes, for every scan |
| Drives | Any drive Windows can list | NTFS only |
| Time for one C: drive | 29 to 50 seconds | 2 to 3 seconds |

Fast scan is off until you switch it on in Settings. Only a small separate reader gets administrator rights. It opens the
drive for reading only and closes when it's done. If you decline the prompt, or the result doesn't match Windows' own
figures, the app uses the normal scan.

The times are from one PC. Yours depend on the drive and the number of files.

## Safety and privacy

- **It only looks.** By default the app can't change, move or delete your files.
- **Moving to the Recycle Bin is optional.** The switch in Settings is off at first. When it's on, the app asks before each
  move and refuses Windows, program and main personal folders. It has no permanent delete.
- **It works offline.** The app blocks its own network access and runs no local server.
- **Nothing keeps running** after you close it.
- **Scans stay on your PC**, in `%LOCALAPPDATA%\ToolDeck\DiskView`. They contain the names of your files, so don't share
  that folder.

## Limitations in v1.1.2

**What it doesn't do**
- It runs on Windows only.
- It doesn't find duplicate files or export lists.
- It doesn't clean anything automatically.
- It has no automatic updates.

**What to know**
- "Not visible to apps" is normal on C:. It covers things like restore points, reserved space and locked folders. The app
  can't say how much each one takes.
- "Leftovers" are suggestions. Read what an item is before you remove it.
- "Increases" needs two scans of the same kind, because fast and normal scans can see different folders.
- Files that share the same data under several names are counted once, so totals can be lower than in Explorer.
- It uses about 250 MB of memory while open, and about 350 MB on a drive with 1.8 million files and folders.
- The "Deep space" colours can be hard to tell apart with blue-yellow colour blindness. Use "Easiest to tell apart".
- The app is unsigned, so Windows may warn about it, and the fast scan prompt says "Unknown publisher".

**Not tested yet**
- It has been tried on only one PC, with Windows 11.
- USB sticks, exFAT drives and spinning hard disks.
- OneDrive files that exist only in the cloud. They should count as 0 on disk.

## Download

Get the zip from the [releases page](https://github.com/UsmanAkram01/disk-view/releases), extract all of it, and run
`Disk View.exe`. Keep the `_internal` folder beside it. Python is not needed. Windows may show a SmartScreen warning
because the app is unsigned: choose **More info**, then **Run anyway**.

Extract it to a normal folder such as Documents, not `Program Files`. Windows marks downloaded files, and the app has to
clear that mark from its own `.dll` files the first time it starts. If it can't, it shows "Disk View couldn't start".

### If Microsoft Defender removes it

Defender may flag `Disk View.exe` in v1.1.2 as `Trojan:Script/Wacatac.B!ml`. We believe this is a false alarm: `!ml` means a
machine-learning guess, and new, unsigned apps packed with PyInstaller often get it. If you downloaded the zip from this
repo's releases page and want to keep using it:

1. Open **Windows Security > Virus & threat protection > Protection history**, and restore `Disk View.exe` if it was removed.
2. Go to **Virus & threat protection settings > Manage settings > Exclusions > Add or remove exclusions**.
3. Choose **Add an exclusion > File** and pick `Disk View.exe`. If Defender removes it before you can, repeat step 1.

Exclude only that file, not a whole folder or drive, because Defender stops checking whatever you exclude. Don't choose
"Allow on device": it could let other files flagged under the same name through. If you'd rather not add an exclusion,
you can run the app from source instead.

## Run from source

Needs Windows, Python 3.15 and the Microsoft Edge WebView2 Runtime. Building the fast scan reader uses the C# compiler
that comes with Windows.

```
py -3.15 -m pip install pywebview
py -3.15 tools/build_fastscan.py
start.bat
```

To try it on a made-up drive without reading your files, run `py -3.15 tools/demo.py`.

## Build the exe

```
py -3.15 -m pip install pyinstaller
py -3.15 tools/build_exe.py
```

This runs the tests and writes the app to `dist\Disk View\`. Keep the whole folder together: the exe needs the files
beside it.

## Tests

```
py -3.15 tools/build_fastscan.py
py -3.15 -m unittest discover -s tests -t .
node tools/ui_check.mjs
```

The last one drives the real app window on a made-up drive and needs Node.js. `node tools/screenshots.mjs` retakes the
pictures above.

## Licence

Disk View is licensed under the [GNU Affero General Public License v3.0](LICENSE). You can use, change and share it. If
you share it or a changed version, include the source code under the same licence. It comes with no warranty.

Notices for the bundled software are in [THIRD-PARTY-LICENSES.txt](THIRD-PARTY-LICENSES.txt). The Windows download includes
both files.
