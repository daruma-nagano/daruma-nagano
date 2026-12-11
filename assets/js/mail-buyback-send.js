/* 郵送買取：RECORE への申込送信。申込内容は当社に保存しない（ブラウザ → RECORE に直接送る）。 */
(function(root){
  "use strict";
  var ENDPOINT_RE=/^https:\/\/co-api\.recore-pos\.com\/bad\/offer$/;
  var TIMEOUT_MS=20000;
  function checkConfig(cfg){
    var c=cfg||{},errors=[];
    if(c.mode!=="demo"&&c.mode!=="live")errors.push("mode");
    if(!ENDPOINT_RE.test(String(c.endpoint||"")))errors.push("endpoint");
    if(!/^\S{10,}$/.test(String(c.identification||"")))errors.push("identification");
    return errors;
  }
  function canSend(cfg){return checkConfig(cfg).length===0;}
  function messageFor(status){
    if(status===400||status===422)return "入力内容を受け付けられませんでした。内容をご確認のうえ、もう一度お試しください。";
    if(status===429)return "ただいま混み合っています。しばらくしてからもう一度お試しください。";
    if(status===401||status===403)return "ただいま申込を受け付けられません。お手数ですが、お電話でお問い合わせください。";
    return "通信に失敗しました。時間をおいてもう一度お試しください。解決しない場合はお電話でお問い合わせください。";
  }
  /* fetchImpl・timerはテストで差し替える。戻り値に個人情報は含めない。 */
  function send(cfg,payload,fetchImpl,opts){
    var o=opts||{},f=fetchImpl||(typeof fetch!=="undefined"?fetch:null);
    if(!canSend(cfg)||!f)return Promise.resolve({ok:false,message:messageFor(403)});
    var ctrl=typeof AbortController!=="undefined"?new AbortController():null;
    var timer=ctrl?setTimeout(function(){ctrl.abort();},o.timeoutMs||TIMEOUT_MS):null;
    return Promise.resolve().then(function(){
      return f(cfg.endpoint,{method:"POST",headers:{"Content-Type":"application/json","X-Identification":cfg.identification},body:JSON.stringify(payload),signal:ctrl?ctrl.signal:undefined,credentials:"omit",cache:"no-store",referrerPolicy:"no-referrer"});
    }).then(function(res){
      if(!res||!res.ok)return {ok:false,status:res?res.status:0,message:messageFor(res?res.status:0)};
      return Promise.resolve(res.json()).then(function(body){
        var code=body&&typeof body.code==="string"?body.code:"";
        return code?{ok:true,code:code}:{ok:false,status:res.status,message:messageFor(0)};
      },function(){return {ok:false,status:res.status,message:messageFor(0)};});
    },function(){return {ok:false,status:0,message:messageFor(0)};}).then(function(r){if(timer)clearTimeout(timer);return r;});
  }
  var api={checkConfig:checkConfig,canSend:canSend,messageFor:messageFor,send:send};
  if(typeof module!=="undefined"&&module.exports){module.exports=api;return;}
  root.darumaMailBuybackSend=api;
})(typeof window!=="undefined"?window:this);
