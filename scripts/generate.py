#!/usr/bin/env python3
"""gpt-image-2 で画像を生成/編集し、outputs/ に保存するスクリプト。

GitHub Actions（.github/workflows/generate.yml）から呼ばれる想定。

処理の流れ:
  1. inputs/job.json を読み、prompt や各種オプションを取得
  2. 環境変数 DISPATCH_PROMPT があれば job.json の prompt より優先（手動実行用）
  3. 参照画像があれば images.edit、なければ images.generate を使用
  4. 返ってきた base64 をデコードして outputs/<日時>.<拡張子> に保存
  5. 同名の <日時>.json に使用したプロンプト等のメタデータを保存
"""

from __future__ import annotations

import base64
import json
import os
import re
import sys
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, NoReturn

try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python < 3.9（通常は到達しない）
    ZoneInfo = None  # type: ignore[assignment]

from openai import OpenAI


# 画像生成モデルは gpt-image-2 に固定
IMAGE_MODEL = "gpt-image-2"

ROOT = Path(__file__).resolve().parent.parent
INPUTS_DIR = ROOT / "inputs"
OUTPUTS_DIR = ROOT / "outputs"
JOB_FILE = INPUTS_DIR / "job.json"

# inputs/ から自動収集する画像の拡張子
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}

# 許容値（範囲外は既定値にフォールバックして警告）
VALID_SIZES = {"1024x1024", "1536x1024", "1024x1536", "auto"}
VALID_QUALITIES = {"low", "medium", "high", "auto"}
VALID_FORMATS = {"png", "jpeg", "webp"}

DEFAULT_SIZE = "1024x1024"
DEFAULT_QUALITY = "high"
DEFAULT_FORMAT = "png"

# format -> 保存時の拡張子
EXT_BY_FORMAT = {"png": "png", "jpeg": "jpg", "webp": "webp"}


def fail(message: str) -> NoReturn:
    """エラーメッセージを表示して終了コード1で停止する。"""
    print(f"ERROR: {message}", file=sys.stderr)
    sys.exit(1)


def load_job() -> dict:
    """inputs/job.json を読み込む。存在しなければ空dictを返す。"""
    if not JOB_FILE.exists():
        return {}
    try:
        data = json.loads(JOB_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        fail(f"inputs/job.json の JSON 解析に失敗しました: {e}")
    if not isinstance(data, dict):
        fail("inputs/job.json はオブジェクト（{...}）である必要があります。")
    return data


def resolve_prompt(job: dict) -> str:
    """プロンプトを決定する。DISPATCH_PROMPT（手動実行）を最優先。"""
    dispatch = (os.environ.get("DISPATCH_PROMPT") or "").strip()
    if dispatch:
        return dispatch
    prompt = str(job.get("prompt") or "").strip()
    if not prompt:
        fail(
            "プロンプトが空です。inputs/job.json の prompt を設定するか、"
            "Run workflow でプロンプトを入力してください。"
        )
    return prompt


def collect_images(job: dict) -> list[Path]:
    """使用する参照画像のパス一覧を返す。

    job["images"] が指定されていればその順番で使用。
    省略時は inputs/ 内の画像ファイルを全部（名前順で）使用する。
    """
    names = job.get("images")
    if names:
        if isinstance(names, str):
            names = [names]
        paths: list[Path] = []
        for name in names:
            p = INPUTS_DIR / str(name)
            if not p.exists():
                fail(f"指定された画像が見つかりません: inputs/{name}")
            paths.append(p)
        return paths

    if not INPUTS_DIR.exists():
        return []
    return sorted(
        p
        for p in INPUTS_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in IMAGE_EXTS
    )


def normalize_choice(value: Any, valid: set[str], default: str, label: str) -> str:
    """値を小文字化し許容セットで検証。範囲外なら既定値に落として警告。"""
    if value is None or value == "":
        return default
    v = str(value).strip().lower()
    if v not in valid:
        print(
            f"WARNING: {label}='{value}' は無効です。'{default}' を使用します。",
            file=sys.stderr,
        )
        return default
    return v


def normalize_size(value: Any) -> str:
    """size を検証する。標準値に加え gpt-image-2 のカスタムサイズも許容。

    カスタムサイズ（例 1280x768）の細かな制約（各辺が16の倍数・アスペクト比
    1:3〜3:1・最大辺3840px 等）は API 側の検証に委ねる。
    """
    if value is None or value == "":
        return DEFAULT_SIZE
    v = str(value).strip().lower()
    if v in VALID_SIZES:
        return v
    if re.fullmatch(r"\d+x\d+", v):
        return v
    print(
        f"WARNING: size='{value}' は無効です。'{DEFAULT_SIZE}' を使用します。",
        file=sys.stderr,
    )
    return DEFAULT_SIZE


def now_jst() -> datetime:
    """現在時刻を JST で返す（解決できなければ警告のうえローカル時刻）。"""
    if ZoneInfo is not None:
        try:
            return datetime.now(ZoneInfo("Asia/Tokyo"))
        except Exception:
            pass
    print(
        "WARNING: Asia/Tokyo を解決できないためローカル時刻を使用します。",
        file=sys.stderr,
    )
    return datetime.now()


def unique_stamp(now: datetime) -> str:
    """outputs/ 内で衝突しないタイムスタンプ文字列を返す。

    秒単位（%Y%m%d_%H%M%S）なので同一秒に走った実行同士は衝突しうる。
    既存ファイルがあれば -2, -3... を付けて上書きを防ぐ。
    """
    base = now.strftime("%Y%m%d_%H%M%S")
    stamp = base
    counter = 2
    while OUTPUTS_DIR.exists() and any(OUTPUTS_DIR.glob(f"{stamp}.*")):
        stamp = f"{base}-{counter}"
        counter += 1
    return stamp


def detect_ext(data: bytes, fallback: str) -> str:
    """実際の画像バイト列から拡張子を判定する。判定不能なら fallback。

    API が要求と異なる形式を返した場合でも、ファイル名と中身がズレないようにする。
    """
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return fallback


def extract_image_bytes(item: Any) -> bytes:
    """レスポンス1件から画像バイト列を取り出す。

    gpt-image 系は通常 b64_json を返す。万一 url が返った場合に備えて
    ダウンロードもフォールバックとして用意する。
    """
    b64 = getattr(item, "b64_json", None)
    if b64:
        return base64.b64decode(b64)
    url = getattr(item, "url", None)
    if url:
        with urllib.request.urlopen(url) as resp:  # noqa: S310 (信頼済みOpenAI URL)
            return resp.read()
    fail("APIレスポンスに画像データ（b64_json / url）が含まれていません。")


def usage_to_dict(usage: Any) -> Any:
    """usage オブジェクトを JSON 化可能な形に変換する。"""
    if usage is None:
        return None
    for attr in ("model_dump", "to_dict", "dict"):
        fn = getattr(usage, attr, None)
        if callable(fn):
            try:
                return fn()
            except Exception:
                continue
    try:
        return dict(usage)
    except Exception:
        return str(usage)


def main() -> None:
    if not (os.environ.get("OPENAI_API_KEY") or "").strip():
        fail("OPENAI_API_KEY が未設定です")

    job = load_job()
    prompt = resolve_prompt(job)
    images = collect_images(job)

    size = normalize_size(job.get("size"))
    quality = normalize_choice(job.get("quality"), VALID_QUALITIES, DEFAULT_QUALITY, "quality")
    fmt = normalize_choice(job.get("format"), VALID_FORMATS, DEFAULT_FORMAT, "format")

    # mode の決定: 明示指定が優先。無ければ画像有無で自動判定。
    mode = str(job.get("mode") or "").strip().lower()
    if mode not in {"edit", "generate"}:
        mode = "edit" if images else "generate"
    if mode == "edit" and not images:
        print(
            "WARNING: mode=edit ですが参照画像がありません。generate に切り替えます。",
            file=sys.stderr,
        )
        mode = "generate"

    # 実際に API へ送る画像。generate モードでは画像を送らないので空にする
    # （メタデータが「使った画像」を正しく反映するため）。
    input_images = images if mode == "edit" else []

    client = OpenAI()

    print(f"model={IMAGE_MODEL} mode={mode} size={size} quality={quality} format={fmt}")
    if input_images:
        print("images: " + ", ".join(p.name for p in input_images))
    print(f"prompt: {prompt}")

    params: dict[str, Any] = dict(
        model=IMAGE_MODEL,
        prompt=prompt,
        size=size,
        quality=quality,
        output_format=fmt,
        n=1,
    )

    try:
        if mode == "edit":
            handles = [open(p, "rb") for p in input_images]
            try:
                result = client.images.edit(image=handles, **params)
            finally:
                for h in handles:
                    h.close()
        else:
            result = client.images.generate(**params)
    except Exception as e:  # noqa: BLE001 (ログに原因を残して停止)
        fail(f"OpenAI API 呼び出しに失敗しました: {type(e).__name__}: {e}")

    data = list(getattr(result, "data", None) or [])
    if not data:
        fail("APIレスポンスに画像が含まれていません（モデレーション等の可能性）。")

    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    now = now_jst()
    stamp = unique_stamp(now)
    fallback_ext = EXT_BY_FORMAT.get(fmt, "png")

    saved: list[Path] = []
    for idx, item in enumerate(data):
        img_bytes = extract_image_bytes(item)
        ext = detect_ext(img_bytes, fallback_ext)
        suffix = "" if len(data) == 1 else f"_{idx + 1}"
        img_path = OUTPUTS_DIR / f"{stamp}{suffix}.{ext}"
        img_path.write_bytes(img_bytes)
        saved.append(img_path)
        print(f"saved: {img_path.relative_to(ROOT)}")

    meta = {
        "model": IMAGE_MODEL,
        "mode": mode,
        "prompt": prompt,
        "size": size,
        "quality": quality,
        "format": fmt,
        "input_images": [p.name for p in input_images],
        "output_images": [p.name for p in saved],
        "created_at": now.isoformat(),
    }
    usage = usage_to_dict(getattr(result, "usage", None))
    if usage is not None:
        meta["usage"] = usage

    meta_path = OUTPUTS_DIR / f"{stamp}.json"
    meta_path.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"saved: {meta_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
