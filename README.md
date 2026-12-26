# Disk View

A Windows app that shows what fills a drive as a 3D star field. Every star is the same amount of data, so a bigger
cluster means a bigger folder. Click a folder to fly into it.

## What it does
- Shows the names and sizes of the biggest items without hovering, next to a list with exact sizes.
- Lets you type how many items to show, and switch to files, old items, leftovers, or what grew since the last scan.
- Searches by name, copies paths and opens items in Explorer.
- Has an optional fast scan for NTFS drives. It reads the drive's index and asks for administrator rights each time.
- Compares a sample of files with Windows' own figures after each scan.

## Safety
- It only looks. Moving items to the Recycle Bin is a setting that is off by default, and it never deletes permanently.
- It has no internet access, no background service and no open ports.

## Build
Needs Windows, Python 3.15, pywebview and PyInstaller.

    py -3.15 -m pip install pywebview pyinstaller
    py -3.15 tools/build_exe.py

This runs the tests, then puts the app in `dist\Disk View\`. To run it from source, use `start.bat`.
To try it on a made-up drive, run `py -3.15 tools/demo.py`.
