const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE_PATH);const [root,support,rendered]=process.argv.slice(2);
(async()=>{const browser=await chromium.launch({headless:true,executablePath:process.env.PORTAL_BROWSER_PATH});let results=[];
try{for(const language of ['fa','en'])for(const width of [320,390,1440]){
 const context=await browser.newContext({viewport:{width,height:1000},reducedMotion:'reduce'});await context.addInitScript(l=>localStorage.setItem('wgportal-language',l),language);await context.addCookies([{name:'csrf_token',value:'foreign-native-cookie',domain:'fixture',path:'/'}]);
 let peers=[{id:91,name:'existing',used_bytes:1073741824,ttl_seconds:86400,latest_handshake:1700000000,conn_status:'online',iface:'wg0',address:'10.0.0.2/32'}],signedIn=true,adminContext=null;let announcements=[{id:1,title:'Important',body:'<img src=x onerror=alert(1)>\nNew notice',active:true,created_at:1700000000}];const calls=[];const dealer={id:1,username:'dealer',active:true,enabled:true,approval_status:'approved',max_peers:10,interfaces:[1],expires_at:4102444800,peer_count:2};
 await context.route('**/*',route=>{const u=new URL(route.request().url()),method=route.request().method();
 if(['/native','/resellers','/reseller'].includes(u.pathname)){const name=u.pathname.slice(1);return route.fulfill({contentType:'text/html',headers:JSON.parse(fs.readFileSync(path.join(rendered,name+'.headers.json'),'utf8')),body:fs.readFileSync(path.join(rendered,name+'.html'))});}
 if(u.pathname==='/login')return route.fulfill({contentType:'text/html',body:'<h1 id="login">Login</h1>'});
 let f=null;if(u.pathname.startsWith('/static/'))f=path.join(root,'.'+u.pathname);if(u.pathname.startsWith('/static/')&&!fs.existsSync(f))f=path.join(support,'.'+u.pathname);if(u.pathname.startsWith('/static/')&&!fs.existsSync(f)&&process.env.OPERATIONS_SUPPORT_ROOT)f=path.join(process.env.OPERATIONS_SUPPORT_ROOT,'.'+u.pathname);if(u.pathname.startsWith('/reseller/assets/'))f=path.join(root,'deploy/linux/reseller_ui',path.basename(u.pathname));
 if(f&&fs.existsSync(f))return route.fulfill({contentType:f.endsWith('.js')?'text/javascript':f.endsWith('.css')?'text/css':f.endsWith('.png')?'image/png':'font/woff2',body:fs.readFileSync(f)});
 const value={csrf:'fixture-csrf',native_csrf:'native'};calls.push({path:u.pathname,method});
 if(u.pathname==='/reseller/api/session'){value.account=signedIn?dealer:null;value.admin_context=adminContext;}
 if(u.pathname.endsWith('/enter')){assert.equal(method,'POST');assert.equal(route.request().headers()['x-reseller-csrf'],'fixture-csrf');adminContext={owner_username:'owner',reseller_username:'dealer',return_url:'/resellers'};value.url='/reseller';}
 if(u.pathname==='/reseller/api/return-owner'){assert.equal(method,'POST');adminContext=null;value.url='/resellers';}
 if(u.pathname.endsWith('/api/notices')){if(method==='POST'){assert(route.request().headers()['idempotency-key']);announcements.push({id:2,...route.request().postDataJSON(),active:true,created_at:1700000000});}value.notices=announcements;}
 if(u.pathname.match(/\/notices\/\d+$/)&&method==='PUT'){announcements.find(n=>n.id===Number(u.pathname.split('/').pop())).active=false;}

 if(u.pathname==='/reseller/api/logout'){signedIn=false;value.ok=true;value.signin_url='/login';}
 if(u.pathname==='/reseller/api/peers'){if(method==='POST'){const payload=route.request().postDataJSON();peers=[{id:1,name:payload.name,used_bytes:0,ttl_seconds:86400}];value.id=1;value.ok=true;}else value.peers=peers;}
 if(u.pathname==='/resellers/api/peers')Object.assign(value,{peers:[{id:91,name:'existing',reseller:{id:1,username:'dealer'},ttl_seconds:86400}],counts:[{reseller_id:1,peer_count:2}],total:1});
 if(u.pathname.endsWith('/accounts'))Object.assign(value,{accounts:u.pathname.startsWith('/resellers/')?[dealer]:[],interfaces:[{id:1,name:'wg0'}],audit:[],operations:[],summary:{},creation_fee:{amount:5000000}});
 if(u.pathname.endsWith('/interface-defaults'))Object.assign(value,{configured:false,defaults:{}});
 if(u.pathname.endsWith('/bot')){if(method==='POST')assert.equal(route.request().headers()['x-csrftoken'],'native','Explicit reseller bot CSRF must survive native fetch wrapper');value.bot={configured:false};}if(u.pathname.endsWith('/security'))Object.assign(value,{enabled:false,recovery_codes_remaining:0});
 if(u.pathname.endsWith('/api_timezone'))value.timezone='UTC';return route.fulfill({status:method==='POST'&&u.pathname==='/reseller/api/peers'?201:200,json:value});});
 const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));page.setDefaultTimeout(6000);
 await page.goto('https://fixture/native');await page.waitForFunction(()=>window.WGPortalLocaleReady);const baseline=await page.locator('#panel-sidebar').boundingBox();const header=await page.locator('.nx-topbar').boundingBox();
 const skip = page.locator('.portal-skip-link');
 await skip.focus();await page.keyboard.press('Enter');
 assert.equal(await page.evaluate(()=>document.activeElement.id),'main-content');
 const translated = await page.evaluate(async()=>{
   const query = document.querySelectorAll;
   let scans = 0;
   document.querySelectorAll = function(selector) {
     if (selector.includes('[data-portal-fa][data-portal-en]')) scans++;
     return query.call(this,selector);
   };
   const button = document.createElement('button');
   button.textContent = 'Refresh';
   try {
     document.getElementById('main-content').append(button);
     await new Promise(requestAnimationFrame);
     return {label:button.textContent,scans};
   } finally {
     document.querySelectorAll = query;
     button.remove();
   }
 });
 assert.deepEqual(translated,{label:language==='fa'?'تازه‌سازی':'Refresh',scans:0});
 if(width>760){await page.locator('#sb2-pin').click();await page.waitForFunction(()=>document.querySelector('#panel-sidebar').classList.contains('is-collapsed'));}
 await page.goto('https://fixture/resellers');await page.waitForFunction(()=>document.querySelector('#loading').hidden);assert.equal(await page.locator('#main-content').count(),1);assert.equal(await page.locator('#account-dialog').count(),1,'No account-dialog collision');
 if(width>760){assert(await page.locator('#panel-sidebar').evaluate(el=>el.classList.contains('is-collapsed')),'Collapse persists across owner route');await page.locator('#sb2-pin').click();await page.waitForFunction(()=>!document.querySelector('#panel-sidebar').classList.contains('is-collapsed'));const next=await page.locator('#panel-sidebar').boundingBox();assert(Math.abs(next.width-baseline.width)<2,'Owner sidebar shares native width');const h=await page.locator('.nx-topbar').boundingBox();assert(Math.abs(h.height-header.height)<2,'Owner shares native header height');}
 assert.equal(await page.locator('#owner-peer-audit').isVisible(),true);assert.equal(await page.locator('#panel-sidebar').getAttribute('class'),'sidebar sb2');
 assert.equal(await page.locator('#owner-tabs [role=tab]').count(),5);
 assert.equal(await page.locator('.owner-peer-count').first().textContent(),language==='fa'?'۲':'2');
 assert.equal(await page.locator('#owner-peer-rows tr td').first().textContent(),language==='fa'?'۱':'1');
 await page.locator('#owner-tab-events').click();assert(await page.locator('#audit-list').isVisible());assert(!await page.locator('.accounts-card').isVisible());
 await page.locator('#owner-tab-review').focus();await page.keyboard.press('End');assert.equal(await page.locator('#owner-tab-notices').getAttribute('aria-selected'),'true');
 await page.locator('#announcement-title').fill('Hello');await page.locator('#announcement-body').fill('A large message');await page.locator('#announcement-form button').click();await page.waitForFunction(()=>document.querySelectorAll('#announcement-history article').length===2);
 assert.equal(await page.locator('#announcement-history img').count(),0);await page.locator('#announcement-history article').last().locator('button').click();await page.waitForFunction(()=>document.querySelectorAll('#announcement-history button').length===1);
 await page.locator('#owner-tab-accounts').click();await page.locator('#account-rows button').filter({hasText:language==='fa'?'لینک ورود نماینده':'Reseller sign-in link'}).click();await page.waitForURL('**/reseller');await page.waitForFunction(()=>document.querySelector('#loading').hidden);assert(await page.locator('#admin-context').isVisible());await page.locator('#return-owner').click();await page.waitForURL('**/resellers');
 await page.goto('https://fixture/reseller');await page.waitForFunction(()=>document.querySelector('#loading').hidden);assert.equal(await page.locator('#reseller-notices img').count(),0);assert((await page.locator('#reseller-notices').textContent()).includes('<img'));assert(await page.locator('#reseller-notices .announcement-body').first().evaluate(el=>parseFloat(getComputedStyle(el).fontSize)>=22));assert.equal(await page.locator('#panel-sidebar a[href="/users"]').count(),0,'Reseller has no native admin navigation');assert.equal(await page.locator('#account-dialog').count(),1);
 const select=async key=>{if(width<=760){await page.locator('#wg-mobile-menu-btn').click();await page.waitForFunction(()=>document.body.classList.contains('wg-mobile-menu-open'));}await page.locator(`[data-reseller-section="${key}"]`).click();await page.waitForFunction(k=>document.querySelector(`[data-reseller-panel="${k}"]`)?.hidden===false,key);if(width<=760)assert.equal(await page.locator('body').evaluate(el=>el.classList.contains('wg-mobile-menu-open')),false);};
 assert(await page.locator('#dealer-dashboard').isVisible());
 assert.equal(await page.locator('#dealer-online-count').textContent(),language==='fa'?'۱':'1');
 assert.equal(await page.locator('#dealer-recent-rows tr').count(),1);
 assert.match(await page.locator('#dealer-recent-rows').textContent(),/existing.*wg0/);
 assert.equal(await page.locator('#dealer-traffic-list progress').getAttribute('value'),'1073741824');
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'Overview fits');
 await select('services');assert.equal(await page.locator('#peer-rows tr td').first().textContent(),language==='fa'?'۱':'1');await page.locator('#peer-name').fill('mobile customer');await page.locator('#peer-form button[type=submit]').click();await page.waitForFunction(()=>document.querySelector('#peer-rows').textContent.includes('mobile customer'));
 await select('children');await page.locator('#add-child').click();let b=await page.locator('#child-dialog').boundingBox();assert(b.x>=-1&&b.x+b.width<=width+1,'Child dialog fits');await page.locator('#close-child-dialog').click();await select('bot');await page.locator('#bot-owner-id').fill('123456789');await page.locator('#bot-token').fill('123456:'+'A'.repeat(35));await page.locator('#bot-form button[type=submit]').click();await page.waitForFunction(()=>document.querySelector('#bot-token').value==='');await select('security');assert.equal(await page.locator('#security-form').isVisible(),true);
 const before=await page.locator('html').getAttribute('lang');await page.locator(width<=760?'#portal-language-toggle-mobile':'#portal-language-toggle').click();await page.waitForFunction(l=>document.documentElement.lang!==l,before);assert.equal(await page.locator('#reseller-security').isVisible(),true,'Language preserves section');
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'No viewport overflow');dealer.active=false;dealer.approval_status='pending';await page.reload();await page.waitForFunction(()=>document.querySelector('#loading').hidden);assert(await page.locator('#reseller-notices').isVisible(),'Paused resellers receive announcements');assert.equal(await page.locator('#reseller-nav-services').isVisible(),false,'Paused account hides operational navigation');assert.equal(await page.locator('#reseller-nav-security').getAttribute('hidden'),null,'Security remains in the role sidebar');await page.locator('#logout').click();await page.locator('#login').waitFor();assert.equal(calls.filter(x=>x.path==='/reseller/api/logout').length,1);assert.deepEqual(errors,[],'No runtime errors');results.push({language,width,status:'passed'});await context.close();
}}finally{await browser.close();}console.log(JSON.stringify(results,null,2));})().catch(e=>{console.error(e);process.exitCode=1});
