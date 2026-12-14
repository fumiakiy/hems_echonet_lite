# Home Assistant Container で快適エアリー版を使う

既存の Marketplace 版を登録したまま、コンテナ内の `/config/custom_components/echonet_lite` にこの版を読み取り専用でマウントします。既存の設定とデバイス登録を利用します。Marketplace 版の更新通知は残ります。使用中は HEMS Echonet Lite の更新・再インストールを実行せず、更新の自動化があれば対象から外してください。

## 導入

1. Home Assistant のバックアップを取り、現在の Compose ファイルも保存します。既存のインテグレーションは削除しません。
2. Docker ホストで、既存の Compose ファイルと同じディレクトリに配布 ZIP を展開します。`airy/echonet_lite/manifest.json` があることを確認します。既存の `/config` ディレクトリとは別に保管してください。
3. 同梱の `compose.airy.yaml` の `- type: bind` から下の項目を、既存の Home Assistant サービスの `volumes` リストに追記します。既存の `/config` や他のマウントは残します。すでに同じ target がある場合はその項目を置き換えます。
4. いつも使う Compose コマンドで設定を検証し、該当サービスを再作成します。以下ではサービス名を `homeassistant` としています。実際の名前は `docker compose config --services` で確認できます。

```sh
docker compose config --quiet
docker compose up -d --no-deps --pull never homeassistant
docker compose exec homeassistant cat /config/custom_components/echonet_lite/manifest.json
```

最後の出力の `version` に `+airy.` があることと、HA のデバイス画面に「独自プロパティ差分記録」があることを確認します。コンテナの再作成中は HA が短時間停止します。

## 更新と復旧

次回は新しい版のフォルダを別名で展開し、`source` を新しいディレクトリに変更して同じコマンドで再作成します。既存ファイルへの上書き展開は古いファイルを残す可能性があります。マウント元を含め、Compose 関連ファイルは HA バックアップとは別に保管します。

Marketplace 版に戻すには、追加した bind マウントの項目だけを削除し、同様に再作成します。既存の Marketplace 版ファイルが残っている場合に元の版が再び見えます。快適エアリー専用のエンティティは使えなくなります。

[Docker の bind mount](https://docs.docker.com/engine/storage/bind-mounts/) ・ [Home Assistant Marketplace](https://www.home-assistant.io/integrations/marketplace/)
