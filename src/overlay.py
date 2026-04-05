"""
Drag overlay — tiny corner handles for moving and resizing the
borderless scrcpy window.

Top-left corner: drag to move.
Bottom-right corner: drag to resize.

Both handles are fully invisible until the mouse enters their zone.
Windows only. Uses tkinter + ctypes.
"""

from __future__ import annotations

import logging
import platform
import threading
import time

logger = logging.getLogger(__name__)

_IS_WINDOWS = platform.system() == "Windows"


class DragOverlay:
    """Corner handles for borderless scrcpy: move (top-left) and resize (bottom-right)."""

    HANDLE_SIZE = 14
    HANDLE_COLOR = "#888888"
    POLL_MS = 200

    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._roots: list = []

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
        for root in self._roots:
            try:
                root.after(0, root.destroy)
            except Exception:
                pass

    def _run(self) -> None:
        import ctypes
        import ctypes.wintypes
        import tkinter as tk

        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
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

        def get_rect(hwnd: int) -> tuple[int, int, int, int]:
            rect = ctypes.wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top

        def set_pos(hwnd: int, x: int, y: int, w: int, h: int) -> None:
            user32.SetWindowPos(hwnd, 0, x, y, w, h, SWP_NOACTIVATE)

        # Wait for scrcpy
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

        sx, sy, sw, sh = get_rect(hwnd)
        hs = self.HANDLE_SIZE

        # ── Move handle (top-left) ──

        move_root = tk.Tk()
        move_root.title("")
        move_root.overrideredirect(True)
        move_root.attributes("-topmost", True)
        move_root.attributes("-alpha", 0.0)
        move_root.geometry(f"{hs}x{hs}+{sx}+{sy}")

        move_handle = tk.Frame(move_root, bg=self.HANDLE_COLOR, cursor="fleur",
                               width=hs, height=hs)
        move_handle.pack(fill="both", expand=True)

        move_dragging = False
        move_sx = 0
        move_sy = 0

        def move_enter(_: tk.Event) -> None:
            move_root.attributes("-alpha", 0.6)

        def move_leave(_: tk.Event) -> None:
            nonlocal move_dragging
            if not move_dragging:
                move_root.attributes("-alpha", 0.0)

        def move_press(e: tk.Event) -> None:
            nonlocal move_dragging, move_sx, move_sy
            move_dragging = True
            move_sx = e.x_root
            move_sy = e.y_root

        def move_drag(e: tk.Event) -> None:
            nonlocal move_dragging, move_sx, move_sy
            if not move_dragging:
                return
            dx = e.x_root - move_sx
            dy = e.y_root - move_sy
            move_sx = e.x_root
            move_sy = e.y_root
            # Move the move handle
            mx = move_root.winfo_x() + dx
            my = move_root.winfo_y() + dy
            move_root.geometry(f"+{mx}+{my}")
            # Move scrcpy
            cx, cy, cw, ch = get_rect(hwnd)
            set_pos(hwnd, cx + dx, cy + dy, cw, ch)
            # Move resize handle too
            resize_root.geometry(f"+{cx + dx + cw - hs}+{cy + dy + ch - hs}")

        def move_release(_: tk.Event) -> None:
            nonlocal move_dragging
            move_dragging = False
            move_root.attributes("-alpha", 0.0)

        move_handle.bind("<Enter>", move_enter)
        move_handle.bind("<Leave>", move_leave)
        move_handle.bind("<ButtonPress-1>", move_press)
        move_handle.bind("<B1-Motion>", move_drag)
        move_handle.bind("<ButtonRelease-1>", move_release)

        # ── Resize handle (bottom-right) ──

        resize_root = tk.Toplevel(move_root)
        resize_root.title("")
        resize_root.overrideredirect(True)
        resize_root.attributes("-topmost", True)
        resize_root.attributes("-alpha", 0.0)
        resize_root.geometry(f"{hs}x{hs}+{sx + sw - hs}+{sy + sh - hs}")

        resize_handle = tk.Frame(resize_root, bg=self.HANDLE_COLOR, cursor="size_nw_se",
                                 width=hs, height=hs)
        resize_handle.pack(fill="both", expand=True)

        resize_dragging = False
        resize_sx = 0
        resize_sy = 0

        def resize_enter(_: tk.Event) -> None:
            resize_root.attributes("-alpha", 0.6)

        def resize_leave(_: tk.Event) -> None:
            nonlocal resize_dragging
            if not resize_dragging:
                resize_root.attributes("-alpha", 0.0)

        def resize_press(e: tk.Event) -> None:
            nonlocal resize_dragging, resize_sx, resize_sy
            resize_dragging = True
            resize_sx = e.x_root
            resize_sy = e.y_root

        def resize_drag(e: tk.Event) -> None:
            nonlocal resize_dragging, resize_sx, resize_sy
            if not resize_dragging:
                return
            dx = e.x_root - resize_sx
            dy = e.y_root - resize_sy
            resize_sx = e.x_root
            resize_sy = e.y_root
            # Resize scrcpy
            cx, cy, cw, ch = get_rect(hwnd)
            nw = max(100, cw + dx)
            nh = max(100, ch + dy)
            set_pos(hwnd, cx, cy, nw, nh)
            # Reposition resize handle
            resize_root.geometry(f"+{cx + nw - hs}+{cy + nh - hs}")

        def resize_release(_: tk.Event) -> None:
            nonlocal resize_dragging
            resize_dragging = False
            resize_root.attributes("-alpha", 0.0)

        resize_handle.bind("<Enter>", resize_enter)
        resize_handle.bind("<Leave>", resize_leave)
        resize_handle.bind("<ButtonPress-1>", resize_press)
        resize_handle.bind("<B1-Motion>", resize_drag)
        resize_handle.bind("<ButtonRelease-1>", resize_release)

        self._roots = [move_root, resize_root]

        # Poll scrcpy position to keep handles aligned
        def poll() -> None:
            if self._stop_event.is_set():
                move_root.destroy()
                return
            try:
                if not move_dragging and not resize_dragging and user32.IsWindow(hwnd):
                    nx, ny, nw, nh = get_rect(hwnd)
                    move_root.geometry(f"{hs}x{hs}+{nx}+{ny}")
                    resize_root.geometry(f"{hs}x{hs}+{nx + nw - hs}+{ny + nh - hs}")
            except Exception:
                pass
            move_root.after(self.POLL_MS, poll)

        move_root.after(self.POLL_MS, poll)

        try:
            move_root.mainloop()
        except Exception:
            pass
