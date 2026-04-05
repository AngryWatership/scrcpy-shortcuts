"""
Drag overlay — a tiny transparent window that sits on top of the scrcpy
borderless window and provides a drag handle.

Windows only. Uses tkinter (ships with Python) and ctypes.
"""

from __future__ import annotations

import logging
import platform
import threading
import time

logger = logging.getLogger(__name__)

_IS_WINDOWS = platform.system() == "Windows"


class DragOverlay:
    """Transparent overlay with a drag handle for borderless scrcpy.

    On non-Windows platforms, start() is a no-op.
    """

    HANDLE_W = 40
    HANDLE_H = 10
    HANDLE_COLOR = "#888888"
    POLL_MS = 200

    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._root = None  # type: ignore

    def start(self) -> None:
        if not _IS_WINDOWS:
            logger.info("Drag overlay not supported on this platform")
            return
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
        import ctypes
        import ctypes.wintypes
        import tkinter as tk

        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        SWP_NOSIZE = 0x0001
        SWP_NOACTIVATE = 0x0010

        def find_scrcpy_hwnd() -> int | None:
            result: list[int] = []

            @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)
            def callback(hwnd: int, _: int) -> bool:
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

        def get_window_rect(hwnd: int) -> tuple[int, int, int, int]:
            rect = ctypes.wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top

        def move_window(hwnd: int, x: int, y: int) -> None:
            user32.SetWindowPos(hwnd, 0, x, y, 0, 0, SWP_NOSIZE | SWP_NOACTIVATE)

        # Wait for scrcpy window
        hwnd = None
        for _ in range(50):
            if self._stop_event.is_set():
                return
            hwnd = find_scrcpy_hwnd()
            if hwnd:
                break
            time.sleep(0.2)

        if not hwnd:
            logger.debug("Drag overlay: scrcpy window not found")
            return

        logger.info("Drag overlay attached to scrcpy window")

        sx, sy, sw, sh = get_window_rect(hwnd)

        root = tk.Tk()
        self._root = root
        root.title("")
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.01)
        root.configure(bg="black")

        overlay_h = self.HANDLE_H + 4
        root.geometry(f"{sw}x{overlay_h}+{sx}+{sy}")

        handle = tk.Frame(root, bg=self.HANDLE_COLOR, cursor="fleur",
                          width=self.HANDLE_W, height=self.HANDLE_H)
        handle.place(relx=0.5, y=2, anchor="n")

        drag_active = False
        drag_start_x = 0
        drag_start_y = 0

        def on_enter(_: tk.Event) -> None:
            root.attributes("-alpha", 0.7)

        def on_leave(_: tk.Event) -> None:
            nonlocal drag_active
            if not drag_active:
                root.attributes("-alpha", 0.01)

        def on_press(e: tk.Event) -> None:
            nonlocal drag_active, drag_start_x, drag_start_y
            drag_active = True
            drag_start_x = e.x_root
            drag_start_y = e.y_root

        def on_drag(e: tk.Event) -> None:
            nonlocal drag_active, drag_start_x, drag_start_y
            if not drag_active:
                return
            dx = e.x_root - drag_start_x
            dy = e.y_root - drag_start_y
            drag_start_x = e.x_root
            drag_start_y = e.y_root
            ox = root.winfo_x() + dx
            oy = root.winfo_y() + dy
            root.geometry(f"+{ox}+{oy}")
            move_window(hwnd, ox, oy)

        def on_release(_: tk.Event) -> None:
            nonlocal drag_active
            drag_active = False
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
        root.bind("<Enter>", on_enter)
        root.bind("<Leave>", on_leave)

        def poll() -> None:
            if self._stop_event.is_set():
                root.destroy()
                return
            try:
                if not drag_active and user32.IsWindow(hwnd):
                    nx, ny, nw, nh = get_window_rect(hwnd)
                    root.geometry(f"{nw}x{overlay_h}+{nx}+{ny}")
            except Exception:
                pass
            root.after(self.POLL_MS, poll)

        root.after(self.POLL_MS, poll)

        try:
            root.mainloop()
        except Exception:
            pass
