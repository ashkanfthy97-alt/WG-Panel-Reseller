"""Render the actual native base and reseller route; browser requests stay mocked."""
import ast,importlib.util,json,os,shutil,subprocess,sys,tempfile,unittest
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from flask import Flask,render_template,request
from jinja2 import ChoiceLoader,FileSystemLoader
from werkzeug.serving import make_server
ROOT=Path(__file__).resolve().parents[1]
SUPPORT=Path(os.environ.get('SHELL_SUPPORT_ROOT',ROOT))
FALLBACK=Path(os.environ.get('OPERATIONS_SUPPORT_ROOT',SUPPORT))
for directory in (FALLBACK,FALLBACK/'deploy/linux',SUPPORT,SUPPORT/'deploy/linux',ROOT,ROOT/'deploy/linux'):
 sys.path.insert(0,str(directory))
spec=importlib.util.spec_from_file_location('shell_browser_routes',ROOT/'deploy/linux/portal_reseller.py');routes=importlib.util.module_from_spec(spec);spec.loader.exec_module(routes)
class ShellBrowserChecks(unittest.TestCase):
 def test_only_versioned_static_assets_are_cached(self):
  app=Flask(__name__,static_folder=str(ROOT/'static'),static_url_path='/static')
  revision=(ROOT/'VERSION').read_text().strip()
  source=ast.parse((ROOT/'app.py').read_text(encoding='utf-8'))
  hooks=[node for node in source.body if isinstance(node,ast.FunctionDef)
         and node.name in {'_panel_frontend_asset_revision','_versioned_panel_asset','cache_headers','inject_sec_headers'}]
  for hook in hooks: hook.decorator_list=[]
  scope={'request':request,'PANEL_VERSION':revision}
  scope.update(_is_https=lambda:False,_load_panel_settings=lambda:{},
               generate_csrf=lambda:'test-token',app=app)
  exec(compile(ast.Module(body=hooks,type_ignores=[]),'app.py','exec'),scope)
  app.after_request(scope['cache_headers'])
  app.after_request(scope['inject_sec_headers'])
  app.url_defaults(scope['_panel_frontend_asset_revision'])
  with app.test_request_context('/'):
   self.assertEqual(app.url_for('static',filename='css/nodes.css'), '/static/css/nodes.css?rev='+revision)
   self.assertEqual(app.url_for('static',filename='js/users.js',rev='old'), '/static/js/users.js?rev=old')
  app.add_url_rule('/panel','panel',lambda:'<main>Private panel</main>')
  client=app.test_client()
  asset='/static/js/base.js'
  with client.get(asset,query_string={'rev':revision}) as current:
   self.assertEqual(current.cache_control.max_age,86400)
   self.assertTrue(current.cache_control.private)
   self.assertFalse(current.headers.getlist('Set-Cookie'))
  for url in (asset,asset+'?rev=old'):
   with client.get(url) as response:
    self.assertTrue(response.cache_control.no_cache)
  with client.get('/panel',query_string={'rev':revision}) as panel:
   self.assertTrue(panel.cache_control.no_store)
   self.assertTrue(any(cookie.startswith('csrf_token=') for cookie in panel.headers.getlist('Set-Cookie')))

 def test_shared_native_shell_and_reseller_workflows(self):
  if not shutil.which('node') or not os.environ.get('PLAYWRIGHT_MODULE_PATH'):self.skipTest('Existing browser runtime required')
  with tempfile.TemporaryDirectory(prefix='shell-browser-') as directory:
   app=Flask(__name__,template_folder=str(ROOT/'templates'),instance_path=directory);app.secret_key='mock-shell-secret'
   app.jinja_loader=ChoiceLoader([FileSystemLoader(ROOT/'templates'),FileSystemLoader(SUPPORT/'templates')])
   app.jinja_env.globals.update(url_for=lambda endpoint,**kw:'/static/'+kw['filename'] if endpoint=='static' else '/'+endpoint.replace('.','/'),current_user=SimpleNamespace(is_authenticated=False,username=None),HAS_NODES=True,HAS_SETTINGS=True,csrf_token=lambda:'native-fixture', PANEL_VERSION=(ROOT/'VERSION').read_text().strip())
   class Core:
    def json(self,method,path,payload=None,**kw):return (200,{'username':'owner'}) if path=='/api/admin' else (200,{})
   database=Path(directory)/'resellers.sqlite3';store=routes.ResellerStore(database)
   account=store.create('dealer','safe-browser-password',[1],10);store.approve(account['id']);account=store.get(account['id'])
   app.register_blueprint(routes.reseller_blueprint('',database,'fake',core=Core(),owner_cookie_reader=lambda:'session=owner',native_scheme=True))
   @app.get('/native')
   def native():return render_template('base.html')
   @app.get('/dashboard-preview', endpoint='index')
   def dashboard_preview():
    return render_template('dashboard-modern.html',
                           current_user=SimpleNamespace(is_authenticated=True, username='owner', is_admin=True))
   client=app.test_client()
   out=Path(directory)
   for name in ['native','dashboard-preview','resellers','reseller']:
    if name=='reseller':
     with client.session_transaction() as session:session['reseller_identity']={'id':account['id'],'version':account['auth_version']}
    response=client.get('/'+name);self.assertEqual(response.status_code,200,response.get_data(as_text=True))
    (out/(name+'.html')).write_bytes(response.get_data());(out/(name+'.headers.json')).write_text(json.dumps({'Content-Security-Policy':response.headers['Content-Security-Policy']} if response.headers.get('Content-Security-Policy') else {}))
   result=subprocess.run(['node',str(ROOT/'tests/operations_ui.cjs'),str(ROOT),str(SUPPORT),directory],capture_output=True,text=True,encoding='utf-8',timeout=240)
   print(result.stdout);self.assertEqual(result.returncode,0,result.stdout+result.stderr)

 def test_public_guide_navigation(self):
  if not shutil.which('node') or not os.environ.get('PLAYWRIGHT_MODULE_PATH'):
   self.skipTest('Existing browser runtime required')
  app = Flask(__name__, template_folder=str(ROOT/'templates'), static_folder=str(ROOT/'static'))
  app.add_url_rule('/', 'index', lambda: 'Panel')
  source = ast.parse((ROOT/'app.py').read_text(encoding='utf-8'))
  endpoints = {'portal_studio_guide', 'portal_studio_guide_peers'}
  views = [node for node in source.body if isinstance(node, ast.FunctionDef) and node.name in endpoints]
  self.assertSetEqual({view.name for view in views}, endpoints)
  exec(compile(ast.Module(body=views, type_ignores=[]), 'app.py', 'exec'),
       {'app': app, 'render_template': render_template})
  with make_server('127.0.0.1', 0, app, threaded=True) as server:
   worker = Thread(target=server.serve_forever, daemon=True)
   worker.start()
   try:
    result = subprocess.run(
     ['node', str(ROOT/'tests/studio_guide.cjs'), f'http://127.0.0.1:{server.server_port}'],
     capture_output=True, text=True, encoding='utf-8', timeout=60,
    )
   finally:
    server.shutdown()
    worker.join()
  print(result.stdout)
  self.assertEqual(result.returncode, 0, result.stdout+result.stderr)

if __name__=='__main__':unittest.main()
