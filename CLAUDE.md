# Claude Code 向け運用ガイド

このリポジトリは「画像＋プロンプト → GitHub Actions で gpt-image-2 実行 → `outputs/` に保存」する仕組みです。
ユーザーは Claude Code のチャットで指示します。**実際の画像生成は GitHub Actions 上の gpt-image-2 が行い、Claude Code 自身は画像を生成しません。**

## ユーザーが画像の生成・編集を頼んだときの手順

1. 受け取った画像を `inputs/` に保存する（例: `inputs/source.png`）。複数枚でも可。
2. `inputs/job.json` を作成/更新する。最低限 `prompt` を設定。必要に応じて以下も設定:
   - `images`: `inputs/` 内のファイル名の配列（省略時は `inputs/` 内の画像を全部使用）
   - `size`: `1024x1024` | `1536x1024` | `1024x1536` | `auto`（既定 `1024x1024`）
   - `quality`: `low` | `medium` | `high` | `auto`（既定 `high`）
   - `format`: `png` | `jpeg` | `webp`（既定 `png`）
   - `mode`: `edit` | `generate`（省略時は画像があれば `edit`、なければ `generate`）
3. 変更を main ブランチに commit & push する。
   ```
   git add inputs && git commit -m "request: <短い説明>" && git push
   ```
4. ワークフロー `generate` が自動で走る。完了まで待つ:
   ```
   gh run watch
   ```
5. 完了したら最新を取得し、`outputs/` の生成画像（時刻名のファイル）をユーザーに提示する:
   ```
   git pull
   ```
6. 失敗したらログを確認し、原因をユーザーに伝える:
   ```
   gh run view --log-failed
   ```
   よくある原因: プロンプトが空 / `OPENAI_API_KEY` 未設定 / OpenAIのモデレーションでブロック / 組織認証(Org Verification)未完了。

## 注意
- 生成のたびに `inputs/job.json` と画像を上書きしてよい。履歴は `outputs/` に時刻付きで残る（画像＋同名の `.json` メタデータ）。
- gpt-image-2 は複雑なプロンプトで最大2分程度かかることがある。GitHub Actions のジョブ上限は十分長いので問題ない。
- ブランチ保護で main への push を制限していると、Actions が `outputs/` をコミットできず失敗する。個人リポジトリでは main を保護しないこと。
