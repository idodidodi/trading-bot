import json
import time
import unittest
from unittest.mock import MagicMock, patch

from clerk_dashboard_api import Gateway, MembershipError


@patch.dict('os.environ', XDG_RUNTIME_DIR='/run/user/test')
class ReviewerAccess(unittest.TestCase):
    def setUp(self):
        self.gateway = Gateway.__new__(Gateway)
        self.gateway.installation = 'test'
        self.gateway.issuer = 'issuer'
        self.gateway.verifier = MagicMock()
        self.gateway.verifier.authenticate.return_value.user_id = 'member'
        self.gateway.connect = MagicMock()
        self.db = self.gateway.connect.return_value.__enter__.return_value
        self.payload = dict(installation='test', operation='/api/signal-reviews')

    def request(self, allowed=True):
        self.db.execute.return_value.fetchone.side_effect = [('member',), (allowed,)]
        return self.gateway.dispatch('token', 'origin', self.payload)

    @patch('clerk_dashboard_api.Path.read_bytes')
    def test_authorized_fresh_snapshot(self, read):
        read.return_value = json.dumps(dict(asOf=int(time.time()*1000), groups=[])).encode()
        self.assertEqual(self.request()['groups'], [])
        self.assertIn('dashboard_can_view', self.db.execute.call_args.args[0])

    @patch('clerk_dashboard_api.Path.read_bytes')
    def test_denied_before_cache_access(self, read):
        with self.assertRaises(MembershipError):
            self.request(False)
        self.payload['input'] = {'action': 'write'}
        with self.assertRaises(ValueError):
            self.request()
        read.assert_not_called()

    @patch('clerk_dashboard_api.Path.read_bytes', return_value=b'{"asOf":1}')
    def test_reject_expired(self, read):
        with self.assertRaises(ValueError):
            self.request()
