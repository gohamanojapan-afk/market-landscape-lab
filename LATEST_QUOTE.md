# 日経平均の現在位置だけを表示
既存の日足取得と同じ yfinance / ^N225 を使い、最新1分足の価格と時刻だけを取得する方式です。地形・正式予報・価格帯は再計算しません。公開画面は5分間隔で最新JSONを読み、当日地形の上でボールを移動します。取得間隔は価格の配信遅延とは別です。確定終値がある日は終値を優先します。

利用条件: [Yahoo利用規約](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html) は事前許諾のない自動取得を制限し、[yfinance](https://ranaroussi.github.io/yfinance/) もデータは個人利用向けと説明しています。公開GitHubのquote-liveブランチは誰でも閲覧可能です。自動取得・公開利用の許諾を確認した場合にのみ、Settings > Secrets and variables > Actions > Variables で YAHOO_QUOTE_AUTHORIZED=true を設定してください。初期状態では定期取得・公開を行いません。許諾のない状態では手入力・既存の許諾済みJSON配信を利用できます。

テスト: python latest_quote.py --self-test （合成データのみ）。実価格取得の成功確認は許諾後の最初の営業日に行います。
