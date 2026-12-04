<div align="center">

<img src="docs/assets/hero-banner.svg" alt="Antigravity Codex Anchor Banner" width="100%" />

<br />
<br />

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg?style=flat-square)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg?style=flat-square&logo=python&logoColor=white)](hooks/codex_anchor.py)
[![Antigravity: App · IDE · CLI](https://img.shields.io/badge/Antigravity-App%20%C2%B7%20IDE%20%C2%B7%20CLI-38BDF8.svg?style=flat-square)](#3-仕組み)
[![Dependencies: Zero](https://img.shields.io/badge/Dependencies-Stdlib%20Only-10B981.svg?style=flat-square)](#4-クイックスタート)
[![Steady-State Overhead: 0](https://img.shields.io/badge/KV--Cache%20Impact-0%25-818CF8.svg?style=flat-square)](#5-設定と技術的境界)

<p>
  <strong>OpenAI Codex のような長期コンテキスト・制約保持体験を Google Antigravity に導入 — ユーザー指示の原文引き継ぎ、必須制約のピン留め、コンパクション直後のワンショット再アンカーを通常ターンの KV キャッシュ負荷ゼロで実現します。</strong>
</p>

<p>
  🌐 <a href="README.md">English</a> · <a href="README.zh-CN.md">简体中文</a> · <strong>日本語</strong>
</p>

<p>
  <a href="#1-なぜ-antigravity-codex-anchor-が必要か">背景と比較</a> •
  <a href="#2-ビジュアル概要">プレビュー</a> •
  <a href="#3-仕組み">アーキテクチャ</a> •
  <a href="#4-クイックスタート">導入方法</a> •
  <a href="#5-設定と技術的境界">設定と境界</a> •
  <a href="#6-同期とアンインストール">同期・削除</a>
</p>

</div>

---

## 1. なぜ Antigravity Codex Anchor が必要か？

長いマルチターンセッションにおいて **OpenAI Codex** が初期要件や禁止事項を忘れにくいのは、主に次の 2 つの設計によるものです。
1. コンパクションのたびに要約文だけでなく、最大 **64k tokens 分のユーザー発話原文（新しい順）** をそのまま次のウィンドウへ引き継ぐこと。
2. コンパクションごとに `WorldState`（`AGENTS.md`・ポリシー・環境情報）を再構築し、最新ユーザー発話の直前という **近接効果（Recency）が最大化される位置** に再挿入すること。

一方 **Google Antigravity** では、`GEMINI.md` / `AGENTS.md` / `always_on` ルールは保持されるものの、チャット中に追加された細かな条件や否定制約（「X は変更禁止」「Y の形式を維持」など）は通常履歴に留まり、`CHECKPOINT` による圧縮時に失われやすくなります。

**Antigravity Codex Anchor** は、Antigravity 標準の `PreInvocation` / `PostToolUse` フックと `always_on` グローバルルールを用いて、Codex 同等の体験をゼロ手間・低負荷で再現します。

| 機能比較 | 標準 Antigravity | OpenAI Codex | Antigravity + Codex Anchor |
|---|---|---|---|
| **チャット内の追加制約** | `CHECKPOINT` 要約で曖昧化・欠落 | 64k tokens の `user` 原文引き継ぎ | **Turn #1 固定 + 48k 文字原文引き継ぎ + 制約自動抽出** |
| **コンパクション後の再アンカー** | 直近リクエストの一部 + 要約のみ | `WorldState` を最新発話直前に再配置 | **新規 `CHECKPOINT` 検出直後に 1 回だけ `systemMessage` 注入** |
| **通常ターンの KV-Cache 影響** | 基準 | 差分のみ出力（変更なしなら 0） | **通常ターンは `{}` を返却（約 50ms、追加トークン 0）** |
| **自動圧縮 & `/compact` 対応** | 標準対応 | 標準対応 | **自動圧縮（`CP -> PR`）と手動 `/compact`（`CP -> USER_INPUT`）両対応** |
| **変更ファイル・成果物追跡** | 要約テキスト依存 | ツール・潜在状態で保持 | **`PostToolUse` で変更パスを追跡 + セッション成果物を自動走査** |

---

## 2. ビジュアル概要

<p align="center">
  <img src="docs/assets/before-after-comparison.svg" alt="導入前後の比較" width="100%" />
</p>

<p align="center">
  <img src="docs/assets/ui-anchor-preview.svg" alt="チャット表示と注入ペイロードのプレビュー" width="100%" />
</p>

---

## 3. 仕組み

<p align="center">
  <img src="docs/assets/architecture-flow.svg" alt="4段階の実行アーキテクチャ" width="100%" />
</p>

1. **通常時は完全ゼロオーバーヘッド**:
   - 新しい `CHECKPOINT (status="DONE")` がない通常ターンでは即座に `{}` を返し、コンテキスト肥大化や KV キャッシュ失効を防ぎます。
   - `PostToolUse` がファイル編集ツールで変更されたパスを `conversationId` 単位で静かに記録します。
2. **自動・手動コンパクションの確実な検知**:
   - `transcriptPath` の末尾 512 KB（必要時は全量）を走査して最新の `CHECKPOINT` `step_index` を取得し、手動 `/compact` 後でも漏れなく検知します。
3. **原文引き継ぎと切り詰め復元**:
   - `USER_INPUT` を抽出し、`truncated_fields` に `"content"` が含まれる場合は `transcript_full.jsonl` から完全な原文を復元、`<ADDITIONAL_METADATA>` を除去します。
   - **Turn #1** を必ず固定し、残り予算で新しい順に最大 `48,000` 文字 / `60` ターンを保持、さらに全ターンから強い制約表現を抽出します。
4. **ワンショット注入 + グローバルルール連携**:
   - 圧縮直後のターンで 1 度だけ `injectSteps[0].systemMessage` を注入し、`rules/codex-context-anchor.md` により推測編集を防いで再読込を促します。

---

## 4. クイックスタート

### Windows (PowerShell)

```powershell
git clone https://github.com/moonrzz/antigravity-codex-anchor.git
cd antigravity-codex-anchor
.\scripts\install.ps1
```

### macOS / Linux (Bash)

```bash
git clone https://github.com/moonrzz/antigravity-codex-anchor.git
cd antigravity-codex-anchor
chmod +x scripts/install.sh scripts/uninstall.sh
./scripts/install.sh
```

インストーラーは既存の `~/.gemini/config/hooks.json` を `hooks.json.pre-codex-anchor.bak` に自動バックアップし、既存フックを壊さずに `"codex-context-anchor"` を追加します。完了後、**Antigravity App / IDE を再起動（または新しい CLI セッションを開始）** してください。

---

## 5. 設定と技術的境界

### 主な調整定数 ([`hooks/codex_anchor.py`](hooks/codex_anchor.py))

| 定数 / 環境変数 | デフォルト | 説明 |
|---|---|---|
| `MAX_VERBATIM_CHARS` | `48_000` | 原文引き継ぎの最大文字数 |
| `MAX_VERBATIM_PROMPTS` | `60` | 原文保持する最大ユーザーターン数 |
| `MAX_FIRST_PROMPT_CHARS` | `4_000` | 固定された Turn #1 の最大文字数 |
| `MAX_PINNED_CONSTRAINTS` / `MAX_PINNED_CHARS` | `40` / `6_000` | 抽出されるハード制約の上限 |
| `MAX_MODIFIED_FILES` | `25` | 会話ごとの変更ファイル保持上限 |
| `CODEX_ANCHOR_STATE_DIR` | `hooks/anchor_state/` | 状態保存先を上書きする環境変数（テスト分離用） |

### 技術的境界について

- **同等再現できる部分（約 95%）**: ユーザー指示と禁止制約の原文引き継ぎ、圧縮直後の近接再アンカー、変更ファイルと成果物の参照維持、通常ターンでのキャッシュ非破壊。
- **プラットフォーム固有の制約**: OpenAI Codex の `ResponseItem::Compaction { encrypted_content }` は Responses API とモデル側の非公開潜在表現に依存するため、過去の巨大なツール出力の細部は、付属のグローバルルールを通じてファイル再読込で補完します。

---

## 6. 同期とアンインストール

ユニットテストの実行:

```bash
python -m unittest discover -s tests -v
```

アンインストール:

```powershell
# Windows (-PurgeState で anchor_state/ も削除)
.\scripts\uninstall.ps1
```

```bash
# macOS / Linux (--purge-state で anchor_state/ も削除)
./scripts/uninstall.sh
```

---

## ライセンス

MIT © 2026 [moonrzz](https://github.com/moonrzz)
