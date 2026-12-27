"""Model download errors must release callers waiting for completion."""

import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from frigate.types import ModelStatusTypesEnum
from frigate.util.downloader import ModelDownloader


class TestModelDownloaderFailure(unittest.TestCase):
    def test_download_and_lock_failures_release_waiters(self):
        for lock_fails in (False, True):
            with (
                self.subTest(lock_fails=lock_fails),
                tempfile.TemporaryDirectory() as directory,
                patch("frigate.util.downloader.InterProcessRequestor") as requestor,
                patch("frigate.util.downloader.FileLock") as file_lock,
            ):
                download = Mock(side_effect=OSError("download failed"))
                if lock_fails:
                    file_lock.return_value.__enter__.side_effect = TimeoutError()
                complete = Mock()
                downloader = ModelDownloader(
                    "test", directory, ["weights", "labels"], download, complete
                )
                released = threading.Event()

                def wait_for_download():
                    downloader.wait_for_download()
                    released.set()

                waiter = threading.Thread(target=wait_for_download, daemon=True)
                waiter.start()
                downloader.ensure_model_files()

                self.assertTrue(released.wait(timeout=5))
                downloader.download_thread.join(timeout=5)
                waiter.join(timeout=5)
                requestor.return_value.stop.assert_called_once()
                complete.assert_not_called()
                self.assertEqual(download.call_count, int(not lock_fails))
                self.assertEqual(
                    [
                        call.args[1]["state"]
                        for call in requestor.return_value.send_data.call_args_list
                    ],
                    [ModelStatusTypesEnum.downloading] * 2
                    + [ModelStatusTypesEnum.error] * 2,
                )
