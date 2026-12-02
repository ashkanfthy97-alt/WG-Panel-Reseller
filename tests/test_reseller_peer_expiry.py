"""Reseller-account expiry with real temporary ownership and simulated WireGuard."""
import ast
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from deploy.linux.reseller_store import ResellerStore


class ResellerPeerExpiryChecks(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        store = self.store = ResellerStore(Path(directory.name) / 'resellers.sqlite3')
        store.prepare_peer_expiry_holds()
        self.parent = store.create('parent', 'safe-test-password', [1], 10)
        store.approve(self.parent['id'])
        self.child = store.create('child', 'safe-test-password', [1], 5, parent_id=self.parent['id'])
        store.approve(self.child['id'])
        iface = SimpleNamespace(node=None, node_id=None, path='fixture.conf', name='wg0')
        self.peers = {}
        self.config = set()
        self.runtime = set()
        self.node_post = Mock(return_value={'ok': True})
        self.usage = Mock()
        self.snapshots = Mock(return_value=12345)
        self.logger = Mock()
        functions = {'_reconcile_reseller_peer_expiry', '_reseller_peer_entitled', '_check_reseller_peer_expiry'}
        source = ast.parse((ROOT / 'app.py').read_text(encoding='utf-8'))
        self.env = {
            'db': SimpleNamespace(session=SimpleNamespace(
                get=lambda _, peer_id: self.peers.get(peer_id), commit=Mock(), rollback=Mock())),
            'Peer': object(),
            'SubscriptionPeer': SimpleNamespace(query=SimpleNamespace(
                filter_by=lambda **_: SimpleNamespace(first=lambda: None))),
            'current_app': SimpleNamespace(logger=self.logger, extensions={'portal_reseller_expiry_store': store}),
            'now_ts': lambda: 100,
            '_effective_expiry_ts': lambda p: p.expires,
            '_peer_in_conf': lambda _, key: key in self.config,
            '_remove_peer': lambda p: self.config.discard(p.public_key),
            '_peer_to_conf': lambda p, **_: self.config.add(p.public_key),
            '_wg_disable': lambda p: self.runtime.discard(p.public_key),
            '_wg_enable': lambda p, **_: self.runtime.add(p.public_key),
            '_wg_peer_keys': lambda _: self.runtime,
            '_iface_up': lambda _: True,
            'iface_devname': lambda obj: obj.name,
            '_host_peer': lambda _: '10.0.0.2/32',
            'node_post': self.node_post,
            '_node_peer_live_total_bytes': self.snapshots,
            '_accumulate_peer_usage': self.usage,
            '_wg_rx_tx': lambda peer: (100, 200),
        }
        block = ast.Module(body=[node for node in source.body if isinstance(node, ast.FunctionDef)
                                 and node.name in functions], type_ignores=[])
        exec(compile(block, 'app.py', 'exec'), self.env)
        self.local_iface = iface

    def add_peer(self, number, owner, *, key=None, expires=300, used=700, status='online', remote=False):
        key = key or f'key-{number}'
        if owner:
            operation = self.store.reserve(owner['id'], f'test-peer-operation-{number}')
            self.store.finish(operation['id'], owner['id'], number, f'key-{number}')
        iface = SimpleNamespace(node='test-node', node_id=4) if remote else self.local_iface
        self.peers[number] = SimpleNamespace(id=number, public_key=key, iface=iface,
            expires=expires, status=status, used_bytes_total=used, limit_bytes=lambda: 1000)
        if not remote:
            self.config.add(key)
            if status == 'online':
                self.runtime.add(key)

    def expire_parent(self):
        with self.store.db(write=True) as db:
            db.execute('UPDATE resellers SET expires_at=1 WHERE id=?', (self.parent['id'],))

    def reconcile(self):
        self.env['_reconcile_reseller_peer_expiry'](self.store)

    def test_only_direct_exact_identity_is_held_and_renewal_preserves_peer_limits(self):
        self.add_peer(1, self.parent)
        self.add_peer(2, self.child)
        self.add_peer(3, None)
        self.add_peer(4, self.parent, key='reused-native-id')
        self.add_peer(5, self.parent, status='blocked')
        self.add_peer(6, self.parent, expires=90)
        self.add_peer(7, self.parent, used=1000)
        self.expire_parent()
        self.reconcile()
        self.assertEqual(self.runtime, {'key-2', 'key-3', 'reused-native-id'})
        self.assertEqual(self.config - {'key-5'}, self.runtime)
        self.assertIn('key-5', self.config)  # administratively blocked peer stays untouched
        self.assertIn(call(self.peers[1], 300), self.usage.call_args_list)
        self.assertTrue(self.store.peer_expiry_blocks(peer_id=1, public_key='key-1'))
        self.assertTrue(self.store.get(self.child['id'])['active'])
        self.assertFalse(self.store.peer_expiry_blocks(peer_id=4, public_key='reused-native-id'))

        self.store.update(self.parent['id'], days=30)
        self.assertTrue(self.store.peer_expiry_blocks(peer_id=1, public_key='key-1'))
        self.reconcile()
        self.assertEqual(self.runtime, {'key-1', 'key-2', 'key-3', 'reused-native-id'})
        self.assertEqual(self.peers[1].used_bytes_total, 700)
        self.assertEqual(self.peers[1].expires, 300)
        self.assertFalse(self.store.peer_expiry_blocks(peer_id=1, public_key='key-1'))
        self.logger.exception.assert_not_called()

    def test_remote_calls_retry_without_resetting_usage_or_enabling_during_hold(self):
        self.add_peer(8, self.parent, remote=True)
        self.expire_parent()
        self.node_post.side_effect = [RuntimeError('node unavailable'), {'ok': True, 'config_held': True}, {'ok': True}]
        self.reconcile()
        self.reconcile()
        self.usage.assert_called_once_with(self.peers[8], 12345)
        with self.assertRaises(RuntimeError):
            self.env['_check_reseller_peer_expiry']('key-8', peer_id=8)
        self.store.update(self.parent['id'], days=30)
        self.reconcile()
        self.assertEqual([call.args[1] for call in self.node_post.call_args_list],
                         ['/api/peer/key-8/disable', '/api/peer/key-8/disable', '/api/peer/key-8/enable'])
        self.assertTrue(self.node_post.call_args_list[0].args[2]['reseller_expiry_hold'])
        self.assertTrue(self.node_post.call_args.kwargs['reseller_resume'])
        self.assertFalse(self.store.peer_expiry_blocks(peer_id=8, public_key='key-8'))
