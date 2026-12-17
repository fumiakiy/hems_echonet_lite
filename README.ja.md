# HEMS Echonet Lite for Home Assistant

[![English](https://img.shields.io/badge/lang-en-lightgrey)](README.md)
[![日本語](https://img.shields.io/badge/lang-ja-blue)](README.ja.md)
[![Validate](https://github.com/sayurin/hems_echonet_lite/actions/workflows/validate.yml/badge.svg)](https://github.com/sayurin/hems_echonet_lite/actions/workflows/validate.yml)
[![License](https://img.shields.io/github/license/sayurin/hems_echonet_lite)](https://github.com/sayurin/hems_echonet_lite/blob/master/LICENSE)
[![Version](https://img.shields.io/github/v/release/sayurin/hems_echonet_lite)](https://github.com/sayurin/hems_echonet_lite/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/sayurin/hems_echonet_lite/latest/total)](https://github.com/sayurin/hems_echonet_lite/releases/latest)
[![Stars](https://img.shields.io/github/stars/sayurin/hems_echonet_lite?style=flat&color=gold)](https://github.com/sayurin/hems_echonet_lite)
[![Sponsor](https://img.shields.io/github/sponsors/sayurin?color=darksalmon)](https://github.com/sponsors/sayurin)

Home Assistant から、家庭内ネットワークに接続された ECHONET Lite 対応機器を操作・監視するインテグレーションです。機器とはローカルネットワーク上で直接通信するため、クラウドサービス、アカウント、API キーは必要ありません。

## このForkでの快適エアリーの使い方

メーカーコード `0x000088` の家庭用エアコンで、`0xF1` と `0xFA` が読める場合に、以下の系統別 `climate` を追加します。

| 型番 | この設置環境で表示する系統 |
| --- | --- |
| YC-5649SX | Zone A、Zone B |
| YC-4049SX | Zone A、Zone B、Zone C |

両機とも3枠に値が入るため、この家の系統数を `kaiteki_airy.py` の `ZONES` に指定しています。
この家のYC-5649SXでは、AiSEG3で系統Bの設定温度を変えると2枠目と3枠目が連動したため、両方の設定温度を更新します。YC-4049SXでは各枠を個別に更新します。系統の割り当ては設置状況によって異なる可能性があります。

- 本体の電源と冷暖房モードは従来のエンティティで操作します。標準の設定温度（`0xB3`）は各系統の設定と異なる場合があります。
- 各系統のサーモスタットカードで室温と設定温度を確認できます。`0xF1` が書き込み可能なら、設定温度を1℃刻みで変更できます。初期の操作範囲は暫定で18～30℃です。
- 変更時には直前に読み取った28バイトのうち対象系統の設定温度だけを置き換えます。AiSEG3やリモコンからの同時操作は避けてください。
- 初回は各系統の値をAiSEG3と照合し、1系統だけ1℃変更して他の系統が変わらないことを確認してください。

Home Assistant Container を Docker Compose で運用している場合は、[読み取り専用マウントによる導入手順](deploy/README.ja.md) を参照してください。作業ツリーから配布 ZIP を生成するには、リポジトリのルートで `python3 scripts/build_airy_compose.py 9` を実行します。末尾の数値はローカルのビルド番号です。出力先は `dist/` です。

手動導入時は既存の `config/custom_components/echonet_lite` を別の場所にバックアップしてから、ZIPの中身を同ディレクトリに展開してHome Assistantを再起動します。HACSで上流版に更新するとこの拡張は上書きされます。

### 運転状態とおすすめタイマー

- 各系統の「運転状態」は「停止」「通常運転」「キープ運転」を表示します。本体の電源が切れている間は「停止」です。キープ運転から在室・不在の判定は行いません。
- キープ運転中も各系統の設定温度を読み書きできます。変更対象は通常時と同じ設定温度欄です。キープ運転中の実際の制御温度とは異なる場合があります。
- 「おすすめタイマー」は系統別のスイッチです。[公開されている独自プロパティ定義](https://github.com/hiroaki0923/ECHONETLite-Custom-MRA/blob/HEAD/MRA_custom/0x0130.json) に従い、タイマー1〜3をすべてONとして扱います。「おすすめタイマー選択」で系統ごとに「無効」「タイマー1」「タイマー2」「タイマー3」を選べます。スイッチでOFFにしたとき、または選択欄で無効にしたときの番号を次回ON時に使います。再起動・再読み込み後など、番号が不明な状態でOFFからONにするとタイマー1を使います。時刻表は編集しません。
- LDKの系統Bは、温度設定と同じく2枠目と3枠目のタイマーを連動させる想定です。初回はAiSEG3で各系統のタイマー表示を確認してください。

### おすすめタイマー時刻表と推定湿度

`+airy.9` では快適エアリーのデバイス画面の「Zone A おすすめタイマー時刻表」などに、選択中のタイマーの通常運転時間を `700-1000, 1600-2300` の形式で表示します。タイマーがオフなら「無効」、通常運転の枠がなければ「終日キープ」です。ダッシュボード設定は不要です。系統の対応は暫定です（A＝F4-1、B＝F4-3、C＝F5-1）。リモコンと照合してください。割り当ては `kaiteki_airy.py` の `ZONE_SCHEDULES` にあります。従来の本体単位のセンサーは診断欄にあります。

**ダッシュボードにも表示する場合（任意）**


[ダッシュボードへの追加方法](deploy/README.ja.md#おすすめタイマー時刻表) と [系統別24時間バー](deploy/airy-zones.yaml)・[全グループ一覧](deploy/airy-timers.yaml) を参照してください。差分記録は OFF のままで使えます。

### 独自プロパティ差分記録

各本体のデバイス画面の「設定」で「独自プロパティ差分記録」をONにします。初期状態はOFFです。機器への書き込みは行いません。

- ON直後の最初の有効な応答を各項目の基準とします。以後、取得完了から30秒ごとに、読み取り可能な `0xF0`〜`0xFE` を2回に分けて照会します。空の応答や通信失敗時は直前の有効な値を保持します。
- 記録するのは変化を観測した日時、型番、EPC、0始まりのバイト位置、変更前後の16進値、推定できる項目です。例として `YC-5649SX F1[7] 31 → 32 系統B キープ運転` は系統Bが通常運転からキープ運転に変わったことを表します。人感による変化かどうかは判定しません。取得の合間に元に戻った変化は検出できません。
- 本体の「診断情報をダウンロード」で取得するJSONの `data.kaiteki_airy_changes` に直近1,000件が入ります。OFFにしても履歴は残ります。再度ONにする前、またはHome Assistantの再起動・連携の再読み込み前に保存してください。履歴には生活パターンが含まれ得るので共有範囲にご注意ください。

長期間の調査でHome Assistantのログにも残すには、以下を `configuration.yaml` の既存の `logger` 設定に統合して再起動してからスイッチをONにしてください。ログ全体で `Kaiteki Airy` を検索できます。診断JSONのみ使う場合、この設定は不要です。

```yaml
logger:
  logs:
    custom_components.echonet_lite.airy_monitor: info
```

### お掃除インジケータ

上記2機種では、本体ごとに「お掃除インジケータ」を追加します。点灯時はON、消灯時はOFF、値を解釈できない場合は不明と表示します。清掃を終えたら「お掃除インジケータをリセット」を押してください。清掃運転を開始するボタンではありません。

リセットは `0xF0` が読み書き可能な場合のみ利用できます。最新の4バイトを取得し、3バイト目が `0x31` の場合だけ `0x30` に変更して送信します。送信後は本体の値を再確認します。LDKで観測した変化を両機種に適用しているため、初回は本体の表示も確認してください。

通知が必要な場合は、Home Assistantの「設定」→「オートメーションとシーン」で次のオートメーションを作成できます。YAML編集画面で貼り付け、2つのエンティティIDを実際のセンサーに置き換えてください。

```yaml
alias: 快適エアリーのお掃除通知
triggers:
  - trigger: state
    entity_id:
      - binary_sensor.ldk_cleaning
      - binary_sensor.room_cleaning
    to: "on"
actions:
  - action: persistent_notification.create
    data:
      title: 快適エアリー
      message: "{{ trigger.to_state.name }} が点灯しました。"
      notification_id: "{{ trigger.entity_id }}"
mode: queued
```

## インストール前にご確認ください

- Home Assistant **2026.12.0 以降**が必要です。
- 接続したい機器が ECHONET Lite に対応し、Home Assistant と同じローカルネットワークから通信できる必要があります。
- ネットワークで IPv4 の UDP マルチキャスト（`224.0.23.0:3610`）が許可されている必要があります。ゲスト Wi-Fi、VLAN、ルーターの設定などで機器間通信が制限されていると、機器を検出できないことがあります。
- コンテナや仮想マシンで Home Assistant を実行している場合、マルチキャスト通信が通るネットワーク設定が必要です。
- 機器によっては、メーカーの設定やアプリで ECHONET Lite を有効にする必要があります。

## 対応機器と機能

機器を自動検出し、機器が公開している情報や操作機能に応じて Home Assistant のエンティティを作成します。たとえば、次のような機器の状態を監視したり、操作したりできます。

- エアコンの運転、温度、風向・風速
- 空気清浄機の運転
- 電気温水器の運転モード、設定温度、湯温
- 電気錠の施錠状態
- 電動シャッターやブラインドの開閉
- 照明のオン・オフや明るさ
- 太陽光発電、蓄電池、電力量メーターなどの電力情報

実機で動作を確認したデバイスクラスと、対応する専用 Home Assistant platform は次のとおりです。専用 platform がないクラスの欄は空欄です。

| 機器 | クラスコード | 専用 platform |
|------|-------------|---------------|
| 家庭用エアコン | `0x0130` | `climate` |
| 空気清浄機 | `0x0135` | `fan` |
| 電動雨戸・シャッター | `0x0263` | `cover`、錠の情報がある場合は `lock` |
| 電気温水器 | `0x026B` | `water_heater` |
| 電気錠 | `0x026F` | `lock` |
| 瞬間式給湯器 | `0x0272` | |
| 浴室暖房乾燥機 | `0x0273` | |
| 住宅用太陽光発電 | `0x0279` | |
| 床暖房 | `0x027B` | |
| 蓄電池 | `0x027D` | |
| 電気自動車充放電器 | `0x027E` | |
| 電力量メーター | `0x0280` | |
| 水流量メーター | `0x0281` | |
| ガスメーター | `0x0282` | |
| 分電盤メーターリング | `0x0287` | |
| 一般照明 | `0x0290` | `light` |
| 単機能照明 | `0x0291` | `light` |
| 照明システム | `0x02A3` | `light` |
| マルチ入力 PCS | `0x02A5` | |
| ハイブリッド給湯機 | `0x02A6` | |
| 冷蔵庫 | `0x03B7` | |
| オーブンレンジ | `0x03B8` | |
| 炊飯器 | `0x03BB` | |
| JEM-A / HA 端子対応スイッチ | `0x05FD` | |
| コントローラ | `0x05FF` | |

専用 platform で扱わないプロパティや、専用 platform のない機器は、プロパティの値と読み書きの可否に応じて次の汎用 platform にマッピングされます。

| Home Assistant platform | マッピングされるプロパティ |
|-------------------------|---------------------------|
| `sensor` | 読み取り専用の数値・選択肢・暦日・日時・時間量 |
| `binary_sensor` | 読み取り専用のオン・オフ値 |
| `switch` | 書き込み可能なオン・オフ値 |
| `select` | 書き込み可能な複数の選択肢 |
| `number` | 書き込み可能な数値・時間量 |
| `button` | 読み取りできず、書き込み操作が 1 種類のプロパティ |
| `date` | 書き込み可能な暦日 |
| `datetime` | 書き込み可能な日時 |
| `time` | 書き込み可能な時刻 |

これらのエンティティがすべての機器に作成されるわけではありません。実際に作成される platform とエンティティは、機器が公開するプロパティによって異なります。

**クラス単位での実機確認は、すべてのメーカー・型番での動作を保証するものではありません。** 同じ種類の機器でも、利用できる操作や表示される情報は機種によって異なります。上記以外の機器も検出・対応する場合がありますが、実機での動作は確認されていません。

<!-- ha-marketplace:exclude-start -->
## インストール

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=sayurin&repository=hems_echonet_lite&category=integration)

1. 上のボタンを選択するか、**設定 → Marketplace** で **HEMS Echonet Lite** を検索します。
2. **インストール** を選び、表示されたバージョンを確認して確定します。
3. セットアップフローで、機器と通信するネットワークインターフェースを選択します。Home Assistant から再起動を求められた場合は、再起動してから設定を続けてください。
<!-- ha-marketplace:exclude-end -->

## 設定

セットアップフローを閉じた場合は、**設定 → デバイスとサービス → インテグレーションを追加** から **HEMS Echonet Lite** を検索してください。ネットワークインターフェースは通常 **自動**（すべてのインターフェースで待ち受け）を選びます。複数のネットワークインターフェースがある場合は、機器と通信できるものを指定してください。

設定が完了すると、ネットワーク上の機器を自動的に検出します。インテグレーションは Home Assistant ごとに 1 つだけ設定できます。ネットワークインターフェースは、あとからインテグレーションの **再設定** で変更できます。

## 制限事項

- IPv4 ネットワークのみ対応しています。
- 機器の検出・通信には UDP マルチキャストが必要です。ネットワーク機器や Home Assistant の実行環境がマルチキャストを遮断している場合は利用できません。
- 機器が公開していない情報や、機器側で読み取り・書き込みに対応していない操作は利用できません。
- 機器からの通知と定期的な通信で状態を更新します。応答速度や更新間隔は機器によって異なり、即時反映を保証するものではありません。

## トラブルシューティング

### 機器が検出されない

1. 機器の電源とネットワーク接続を確認します。
2. 機器で ECHONET Lite が有効になっていることを確認します。
3. Home Assistant と機器が同じネットワーク上にあり、UDP マルチキャスト（`224.0.23.0:3610`）が遮断されていないことを確認します。ゲスト Wi-Fi や VLAN を使用している場合は、ネットワーク間の通信設定も確認してください。
4. Home Assistant が複数のネットワークに接続されている場合は、インテグレーションのネットワークインターフェースを変更してみてください。
5. Home Assistant のログと **設定 → システム → 修復** に、このインテグレーションの問題が表示されていないか確認します。

機器が検出されない場合や、対応状況について質問がある場合は、[GitHub の Issues](https://github.com/sayurin/hems_echonet_lite/issues) をご確認ください。問い合わせの際は、機器のメーカー・型番、Home Assistant のバージョン、ネットワーク構成、関連するログを添えてください。

## 削除

Home Assistant の **設定 → デバイスとサービス** から **HEMS Echonet Lite** を選択し、インテグレーションを削除します。HACS からも削除する場合は、先に Home Assistant からインテグレーションを削除してください。

## 関連リンク

- [ECHONET コンソーシアム](https://echonet.jp/)
- [pyhems — ECHONET Lite 通信ライブラリ](https://github.com/sayurin/pyhems)
