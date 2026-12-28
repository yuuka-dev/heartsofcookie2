# Hearts of Cookie2 [1.20 Unofficial]

[![HoI4](https://img.shields.io/badge/Hearts%20of%20Iron%20IV-1.20.2.1-blue.svg)](https://store.steampowered.com/app/394360/)
[![状態](https://img.shields.io/badge/%E7%8A%B6%E6%85%8B-%E4%BD%9C%E6%A5%AD%E4%B8%AD-orange.svg)](docs/v1.20-launch-test.md)
[![Unofficial](https://img.shields.io/badge/Unofficial-%E9%9D%9E%E5%85%AC%E5%BC%8F-lightgrey.svg)](https://steamcommunity.com/sharedfiles/filedetails/?id=1544271980)

> Hearts of Iron IV の MOD「Hearts of Cookie2」（v2.7.0，HoI4 1.13.6 向け）を，現行の HoI4 1.20.2.1 で動くようにする**非公式**の作業リポジトリです．

![サムネイル](./thumbnail.png)

## これは何か

- 元の MOD は [Steam Workshop の Hearts of Cookie2](https://steamcommunity.com/sharedfiles/filedetails/?id=1544271980) です．このリポジトリは，その作者によるものではありません．
- 元の MOD は HoI4 1.13.6 向けで，現行のゲームではそのままでは動きません．ここでは，MOD の中身を保ったまま，現行のバニラに合わせ直しています．
- **作業の途中です．** 遊べる完成品ではありません．Steam Workshop には，まだ公開していません．

## いまの状態（2026-12-29）

| 項目 | 状態 |
|---|---|
| 起動してメインメニューまで | できる |
| 国を選んでゲームを開始 | できる |
| 時間を進める | ゲーム内 1940 年 3 月まで（4 年 2 か月ぶん），クラッシュなし |
| 読み込み時のエラー | 約 5,700 件が残っている（古い上書きファイルが原因のものが中心） |
| 技術ツリー・特別計画・科学者 | 現行バニラの形に合わせた |
| MOD 独自のドクトリン | 現行の仕組みへの作り直しが未着手 |
| 1.14 以降にバニラが作り直した国家方針 | 扱いが未決 |

起動確認のたびの結果は [docs/v1.20-launch-test.md](docs/v1.20-launch-test.md) にあります．

## 進め方

MOD のファイルの多くは，バニラのファイルを丸ごと置き換える「上書き」です．古い版のバニラを土台にした上書きが残っていると，現行バニラが足した定義が隠れて，エラーや表示の崩れになります．
そこで，上書きを 1 本ずつ，次の 3 つを比べて作り直しています．

| 役割 | 版 |
|---|---|
| 基準（MOD の元になったバニラ） | 1.13.7（ファイルによっては，それより古い版） |
| MOD | v2.7.0（タグ `v2.7.0`） |
| 現行のバニラ | 1.20.2.1 |

決まりは 2 つです．

- MOD が変えた所は，MOD の値を残す．
- MOD が変えていない所（古い版のバニラと同じ所）は，現行バニラに合わせる．

```
基準 (バニラ 1.13.7) ──┬── MOD が変えた行 ──────────┐
                       │                             ├─→ 現行バニラを土台に，MOD の変更だけを当てる
現行 (バニラ 1.20.2.1) ─┴── バニラが変えた行・足した行 ┘
```

記録は `docs/` にあります．

| 文書 | 中身 |
|---|---|
| [v1.20-override-classification.md](docs/v1.20-override-classification.md) | 上書きファイルの仕分け（どのファイルにどんな作業が要るか） |
| [v1.20-states-merge.md](docs/v1.20-states-merge.md) | ステート（`history/states`）の取り込み |
| [v1.20-overrides-old-survey.md](docs/v1.20-overrides-old-survey.md) | 古い版のバニラとの突き合わせ |
| [v1.20-merge-2c.md](docs/v1.20-merge-2c.md) | 衝突のあるファイルの取り込みと，その判断 |
| [v1.20-launch-test.md](docs/v1.20-launch-test.md) | 起動確認の結果と，エラーの原因のファイル |

## リポジトリの中身

| 場所 | 中身 |
|---|---|
| `common/` `events/` `history/` `interface/` `localisation/` `gfx/` `sound/` `map/` `portraits/` | MOD の本体 |
| `music/` | 曲の定義（`.txt` と `.asset`）だけ．**曲のファイル（`.ogg`）は入れていません** |
| `docs/` | 作業の記録（上の表） |
| `tools/` | 仕分け・取り込み・ログの集計に使う Python のスクリプトと，そのテスト |
| `descriptor.mod` | MOD の名前と，対応するゲームの版 |

曲のファイルを入れていないので，このリポジトリを取り出しただけでは，曲は鳴りません．

## 手元で動かす

### 前提

- Hearts of Iron IV 1.20.2.1
- 集計の道具を動かす場合は Python 3.12

### 置き方

1. このリポジトリを，好きな場所に取り出す．
2. HoI4 のユーザーフォルダの `mod` フォルダ（`ドキュメント\Paradox Interactive\Hearts of Iron IV\mod`）に，次の中身のファイルを `heartsofcookie2_dev.mod` のような名前で置く．`path` は，取り出した場所に合わせる．

   ```
   name="Hearts of Cookie2 [1.20 Unofficial] DEV"
   supported_version="1.20.*"
   path="C:/path/to/heartsofcookie2"
   ```

   名前の末尾の「DEV」は，このリポジトリの作業版であることの印（`descriptor.mod` にも入っている）．配布用のフォルダを作る `tools/build_dist.py` が外す．

3. ランチャーのプレイセットに入れて起動する．

Workshop 版の Hearts of Cookie2 と同時に有効にしないでください（同じファイルを取り合います）．

### 道具のテスト

```
python -I tools/tests/test_build_dist.py
python -I tools/tests/test_launch_log.py
python -I tools/tests/test_merge_overrides.py
python -I tools/tests/test_merge_states.py
python -I tools/tests/test_overrides_old.py
python -I tools/tests/test_states_children.py
```

道具の一部は，バニラのファイルの写し（版ごとのフォルダ）を引数に取ります．使い方は各スクリプトの先頭に書いてあります．

## ブランチ

| ブランチ | 中身 |
|---|---|
| `main` / `dev` | v2.7.0 の状態（作業が区切りに達したら取り込む） |
| `feature/hoi4-1.20-support` | 1.20 対応の作業．**いま見るのはここ** |

## 権利について

- MOD の中身（スクリプト，画像，音声など）の権利は，元の MOD の作者と，それぞれの権利者にあります．
- このリポジトリは，利用の許諾（ライセンス）を定めていません．
- `docs/` と `tools/` は，このリポジトリで書いたものです．
- 載せていることに問題がある場合は，issue で知らせてください．
