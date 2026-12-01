(() => {
  'use strict';
  const $=selector=>document.querySelector(selector),base='/telegram-commerce/api',number=new Intl.NumberFormat('fa-IR');
  const money=value=>Number.isSafeInteger(value)?number.format(value)+' تومان':'—',date=value=>value?new Intl.DateTimeFormat('fa-IR',{dateStyle:'medium',timeStyle:'short'}).format(new Date(typeof value==='number'?value*1000:value)):'—';
  const tabs=[['dashboard','نمای کلی'],['products','طرح‌ها'],['payments','پرداخت‌ها'],['bank','💳 حساب بانکی'],['customers','مشتری‌ها'],['trials','تست رایگان'],['notifications','اطلاع‌رسانی'],['settings','تنظیمات'],['discounts','تخفیف‌ها'],['support','پشتیبانی'],['jobs','عملیات و سابقه']];
  const labels={active:'فعال',approved:'تأییدشده',pending_review:'در انتظار بررسی',pending_payment:'در انتظار پرداخت',rejected:'ردشده',failed:'ناموفق',processing:'در حال اجرا',pending:'در انتظار',sent:'ارسال‌شده',completed:'تکمیل‌شده',expired:'منقضی',cancelled:'لغوشده',open:'باز',answered:'پاسخ داده‌شده',closed:'بسته',uncertain:'نیازمند تطبیق',retry:'در انتظار تلاش مجدد',sending:'در حال ارسال',provisioning:'در حال آماده‌سازی',refund_pending:'در انتظار بازپرداخت',refunded:'بازپرداخت‌شده'};
  let csrf='',currentTab='dashboard',generation=0,settings={},targets=[],targetsPromise=null,targetLoadError=null;const cache=new Map(),keys=new Map();
  const node=(tag,text,className)=>{const value=document.createElement(tag);if(text!==undefined)value.textContent=String(text);if(className)value.className=className;return value;};
  const control=(text,task,className='')=>{const value=node('button',text,className);value.type='button';value.addEventListener('click',()=>run(value,task));return value;};
  function status(message,kind=''){const box=$('#commerce-status');box.textContent=message;box.className='commerce-status '+kind;box.hidden=!message;}
  function unique(scope,payload){const fingerprint=scope+':'+JSON.stringify(payload);if(!keys.has(fingerprint))keys.set(fingerprint,crypto.randomUUID());return{key:keys.get(fingerprint),done:()=>keys.delete(fingerprint)};}
  function responseError(status){const messages={400:'اطلاعات درخواست یا نشست معتبر نیست؛ صفحه را تازه کنید و دوباره تلاش کنید.',401:'نشست مدیریت پایان یافته است؛ دوباره وارد حساب مدیر اصلی شوید.',403:'دسترسی یا نشست امنیتی معتبر نیست؛ صفحه را تازه کنید.',413:'حجم درخواست بیش از حد مجاز است.',429:'تعداد درخواست‌ها زیاد است؛ کمی بعد دوباره تلاش کنید.',500:'سرور نتوانست تنظیمات را پردازش کند؛ وضعیت سرویس را بررسی کنید و پیش از تکرار، تنظیمات ذخیره‌شده را تازه کنید.',502:'ارتباط سرویس کامل نشد؛ کمی بعد وضعیت تنظیمات را تازه کنید.',503:'سرویس موقتاً در دسترس نیست؛ کمی بعد دوباره تلاش کنید.',504:'پاسخ سرویس دیر رسید؛ پیش از تکرار، تنظیمات ذخیره‌شده را تازه کنید.'};const error=new Error(messages[status]||'پاسخ سرور قابل خواندن نیست؛ صفحه را تازه کنید و وضعیت ذخیره‌شدن تنظیمات را بررسی کنید.');error.status=status;return error;}
  function numericManager(value){const normalized=String(value??'').trim().replace(/[۰-۹]/g,digit=>String(digit.charCodeAt(0)-1776)).replace(/[٠-٩]/g,digit=>String(digit.charCodeAt(0)-1632));if(normalized&&(!/^[1-9][0-9]{0,15}$/.test(normalized)||!Number.isSafeInteger(Number(normalized))||Number(normalized)>=2**52))throw new Error('آیدی عددی مدیر بات باید یک عدد صحیح مثبت معتبر باشد؛ آن را از حساب تلگرام خود بگیرید.');return normalized;}
  async function api(path,{method='GET',data,key}={}){const headers=new Headers({Accept:'application/json'});if(data!==undefined)headers.set('Content-Type','application/json');if(method!=='GET'){if(!csrf)throw new Error('ابتدا وضعیت مدیریت را تازه کنید.');headers.set('X-Commerce-CSRF',csrf);headers.set('Idempotency-Key',key||crypto.randomUUID());}const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),45000);try{const response=await fetch(base+path,{method,headers,cache:'no-store',credentials:'same-origin',redirect:'error',signal:controller.signal,...(data!==undefined?{body:JSON.stringify(data)}:{})});let value;try{value=await response.json();}catch{throw responseError(response.status);}if(!value||typeof value!=='object'||Array.isArray(value))throw responseError(response.status);if(value.csrf)csrf=value.csrf;if(!response.ok||value.error){const error=new Error(value.message&&/[\u0600-\u06ff]/.test(value.message)?value.message.replace(/[0-9]{5,20}:[A-Za-z0-9_-]{20,120}/g,'[توکن پنهان]'):responseError(response.status).message);error.status=response.status;throw error;}return value;}catch(error){if(error.name==='AbortError')throw new Error('پاسخ سرور دیر رسید. پیش از تکرار، وضعیت ذخیره‌شدن تنظیمات یا عملیات مالی را تازه کنید.');throw error;}finally{clearTimeout(timer);}}
  async function run(button,task){if(button.disabled)return;button.disabled=true;button.setAttribute('aria-busy','true');try{await task();}catch(error){if($('#commerce-dialog').open){let box=$('#commerce-dialog-body .dialog-error');if(!box){box=node('p','','dialog-error');box.setAttribute('role','alert');$('#commerce-dialog-body').append(box);}box.textContent=error.message;}else status(error.message,'error');}finally{button.disabled=false;button.removeAttribute('aria-busy');}}
  function modal(title){$('#commerce-dialog-title').textContent=title;const root=$('#commerce-dialog-body');root.replaceChildren();if(!$('#commerce-dialog').open)$('#commerce-dialog').showModal();return root;}
  function badge(value){return node('span',labels[value]||'ثبت‌شده','badge '+String(value||'').replace(/[^a-z_]/g,''));}
  function empty(root,title,copy='پس از ثبت اطلاعات، موارد در این بخش نمایش داده می‌شوند.'){const box=node('div',undefined,'empty-state');box.append(node('strong',title),node('span',copy));root.append(box);}
  function heading(root,title,action){const top=node('div',undefined,'commerce-section-heading');top.append(node('h2',title));if(action)top.append(action);root.append(top);}
  function card(root,title){const value=node('section',undefined,'commerce-card');if(title)value.append(node('h2',title));root.append(value);return value;}
  function detail(root,pairs){const list=node('dl');for(const[label,value]of pairs)list.append(node('dt',label),node('dd',value??'—'));root.append(list);return list;}
  function table(root,headers,items,render){if(!items.length){empty(root,'موردی ثبت نشده است.');return;}const wrap=node('div',undefined,'commerce-table-scroll'),grid=node('table',undefined,'commerce-table'),head=node('thead'),row=node('tr'),body=node('tbody');for(const name of headers){const th=node('th',name);th.scope='col';row.append(th);}head.append(row);for(const item of items){const tr=node('tr');render(tr,item);body.append(tr);}grid.append(head,body);wrap.append(grid);root.append(wrap);}
  function cell(row,value){const td=node('td');if(value instanceof Node)td.append(value);else td.textContent=String(value??'—');row.append(td);return td;}
  function field(form,labelText,name,{type='text',value='',required=false,options,min,max,help,full=false}={}){const wrap=node('div',undefined,full?'full':''),label=node('label',labelText),id='commerce-field-'+name;label.htmlFor=id;let input;if(options){input=node('select');for(const option of options){const opt=node('option',typeof option==='object'?option.label:option);opt.value=typeof option==='object'?option.value:option;input.append(opt);}}else input=node(type==='textarea'?'textarea':'input');input.id=id;input.name=name;if(!options&&type!=='textarea')input.type=type;input.required=required;if(type==='checkbox')input.checked=Boolean(value);else if(!options||value!==''&&value!=null)input.value=value??'';if(min!==undefined)input.min=min;if(max!==undefined)input.max=max;if(type==='number')input.inputMode='numeric';if(type==='password')input.autocomplete='new-password';wrap.append(label,input);if(help)wrap.append(node('p',help,'help'));form.append(wrap);return input;}
  function submit(form,text,handler){const button=node('button',text);button.type='submit';form.append(button);form.addEventListener('submit',event=>{event.preventDefault();run(button,()=>handler());});return button;}
  function json(value,fallback={}){if(!value.trim())return fallback;try{return JSON.parse(value);}catch{throw new Error('ساختار تنظیمات صحیح نیست؛ قالب JSON را بررسی کنید.');}}
  function pretty(value){return JSON.stringify(value??{},null,2);}
  async function load(name,{force=false}={}){if(!force&&cache.has(name))return cache.get(name);const endpoints={bank:'payment-destinations',support:'tickets',trials:'settings',notifications:'settings'};const value=await api('/'+(endpoints[name]||name));cache.set(name,value);return value;}
  async function showTab(name, {focus = false, force = false} = {}) {
    if (!tabs.some(item => item[0] === name)) name = 'dashboard';
    currentTab = name;
    const request = ++generation;
    const panel = $('#commerce-panel');
    const warm = !force && cache.has(name);
    document.querySelectorAll('[data-commerce-tab]').forEach(button => {
      const selected = button.dataset.commerceTab === name;
      button.setAttribute('aria-selected', String(selected));
      button.tabIndex = selected ? 0 : -1;
    });
    panel.setAttribute('aria-labelledby', 'commerce-tab-' + name);
    panel.setAttribute('aria-busy', 'true');
    panel.replaceChildren();
    $('#commerce-loading').hidden = warm;
    history.replaceState(null, '', '#' + name);
    status('');
    try {
      const value = warm ? cache.get(name) : await load(name, {force});
      if (request !== generation) return;
      await renderers[name](panel, value);
      if (request === generation && focus) panel.focus({preventScroll:true});
    } catch (error) {
      if (request !== generation) return;
      panel.replaceChildren();
      status(error.message, 'error');
      const root = card(panel, 'اطلاعات دریافت نشد');
      root.append(control('تلاش دوباره', () => showTab(name, {force:true}), 'secondary'));
    } finally {
      if (request === generation) {
        $('#commerce-loading').hidden = true;
        panel.setAttribute('aria-busy', 'false');
      }
    }
  }
  async function saved(message){cache.clear();$('#commerce-dialog').close();await showTab(currentTab,{force:true});status(message,'success');}

  function amountPrices(parent,storedPricing){
    const section=node('section',undefined,'commerce-card full exact-prices');
    section.append(node('h3','قیمت مقدارهای مشخص'),
      node('p','اختیاری. اگر برای یک مقدار قیمت تعیین کنید، همان قیمت برای آن مقدار حساب می‌شود. سایر مقدارها با نرخ واحد محاسبه می‌شوند.','help'));
    parent.append(section);
    const axes=[
      ['traffic_amount_prices','حجم','حجم (گیگابایت)',100000],
      ['duration_amount_prices','مدت','مدت (روز)',3650],
      ['device_amount_prices','دستگاه','تعداد دستگاه',5],
    ];
    const lists=axes.map(([key,title,quantityLabel,maxQuantity])=>{
      const group=node('fieldset',undefined,'exact-price-axis'),rows=node('div');
      group.append(node('legend',title),rows);
      section.append(group);
      let nextId=0;
      const limit=Math.min(30,maxQuantity);
      const syncRows=()=>{
        add.setAttribute('aria-disabled',String(rows.children.length>=limit));
        section.dispatchEvent(new Event('change'));
      };
      const add=control('افزودن قیمت '+title,()=>{
        if(rows.children.length<limit)appendRow().focus();
      },'secondary');
      function appendRow(quantity='',price=''){
        const id='amount-price-'+key+'-'+nextId++;
        const row=node('div',undefined,'exact-price-row');
        const quantityInput=field(row,quantityLabel,id+'-quantity',{type:'number',value:quantity,min:1,max:maxQuantity,required:true});
        const priceInput=field(row,'قیمت این مقدار (تومان)',id+'-price',{type:'number',value:price,min:0,max:1000000000000,required:true});
        const remove=control('حذف',()=>{row.remove();syncRows();add.focus();},'secondary');
        remove.setAttribute('aria-label','حذف قیمت '+title);
        row.append(remove);
        rows.append(row);
        syncRows();
        return quantityInput;
      }
      for(const [quantity,price] of Object.entries(storedPricing[key]||{}))appendRow(quantity,price);
      group.append(add);
      return [key,rows,maxQuantity];
    });
    return {
      hasRows:()=>lists.some(([,rows])=>rows.children.length>0),
      onChange:listener=>section.addEventListener('change',listener),
      toggle(enabled){
        section.hidden=!enabled;
        for(const input of section.querySelectorAll('input'))input.disabled=!enabled;
      },
      values(){
        const result={};
        for(const [key,rows,maxQuantity] of lists){
          const prices={};
          for(const row of rows.children){
            const [quantityInput,priceInput]=row.querySelectorAll('input');
            const quantity=Number(quantityInput.value),price=Number(priceInput.value);
            if(!Number.isSafeInteger(quantity)||quantity<1||quantity>maxQuantity||priceInput.value===''||
              !Number.isSafeInteger(price)||price<0||price>1000000000000)throw new Error('مقدار و قیمت مشخص باید عدد صحیح و در محدودهٔ مجاز باشند.');
            if(Object.hasOwn(prices,quantity))throw new Error('برای هر مقدار فقط یک قیمت وارد کنید.');
            prices[quantity]=price;
          }
          if(Object.keys(prices).length)result[key]=prices;
        }
        return result;
      },
    };
  }

  function productDialog(product=null){
    const root=modal(product?'ویرایش طرح':'افزودن طرح'),form=node('form'),grid=node('div',undefined,'commerce-form-grid');
    form.append(grid);
    const name=field(grid,'نام طرح','product-name',{value:product?.name,required:true});
    name.maxLength=160;
    const category=field(grid,'دسته‌بندی','product-category',{value:product?.category||'economy',
      options:[{value:'economy',label:'اقتصادی'},{value:'custom',label:'حجم دلخواه'},{value:'unlimited',label:'نامحدود'}]});
    const traffic=field(grid,'حجم پایه (گیگابایت)','product-traffic',{type:'number',value:product?.traffic_gb??10,min:1,max:100000});
    const days=field(grid,'اعتبار پایه (روز)','product-days',{type:'number',value:product?.days??30,min:1,max:3650,required:true});
    const devices=field(grid,'تعداد کانفیگ دستگاه','product-devices',{type:'number',value:product?.devices??1,min:1,max:5,required:true,
      help:'برای هر دستگاه یک کانفیگ مستقل ساخته می‌شود.'});
    const price=field(grid,'قیمت پایه (تومان)','product-price',{type:'number',value:product?.price_toman??'',min:1,max:1000000000,required:true});
    const rateFields=[
      ['per_gb_toman','قیمت هر گیگابایت (تومان)','product-per-gb'],
      ['per_day_toman','قیمت هر روز (تومان)','product-per-day'],
      ['per_device_toman','قیمت هر دستگاه (تومان)','product-per-device'],
    ];
    const legacyPricing={...(product?.pricing||{})};
    const rates=rateFields.map(([key,label,id])=>{
      const input=field(grid,label,id,{type:'number',value:legacyPricing[key]??'',min:0,max:1000000000});
      delete legacyPricing[key];
      return [key,input];
    });
    const rateHelp=node('p','قیمت طرح دلخواه از جمع هزینهٔ حجم، روز و دستگاه محاسبه می‌شود. برای نرخ رایگان، صفر بگذارید.','help full');
    grid.append(rateHelp);
    const specificPrices=amountPrices(grid,legacyPricing);
    const amountPriceKeys=['traffic_amount_prices','duration_amount_prices','device_amount_prices'];
    for(const key of amountPriceKeys)delete legacyPricing[key];
    const target=field(grid,'مقصد ساخت سرویس','product-target',{type:'textarea',value:pretty(product?.target||{}),required:true,full:true,
      help:'برای استفاده از اینترفیس فروش بات، {} را نگه دارید. اگر در تنظیمات بات اینترفیس انتخاب نشده، مقصد اختصاصی طرح را از فهرست زیر تعیین کنید. اینترفیس سفارش‌ها و اشتراک‌های قبلی تغییر نمی‌کند.'});
    if(targets.length){
      const options=node('div',undefined,'commerce-actions');
      for(const item of targets)options.append(control(item.label||item.name||pretty(item.target||item),()=>{target.value=pretty(item.target||item);},'secondary'));
      grid.append(options);
    }
    const advanced=field(grid,'گزینه‌های قیمت‌گذاری قبلی (JSON)','product-pricing',{type:'textarea',value:pretty(legacyPricing),full:true,
      help:'این تنظیمات برای طرح‌هایی است که نرخ واحد ندارند. قیمت‌ها به تومان هستند.'});
    const active=field(grid,'طرح فعال باشد','product-active',{type:'checkbox',value:product?.active??false,
      help:'طرح جدید تا زمانی که فعال نشود در فروشگاه عرضه نمی‌شود.'});
    function updateRates(){
      const custom=category.value==='custom';
      const useRates=custom&&(product?.category!=='custom'||rates.some(([key,input])=>input.value!==''||Object.hasOwn(product?.pricing||{},key))||specificPrices.hasRows());
      rateHelp.hidden=!custom;
      specificPrices.toggle(custom);
      for(const [,input] of rates){
        input.parentElement.hidden=!custom;
        input.disabled=!custom;
        input.required=useRates;
      }
      price.parentElement.hidden=useRates;
      price.disabled=useRates;
      price.required=!useRates;
      traffic.required=useRates;
      traffic.disabled=category.value==='unlimited';
    }
    category.addEventListener('change',updateRates);
    for(const [,input] of rates)input.addEventListener('input',updateRates);
    specificPrices.onChange(updateRates);
    updateRates();
    submit(form,product?'ذخیرهٔ تغییرات':'ثبت طرح',async()=>{
      const pricing=json(advanced.value);
      if(!pricing||typeof pricing!=='object'||Array.isArray(pricing))throw new Error('تنظیمات قیمت‌گذاری باید یک شیء JSON باشد.');
      for(const key of [...rates.map(([key])=>key),...amountPriceKeys])delete pricing[key];
      let basePrice=Number(price.value);
      if(category.value==='custom'&&(price.disabled||specificPrices.hasRows())){
        for(const [key,input] of rates){
          if(input.value==='')throw new Error('نرخ هر گیگابایت، هر روز و هر دستگاه را وارد کنید.');
          pricing[key]=Number(input.value);
        }
        if(!rates.some(([key])=>pricing[key]>0))throw new Error('حداقل یکی از نرخ‌ها باید بیشتر از صفر باشد.');
        Object.assign(pricing,specificPrices.values());
        const quantities=[Number(traffic.value),Number(days.value),Number(devices.value)];
        basePrice=rates.reduce((total,[key],index)=>total+(pricing[amountPriceKeys[index]]?.[quantities[index]]??
          quantities[index]*pricing[key]),0);
        if(basePrice<1||basePrice>1000000000000)throw new Error('قیمت مقدارهای پایه باید مثبت و در محدودهٔ مجاز باشد.');
      }
      const payload={name:name.value.trim(),category:category.value,traffic_gb:category.value==='unlimited'?null:Number(traffic.value),
        days:Number(days.value),devices:Number(devices.value),price_toman:basePrice,target:json(target.value),pricing,active:active.checked};
      const operation=unique('product:'+(product?.id||'new'),payload);
      await api('/products'+(product?'/'+Number(product.id):''),{method:product?'PUT':'POST',data:payload,key:operation.key});
      operation.done();
      await saved('طرح ذخیره شد.');
    });
    root.append(form);
  }
  function bankDialog(destination=null){const root=modal(destination?'ویرایش مقصد پرداخت':'افزودن مقصد پرداخت');root.append(node('p','این اطلاعات فقط روی سرور ذخیره می‌شوند. تغییر مقصد در سابقه ثبت می‌شود و اطلاعات سفارش‌های قبلی حفظ می‌شوند.','payment-note'));const form=node('form'),numberInput=field(form,'شماره کارت ۱۶ رقمی','bank-card',{value:destination?.card_number||'',required:true});numberInput.dir='ltr';numberInput.inputMode='numeric';numberInput.maxLength=23;const holder=field(form,'نام و نام خانوادگی صاحب کارت','bank-holder',{value:destination?.cardholder_name||'',required:true}),bank=field(form,'نام بانک (اختیاری)','bank-name',{value:destination?.bank_name||''}),instructions=field(form,'راهنمای پرداخت','bank-instructions',{type:'textarea',value:destination?.instructions||'پس از واریز مبلغ دقیق، تصویر رسید یا شماره پیگیری را ثبت کنید. فعال‌سازی پس از تأیید مدیر انجام می‌شود.'}),active=field(form,'مقصد پرداخت فعال باشد','bank-active',{type:'checkbox',value:destination?.active??false});submit(form,'ذخیرهٔ مقصد پرداخت',async()=>{const cardNumber=numberInput.value.replace(/[\s-]/g,'');if(!/^\d{16}$/.test(cardNumber))throw new Error('شماره کارت باید شامل ۱۶ رقم انگلیسی باشد.');const payload={card_number:cardNumber,cardholder_name:holder.value.trim(),bank_name:bank.value.trim(),instructions:instructions.value.trim(),active:active.checked},operation=unique('bank:'+(destination?.id||'new'),payload);await api('/payment-destinations'+(destination?'/'+Number(destination.id):''),{method:destination?'PUT':'POST',data:payload,key:operation.key});operation.done();await saved('اطلاعات مقصد پرداخت ثبت شد.');});root.append(form);}
  async function paymentReview(payment){let value=payment;try{const response=await api('/payments/'+Number(payment.id));value=response.payment||response;}catch(error){if(error.status!==404)throw error;}const root=modal('بررسی پرداخت '+number.format(value.id));root.append(badge(value.status));detail(root,[['سفارش',value.order_id],['مشتری',value.customer_name||value.customer_id],['مبلغ',money(value.amount_toman??value.total_toman)],['زمان ثبت',date(value.created_at)],['زمان بررسی',date(value.reviewed_at)],['بررسی‌کننده',value.reviewed_by||value.reviewer]]);const destination=value.payment_destination||value.destination;if(destination)detail(root,[['کارت مقصد',destination.card_number],['صاحب کارت',destination.cardholder_name]]);if(value.transaction_text)root.append(node('p',value.transaction_text,'payment-note'));for(const receipt of value.receipts||[]){const section=card(root,'رسید پرداخت');section.append(node('p',receipt.transaction_text||receipt.text||''));if(receipt.id||receipt.url){const image=node('img');image.src=base+'/payments/'+Number(value.id)+'/receipt';image.alt='رسید ارسالی مشتری';image.className='receipt-image';section.append(image);}}if((value.receipt_id||value.receipt_reference)&&!value.receipts?.length){const image=node('img');image.src=base+'/payments/'+Number(value.id)+'/receipt';image.alt='رسید پرداخت مشتری';image.className='receipt-image';root.append(image);}if(value.status!=='pending_review')return;const form=node('form'),decision=field(form,'نتیجهٔ بررسی','review-decision',{options:[{value:'approved',label:'تأیید پرداخت'},{value:'rejected',label:'رد پرداخت'},{value:'more_info',label:'درخواست اطلاعات بیشتر'}]}),reason=field(form,'دلیل رد یا اطلاعات تکمیلی','review-reason',{type:'textarea'}),confirmation=field(form,'رسید و مبلغ را بررسی کرده‌ام؛ نتیجه را ثبت کن','review-confirm',{type:'checkbox',required:true});submit(form,'ثبت نتیجهٔ بررسی',async()=>{if(!confirmation.checked)throw new Error('ابتدا بررسی رسید را تأیید کنید.');if(decision.value!=='approved'&&!reason.value.trim())throw new Error('دلیل رد یا اطلاعات درخواستی را وارد کنید.');const payload={decision:decision.value,reason:reason.value.trim()},operation=unique('review:'+value.id,payload);await api('/payments/'+Number(value.id)+'/review',{method:'POST',data:payload,key:operation.key});operation.done();await saved('نتیجهٔ بررسی ثبت شد؛ آماده‌سازی و اطلاع‌رسانی از صف عملیات انجام می‌شوند.');});root.append(form);}
  function customerConfigs(root,customer,subscriptions){
    const configs=subscriptions.flatMap(subscription=>(subscription.configs||[]).map(peer=>({peer,subscription})));
    const section=card(root,'کانفیگ‌های ساخته‌شده');
    section.classList.add('customer-configs');
    if(!configs.length){empty(section,'برای این مشتری هنوز کانفیگی ساخته نشده است.','');return;}
    const preview=node('div',undefined,'customer-config-preview');
    preview.hidden=true;
    function showQR(url,label){
      preview.replaceChildren();
      const image=node('img');
      image.alt='کد QR '+label;
      image.addEventListener('error',()=>{
        if(!image.isConnected)return;
        const error=node('p','کد QR این کانفیگ دیگر در دسترس نیست.','dialog-error');
        error.setAttribute('role','alert');
        preview.replaceChildren(error,close);
        close.focus();
      },{once:true});
      const close=control('بستن QR',()=>{preview.replaceChildren();preview.hidden=true;},'secondary');
      preview.append(node('h3',label),image,close);
      preview.hidden=false;
      image.src=url;
      close.focus();
    }
    for(const [trial,title] of [[true,'کانفیگ‌های تست رایگان'],[false,'کانفیگ‌های پولی']]){
      const group=configs.filter(({subscription})=>Boolean(subscription.trial)===trial);
      if(!group.length)continue;
      section.append(node('h3',title));
      table(section,['اشتراک','دستگاه','وضعیت','عملیات'],group,(row,{subscription,peer})=>{
        const label=peer.name||'دستگاه '+number.format(peer.id);
        const endpoint=base+'/customers/'+Number(customer.id)+'/subscriptions/'+Number(subscription.id)+'/peers/'+Number(peer.id);
        cell(row,subscription.product_name||'اشتراک '+number.format(subscription.id));
        cell(row,label);
        cell(row,badge(subscription.status));
        const actions=node('div',undefined,'commerce-actions');
        actions.append(control('دانلود کانفیگ',async()=>{
          const response=await fetch(endpoint+'/config',{cache:'no-store',credentials:'same-origin',redirect:'error'});
          if(!response.ok||!response.headers.get('Content-Type')?.startsWith('text/plain')){
            throw new Error('فایل این کانفیگ در دسترس نیست. وضعیت اشتراک را بررسی کنید.');
          }
          const url=URL.createObjectURL(await response.blob()),download=node('a');
          download.href=url;
          download.download='wireguard-'+Number(peer.id)+'.conf';
          section.append(download);
          download.click();
          download.remove();
          setTimeout(()=>URL.revokeObjectURL(url),1000);
        },'secondary'),control('نمایش QR',()=>showQR(endpoint+'/qr',label),'secondary'));
        cell(row,actions);
      });
    }
    section.append(preview);
  }
  async function customerDetail(customer){
    const response=await api('/customers/'+Number(customer.id)),value=response.customer||response,root=modal('حساب مشتری');
    const subscriptions=response.subscriptions||value.subscriptions||[];
    detail(root,[['نام',value.first_name||value.name],['نام کاربری',value.username],['شناسهٔ تلگرام',value.telegram_id],
      ['موجودی کیف پول',money(value.balance_toman??value.wallet?.balance_toman)],['عضویت',date(value.created_at)],['وضعیت',value.suspended?'متوقف':'فعال']]);
    customerConfigs(root,value,subscriptions);
    table(root,['اشتراک','وضعیت','اعتبار'],subscriptions,(row,item)=>{cell(row,item.id);cell(row,badge(item.status));cell(row,date(item.expires_at));});
    const actions=node('div',undefined,'commerce-actions');
    actions.append(control('اصلاح اعتبار کیف پول',()=>walletAdjustment(value),'secondary'),control(value.suspended?'رفع تعلیق مشتری':'تعلیق مشتری',async()=>{
      await api('/customers/'+Number(value.id),{method:'PUT',data:{suspended:!value.suspended}});
      await saved('وضعیت مشتری ذخیره شد.');
    },'danger'));
    root.append(actions);
    const transactions=response.transactions||response.ledger||value.ledger;
    if(transactions){
      const section=card(root,'سابقهٔ کیف پول');
      table(section,['زمان','شرح','مبلغ'],transactions,(row,item)=>{cell(row,date(item.created_at));cell(row,item.description||item.reason||item.kind);cell(row,money(item.amount_toman));});
    }
  }
  function walletAdjustment(customer){const root=modal('اصلاح اعتبار کیف پول'),form=node('form');root.append(node('p','اعتبار با یک سند جدید اصلاح می‌شود؛ سابقهٔ مالی قبلی تغییر نمی‌کند.','payment-note'));const amount=field(form,'مبلغ اصلاح به تومان (منفی برای کسر)','adjustment-amount',{type:'number',required:true,min:-1000000000,max:1000000000}),reason=field(form,'دلیل اصلاح','adjustment-reason',{type:'textarea',required:true}),confirm=field(form,'مبلغ و حساب مشتری را بررسی کرده‌ام','adjustment-confirm',{type:'checkbox',required:true});submit(form,'ثبت اصلاح اعتبار',async()=>{if(!confirm.checked)throw new Error('تأیید بررسی مبلغ لازم است.');const payload={amount_toman:Number(amount.value),reason:reason.value.trim()},operation=unique('adjustment:'+customer.id,payload);await api('/customers/'+Number(customer.id)+'/wallet-adjustment',{method:'POST',data:payload,key:operation.key});operation.done();await saved('سند اصلاح کیف پول ثبت شد.');});root.append(form);}
  async function bankHistory(destination){const value=await api('/payment-destinations/'+Number(destination.id)+'/audit'),root=modal('سابقهٔ تغییرات حساب بانکی');table(root,['زمان','مدیر','صاحب کارت','شماره کارت'],value.audit||[],(row,item)=>{let snapshot={};try{snapshot=typeof item.snapshot==='string'?JSON.parse(item.snapshot):item.snapshot||{};}catch{}cell(row,date(item.created_at));cell(row,item.actor);cell(row,snapshot.cardholder_name||'—');cell(row,snapshot.card_number||'—');});}
  function targetKey(value){if(!value||!Object.keys(value).length)return '';if(value.scope==='local')return JSON.stringify({scope:'local',iface_id:value.iface_id});if(value.scope==='node')return JSON.stringify({scope:'node',node_id:value.node_id,iface:value.iface});return JSON.stringify(value);}
  async function refreshTargets(){try{const value=await api('/targets');if(!Array.isArray(value.targets))throw new Error('فهرست اینترفیس‌ها معتبر دریافت نشد.');targets=value.targets;targetLoadError=null;return targets;}catch(error){targetLoadError=error;throw error;}}
  async function settingsForm(root,value,{trialOnly=false}={}){
    settings=value.settings||value;
    const form=node('form'),inputGroups=node('div',undefined,'commerce-interface-groups'),inventoryState=node('p','در حال دریافت اینترفیس‌های موجود…','help');inventoryState.setAttribute('role','status');form.append(inputGroups,inventoryState);root.append(form);
    const inputs={},selectors=[];
    function interfaceSection(key,title,help){
      const section=node('section',undefined,'commerce-interface-section');section.setAttribute('aria-labelledby','commerce-'+key+'-heading');const heading=node('h3',title);heading.id='commerce-'+key+'-heading';section.append(heading,node('p',help,'help'));
      const input=field(section,'انتخاب اینترفیس',key,{value:'',options:[{value:'',label:'در حال دریافت…'}]});input.disabled=true;inputGroups.append(section);inputs[key]=input;selectors.push({key,input});
    }
    if(!trialOnly)interfaceSection('bot_target','اینترفیس فروش بات','سرویس‌های خریداری‌شدهٔ جدید از بات و پنل کاربری روی این اینترفیس ساخته می‌شوند. انتخاب جدید، سفارش‌های قبلی و مقصد تمدید اشتراک‌های موجود را تغییر نمی‌دهد.');
    interfaceSection('trial_target','اینترفیس تست رایگان','فقط کانفیگ تست رایگان روی این اینترفیس ساخته می‌شود؛ انتخاب آن مستقل از اینترفیس فروش بات است.');
    function fillSelector({key,input},selected){
      const options=[{value:'',label:key==='bot_target'?'تعیین نشده؛ استفاده از اینترفیس طرح':'اینترفیس تست را انتخاب کنید'}];
      for(const item of targets){const target=item.target||(item.scope==='node'?{scope:'node',node_id:item.node_id,iface:item.iface}:{scope:'local',iface_id:item.iface_id});const targetValue=targetKey(target);if(!targetValue)continue;const title=item.label||item.name||(target.scope==='node'?'سرور '+target.node_id+' · '+target.iface:'اینترفیس محلی '+target.iface_id);options.push({value:targetValue,label:title});}
      if(selected&&!options.some(option=>option.value===selected))options.push({value:selected,label:'انتخاب ذخیره‌شده فعلاً در دسترس نیست؛ بدون تغییر حفظ می‌شود'});
      input.replaceChildren();for(const option of options){const element=node('option',option.label);element.value=option.value;input.append(element);}input.value=selected;input.disabled=false;
    }
    await targetsPromise;
    for(const selector of selectors)fillSelector(selector,targetKey(settings[selector.key]||{}));
    const inventoryText=()=>targetLoadError?'دریافت اینترفیس‌ها ناموفق بود؛ انتخاب ذخیره‌شده حفظ شده است. برای تغییر، فهرست را دوباره دریافت کنید.':targets.length?'اینترفیس‌های موجود سرور و لوکیشن‌ها آمادهٔ انتخاب هستند.':'اینترفیسی برای انتخاب دریافت نشد. ابتدا اینترفیس را در بخش مدیریت سرورها ایجاد کنید؛ انتخاب ذخیره‌شده حفظ می‌شود.';
    inventoryState.textContent=inventoryText();
    const refresh=control('↻ دریافت دوبارهٔ اینترفیس‌ها',async()=>{inventoryState.textContent='در حال دریافت اینترفیس‌ها…';const selection=selectors.map(selector=>selector.input.value);try{await refreshTargets();selectors.forEach((selector,index)=>fillSelector(selector,selection[index]));}finally{inventoryState.textContent=inventoryText();}},'secondary');form.append(refresh);
    const grid=node('div',undefined,'commerce-form-grid');form.append(grid);const add=(key,label,options={})=>inputs[key]=field(grid,label,key,{value:settings[key],...options});
    if(!trialOnly){add('bot_enabled','بات عمومی فعال باشد',{type:'checkbox'});add('bot_token','توکن بات عمومی',{type:'password',value:'',help:'برای حفظ توکن فعلی خالی بگذارید. توکن هرگز در پاسخ یا کد صفحه نمایش داده نمی‌شود.'});add('manager_chat_id','آیدی عددی مدیر بات',{type:'text',value:settings.manager_chat_id??'',help:'آیدی عددی حساب تلگرام دریافت‌کنندهٔ اعلان‌های مدیریت را وارد کنید و ابتدا همان حساب در بات /start بزند. این انتخاب، بات عمومی را برای مشتریان محدود نمی‌کند و دسترسی مدیریت پنل نمی‌دهد.'});inputs.manager_chat_id.inputMode='numeric';inputs.manager_chat_id.autocomplete='off';inputs.manager_chat_id.maxLength=64;const syncManager=()=>inputs.manager_chat_id.required=inputs.bot_enabled.checked;inputs.bot_enabled.addEventListener('change',syncManager);syncManager();add('public_base_url','آدرس عمومی HTTPS پنل',{type:'url',help:'برای مثال https://panel.example.com؛ بدون مسیر اضافی.'});add('support_username','نام کاربری پشتیبانی (بدون @)');add('referral_percent','درصد پاداش اولین خرید تأییدشده',{type:'number',min:0,max:100});add('extra_device_price_toman','هزینهٔ پیش‌فرض دستگاه اضافه (تومان)',{type:'number',min:0,max:1000000000});add('topup_amounts','مبلغ‌های پیشنهادی شارژ (JSON)',{type:'textarea',value:pretty(settings.topup_amounts||[]),full:true});add('payment_instructions','راهنمای عمومی پرداخت',{type:'textarea',full:true});}
    const trialEnabled=add('trial_enabled','تست رایگان فعال باشد',{type:'checkbox'});add('trial_hours','مدت تست (ساعت)',{type:'number',min:1,max:168});add('trial_traffic_gb','حجم تست (گیگابایت)',{type:'number',min:1,max:100});
    const syncRequired=()=>inputs.trial_target.required=trialEnabled.checked;trialEnabled.addEventListener('change',syncRequired);syncRequired();
    submit(form,'ذخیرهٔ تنظیمات',async()=>{const payload={};for(const[key,input]of Object.entries(inputs)){if(key==='bot_token'&&!input.value.trim())continue;payload[key]=key==='manager_chat_id'?numericManager(input.value):input.type==='checkbox'?input.checked:input.type==='number'?Number(input.value):['bot_target','trial_target','topup_amounts'].includes(key)?json(input.value,key==='topup_amounts'?[]:{}):input.value.trim();}await api('/settings',{method:'PUT',data:payload});await saved('تنظیمات ذخیره شد.');});
  }
  function discountDialog(discount=null){const root=modal(discount?'ویرایش کد تخفیف':'افزودن کد تخفیف'),form=node('form'),code=field(form,'کد تخفیف','discount-code',{value:discount?.code||'',required:true}),kind=field(form,'نوع تخفیف','discount-kind',{value:discount?.kind||'percent',options:[{value:'percent',label:'درصدی'},{value:'fixed',label:'مبلغ ثابت تومان'}]}),amount=field(form,'مقدار درصد یا مبلغ','discount-value',{type:'number',value:discount?.value??'',min:1,required:true}),expires=field(form,'انقضا (اختیاری)','discount-expires',{type:'datetime-local',value:discount?.expires_at?new Date(discount.expires_at*1000).toISOString().slice(0,16):''}),usage=field(form,'سقف کل استفاده','discount-max-uses',{type:'number',value:discount?.max_uses??1,min:1,max:1000000}),perCustomer=field(form,'سقف استفادهٔ هر مشتری','discount-per-customer',{type:'number',value:discount?.per_customer??1,min:1,max:1000}),products=field(form,'شناسهٔ طرح‌های مجاز (JSON؛ [] یعنی همه)','discount-products',{type:'textarea',value:pretty(discount?.product_ids||[])}),first=field(form,'فقط اولین خرید مشتری','discount-first',{type:'checkbox',value:discount?.first_purchase??false}),active=field(form,'کد فعال باشد','discount-active',{type:'checkbox',value:discount?.active??false});submit(form,'ذخیرهٔ کد تخفیف',async()=>{const payload={code:code.value.trim(),kind:kind.value,value:Number(amount.value),expires_at:expires.value?Math.floor(new Date(expires.value).getTime()/1000):null,max_uses:Number(usage.value),per_customer:Number(perCustomer.value),product_ids:json(products.value,[]),first_purchase:first.checked,active:active.checked};await api('/discounts'+(discount?'/'+Number(discount.id):''),{method:discount?'PUT':'POST',data:payload});await saved('کد تخفیف ذخیره شد.');});root.append(form);}
  function supportReceipts(root,receipts,{showCustomer=false}={}){
    const columns=['پرداخت','سفارش','مبلغ','وضعیت','زمان','تصویر'];
    if(showCustomer)columns.splice(1,0,'مشتری');
    if(!receipts.length){empty(root,'رسیدی ثبت نشده است.','پس از ارسال تصویر رسید، در این بخش نمایش داده می‌شود.');return;}
    table(root,columns,receipts,(row,receipt)=>{
      cell(row,number.format(receipt.id));
      if(showCustomer)cell(row,receipt.customer_name||receipt.customer_id);
      cell(row,receipt.order_id?number.format(receipt.order_id):'شارژ کیف پول');
      cell(row,money(receipt.amount_toman));
      cell(row,badge(receipt.status));
      cell(row,date(receipt.created_at));
      const link=node('a','مشاهدهٔ تصویر','commerce-button secondary');
      link.href=base+'/payments/'+Number(receipt.id)+'/receipt';
      link.target='_blank';
      link.rel='noopener noreferrer';
      link.setAttribute('aria-label','مشاهدهٔ تصویر رسید '+number.format(receipt.id));
      cell(row,link);
    });
  }
  async function supportDialog(ticket){
    const response=await api('/tickets/'+Number(ticket.id));
    const value=response.ticket||response,root=modal(value.subject||'درخواست پشتیبانی');
    detail(root,[['مشتری',value.customer_name||value.customer_id],['دسته‌بندی',({payment:'پرداخت',connection:'مشکل اتصال',subscription:'اشتراک',wallet:'کیف پول',other:'سایر'}[value.category]||value.category)],['وضعیت',labels[value.status]||value.status]]);
    if(response.receipts?.length)supportReceipts(card(root,'رسیدهای این مشتری'),response.receipts);
    for(const item of response.messages||value.messages||[]){
      const admin=item.role==='admin'||item.sender==='admin'||String(item.actor||'').startsWith('admin:');
      const message=node('div',undefined,'message '+(admin?'admin':''));
      const content=node('div',String(item.body??item.message??'').replace(/\\n\\n/g,'\n\n'),'ticket-message-body');
      content.dir='auto';
      message.append(node('small',(admin?'پشتیبانی':'مشتری')+' · '+date(item.created_at)),content);
      if(item.attachment_id||item.attachment_reference){
        const anchor=node('a','مشاهدهٔ پیوست','commerce-button secondary');
        anchor.href=base+'/tickets/'+Number(value.id)+'/attachments/'+Number(item.attachment_id||item.id);
        anchor.target='_blank';anchor.rel='noopener';message.append(anchor);
      }
      root.append(message);
    }
    const form=node('form'),body=field(form,'پاسخ به مشتری','support-reply',{type:'textarea',required:true}),close=field(form,'پس از پاسخ، درخواست بسته شود','support-close',{type:'checkbox'});
    submit(form,'ارسال پاسخ',async()=>{const payload={body:body.value.trim(),close:close.checked},operation=unique('ticket-reply:'+value.id,payload);await api('/tickets/'+Number(value.id)+'/reply',{method:'POST',data:payload,key:operation.key});operation.done();await saved('پاسخ ثبت شد؛ اعلان در صف ارسال قرار گرفت.');});
    root.append(form);
  }
  const renderers={
    dashboard(root,value){const data=value.dashboard||value,grid=node('div',undefined,'commerce-stat-grid');for(const[label,keys,monetary]of [['مشتری‌های تلگرام',['total_customers','customers']],['اشتراک فعال',['active_subscriptions']],['تست‌های فعال',['trial_subscriptions','active_trials']],['پرداخت‌های نیازمند بررسی',['pending_payments']],['درآمد تأییدشده',['revenue_toman'],true],['تعهد کیف پول',['wallet_liability_toman','wallet_liabilities_toman'],true],['پاداش دعوت',['referral_rewards_toman'],true],['آماده‌سازی ناموفق',['failed_provisioning']]]){const item=node('article',undefined,'commerce-card commerce-stat'),key=keys.find(name=>Number.isFinite(data[name]));item.append(node('span',label),node('strong',key?(monetary?money(data[key]):number.format(data[key])):'—'));grid.append(item);}root.append(grid);const note=card(root,'پرداخت شفاف، فعال‌سازی کنترل‌شده');note.append(node('p','پرداخت کارت‌به‌کارت فقط پس از بررسی دستی مدیر تأیید می‌شود. وضعیت کارهای آماده‌سازی، ارسال اعلان و خطاها در بخش «عملیات و سابقه» دیده می‌شود.'));const controls=node('div',undefined,'commerce-actions');controls.append(control('بررسی پرداخت‌ها',()=>showTab('payments')),control('تنظیم بات عمومی',()=>showTab('settings'),'secondary'));note.append(controls);},
    products(root,value){heading(root,'طرح‌های فروش',control('＋ افزودن طرح',()=>productDialog()));table(root,['طرح','حجم / زمان','دستگاه','قیمت','وضعیت','عملیات'],value.products||[],(row,item)=>{cell(row,item.name);cell(row,(item.traffic_gb==null?'نامحدود':number.format(item.traffic_gb)+' گیگابایت')+' / '+number.format(item.days)+' روز');cell(row,number.format(item.devices));cell(row,money(item.price_toman));cell(row,badge(item.active?'active':'suspended'));cell(row,control('ویرایش',()=>productDialog(item),'secondary'));});},
    payments(root,value){heading(root,'رسیدها و پرداخت‌ها');const search=node('form',undefined,'commerce-search'),statusInput=field(search,'وضعیت پرداخت','payment-filter',{options:[{value:'all',label:'همهٔ وضعیت‌ها'},{value:'pending_review',label:'در انتظار بررسی'},{value:'approved',label:'تأییدشده'},{value:'rejected',label:'ردشده'}]});const refresh=control('اعمال فیلتر',async()=>{const response=await api('/payments?status='+encodeURIComponent(statusInput.value));cache.set('payments',response);await showTab('payments');},'secondary');search.append(refresh);root.append(search);table(root,['پرداخت / سفارش','مشتری','مبلغ','زمان','وضعیت','عملیات'],value.payments||[],(row,item)=>{cell(row,'#'+item.id+' / #'+item.order_id);cell(row,item.customer_name||item.customer_id);cell(row,money(item.amount_toman??item.total_toman));cell(row,date(item.created_at));cell(row,badge(item.status));cell(row,control(item.status==='pending_review'?'بررسی رسید':'مشاهده',()=>paymentReview(item),'secondary'));});},
    bank(root,value){heading(root,'حساب‌های بانکی مقصد',control('＋ افزودن مقصد',()=>bankDialog()));root.append(node('p','هیچ شماره کارت یا اطلاعات واقعی بانکی داخل کد قرار نمی‌گیرد. مقصد پرداخت را اینجا ثبت و فعال کنید.','payment-note'));table(root,['صاحب کارت','شماره کارت','بانک','وضعیت','عملیات'],value.payment_destinations||value.destinations||[],(row,item)=>{cell(row,item.cardholder_name);const td=cell(row,item.card_number);td.dir='ltr';cell(row,item.bank_name||'—');cell(row,badge(item.active?'active':'suspended'));const actions=node('div',undefined,'commerce-actions');actions.append(control('ویرایش',()=>bankDialog(item),'secondary'),control('سابقهٔ تغییرات',()=>bankHistory(item),'secondary'));cell(row,actions);});},
    customers(root,value){heading(root,'مشتری‌های تلگرام');const search=node('form',undefined,'commerce-search'),query=field(search,'جست‌وجوی نام یا شناسه','customer-search');submit(search,'جست‌وجو',async()=>{const response=await api('/customers?q='+encodeURIComponent(query.value.trim()));cache.set('customers',response);await showTab('customers');});root.append(search);table(root,['مشتری','شناسهٔ تلگرام','اشتراک‌ها','کانفیگ‌ها','موجودی','عضویت','عملیات'],value.customers||[],(row,item)=>{const name=node('div');name.append(node('strong',item.first_name||item.name||'مشتری'),node('small',item.username?'@'+item.username:''));cell(row,name);cell(row,item.telegram_id);cell(row,number.format(item.subscription_count??0));cell(row,number.format(item.config_count??0));cell(row,money(item.balance_toman??item.wallet_balance_toman));cell(row,date(item.created_at));cell(row,control('جزئیات',()=>customerDetail(item),'secondary'));});},
    trials(root,value){const section=card(root,'تنظیمات تست رایگان');section.append(node('p','واجد شرایط بودن و ظرفیت سرویس پیش از ساخت بررسی می‌شوند؛ هر مشتری تنها یک تست دریافت می‌کند.'));return settingsForm(section,value,{trialOnly:true});},
    async notifications(root,value){const section=card(root,'اعلان به مشتری‌های بات عمومی');section.append(node('p','پیام پس از تأیید شما در صف ارسال قرار می‌گیرد. خطاهای ارسال و محدودیت تلگرام در بخش عملیات قابل مشاهده‌اند.'));const form=node('form'),title=field(form,'عنوان پیام','notification-title',{required:true}),body=field(form,'متن پیام','notification-body',{type:'textarea',required:true}),preview=node('div',undefined,'message');body.maxLength=3000;form.append(preview);body.addEventListener('input',()=>preview.textContent=body.value);const confirm=field(form,'این پیام برای مشتری‌های بات عمومی ارسال شود','notification-confirm',{type:'checkbox',required:true});submit(form,'ثبت پیام در صف ارسال',async()=>{if(!confirm.checked)throw new Error('ارسال پیام را تأیید کنید.');const payload={title:title.value.trim(),body:body.value.trim()},operation=unique('announcement',payload);await api('/announcements',{method:'POST',data:payload,key:operation.key});operation.done();await saved('پیام در صف ارسال قرار گرفت.');});section.append(form);const settingsValue=value.settings||value;if(settingsValue.bot_username)detail(section,[['بات فعال','@'+settingsValue.bot_username]]);},
    settings(root,value){const section=card(root,'بات عمومی و سیاست‌های فروش');section.append(node('p','مبالغ عدد صحیح تومان هستند؛ هر تومان ۱۰ ریال است. کلیدهای خصوصی و توکن بات در پاسخ‌های عمومی نمایش داده نمی‌شوند.','payment-note'));return settingsForm(section,value);},
    discounts(root,value){heading(root,'کدهای تخفیف',control('＋ افزودن کد',()=>discountDialog()));table(root,['کد','نوع / مقدار','استفاده','انقضا','وضعیت','عملیات'],value.discounts||[],(row,item)=>{cell(row,item.code);cell(row,(item.kind==='percent'?number.format(item.value)+' درصد':money(item.value)));cell(row,number.format(item.used_count??0)+' / '+number.format(item.max_uses));cell(row,date(item.expires_at));cell(row,badge(item.active?'active':'suspended'));cell(row,control('ویرایش',()=>discountDialog(item),'secondary'));});},
    support(root,value){
      heading(root,'درخواست‌های پشتیبانی');
      table(root,['درخواست','مشتری','موضوع','وضعیت','زمان','رسیدهای پرداخت','عملیات'],value.tickets||[],(row,item)=>{
        cell(row,item.id);cell(row,item.customer_name||item.customer_id);cell(row,item.subject||item.title);
        cell(row,badge(item.status));cell(row,date(item.created_at));
        const count=item.receipt_count;
        cell(row,count>0?control(number.format(count)+' رسید',()=>supportDialog(item),'secondary'):'—');
        cell(row,control('گفت‌وگو و پاسخ',()=>supportDialog(item),'secondary'));
      });
      supportReceipts(card(root,'رسیدهای پرداخت'),value.receipts||[],{showCustomer:true});
    },
    async jobs(root,value){heading(root,'صف عملیات و اعلان‌ها');table(root,['شناسه','نوع','وضعیت','تلاش‌ها','آخرین نتیجه','عملیات'],value.jobs||[],(row,item)=>{cell(row,item.id);cell(row,({provision:'ساخت سرویس',notification:'اعلان تلگرام',renew:'تمدید',expire:'پایان اعتبار'}[item.kind]||item.kind));cell(row,badge(item.status));cell(row,item.attempts??0);cell(row,item.last_error?'نیازمند بررسی مدیر':date(item.updated_at||item.created_at));const actions=node('div',undefined,'commerce-actions');actions.append(control('جزئیات',()=>{const content=modal('جزئیات عملیات');detail(content,[['شناسه',item.id],['وضعیت',labels[item.status]||item.status],['نوع',item.kind],['خطا',item.last_error||'—'],['زمان',date(item.updated_at||item.created_at)]]);},'secondary'));if(item.kind!=='notification'&&['failed','pending','uncertain'].includes(item.status))actions.append(control('بررسی و بازیابی',async()=>{const content=modal('بررسی عملیات');content.append(node('p','عملیات نامطمئن ابتدا با Peerهای موجود تطبیق داده می‌شود. بدون بررسی، ساخت مجدد انجام نمی‌شود.','payment-note'));const form=node('form'),note=field(form,'توضیح بررسی مدیر','reconcile-note',{type:'textarea',required:true});submit(form,'ثبت درخواست بررسی',async()=>{const payload={note:note.value.trim()},operation=unique('reconcile:'+item.id,payload);await api('/jobs/'+Number(item.id)+'/reconcile',{method:'POST',data:payload,key:operation.key});operation.done();await saved('درخواست بررسی عملیات ثبت شد.');});content.append(form);},'secondary'));cell(row,actions);});const section=card(root,'رویدادهای مدیریتی');try{const audit=await api('/audit');table(section,['زمان','مدیر','عملیات','مرجع'],audit.audit||audit.events||[],(row,item)=>{cell(row,date(item.created_at));cell(row,item.actor);cell(row,item.action);cell(row,item.entity_id||item.reference||'—');});}catch{section.append(node('p','سابقه دریافت نشد؛ دوباره تازه‌سازی کنید.'));}if(!section.isConnected)return;const health=card(root,'وضعیت اجزای فروش');try{const response=await api('/health');detail(health,[['وضعیت سرویس',response.ok?'پاسخ‌گو':'نیازمند بررسی'],['اجرای بات',response.bot?.status==='running'?'فعال':response.bot?.bot_enabled||response.bot?.enabled?'در حال راه‌اندازی':'غیرفعال'],['وضعیت پردازش صف',response.runtime?.state==='running'?'فعال':response.runtime?.state==='disabled'?'غیرفعال':'نامشخص']]);}catch{health.append(node('p','وضعیت سرویس دریافت نشد.'));}}
  };
  const tablist=$('#commerce-tabs');for(const[name,label]of tabs){const button=control(label,()=>showTab(name,{focus:true}));button.id='commerce-tab-'+name;button.dataset.commerceTab=name;button.setAttribute('role','tab');button.setAttribute('aria-controls','commerce-panel');button.setAttribute('aria-selected',String(name===currentTab));button.tabIndex=name===currentTab?0:-1;tablist.append(button);}
  tablist.addEventListener('keydown',event=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;event.preventDefault();const index=tabs.findIndex(item=>item[0]===currentTab),next=event.key==='Home'?0:event.key==='End'?tabs.length-1:(index+(event.key==='ArrowLeft'?1:-1)+tabs.length)%tabs.length;$('#commerce-tab-'+tabs[next][0]).focus();showTab(tabs[next][0]);});
  $('#commerce-dialog-close').addEventListener('click',()=>$('#commerce-dialog').close());$('#commerce-refresh').addEventListener('click',event=>run(event.currentTarget,async()=>{cache.clear();await showTab(currentTab,{force:true});}));
  window.addEventListener('hashchange',()=>showTab(location.hash.slice(1)));targetsPromise=refreshTargets().catch(()=>null);showTab(location.hash.slice(1)||'dashboard');
})();
