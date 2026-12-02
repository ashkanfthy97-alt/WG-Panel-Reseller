"""Temporary filesystem checks for durable WireGuard peer expiry holds."""
import ast
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]


class NodeResellerExpiryHoldChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conf_dir = Path(self.tmp.name)
        self.conf = self.conf_dir / 'wg0.conf'
        self.original = ('[Interface]\nPrivateKey = server-key\n\n'
                         '[Peer]\nPublicKey = key-one\nAllowedIPs = 10.0.0.2/32\n\n'
                         '[Peer]\nPublicKey = key-two\nAllowedIPs = 10.0.0.3/32\n'
                         'Endpoint = example.test:51820\nPersistentKeepalive = 25\n')
        self.conf.write_text(self.original, encoding='utf-8')

        source = ast.parse((ROOT / 'agent/node_agent.py').read_text(encoding='utf-8'))
        wanted = {'_RESELLER_HOLD_PREFIX', '_reseller_peer_hold', '_conf_has_peer'}
        body = [node for node in source.body if
                (isinstance(node, ast.FunctionDef) and node.name in wanted) or
                (isinstance(node, ast.Assign) and any(
                    isinstance(target, ast.Name) and target.id in wanted for target in node.targets))]
        module = ast.Module(body=body, type_ignores=[])
        self.env = {
            'os': os,
            '_wg_conf_dir': lambda: str(self.conf_dir),
            '_write_conf_atomic': lambda path, text: Path(path).write_text(text, encoding='utf-8'),
        }
        fake_fcntl = types.ModuleType('fcntl')
        fake_fcntl.LOCK_EX = 1
        fake_fcntl.LOCK_UN = 2
        fake_fcntl.flock = lambda *_: None
        old_fcntl = sys.modules.get('fcntl')
        sys.modules['fcntl'] = fake_fcntl
        self.addCleanup(self._restore_fcntl, old_fcntl)
        exec(compile(module, 'node_agent.py', 'exec'), self.env)

    @staticmethod
    def _restore_fcntl(previous):
        if previous is None:
            sys.modules.pop('fcntl', None)
        else:
            sys.modules['fcntl'] = previous

    def test_expiry_hold_survives_reload_and_restores_only_matching_peer(self):
        hold = self.env['_reseller_peer_hold']
        self.assertEqual(hold('key-two', held=True),
                         {'found': True, 'changed': True, 'interface': 'wg0'})
        held_text = self.conf.read_text(encoding='utf-8')
        self.assertIn('PublicKey = key-one', held_text)
        self.assertNotIn('\nPublicKey = key-two', held_text)
        self.assertIn('# WGPORTAL_RESELLER_EXPIRY_HOLD_BEGIN key-two', held_text)
        self.assertTrue(self.env['_conf_has_peer'](str(self.conf), 'key-two'))
        self.assertEqual(hold('key-two', held=True)['changed'], False)
        self.assertFalse(hold('key-two', held=False, inspect_only=True)['changed'])
        details = hold('key-two', held=False, inspect_only=True)['info']
        self.assertEqual(details['iface'], 'wg0')
        self.assertEqual(details['allowed'], '10.0.0.3/32')
        self.assertEqual(details['endpoint'], 'example.test:51820')
        self.assertEqual(details['keep'], 25)

        hold('key-two', held=False)
        self.assertEqual(self.conf.read_text(encoding='utf-8'), self.original)
        self.assertTrue(self.env['_conf_has_peer'](str(self.conf), 'key-two'))


if __name__ == '__main__':
    unittest.main()
