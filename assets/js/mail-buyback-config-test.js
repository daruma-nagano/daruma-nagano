/* 郵送買取 試験用ページ（ja/purchase/mail-test-k7q3/）だけが読む送信設定。
   公開中の郵送買取ページは mail-buyback-config.js（paused）のまま。試験が終わったら、このファイルと試験用ページを消す。 */
window.darumaMailBuybackConfig = {
  mode: "live",
  endpoint: "https://co-api.recore-pos.com/bad/offer",
  identification: "rc_TV1Pk5ofl9eI0dYnkbCV_Aa4eFKsW9WLcpZ_4siROkc",
  productMap: {}
};
