#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BlueHIDFlow USB host controller - camera OCR -> local knowledge base -> BLE HID reply.

Protocol on COM9 (USB CDC):
  host -> device : JSON command line, e.g. {"action":"TAP","params":{"x":500,"y":300}}\n
  device -> host : IMG:<base64-jpeg>\n | ACK:<json>\n | ERR:<text>\n (other lines ignored)

Usage:
  python wechat_reply.py --once            # capture + OCR + match, print result only
  python wechat_reply.py --dry-run         # full loop, never send HID actions
  python wechat_reply.py                   # full loop, send replies
"""

import argparse
import base64
import difflib
import json
import logging
import re
import sys
import time
from pathlib import Path

try:
    import serial
except ImportError:
    sys.exit("Missing dependency: pyserial  (pip install -r requirements.txt)")

LOG = logging.getLogger("wechat")


class Device:
    """Thin USB-serial transport for BlueHIDFlow."""

    def __init__(self, port: str, baud: int = 115200, timeout: float = 2.0):
        self.ser = serial.Serial()
        self.ser.port = port
        self.ser.baudrate = baud
        self.ser.timeout = timeout
        # Keep DTR/RTS de-asserted so opening the port does not reset the ESP32-S3
        # (a reset would drop the BLE link to the phone).
        self.ser.dtr = False
        self.ser.rts = False
        self.ser.open()
        time.sleep(0.15)
        self.ser.reset_input_buffer()
        self._buf = b""

    def close(self):
        self.ser.close()

    def _readline(self, deadline: float) -> bytes | None:
        """Read one complete line; never return a partial line on timeout.

        A 25KB JPEG becomes a ~34KB base64 line, which can take longer than a
        single pyserial timeout at 115200 baud. Returning a partial line here
        truncates the JPEG, so we wait for the newline explicitly.
        """
        while b"\n" not in self._buf:
            remaining = deadline - time.time()
            if remaining <= 0:
                return None
            # Short timeout + in_waiting so an ACK that arrives in 10ms is
            # returned immediately (previously each read blocked the full 0.5s,
            # adding ~0.5s to every single command round-trip).
            self.ser.timeout = min(remaining, 0.02)
            waiting = self.ser.in_waiting
            chunk = self.ser.read(min(waiting, 8192) if waiting > 0 else 1)
            if chunk:
                self._buf += chunk
                if len(self._buf) > 2_000_000:
                    LOG.warning("serial buffer overflow, dropping stale data")
                    self._buf = self._buf[-4096:]
        line, self._buf = self._buf.split(b"\n", 1)
        return line

    def send(self, action: str, params: dict | None = None, msg_id: str | None = None) -> str:
        msg_id = msg_id or str(int(time.time() * 1000))
        cmd = {
            "action": action,
            "params": params or {},
            "message_id": msg_id,
        }
        line = json.dumps(cmd, ensure_ascii=False) + "\n"
        LOG.debug("TX %s", line.strip())
        self.ser.write(line.encode("utf-8"))
        self.ser.flush()
        return msg_id

    def read_event(self, wait_timeout: float = 20.0):
        """Return ('IMG', bytes) | ('ACK', dict) | ('ERR', str). Ignores log lines."""
        deadline = time.time() + wait_timeout
        while time.time() < deadline:
            raw = self._readline(deadline)
            if raw is None:
                continue
            line = raw.decode("utf-8", "replace").strip()
            if line.startswith("IMG:"):
                try:
                    return "IMG", base64.b64decode(line[4:])
                except Exception as exc:
                    LOG.warning("bad IMG frame: %s", exc)
            elif line.startswith("ACK:"):
                try:
                    return "ACK", json.loads(line[4:])
                except Exception:
                    LOG.warning("bad ACK: %s", line[:120])
            elif line.startswith("ERR:"):
                return "ERR", line[4:]
            elif line:
                LOG.debug("DEV %s", line[:160])
        return "TIMEOUT", None

    def wait_ack(self, msg_id: str | None = None, wait_timeout: float = 10.0) -> bool:
        """Wait for the ACK of msg_id; ACKs from other commands are skipped."""
        deadline = time.time() + wait_timeout
        while time.time() < deadline:
            kind, payload = self.read_event(max(0.05, deadline - time.time()))
            if kind == "ACK":
                got = str(payload.get("message_id", ""))
                if msg_id and got and got != msg_id:
                    LOG.debug("skip stale ack %s", got)
                    continue
                ok = str(payload.get("status", "")).upper() == "SUCCESS"
                if not ok:
                    LOG.warning("command failed: %s", payload)
                return ok
            if kind == "TIMEOUT":
                return False
            LOG.warning("unexpected response during ACK wait: %s %s", kind, payload)
        return False

    def command(self, action: str, params: dict | None = None, wait_timeout: float = 10.0) -> bool:
        return self.wait_ack(self.send(action, params), wait_timeout)

    def capture(self, wait_timeout: float = 25.0) -> bytes | None:
        msg_id = self.send("CAPTURE")
        jpeg = None
        deadline = time.time() + wait_timeout
        while time.time() < deadline:
            kind, payload = self.read_event(max(0.05, deadline - time.time()))
            if kind == "IMG":
                jpeg = payload
                continue  # CAPTURE also emits an ACK after the image; consume it
            if kind == "ACK":
                got = str(payload.get("message_id", ""))
                if msg_id and got and got != msg_id:
                    continue
                if str(payload.get("status", "")).upper() != "SUCCESS":
                    LOG.warning("capture failed: %s", payload)
                    return None
                return jpeg
            if kind == "ERR":
                LOG.error("capture error: %s", payload)
                return None
            if kind == "TIMEOUT":
                break
        LOG.error("capture timeout (got image: %s)", jpeg is not None)
        return None


def rotate_frame(img, degrees: int = 0):
    """Rotate a decoded frame so OCR sees text upright (0/90/180/270)."""
    import cv2

    degrees = int(degrees) % 360
    if degrees == 180:
        return cv2.rotate(img, cv2.ROTATE_180)
    if degrees == 90:
        return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    if degrees == 270:
        return cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return img


def sharpness_score(img) -> float:
    """Laplacian variance: higher = sharper. <30 blurry, >80 good, >150 very sharp."""
    import cv2

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


class OCR:
    """Offline Chinese OCR via RapidOCR (ONNX Runtime)."""

    def __init__(self, rotate: int = 180):
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError:
            sys.exit("Missing dependency: rapidocr_onnxruntime  (pip install -r requirements.txt)")
        self.engine = RapidOCR()
        self.rotate = rotate

    def text(self, jpeg_bytes: bytes) -> str:
        import numpy as np
        import cv2

        arr = np.frombuffer(jpeg_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            LOG.error("cannot decode JPEG frame")
            return ""
        img = rotate_frame(img, self.rotate)
        result, _ = self.engine(img)
        if not result:
            return ""
        # result: [[box, text, score], ...] in reading order
        return "\n".join(str(item[1]) for item in result if float(item[2]) > 0.5)


class KnowledgeBase:
    """Keyword / fuzzy matching against a local JSON knowledge base."""

    def __init__(self, path: Path, threshold: float = 0.62):
        self.path = path
        self.threshold = threshold
        self.entries = json.loads(path.read_text(encoding="utf-8"))["entries"]
        LOG.info("loaded %d knowledge entries from %s", len(self.entries), path)

    def match(self, text: str):
        if not text.strip():
            return None, 0.0
        normalized = re.sub(r"[\s\W_]+", "", text)
        lines = [re.sub(r"[\s\W_]+", "", ln) for ln in text.splitlines()]
        best, best_score = None, 0.0
        for entry in self.entries:
            for kw in entry.get("keywords", []):
                kw = re.sub(r"[\s\W_]+", "", str(kw))
                if not kw:
                    continue
                # Whole-phrase hit inside the OCR text is a strong signal.
                if kw in normalized:
                    score = 1.0
                else:
                    # Fuzzy match against each OCR line, not the whole page.
                    score = max(
                        (difflib.SequenceMatcher(None, kw, ln).ratio() for ln in lines if ln),
                        default=0.0,
                    )
                if score > best_score:
                    best, best_score = entry, score
        if best and best_score >= self.threshold:
            return best, round(best_score, 3)
        return None, round(best_score, 3)


def reply(dev: Device, entry: dict, cfg: dict, dry_run: bool):
    """Send one reply through BLE HID."""
    pinyin = entry.get("reply_pinyin", "")
    ascii_text = entry.get("reply_ascii", "")
    display = entry.get("reply_display") or pinyin or ascii_text
    ime = cfg.get("ime", "pinyin")

    if dry_run:
        LOG.info("[DRY-RUN] would reply: %s", display)
        return

    # 1) tap the WeChat input box (phone screen coordinates)
    x, y = cfg["input_point"]
    if not dev.command("TAP", {"x": x, "y": y}):
        LOG.error("tap input box failed")
        return
    time.sleep(0.4)

    if ime == "pinyin" and pinyin:
        # 2) type pinyin, press SPACE to choose the 1st Chinese candidate
        if not dev.command("INPUT", {"text": pinyin, "confirm": "space"}):
            LOG.error("input pinyin failed")
            return
        time.sleep(0.4)
        send_text(dev, cfg)
        LOG.info("replied (pinyin): %s -> %s", display, pinyin)
    else:
        text = ascii_text or display
        dev.command("INPUT", {"text": text, "confirm": "enter"})
        LOG.info("replied: %s", text)


def send_text(dev: Device, cfg: dict):
    """Send the message currently in the WeChat input box.

    Android WeChat treats ENTER as newline by default, so the reliable path is:
    hide the keyboard (BACK) then TAP the green send button at the bottom-right.
    Set send_mode="enter" if the phone has 微信-设置-聊天-回车键发送消息 enabled.
    """
    mode = cfg.get("send_mode", "enter")
    if mode == "enter":
        dev.command("KEY_PRESS", {"key": "ENTER"})
        return
    # tap the send button; coordinates are stable only while the keyboard is hidden
    dev.command("KEY_PRESS", {"key": "BACK"})
    time.sleep(0.9)
    sx, sy = cfg.get("send_point", [985, 2267])
    if not dev.command("TAP", {"x": sx, "y": sy}):
        LOG.error("tap send button failed")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--once", action="store_true", help="one capture + OCR + match, no HID action")
    ap.add_argument("--dry-run", action="store_true", help="never send HID actions")
    ap.add_argument("--save-frames", action="store_true", help="save captured JPEGs to ./frames")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    root = Path(__file__).resolve().parent
    cfg = json.loads((root / args.config).read_text(encoding="utf-8"))
    kb = KnowledgeBase(root / cfg.get("knowledge_file", "knowledge.json"),
                       cfg.get("match_threshold", 0.62))
    ocr = OCR(cfg.get("rotate", 180))
    dev = Device(cfg.get("port", "COM10"), cfg.get("baud", 115200))

    if args.save_frames:
        (root / "frames").mkdir(exist_ok=True)

    last_text = ""
    try:
        while True:
            jpeg = dev.capture()
            if jpeg is None:
                time.sleep(2)
                continue

            if args.save_frames:
                (root / "frames" / f"{int(time.time() * 1000)}.jpg").write_bytes(jpeg)

            text = ocr.text(jpeg)
            LOG.info("OCR:\n%s", text or "(empty)")

            hit, score = kb.match(text)
            if hit:
                LOG.info("matched %s (score %.3f) -> %s", hit.get("id"), score,
                         hit.get("reply_display", hit.get("reply_pinyin")))
                if not args.once and text != last_text:
                    reply(dev, hit, cfg, args.dry_run)
            else:
                LOG.info("no knowledge match (best score %.3f)", score)

            last_text = text
            if args.once:
                break
            time.sleep(cfg.get("poll_interval_sec", 3))
    except KeyboardInterrupt:
        LOG.info("stopped")
    finally:
        dev.close()


if __name__ == "__main__":
    main()
