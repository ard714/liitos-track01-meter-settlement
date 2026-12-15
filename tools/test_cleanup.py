"""Host-side regression checks. Docker responses are simulated."""
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tasks/meter-settlement/tests'))
from check import Case


class Cleanup(unittest.TestCase):
    def setUp(self):
        self.case = Case.__new__(Case)
        self.case.docker = True
        self.case.g = Mock()
        self.client = Mock(tag='settle-test')
        self.client.poll.return_value = None
        self.client.wait.return_value = 0
        self.case.processes = [self.client]
        self.failed = subprocess.CompletedProcess(['docker','kill'],1)
        self.absent = subprocess.CompletedProcess(['docker','ps'],0,b'')

    @patch('check.subprocess.run')
    def test_auto_removed(self, run):
        run.side_effect = [self.failed,self.absent]
        self.case.cleanup()
        self.client.wait.assert_called_once()
        self.case.g.server_close.assert_called_once()
        self.assertIn('name=^/settle-test$',run.call_args.args[0])

    @patch('check.subprocess.run')
    def test_still_present(self, run):
        run.side_effect = [self.failed,subprocess.CompletedProcess([],0,b'abc')]
        with self.assertRaises(subprocess.CalledProcessError):
            self.case.cleanup()
        self.case.g.shutdown.assert_called_once()

    @patch('check.subprocess.run')
    def test_daemon_unreachable(self, run):
        run.side_effect = [self.failed,subprocess.CalledProcessError(1,['docker','ps'])]
        with self.assertRaises(subprocess.CalledProcessError):
            self.case.cleanup()

    @patch('check.subprocess.run')
    def test_launch_error(self, run):
        self.client.wait.return_value = 125
        run.side_effect = [self.failed,self.absent]
        with self.assertRaises(subprocess.CalledProcessError):
            self.case.cleanup()

    @patch('check.subprocess.run')
    def test_fault_injection_requires_kill(self, run):
        run.return_value = self.failed
        with self.assertRaises(subprocess.CalledProcessError):
            self.case.stop(self.client)

    @patch('check.subprocess.run')
    def test_successful_kill(self, run):
        run.return_value = subprocess.CompletedProcess([],0)
        self.case.stop(self.client)
        self.client.wait.assert_called_once()


if __name__ == '__main__':
    unittest.main(verbosity=2)
