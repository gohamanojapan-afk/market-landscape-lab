# 日経平均の個人用遅延価格接続

公開 GitHub Pages に個人契約の価格を再配信しません。Twelve Data の公式 N225 銘柄・quote API を利用する、localhost 専用の Python ブリッジです。API キーは端末のメモリだけに保持し、価格は GitHub へ保存しません。

## 利用前の確認

- [Twelve Data 指数一覧](https://twelvedata.com/indices) に N225 が掲載されています。ただし契約プラン別の場中アクセス・遅延・Nikkei 固有のライセンスは未確認です。購入前に [サポート](https://support.twelvedata.com/en/articles/5332349-commercial-and-personal-usage) に、N225 の1分 quote を個人のローカル分析・表示に利用できることを確認してください。
- [日経のライセンス](https://indexes.nikkei.co.jp/nkave/license/)：個人利用の範囲を超える公開・再配信には別途許諾が必要です。
- 実際の配信遅延は契約とデータ源に依存します。5分間隔はアプリの取得間隔です。

## 起動

リポジトリをPCに取得し、Python 3.9以上でリポジトリ直下から `python private_quote.py` を実行します。利用条件確認後、YES、APIキーを入力してください。取得に成功した場合のみ http://127.0.0.1:8766/daily.html を起動します。キーを公開サイトやチャットに入力する必要はありません。

地形は既存公開アーカイブから読み込み、場中価格だけは自分の端末から直接APIへ問い合わせます。サーバーはループバック以外で待ち受けず、クロスオリジンの取得を許可しません。PCを起動している間のみ利用できます。スマートフォンからの利用には別途、認証済みの非公開環境が必要です。公開ページの既存の配信設定は、利用許諾済み・認証等で適切に保護された配信先向けです。

`python private_quote.py --self-test` は価格形式・時刻・アクセス制限を合成データで確認します。実API接続は契約とキーが必要です。

出典: [quote API](https://twelvedata.com/docs/market-data/quote)。`last_quote_at` はベンダー提供の最終1分足時刻であり取得時刻ではありません。
