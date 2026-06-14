# gpt-image-2 × GitHub Actions 画像生成

Claude Code のチャットで「画像＋プロンプト」を渡すと、**GitHub Actions 上で gpt-image-2 が実行**され、生成画像が **このリポジトリの `outputs/`** に保存される仕組みです。Webアプリのホスティングは不要で、必要なのは OpenAI の API キーだけです（OpenAI の従量課金は発生します）。

## 全体の流れ

```
Claude Code のチャット（画像＋プロンプト）
   └─ inputs/ に画像と job.json を保存して push
        └─ GitHub Actions（generate）が自動起動
             └─ scripts/generate.py が gpt-image-2 を呼ぶ
                  ├─ 画像あり → images.edit（その画像をもとに編集）
                  └─ 画像なし → images.generate（新規生成）
                       └─ 生成画像を outputs/ にコミット
```

`outputs/` には `日時.png`（画像）と `日時.json`（使ったプロンプト等のメタデータ）が残ります。

---

## 必要なもの

- **GitHub アカウント**（このファイル一式を置くリポジトリ）
- **OpenAI の API キー**（https://platform.openai.com/api-keys ）
  - gpt-image-2 の利用には**組織認証（Organization Verification）が必要な場合があります**。利用できない場合は OpenAI の設定画面で認証状況を確認してください。
- **Claude Code**（このリポジトリに接続して操作。チャットの入力役）

---

## セットアップ手順

### 1. リポジトリを用意する
このフォルダ一式を GitHub リポジトリに置きます（Claude Code で新規リポジトリを作ってファイルを追加、または GitHub の Web からアップロード）。`main` ブランチに置いてください。

### 2. Secret に OpenAI キーを登録する
GitHub のリポジトリ画面で **Settings → Secrets and variables → Actions → New repository secret** を開き、次を登録します。

| Name | Value |
| --- | --- |
| `OPENAI_API_KEY` | あなたの OpenAI API キー（`sk-...`） |

### 3. Actions の書き込み権限を確認する
このワークフローは生成画像を `outputs/` に**コミット**します。次のどちらかで書き込みを許可してください（通常はどちらか一方でOK）。

- ワークフロー側で `permissions: contents: write` を指定済み（このリポジトリは設定済み）。
- 念のため **Settings → Actions → General → Workflow permissions** を **Read and write permissions** にしておくと確実です。

### 4. main ブランチを保護しない
`main` にブランチ保護（PR必須など）をかけていると、Actions が `outputs/` をコミットできず失敗します。個人利用では保護なしにしてください。

これで準備完了です。

---

## 使い方

### A. Claude Code のチャットから（推奨）
Claude Code に、このリポジトリを開いた状態で、画像を添付して例えば次のように頼みます。

> この写真の背景を白ホリゾントに変えて、清潔感のあるサロン広告風にして。正方形で。

Claude Code が `CLAUDE.md` の手順に従って、画像を `inputs/` に保存 → `inputs/job.json` を作成 → push → Actions の完了を待って → `outputs/` の結果を見せてくれます。プロンプトや画像は毎回自由に変えられます。

### B. 手動で動かす（Claude Code を使わない場合）
- **方法1（push）**: `inputs/` に画像（例 `source.png`）と `inputs/job.json` を置いて push。`inputs/job.example.json` を参考にしてください。
- **方法2（ボタン）**: GitHub の **Actions → generate → Run workflow** で、プロンプトを入力して実行（画像はあらかじめ `inputs/` に置いておく）。手動入力したプロンプトは `job.json` より優先されます。

### inputs/job.json の書き方

```json
{
  "prompt": "生成したい内容（必須）",
  "images": ["source.png"],
  "size": "1024x1024",
  "quality": "high",
  "format": "png",
  "mode": "edit"
}
```

| キー | 説明 | 既定 |
| --- | --- | --- |
| `prompt` | 生成・編集の指示（必須） | — |
| `images` | `inputs/` 内のファイル名の配列。省略時は `inputs/` 内の画像を全部使う | （inputs内の全画像） |
| `size` | `1024x1024` / `1536x1024` / `1024x1536` / `auto`（gpt-image-2 はカスタム `幅x高さ` も可） | `1024x1024` |
| `quality` | `low` / `medium` / `high` / `auto` | `high` |
| `format` | `png` / `jpeg` / `webp` | `png` |
| `mode` | `edit`（画像を編集）/ `generate`（新規生成）。省略時は画像があれば `edit` | 自動 |

---

## コスト・制限の注意（正直に）

- **OpenAI の従量課金**: gpt-image-2 は枚数・サイズ・品質に応じて課金されます。**最新の料金は OpenAI の料金ページで確認**してください（金額はここに書きません。変わるため）。
- **GitHub Actions の無料枠（目安・変わり得ます）**: 公開リポジトリは Actions が実質無制限。非公開リポジトリは無料プランで月およそ2,000分まで。1回の生成は数分なので通常は余裕です。
- **実行時間の上限**: GitHub Actions の1ジョブの上限は十分長い（最大6時間）ため、gpt-image-2 が最大2分程度かかっても問題ありません（Vercel の60秒制限のような問題は起きません）。
- **リポジトリの肥大化**: 生成画像を `outputs/` にコミットし続けると、リポジトリ容量が増えます。不要分は定期的に削除するか、必要になれば下記の通り Google Drive 出力を追加してください。
- **入力画像のサイズ**: 大きすぎる画像は OpenAI 側の上限に当たることがあります。一般的な写真サイズなら問題ありません。

---

## あとから Google Drive 出力を足したい場合（概要）

1. Google Cloud でプロジェクト作成 → Drive API を有効化。
2. サービスアカウントを作成し、鍵 JSON を発行。出力先の Drive フォルダをそのサービスアカウントのメールアドレスに「編集者」で共有。
3. 鍵 JSON とフォルダ ID を GitHub Secret に登録（例 `GDRIVE_SA_JSON`, `GDRIVE_FOLDER_ID`）。
4. `scripts/generate.py` の保存処理のあとに、`google-api-python-client` で `outputs/` の画像を Drive にアップロードする処理を追加。

※サービスアカウントがアップロードしたファイルはサービスアカウント所有になります（個人 Gmail だと容量の扱いに癖があります）。ユーザー所有にしたい場合は OAuth リフレッシュトークン方式もあります。必要になったら声をかけてください。手順を用意します。

---

## トラブルシュート

| 症状 | 原因・対処 |
| --- | --- |
| ワークフローが走らない | push が `inputs/**` を含んでいるか確認。または Actions → Run workflow で手動実行。 |
| `OPENAI_API_KEY が未設定です` | Secret に `OPENAI_API_KEY` を登録（手順2）。 |
| `outputs` をコミットできず失敗 | Workflow permissions を Read and write に（手順3）。main のブランチ保護を外す（手順4）。 |
| 401 / 認証エラー | API キーが正しいか、gpt-image-2 の組織認証が済んでいるか確認。 |
| モデレーションでブロック | プロンプトや画像の表現を変えて再実行。 |
| プロンプトが空エラー | `inputs/job.json` の `prompt` を設定（または Run workflow でプロンプト入力）。 |

---

## 仕組み（参考）

- 画像生成モデルは **gpt-image-2 に固定**（`scripts/generate.py` の `IMAGE_MODEL`）。
- 参照画像がある場合は `client.images.edit(...)`、ない場合は `client.images.generate(...)` を使用。どちらも返ってくる base64 をデコードして保存します。
- gpt-image-2 では透過背景は使えないため、背景指定はプロンプトで行ってください。
