"""Offline regression tests for reviewed verifier boundaries."""
import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import threading

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tasks/meter-settlement/tests'))
from check import Case, Handler, ENV


class ReviewedChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir='/tmp')
        self.addCleanup(tmp.cleanup)
        c = self.case = Case.__new__(Case)
        c.db = Path(tmp.name)/'ledger.db'
        c.schema = None
        c.sql((ENV/'schema.sql').read_text())

    def test_operator_trigger_lifecycle(self):
        self.case.sql("CREATE TRIGGER refuse BEFORE INSERT ON settlements BEGIN SELECT RAISE(ABORT,'busy'); END;")
        self.assertEqual(self.case.sql('SELECT * FROM settlements'),[])
        self.case.sql('DROP TRIGGER refuse;')
        self.assertEqual(self.case.sql('SELECT * FROM batches'),[])

    def test_unexpected_schema(self):
        import sqlite3
        db = sqlite3.connect(self.case.db)
        db.execute('CREATE TABLE unexpected (n)')
        db.close()
        with self.assertRaisesRegex(AssertionError,'schema or trigger'):
            self.case.sql('SELECT * FROM batches')

    def test_link_rejected(self):
        Path(str(self.case.db)+'-journal').symlink_to('missing')
        with self.assertRaisesRegex(AssertionError,'linked ledger'):
            self.case.sql('SELECT * FROM batches')

    def request(self,mode):
        g = SimpleNamespace(guard=threading.Lock(),mode=mode,calls=[],paid={},held_keys=[],
                            entered=threading.Event(),release=threading.Event())
        g.release.set()
        h = Mock(server=g,path='/settlements/sample',headers={'Content-Length':'2'},rfile=io.BytesIO(b'[]'))
        Handler.do_PUT(h)
        return g,h

    def test_non_acknowledgement(self):
        g,h = self.request('unacknowledged')
        h.send_response.assert_called_once_with(204)
        self.assertFalse(g.paid)
        self.assertEqual(g.calls,[('sample',[])])

    def test_pause_records_request(self):
        g,h = self.request('hold')
        self.assertEqual(g.held_keys,['sample'])
        h.send_response.assert_called_once_with(200)


if __name__=='__main__':
    unittest.main(verbosity=2)
