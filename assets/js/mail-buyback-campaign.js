/* 郵送買取キャンペーン：計算と表示。設定は mail-buyback-campaign-data.js。通信・保存はしない。 */
(function(root){
  "use strict";
  var SIZES=[60,80,100];
  var REGION={"北海道":"北海道","青森県":"北東北","秋田県":"北東北","岩手県":"北東北","宮城県":"南東北","山形県":"南東北","福島県":"南東北",
    "茨城県":"関東","栃木県":"関東","群馬県":"関東","埼玉県":"関東","千葉県":"関東","東京都":"関東","神奈川県":"関東","山梨県":"関東",
    "新潟県":"新潟","長野県":"長野県内","富山県":"北陸","石川県":"北陸","福井県":"北陸","静岡県":"中部","愛知県":"中部","三重県":"中部","岐阜県":"中部",
    "大阪府":"関西","京都府":"関西","滋賀県":"関西","奈良県":"関西","和歌山県":"関西","兵庫県":"関西","岡山県":"中国","広島県":"中国","山口県":"中国","鳥取県":"中国","島根県":"中国",
    "香川県":"四国","徳島県":"四国","愛媛県":"四国","高知県":"四国","福岡県":"九州","佐賀県":"九州","長崎県":"九州","熊本県":"九州","大分県":"九州","宮崎県":"九州","鹿児島県":"九州","沖縄県":"沖縄"};
  function yen(n){return Number(n).toLocaleString("ja-JP")+"円";}
  function num(v){var n=Number(v);return Number.isFinite(n)&&n>0?Math.floor(n):0;}
  function upOn(d){return !!(d&&d.up&&d.up.enabled&&num(d.up.minBoxes)&&num(d.up.perBox));}
  function shipOn(d){return !!(d&&d.ship&&d.ship.enabled&&num(d.ship.minBoxes)&&d.fees);}
  function upText(d){return d.up.minBoxes+"BOX以上で 1BOXあたり"+yen(d.up.perBox)+"アップ";}
  function shipText(d){return d.ship.minBoxes+"BOX以上で 送料お返し（"+(num(d.ship.maxSize)||100)+"サイズの送料まで）";}
  function startText(d){var m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(d.start||"");return m?Number(m[2])+"月"+Number(m[3])+"日から":"";}
  function sizeFor(d,qty){var list=d.boxSizes||[],max=num(d.ship.maxSize)||100;for(var i=0;i<list.length;i++){if(qty<=list[i][0])return Math.min(list[i][1],max);}return max;}
  /* lines: [{qty}]、prefecture: 都道府県名。戻り値は上乗せの目安。 */
  function compute(d,lines,prefecture){
    var qty=(lines||[]).reduce(function(a,l){return a+(num(l.qty));},0),r={qty:qty,up:0,ship:0,total:0,region:"",size:0,hints:[],lines:[]};
    if(upOn(d)){if(qty>=d.up.minBoxes){r.up=qty*d.up.perBox;r.lines.push({label:"キャンペーン：1BOXあたり"+yen(d.up.perBox)+"アップ（目安）",note:qty+"BOX × "+yen(d.up.perBox),amount:r.up});}
      }
    if(shipOn(d)){var reg=REGION[prefecture]||"",fees=reg&&d.fees[reg];
      if(qty>=d.ship.minBoxes){r.size=sizeFor(d,qty);r.region=reg;
        if(fees){r.ship=num(fees[SIZES.indexOf(r.size)]);r.lines.push({label:"キャンペーン：送料をお返し（目安）",note:prefecture+"から"+r.size+"サイズの送料（"+(num(d.ship.maxSize)||100)+"サイズまで）",amount:r.ship});}
        else r.lines.push({label:"キャンペーン：送料をお返し",note:"都道府県を選ぶと金額の目安が出ます",amount:0});}
      }
    var need=Math.max(upOn(d)?num(d.up.minBoxes):0,shipOn(d)?num(d.ship.minBoxes):0),what=[];if(upOn(d)&&qty<d.up.minBoxes)what.push("1BOXあたり"+yen(d.up.perBox)+"アップ");if(shipOn(d)&&qty<d.ship.minBoxes)what.push("送料お返し");
    if(qty>0&&what.length)r.hints.push("あと"+(need-qty)+"BOXで、"+what.join("と")+"の対象です（検品で買取できた数で決まります）");
    r.total=r.up+r.ship;return r;}
  function commentLines(d,res){if(!res||!res.lines.length)return [];var out=["【キャンペーン（設定 "+(d.updatedAt||"")+"）】"];res.lines.forEach(function(l){out.push(l.label+"："+l.note+(l.amount?" = "+yen(l.amount):""));});if(res.total)out.push("キャンペーン上乗せの目安："+yen(res.total)+"（検品後に買取できたBOXの数で確定）");return out;}
  function active(d){return upOn(d)||shipOn(d);}
  function bannerItems(d){var a=[];if(upOn(d))a.push(upText(d));if(shipOn(d))a.push(shipText(d));return a;}
  var api={startText:startText,REGION:REGION,compute:compute,commentLines:commentLines,active:active,upOn:upOn,shipOn:shipOn,upText:upText,shipText:shipText,bannerItems:bannerItems,yen:yen};
  if(typeof module!=="undefined"&&module.exports){module.exports=api;return;}
  root.darumaMailBuybackCampaign=api;
  function esc(s){return String(s).replace(/[&<>"']/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c];});}
  document.addEventListener("DOMContentLoaded",function(){
    var d=root.darumaMailBuybackCampaignData;if(!active(d))return;
    var items=bannerItems(d),header=document.querySelector("header");
    if(header&&!document.querySelector(".cp-bar")){var bar=document.createElement("div");bar.className="cp-bar";bar.setAttribute("role","region");bar.setAttribute("aria-label","キャンペーンのお知らせ");
      bar.innerHTML='<div class="container"><b>キャンペーン中'+(startText(d)?'（'+esc(startText(d))+'）':'')+'</b>'+items.map(function(t){return '<span>'+esc(t)+'</span>';}).join("")+'<a href="/daruma-nagano/ja/purchase/mail/#campaign">詳しく見る</a></div>';header.parentNode.insertBefore(bar,header.nextSibling);}
    var card=document.querySelector("[data-cp-card]");
    if(card){var li=[];if(upOn(d))li.push('<li><strong>'+esc(upText(d))+'</strong>：検品のうえ買取できたBOXが'+d.up.minBoxes+'以上なら、買取額に1BOXあたり'+esc(yen(d.up.perBox))+'を上乗せします。対象はすべての商品で、BOXの数は商品をまたいで合計します。</li>');
      if(shipOn(d))li.push('<li><strong>'+esc(shipText(d))+'</strong>：送料はいったん<strong>元払い</strong>でお支払いください。買取できたBOXが'+d.ship.minBoxes+'以上なら、お住まいの都道府県と届いた箱の大きさから、下の当店の送料表で決めた額（'+(num(d.ship.maxSize)||100)+'サイズの額が上限）を、買取代金と一緒にお返しします。お支払いになった送料と違うことがあります。上限を超える分はお客様のご負担です。</li>');
      var feeRows=Object.keys(d.fees).map(function(k){return '<tr><th>'+esc(k)+'</th>'+d.fees[k].map(function(v){return '<td>'+esc(yen(v))+'</td>';}).join("")+'</tr>';}).join("");
      card.innerHTML='<h2>郵送買取キャンペーン実施中'+(startText(d)?'<span class="cp-period">'+esc(startText(d))+'（終了日はこのページでお知らせします）</span>':'')+'</h2><ul>'+li.join("")+'</ul><p class="cp-strong">着払いの荷物は、キャンペーン中も受け取りできません。</p><p class="cp-note-h">ご注意</p><ol class="cp-notes"><li>対象は、お申し込みの日に実施中のキャンペーンです。</li><li>BOXの数は、検品のうえ買取できた数で数えます。</li><li>買取できた数が条件を下回ると、上乗せも送料のお返しも対象外になり、送料はお客様のご負担です。</li><li>送料のお返しは1回のお申し込みにつき1回分です。お客様のご都合で返送・キャンセルになった場合は対象外です。</li><li>キャンペーンは予告なく変更・終了することがあります。くわしくは<a href="/daruma-nagano/ja/purchase/mail/terms/#campaign">利用規約 第8条の2</a>をご覧ください。</li></ol>'+(shipOn(d)?'<details class="cp-fees"><summary>当店の送料表（お返しする額）を見る</summary><table><thead><tr><th>お住まいの地域</th><th>60サイズ</th><th>80サイズ</th><th>100サイズ</th></tr></thead><tbody>'+feeRows+'</tbody></table><small>地域の分け方は、宅急便の地域区分（長野県内は同一県内の料金）です。</small></details>':'');card.hidden=false;}
    document.querySelectorAll('a[href$="/ja/purchase/mail/"].r3-button,a[href$="/ja/purchase/mail/"].link-card').forEach(function(a){if(a.querySelector(".cp-btn-badge"))return;a.classList.add("cp-rel");a.insertAdjacentHTML("beforeend",'<span class="cp-btn-badge">キャンペーン中</span>');});
  });
})(typeof window!=="undefined"?window:this);
