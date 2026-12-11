/* 郵送買取の送信設定。
   mode: "paused"（受付前：画面は本番と同じ、申込ボタンを押しても何もしない・送信しない）／"preview"（送信しない・確認用の表示）／"demo"（RECOREデモ環境へ送信）／"live"（本番へ送信）
   identification: RECORE（NOVASTO）発行の送信キー。申込の作成だけができるキーで、ページに置く前提（RECOREのサンプルと同じ）。
   productMap: 価格表の商品ID → RECORE の商品ID・グレードID。対応がない商品は備考（comment）にだけ載る。
   ※ demo のキーは本番サイトに載せないこと。 */
window.darumaMailBuybackConfig = {
  mode: "paused",
  endpoint: "https://co-api.recore-pos.com/bad/offer",
  identification: "",
  productMap: {}
};
