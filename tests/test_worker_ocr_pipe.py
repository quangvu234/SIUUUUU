"""Ngăn treo OCR do DLL native và luồng đọc stdin trên worker Windows."""
import importlib.util
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import unittest


@unittest.skipUnless(os.name == "nt" and all(importlib.util.find_spec(name) for name in ("numpy", "scipy")),
                     "Kiểm thử deadlock Windows cần NumPy và SciPy")
class WorkerOCRPipeTests(unittest.TestCase):
    def test_ocr_finishes_while_parent_keeps_control_pipe_open(self):
        fixture = Path(__file__).parent / "fixtures" / "ocr_worker_pipe.py"
        process = subprocess.Popen([sys.executable, "-X", "utf8", "-u", "-B", str(fixture)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        output = queue.Queue()

        def read():
            for line in process.stdout:
                output.put(line.rstrip())
            output.put(None)

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        lines = []
        try:
            config = {"plan": [{"kind": "keyword", "value": "fixture"}],
                      "options": {"max_posts": 1, "max_comments": 0, "ocr": True}}
            process.stdin.write(json.dumps(config) + "\n")
            process.stdin.flush()
            deadline = time.monotonic() + 40
            while time.monotonic() < deadline:
                try:
                    line = output.get(timeout=max(.1, deadline - time.monotonic()))
                except queue.Empty:
                    self.fail("OCR worker bị treo khi stdin còn mở: " + "\n".join(lines))
                if line is None:
                    self.fail("Worker dừng trước khi hoàn thành: " + "\n".join(lines))
                lines.append(line)
                if line == "OCR_PIPE_DONE:0":
                    break
            else:
                self.fail("Worker không kết thúc trong thời gian cho phép")
            # Chỉ đóng sau khi đã nhận bằng chứng hoàn thành, tránh che deadlock bằng EOF.
            process.stdin.close()
            self.assertEqual(process.wait(timeout=5), 0, "\n".join(lines))
            self.assertTrue(any("OCR đã sẵn sàng" in line for line in lines))
            self.assertTrue(any("Đã lưu dữ liệu" in line for line in lines))
        finally:
            if not process.stdin.closed:
                process.stdin.close()
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
            reader.join(timeout=2)
            process.stdout.close()
