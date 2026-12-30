"""旧命令必须在读取标准输入前退出。"""

import subprocess
import sys
import unittest
from pathlib import Path


class LegacyCommand(unittest.TestCase):
    def test_publish_rejects_before_reading(self):
        command = [sys.executable, "-I", "-B", str(Path(__file__).with_name("publish.py")), "publish"]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            try:
                # 管道保持打开，不送入任何字节，避免把读入后才拒收误判为已冻结。
                code = child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.communicate()
                self.fail("旧入口仍在等待上传")
            out, err = child.communicate(timeout=5)
        self.assertEqual((code, out, err.strip()), (1, b"", b"legacy publish frozen"))
