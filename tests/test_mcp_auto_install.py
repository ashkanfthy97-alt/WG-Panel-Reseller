"""MCP auto-install (wg.py Update) source/unit checks. No service is executed."""
import ast
import json
import secrets
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_function(name, **namespace):
    source = ast.parse((ROOT / 'wg.py').read_text(encoding='utf-8'))
    function = next(node for node in source.body
                    if isinstance(node, ast.FunctionDef) and node.name == name)
    module = ast.Module(body=[function], type_ignores=[])
    exec(compile(module, 'wg.py', 'exec'), namespace)
    return namespace[name]


class McpAutoInstallChecks(unittest.TestCase):
    def _base_namespace(self):
        return dict(
            Path=Path, Dict=dict, List=list, secrets=secrets,
            _MCP_TLS_PORT=8443, _MCP_LOCAL_PORT=8765,
            load_json=lambda path, default: (json.loads(Path(path).read_text(encoding='utf-8'))
                                             if Path(path).is_file() else default),
            readtext=lambda path: Path(path).read_text(encoding='utf-8') if Path(path).is_file() else '',
            parse_env=load_function('parse_env', Dict=dict),
            _tls=lambda root: False,
            _runtime_bind=lambda root: '0.0.0.0:8000',
            _ensure_local_panel_hostname=lambda host: True,
            _mcp_env_path=lambda root: Path(root) / 'mcp_server' / '.env',
        )

    def test_env_values_preserve_tokens_and_use_real_db_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'mcp_server').mkdir()
            (root / 'instance').mkdir()
            (root / '.env').write_text('API_KEY=panel-key-123\n', encoding='utf-8')
            keep_manus = 'm' * 48
            (root / 'mcp_server' / '.env').write_text(
                f'WG_MCP_TOKEN_MANUS={keep_manus}\nWG_MCP_TOKEN_CHATGPT=short\n',
                encoding='utf-8')
            ns = self._base_namespace()
            ns['_mcp_reseller_db_path'] = load_function(
                '_mcp_reseller_db_path', Path=Path, Dict=dict)
            ns['_mcp_panel_base_url'] = load_function('_mcp_panel_base_url', **{
                k: v for k, v in ns.items() if k in (
                    'Path', 'load_json', '_tls', '_runtime_bind', '_ensure_local_panel_hostname')})
            env_values = load_function('_mcp_env_values', **ns)(root)
            self.assertEqual(env_values['WG_MCP_TOKEN_MANUS'], keep_manus)
            self.assertGreaterEqual(len(env_values['WG_MCP_TOKEN_CHATGPT']), 32)
            self.assertEqual(env_values['WG_MCP_PANEL_API_KEY'], 'panel-key-123')
            self.assertEqual(env_values['WG_MCP_PANEL_BASE_URL'], 'http://127.0.0.1:8000')
            self.assertEqual(env_values['WG_MCP_HOST'], '127.0.0.1')
            self.assertEqual(env_values['WG_MCP_COMMERCE_DB'],
                             str(root / 'instance' / 'telegram-commerce' / 'commerce.sqlite3'))
            self.assertEqual(env_values['WG_MCP_RESELLER_DB'],
                             str(root / 'instance' / 'resellers.sqlite3'))
            self.assertEqual(env_values['WG_MCP_RESELLER_TRIAL_DAYS'], '15')
            self.assertNotIn('WG_MCP_TLS_CERT', env_values)

    def test_update_flow_installs_mcp_and_preserves_its_files(self):
        source = (ROOT / 'wg.py').read_text(encoding='utf-8')
        finish = next(node for node in ast.parse(source).body
                      if isinstance(node, ast.FunctionDef) and node.name == '_finish_project_change')
        calls = [n.func.id for n in ast.walk(finish)
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
        self.assertIn('_ensure_mcp_installed', calls)
        self.assertIn('wg-portal-mcp.service', source)
        patterns = load_function('_update_preserve_patterns', List=list)()
        self.assertIn('mcp_venv/', patterns)
        self.assertIn('mcp_server/.env', patterns)
        self.assertNotIn('/opt/' + 'wg-panel', source)

    def test_panel_has_mcp_tab_route_and_links(self):
        app_source = (ROOT / 'app.py').read_text(encoding='utf-8')
        self.assertIn("@app.get('/ai-mcp')", app_source)
        self.assertIn('def mcp_page():', app_source)
        base = (ROOT / 'templates' / 'base.html').read_text(encoding='utf-8')
        self.assertGreaterEqual(base.count('href="/ai-mcp"'), 2)
        page = (ROOT / 'templates' / 'mcp.html').read_text(encoding='utf-8')
        self.assertIn('mcp_token_chatgpt', page)
        self.assertIn('mcp_token_manus', page)

    def test_in_site_update_also_installs_mcp(self):
        updater = (ROOT / 'scripts' / 'panel_update.py').read_text(encoding='utf-8')
        self.assertNotIn('use the product installer to update', updater)
        self.assertIn('"mcp_venv"', updater)
        self.assertIn('_ensure_mcp_installed', updater)
        self.assertIn('install_mcp(', updater)


if __name__ == '__main__':
    unittest.main()
