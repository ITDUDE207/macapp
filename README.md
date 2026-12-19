# MultiUse V3.2

A multi-purpose desktop workspace built with Python and Tkinter. V3 adds a live
System Monitor, a built-in local command terminal, and an extensible Python
plugin system while retaining the earlier tools.

## Included features

- Home dashboard with quick-access cards and a scrollable content area
- Notes: write and save `.txt` files
- Calculator: safe arithmetic evaluator
- File Tools: choose and open a folder in the system file manager
- Web shortcuts: GitHub, Python and OpenAI
- Minecraft: launch the bundled Eaglercraft HTML game in a separate fullscreen
  native webview window (not the default browser)
- System Monitor: CPU usage, memory, system-drive storage, network totals and
  top running processes; refreshes automatically while the page is open
- Built-in Terminal: interactive local command shell
- Plugin System: discover and load Python plugins from the `plugins` folder
- Settings and About

## Run on Windows 11

1. Install Python 3.12 or newer from https://www.python.org/downloads/windows/.
   Enable **Add Python to PATH** during installation.
2. Extract the project folder.
3. Open PowerShell in the folder containing `main.py`.
4. Install dependencies:

   ```powershell
   py -3 -m pip install -r requirements.txt
   ```

5. Start MultiUse:

   ```powershell
   py -3 main.py
   ```

Tkinter is included with the standard Windows Python installer. The Minecraft
window also requires Microsoft Edge WebView2 Runtime, which is present on most
Windows 11 systems.

## System Monitor

The System Monitor uses `psutil` to read local CPU, memory, disk, network and
process information. It refreshes approximately every two seconds while its
page is open. Some process details may be unavailable without elevated rights;
MultiUse does not need administrator access for normal operation.

## Built-in Terminal

The Terminal runs a local command shell as the same Windows/macOS user who
started MultiUse. On Windows it uses PowerShell (or falls back to `cmd.exe`).
On macOS/Linux it starts the user's configured shell using a real PTY with a
controlling terminal and its own session. This improves terminal detection,
shell job control, signals, and compatibility with interactive command-line
programs. Windows continues to use PowerShell (or `cmd.exe`). The terminal page
currently submits commands as lines; it is not a complete keyboard-emulating
terminal for every full-screen TUI (for example, using all Vim shortcuts or
navigating `top`). Commands can read or modify files and run programs with your
account's permissions. Only run commands you understand. This is a local
terminal, not a sandbox.

## Plugin system

When running from source, plugins are Python files placed in the `plugins`
folder next to `main.py`. In a packaged build, the writable plugin folder is
`%USERPROFILE%\.multiuse\plugins` on Windows and `~/.multiuse/plugins` on
macOS. MultiUse loads `.py` files in that folder at startup. The Plugins page has a
**Reload plugins** button to discover additions without restarting the app.

A plugin must define a `register(app)` function and call `app.register_plugin`.
The callback receives `(parent_window, app)` and can build its own Tkinter UI.

Minimal example:

```python
import tkinter as tk


def register(app):
    app.register_plugin(
        name="My Plugin",
        description="A short description of this extension.",
        action_label="Open",
        callback=show_window,
    )


def show_window(parent, app):
    parent.configure(bg="#10141c")
    tk.Label(parent, text="Hello from my plugin!").pack(padx=20, pady=20)
```

**Plugin security:** Python plugins are trusted code. They can access files,
run commands and use the same permissions as MultiUse. Only install plugins
that you wrote or obtained from a source you trust. MultiUse does not sandbox
plugins.

The included `plugins/example_hello.py` demonstrates the API.

## Build the Mac app using GitHub Actions

1. Create a private GitHub repository and upload the contents of this project
   folder (not the outer ZIP folder).
2. Ensure the default branch is named `main`.
3. Open the repository's **Actions** tab.
4. Select **Build MultiUse for macOS**, then **Run workflow**. A push to `main`
   also triggers a build.
5. Download the `MultiUse-macOS-AppleSilicon` artifact from the completed run.
6. Unzip it on your Mac and move `MultiUse.app` to Applications.

The workflow uses a GitHub-hosted macOS runner and is intended for Apple
Silicon Macs. The app is unsigned and not notarized, so macOS may require
approval in Privacy & Security before first launch. You do not need to install
Python or run build commands on the Mac.

## Dependencies

- `pywebview`: embedded fullscreen HTML game window
- `psutil`: system monitoring
- `pty`: Python standard-library PTY and controlling-terminal support on macOS/Linux

Do not copy a full `pip freeze` into requirements; keep only direct project
dependencies here.

## Minecraft HTML app

The supplied `eaglercraft-26.2-zeus-skins.html` file is bundled with the app.
The Minecraft button starts a second MultiUse process that opens the HTML in a
native webview window in fullscreen. On Windows, install WebView2 Runtime if
it is missing. WebGL/WebAssembly compatibility and performance depend on the
platform webview and graphics drivers.
