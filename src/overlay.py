"""
Drag overlay — a tiny transparent window that sits on top of the scrcpy
borderless window and provides a drag handle.

How it works:
1. Finds the scrcpy window by process name (same approach as focus checker)
2. Creates a transparent tkinter window that tracks scrcpy's position
3. Shows a small drag handle at the top center on mouse hover
4. Dragging the handle moves the scrcpy window underneath

No impact on video latency — this window doesn't touch the video stream.
Requires: tkinter (ships with Python), ctypes (Windows only).
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import logging
import platform
import threading
import time

logger = logging.getLogger(__name__)

# Only works on Windows
if platform.system() != "Windows":
    class DragOverlay:
        """Stub for non-Windows platforms."""
        def start(self) -> None:
            logger.info("Drag overlay not supported on this platform")
        def stop(self) -> None:
            pass
else:
    import tkinter as tk

    # Win32 constants
    SWP_NOSIZE = 0x0001
    SWP_NOACTIVATE = 0x0010
    SWP_SHOWWINDOW = 0x0040
    HWND_TOPMOST = -1
    GWL_EXSTYLE = -20
    WS_EX_TOOLWINDOW = 0x0080
    WS_EX_TOPMOST = 0x0008
    WS_EX_LAYERED = 0x80000
    WS_EX_TRANSPARENT = 0x20
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    def _find_scrcpy_hwnd() -> int | None:
        """Find the scrcpy window handle by process name."""
        result = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)
        def callback(hwnd, _):
            if not user32.IsWindowVisible(hwnd):
                return True
            pid = ctypes.wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if handle:
                buf = ctypes.create_unicode_buffer(260)
                size = ctypes.wintypes.DWORD(260)
                kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
                kernel32.CloseHandle(handle)
                if "scrcpy" in buf.value.lower():
                    result.append(hwnd)
            return True

        user32.EnumWindows(callback, 0)
        return result[0] if result else None

    def _get_window_rect(hwnd: int) -> tuple[int, int, int, int]:
        """Get window position and size: (x, y, width, height)."""
        rect = ctypes.wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top

    def _move_window(hwnd: int, x: int, y: int) -> None:
        """Move a window without resizing it."""
        user32.SetWindowPos(hwnd, 0, x, y, 0, 0, SWP_NOSIZE | SWP_NOACTIVATE)

    class DragOverlay:
        """Transparent overlay with a drag handle for borderless scrcpy."""

        HANDLE_W = 40
        HANDLE_H = 10
        HANDLE_COLOR = "#888888"
        POLL_MS = 200  # how often to check scrcpy position

        def __init__(self):
            self._thread: threading.Thread | None = None
            self._stop_event = threading.Event()
            self._root: tk.Tk | None = None

        def start(self) -> None:
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run, daemon=True, name="drag-overlay"
            )
            self._thread.start()

        def stop(self) -> None:
            self._stop_event.set()
            if self._root:
                try:
                    self._root.after(0, self._root.destroy)
                except Exception:
                    pass

        def _run(self) -> None:
            # Wait for scrcpy window to appear
            hwnd = None
            for _ in range(50):  # wait up to 10 seconds
                if self._stop_event.is_set():
                    return
                hwnd = _find_scrcpy_hwnd()
                if hwnd:
                    break
                time.sleep(0.2)

            if not hwnd:
                logger.debug("Drag overlay: scrcpy window not found")
                return

            logger.info("Drag overlay attached to scrcpy window")

            # Get initial scrcpy position
            sx, sy, sw, sh = _get_window_rect(hwnd)

            # Create tkinter overlay
            root = tk.Tk()
            self._root = root
            root.title("")
            root.overrideredirect(True)  # no window frame
            root.attributes("-topmost", True)
            root.attributes("-alpha", 0.01)  # nearly invisible by default
            root.configure(bg="black")

            # Size: just wide enough for the handle area, thin strip at the top
            overlay_h = self.HANDLE_H + 4
            root.geometry(f"{sw}x{overlay_h}+{sx}+{sy}")

            # Drag handle — centered, appears on hover
            handle = tk.Frame(root, bg=self.HANDLE_COLOR, cursor="fleur",
                              width=self.HANDLE_W, height=self.HANDLE_H)
            handle.place(relx=0.5, y=2, anchor="n")
            handle.visible = False

            # Drag state
            drag = {"active": False, "start_x": 0, "start_y": 0}

            def on_enter(_):
                root.attributes("-alpha", 0.7)

            def on_leave(_):
                if not drag["active"]:
                    root.attributes("-alpha", 0.01)

            def on_press(e):
                drag["active"] = True
                drag["start_x"] = e.x_root
                drag["start_y"] = e.y_root

            def on_drag(e):
                if not drag["active"]:
                    return
                dx = e.x_root - drag["start_x"]
                dy = e.y_root - drag["start_y"]
                drag["start_x"] = e.x_root
                drag["start_y"] = e.y_root

                # Move both overlay and scrcpy window
                ox = root.winfo_x() + dx
                oy = root.winfo_y() + dy
                root.geometry(f"+{ox}+{oy}")
                _move_window(hwnd, ox, oy)

            def on_release(_):
                drag["active"] = False
                # Check if mouse is still over overlay
                mx = root.winfo_pointerx()
                my = root.winfo_pointery()
                ox = root.winfo_x()
                oy = root.winfo_y()
                ow = root.winfo_width()
                oh = root.winfo_height()
                if not (ox <= mx <= ox + ow and oy <= my <= oy + oh):
                    root.attributes("-alpha", 0.01)

            handle.bind("<Enter>", on_enter)
            handle.bind("<Leave>", on_leave)
            handle.bind("<ButtonPress-1>", on_press)
            handle.bind("<B1-Motion>", on_drag)
            handle.bind("<ButtonRelease-1>", on_release)

            # Also bind to the root for the full strip area
            root.bind("<Enter>", on_enter)
            root.bind("<Leave>", on_leave)

            # Poll scrcpy position to keep overlay aligned
            def poll():
                if self._stop_event.is_set():
                    root.destroy()
                    return
                try:
                    if not drag["active"] and user32.IsWindow(hwnd):
                        nx, ny, nw, nh = _get_window_rect(hwnd)
                        root.geometry(f"{nw}x{overlay_h}+{nx}+{ny}")
                except Exception:
                    pass
                root.after(self.POLL_MS, poll)

            root.after(self.POLL_MS, poll)

            try:
                root.mainloop()
            except Exception:
                pass
