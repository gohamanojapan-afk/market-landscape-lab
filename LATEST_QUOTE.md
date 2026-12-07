# 現在位置の表示（必要時のみ）
地形と色帯は固定。ページを開いた時と「最新情報を取得」を押した時だけ価格を読み込みます。タイマー・軌跡・移動アニメーション・5分間隔の価格収集スケジュールは廃止しました。確定終値がある日は終値優先です。

GitHub Pages は静的サイトのため、公開ページのボタンだけでは Python/yfinance を実行できません。公開版は接続済みの許諾済み JSON 配信の最新値を読み込み、未接続時は既存の始値・確定終値を表示します。別の HTTPS JSON 配信先も指定できます。

実際に開いた時・押した時に yfinance で ^N225 の最新1分足を取得する個人向け方式は、既存の private_quote.py を再利用します。利用許諾確認後に `pip install yfinance`、`python private_quote.py --provider yahoo` を実行します。ローカル端末だけで閲覧し、価格を公開しません。Twelve Data の既存方式は --provider twelvedata で選択可能です。

[Yahoo利用規約](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html) は無許諾の自動取得を制限しています。公開 JSON を手動で更新する GitHub Actions は、取得・公開両方の許諾を確認し YAHOO_QUOTE_AUTHORIZED=true を設定した場合だけ手動実行できます。自動実行スケジュールはありません。実配信の接続は未確認です。
