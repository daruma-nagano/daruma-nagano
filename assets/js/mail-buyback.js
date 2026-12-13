/* 郵送買取：画面と入力チェック。送信は mail-buyback-send.js（このファイルは通信・保存をしない）。 */
(function(root){
  "use strict";
  var MAX_QTY=99,IMG_BASE="/daruma-nagano/assets/img/mail-buyback/";
  var LABELS={last_name:"姓",first_name:"名",postal_code:"郵便番号",prefecture:"都道府県",address1:"市区町村",address2:"番地・建物名・部屋番号",tel:"電話番号",email:"メールアドレス"};
  function trim(v){return String(v==null?"":v).trim();}
  function normalize(v){return trim(v).normalize("NFKC").toLowerCase().replace(/\s+/g,"");}
  function quantity(v){var n=Number(v);return Number.isFinite(n)?Math.min(MAX_QTY,Math.max(0,Math.floor(n))):0;}
  function filterItems(items,category,keyword){var k=normalize(keyword);return items.filter(function(it){return (!category||category==="all"||it.category===category)&&(!k||normalize(it.name).indexOf(k)>=0||normalize(it.code).indexOf(k)>=0);});}
  function cartLines(items,cart){var byId=Object.create(null);items.forEach(function(it){byId[it.id]=it;});return Object.keys(cart).filter(function(id){return quantity(cart[id])>0&&byId[id]&&Number.isFinite(Number(byId[id].price))&&Number(byId[id].price)>0;}).map(function(id){var it=byId[id],q=quantity(cart[id]);return {id:id,name:it.name,categoryLabel:it.categoryLabel,price:Number(it.price),qty:q,subtotal:Number(it.price)*q};});}
  function cartTotal(lines){return lines.reduce(function(a,l){return {qty:a.qty+l.qty,amount:a.amount+l.subtotal};},{qty:0,amount:0});}
  function yen(n){return Number(n).toLocaleString("ja-JP")+"円";}
  function getIssues(values,lines){var issues=[];function add(field,message){issues.push({field:field,message:message});}
    if(!lines.length)add("products","買取を希望する商品を1点以上選んでください。");
    Object.keys(LABELS).forEach(function(k){if(!trim(values[k]))add(k,LABELS[k]+"を入力してください。");});
    ["last_name","first_name","last_kana","first_kana"].forEach(function(k){if(trim(values[k]).length>50)add(k,"お名前・フリガナは各50文字以内で入力してください。");});
    if(trim(values.postal_code)&&!/^\d{3}-?\d{4}$/.test(trim(values.postal_code)))add("postal_code","郵便番号は7桁で入力してください。");
    if(trim(values.tel)&&!/^0\d{9,10}$/.test(trim(values.tel).replace(/-/g,"")))add("tel","電話番号は0から始まる10桁または11桁で入力してください。");
    if(trim(values.email)&&(!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(trim(values.email))||trim(values.email).length>256))add("email","メールアドレスの形式をご確認ください。");
    if(["EMAIL","SMS"].indexOf(values.message_channel)<0)add("message_channel","連絡方法を選択してください。");
    if(!values.agree_age)add("agree_age","18歳以上で、ご本人からのお申し込みであることの確認が必要です。");
    if(!values.agree_terms)add("agree_terms","郵送買取利用規約と買取条件への同意が必要です。");
    if(!values.agree_deadline)add("agree_deadline","単価の決まり方と減額についての同意が必要です。");
    if(!values.agree_privacy)add("agree_privacy","個人情報の取り扱いへの同意が必要です。");
    if(trim(values.note).length>1000)add("note","備考は1,000文字以内で入力してください。");
    return issues;
  }
  function validateForm(values,lines){return getIssues(values,lines).map(function(i){return i.message;});}
  function buildComment(values,lines,updatedAt){var total=cartTotal(lines),out=["【申込希望商品・表示価格による参考額】","価格データ基準日時："+(trim(updatedAt)||"未取得")];lines.forEach(function(l){out.push(l.name+" × "+l.qty+"点 × "+yen(l.price)+" = "+yen(l.subtotal));});out.push("参考合計："+total.qty+"点 / "+yen(total.amount));out.push("表示価格は目安です。単価は当店の承認メールで確定します。");out.push("確認：18歳以上（高校生不可）・本人申込／郵送買取利用規約と個人情報の取り扱いに同意");if(trim(values.note))out.push("【ご相談・備考】",trim(values.note));return out.join("\n");}
  function buildGoods(lines,productMap){var map=productMap||{},goods=[],unmapped=[];lines.forEach(function(l){var m=map[l.id],pid=m&&Number(m.product_id),gid=m&&m.grade_id!=null?Number(m.grade_id):null;if(m&&Number.isInteger(pid)&&pid>0&&(gid===null||(Number.isInteger(gid)&&gid>=1&&gid<=6))){var g={product_id:pid,quantity:l.qty};if(gid!==null)g.grade_id=gid;goods.push(g);}else unmapped.push(l.id);});return {goods:goods,unmapped:unmapped};}
  function buildRecorePayload(values,lines,updatedAt,productMap){if(validateForm(values,lines).length)throw new Error("入力内容の確認が完了していません。");var p={is_pickup:false,pickups:[{pickup_date:null,pickup_time:null,size_code:null,material_code:null}],last_name:trim(values.last_name),first_name:trim(values.first_name),last_kana:trim(values.last_kana),first_kana:trim(values.first_kana),postal_code:trim(values.postal_code),prefecture:trim(values.prefecture),address1:trim(values.address1),address2:trim(values.address2),email:trim(values.email),tel:trim(values.tel),message_channel:values.message_channel,comment:buildComment(values,lines,updatedAt),member_jwt:null};var g=buildGoods(lines,productMap).goods;if(g.length)p.goods=g;return p;}
  function preparePreview(values,lines,updatedAt){var issues=getIssues(values,lines);return {status:issues.length?"invalid":"preview_only",issues:issues,summary:cartTotal(lines),priceUpdatedAt:trim(updatedAt),canTransmit:false};}
  var api={normalize:normalize,quantity:quantity,filterItems:filterItems,cartLines:cartLines,cartTotal:cartTotal,yen:yen,getIssues:getIssues,validateForm:validateForm,buildComment:buildComment,buildGoods:buildGoods,buildRecorePayload:buildRecorePayload,preparePreview:preparePreview};
  if(typeof module!=="undefined"&&module.exports){module.exports=api;return;}
  var data=root.darumaMailBuybackPrices||{items:[],updatedAt:""},cfg=root.darumaMailBuybackConfig||{mode:"preview"},sender=root.darumaMailBuybackSend,paused=cfg.mode==="paused",images=root.darumaMailBuybackImages||{},sendMode=paused||!!(sender&&sender.canSend(cfg)),pending=null,sending=false,items=data.items||[],cart=Object.create(null),state={category:"all",keyword:""};
  var $=function(s){return document.querySelector(s);};
  function esc(s){return String(s).replace(/[&<>"']/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c];});}
  function renderTable(){var rows=filterItems(items,state.category,state.keyword);$("[data-mb-count]").textContent=rows.length+"件";$("[data-mb-rows]").innerHTML=rows.map(function(it){var img=Object.prototype.hasOwnProperty.call(images,it.id)?images[it.id]:"";return '<tr><td class="mb-name"><div class="mb-product">'+(img?'<img class="mb-thumb" src="'+IMG_BASE+esc(img)+'" alt="" width="64" height="80" loading="lazy" decoding="async">':'<span class="mb-thumb mb-thumb-none" aria-hidden="true">画像<br>準備中</span>')+'<div class="mb-product-copy"><span class="mb-category">'+esc(it.categoryLabel)+'</span><strong>'+esc(it.name)+'</strong>'+(it.code?'<span class="mb-code">'+esc(it.code)+'</span>':'')+'</div></div></td><td class="mb-price">'+yen(it.price)+'</td><td><input class="mb-qty" type="number" min="0" max="'+MAX_QTY+'" step="1" inputmode="numeric" value="'+(cart[it.id]||0)+'" data-id="'+esc(it.id)+'" aria-label="'+esc(it.name)+'の数量"></td></tr>';}).join("")||'<tr><td colspan="3">該当する商品がありません。検索条件を変更してください。</td></tr>';}
  function renderCart(){var lines=cartLines(items,cart),total=cartTotal(lines);$("[data-mb-cart]").innerHTML=lines.length?lines.map(function(l){return '<li><span>'+esc(l.name)+' × '+l.qty+'点</span><strong>'+yen(l.subtotal)+'</strong></li>';}).join(""):'<li class="mb-empty">価格表で数量を選ぶと、ここに表示されます。</li>';$("[data-mb-total-qty]").textContent=total.qty+"点";$("[data-mb-inline-qty]").textContent=total.qty+"点";$("[data-mb-total]").textContent=yen(total.amount);}
  document.addEventListener("DOMContentLoaded",function(){if(!$("[data-mb-rows]"))return;$("[data-mb-updated]").textContent=trim(data.updatedAt)||"未取得";
    document.querySelectorAll("[data-mb-cat]").forEach(function(b){b.addEventListener("click",function(){state.category=b.getAttribute("data-mb-cat");document.querySelectorAll("[data-mb-cat]").forEach(function(x){x.setAttribute("aria-pressed",x===b?"true":"false");});renderTable();});});
    $("[data-mb-search]").addEventListener("input",function(ev){state.keyword=ev.target.value;renderTable();});
    $("[data-mb-rows]").addEventListener("input",function(ev){if(!ev.target.matches('.mb-qty'))return;cart[ev.target.getAttribute("data-id")]=quantity(ev.target.value);renderCart();});
    $("[data-mb-rows]").addEventListener("change",function(ev){if(ev.target.matches('.mb-qty'))ev.target.value=quantity(ev.target.value);});
    var form=$("[data-mb-form]");form.addEventListener("input",function(ev){ev.target.removeAttribute("aria-invalid");});form.addEventListener("change",function(ev){ev.target.removeAttribute("aria-invalid");});
    form.addEventListener("submit",function(ev){ev.preventDefault();var values={};["last_name","first_name","last_kana","first_kana","postal_code","prefecture","address1","address2","tel","email","message_channel","note"].forEach(function(k){values[k]=form.elements[k].value;});["agree_age","agree_terms","agree_deadline","agree_privacy"].forEach(function(k){values[k]=form.elements[k].checked;});var lines=cartLines(items,cart),result=preparePreview(values,lines,data.updatedAt),box=$("[data-mb-result]");form.querySelectorAll('[aria-invalid]').forEach(function(n){n.removeAttribute('aria-invalid');});box.hidden=false;
      if(result.issues.length){box.className="mb-result mb-error";box.setAttribute("role","alert");box.innerHTML='<strong>入力内容をご確認ください</strong><ul>'+result.issues.map(function(i){return '<li>'+esc(i.message)+'</li>';}).join('')+'</ul>';result.issues.forEach(function(i){if(form.elements[i.field])form.elements[i.field].setAttribute("aria-invalid","true");});box.focus();}
      else if(!sendMode){box.className="mb-result mb-preview";box.setAttribute("role","status");box.innerHTML='<strong>入力内容を確認しました。まだ送信されていません。</strong><p>選択した商品は '+result.summary.qty+'点、参考合計 '+yen(result.summary.amount)+' です。</p><p>このページは確認用のため、申込受付・確認メールの送信は行いません。</p>';box.focus();}
      else{pending=buildRecorePayload(values,lines,data.updatedAt,cfg.productMap);box.className="mb-result mb-preview";box.setAttribute("role","status");box.innerHTML='<strong>この内容で申し込みますか？</strong><p>選択した商品は '+result.summary.qty+'点、参考合計 '+yen(result.summary.amount)+' です。表示価格は目安で、単価は当店の承認メールで確定します。承認メールが届くまで発送しないでください。</p><button type="button" class="btn primary mb-check-button" data-mb-send>この内容で申し込む</button>';box.focus();}
    });
    $("[data-mb-result]").addEventListener("click",function(ev){if(paused||!ev.target.matches("[data-mb-send]")||sending||!pending)return;sending=true;var box=$("[data-mb-result]"),btn=ev.target;btn.disabled=true;btn.textContent="送信しています…";
      sender.send(cfg,pending,null).then(function(r){sending=false;if(r.ok){pending=null;form.querySelector('[data-mb-enable]').disabled=true;box.className="mb-result mb-preview";box.setAttribute("role","status");box.innerHTML='<strong>お申し込みを受け付けました。</strong><p>受付番号：<strong>'+esc(r.code)+'</strong></p><p>ご登録のメールアドレス（またはSMS）に受付のご案内をお送りします。案内に従って、元払いで発送してください。</p>';box.focus();}
        else{btn.disabled=false;btn.textContent="この内容で申し込む";var p=document.createElement("p");p.className="mb-send-error";p.setAttribute("role","alert");p.textContent=r.message;var old=box.querySelector(".mb-send-error");if(old)old.remove();box.appendChild(p);}
      });});
    if(sendMode){document.querySelectorAll("[data-mb-preview-only]").forEach(function(n){n.hidden=true;});}
    renderTable();renderCart();form.querySelector('[data-mb-enable]').disabled=false;
  });
})(typeof window!=="undefined"?window:this);