"""Self-test mode (``--self-test DIR``): the page runs a scripted scenario in the
real window and posts a report; the backend writes it to DIR and the app exits.

Exit codes: 0 report with ok = true, 1 report with ok = false, 2 no report
before the timeout (or the window could not be opened).
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import re
import sys
import threading
import time
from datetime import datetime, timezone

IMAGE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class ReportError(ValueError):
    pass


class SelfTest:
    def __init__(self, directory, timeout=240.0, on_finish=None):
        self.dir = os.path.abspath(directory)
        os.makedirs(self.dir, exist_ok=True)
        self.workspace = os.path.join(self.dir, "workspace")
        os.makedirs(self.workspace, exist_ok=True)
        # the settings of the run (never the user's file): the scenario changes the
        # results folder through the page and back again
        self.settings_path = os.path.join(self.dir, "settings.json")
        from .settings import save as save_settings
        save_settings({"workspace": self.workspace}, self.settings_path)
        self.timeout = float(timeout)
        self.on_finish = on_finish          # called once, from a non-GUI thread
        self.exit_code = None
        self.done = threading.Event()
        self._lock = threading.Lock()
        self._log_lock = threading.Lock()
        self.log_path = os.path.join(self.dir, "server.log")
        with open(self.log_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(f"OrbiTUS self-test log, started {self._now()}\n")
        self._timer = None

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

    def log(self, text):
        line = f"{time.strftime('%H:%M:%S')} {text}".rstrip() + "\n"
        with self._log_lock:
            try:
                with open(self.log_path, "a", encoding="utf-8", newline="\n") as f:
                    f.write(line)
            except OSError:
                pass

    # ------------------------------------------------------------ timer

    def start_timer(self):
        self._timer = threading.Thread(target=self._watch, daemon=True, name="selftest-timeout")
        self._timer.start()

    def _watch(self):
        if not self.done.wait(self.timeout):
            self.fail(["timeout"], code=2)

    # ----------------------------------------------------------- report

    def _write_json(self, data):
        path = os.path.join(self.dir, "report.json")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        return path

    def _finish(self, code):
        with self._lock:
            if self.exit_code is not None:
                return False
            self.exit_code = code
        self.log(f"self-test finished, exit code {code}")
        self.done.set()
        if self.on_finish is not None:
            # let the HTTP answer leave before the server goes down
            threading.Timer(0.3, self.on_finish, args=(code,)).start()
        return True

    def fail(self, errors, code=2, extra=None):
        if self.exit_code is not None:
            return
        data = {"ok": False, "errors": list(errors), "received_at": self._now(),
                "platform": sys.platform, "frozen": bool(getattr(sys, "frozen", False))}
        data.update(extra or {})
        self._write_json(data)
        self.log(f"self-test failed: {errors}")
        self._finish(code)

    @staticmethod
    def _decode_images(images):
        if images is None:
            return {}
        if not isinstance(images, dict):
            raise ReportError("images must be an object")
        out = {}
        for name, value in images.items():
            if not isinstance(name, str) or not IMAGE_NAME.match(name):
                raise ReportError(f"bad image name {name!r}")
            if not isinstance(value, str):
                raise ReportError(f"image {name}: not a string")
            data = value
            if data.startswith("data:"):
                head, _, data = data.partition(",")
                if head != "data:image/png;base64":
                    raise ReportError(f"image {name}: not a base64 PNG data URL")
            try:
                raw = base64.b64decode(data, validate=True)
            except (binascii.Error, ValueError):
                raise ReportError(f"image {name}: invalid base64")
            if not raw.startswith(PNG_SIGNATURE):
                raise ReportError(f"image {name}: not a PNG")
            out[name] = raw
        return out

    def write_report(self, body, meta):
        """Validate and write report.json and the PNGs. Returns the paths written."""
        if self.exit_code is not None:
            raise ReportError("a report was already written")
        if not isinstance(body, dict) or not isinstance(body.get("ok"), bool):
            raise ReportError("the report needs a boolean 'ok'")
        images = self._decode_images(body.get("images"))
        data = {k: v for k, v in body.items() if k != "images"}
        data["received_at"] = self._now()
        data["app"] = meta.get("app")
        data["versions"] = meta.get("versions")
        data["platform"] = sys.platform
        data["frozen"] = bool(getattr(sys, "frozen", False))
        data["images"] = sorted(images)
        written = [self._write_json(data)]
        for name, raw in images.items():
            p = os.path.join(self.dir, f"{name}.png")
            with open(p, "wb") as f:
                f.write(raw)
            written.append(p)
        self.log(f"report received: ok = {body['ok']}, {len(body.get('steps') or [])} steps, "
                 f"{len(images)} images")
        self._finish(0 if body["ok"] else 1)
        return written
