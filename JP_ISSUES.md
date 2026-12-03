# jp-custom 課題管理（GitHub Issues への移行前提）

2026-12-03 に GitHub フォーク（chemAkipe/last30days-skill）を作成し、全項目を
GitHub Issues へ移行済み。以後の課題管理の正本は Issues 側で、このファイルは
移行済みの一覧として残す。

基準点: 上流 ed7ec6752b766ea3eb62239b374900764e9b5453（v4.6.0系）
jp-custom のコミット: f89e8146（設計書）、c857bdca（日本語ソース v1 実装）

状態の凡例: open（未着手）/ doing（対応中）/ done（解消）/ wontfix（対応しない判断）

---

## JP-001 はてなブックマークの日本語クエリで取りこぼしが大きい

- GitHub Issue: [#1](https://github.com/chemAkipe/last30days-skill/issues/1)
- 優先度: 高 / 状態: open
- 症状: トピック「生成AIエージェント」の試験ランで、はてブの取得が1件のみだった（Qiita 10件、Zenn 5件）。
- 根拠: 2026-11-26 の試験ラン（--search qiita,zenn,hatenabookmark）のログ。
- 対処案: クエリを分割して複数回投げる、タグ検索（/search/tag）の併用、はてブ側の検索仕様（分かち書き・AND解釈）の確認から始める。

## JP-002 Zenn レーンがクエリ依存で 0 件になる

- GitHub Issue: [#2](https://github.com/chemAkipe/last30days-skill/issues/2)
- 優先度: 高 / 状態: open
- 症状: "Claude Code" では取得できた一方、プランナーが小文字化した "claude code" では 0 件になった。
- 根拠: 2026-11-26 の試験ラン2回（モジュール単体とエンジン経由）の比較。
- 対処案: `order` パラメータの使い分け、`next_page` を使ったページング、タイトル以外（本文冒頭等）での関連度判定の検討。

## JP-003 関連度フロア（0.25）の日本語キャリブレーション未実施

- GitHub Issue: [#3](https://github.com/chemAkipe/last30days-skill/issues/3)
- 優先度: 高 / 状態: open
- 症状: 値は dev.to（英語）からの流用。日本語は bigram の重なりが膨らみやすく、Qiita では16件中6件が足切りで落ちた。
- 根拠: 2026-11-26 の試験ランの prune ログ。
- 対処案: 日本語トピック数件で分布を取り、ソース別にフロアを見直す。

## JP-004 Qiita / Zenn はタイトルしか持たず、ブリーフの材料が痩せる

- GitHub Issue: [#4](https://github.com/chemAkipe/last30days-skill/issues/4)
- 優先度: 中 / 状態: open
- 症状: 両ソースとも item の text が空で、クラスタリングと引用材料がタイトル頼み。Qiita のコメント取得（dev.to にはある enrich 相当）も未実装。
- 対処案: Qiita は本文冒頭を text に入れる、コメント enrich を追加する。Zenn は本文取得の可否を確認する。

## JP-005 はてブの日付は「初回ブクマ日」で公開日ではない

- GitHub Issue: [#5](https://github.com/chemAkipe/last30days-skill/issues/5)
- 優先度: 中 / 状態: open
- 症状: `dc:date` の意味が他ソースと異なり、古い記事が新鮮に見える／息の長い記事が窓外に落ちる。
- 対処案: date_confidence を下げる、または metadata に日付の意味を明記して合成側へ伝える。

## JP-006 エンゲージメントの重みが日本の絶対数では効かない

- GitHub Issue: [#6](https://github.com/chemAkipe/last30days-skill/issues/6)
- 優先度: 中 / 状態: open
- 症状: (likes+stocks)/100 等の式は、日本の記事の小さい絶対数ではほぼ0に張り付き、順位が関連度頼みになる。
- 対処案: ソース別の分母見直し、または対数スケールの採用を検討する。

## JP-007 はてブ RSS パースの堅牢性

- GitHub Issue: [#7](https://github.com/chemAkipe/last30days-skill/issues/7)
- 優先度: 中 / 状態: open
- 症状: 外部 XML を素の ElementTree で読み、サイズ上限の明示がない。上流のセキュリティ姿勢と比べると弱い。
- 対処案: http 層の max_bytes を明示する、パース失敗時の扱いを現状のエラー表面化で固定する。

## JP-008 テスト不足（統合・モック）

- GitHub Issue: [#8](https://github.com/chemAkipe/last30days-skill/issues/8)
- 優先度: 中 / 状態: open
- 症状: 現在のテストは検索・変換の基本とレジストリ定数のみ。normalize と pipeline dispatch の統合テストがなく、モックモードでの3ソースの挙動は未検証。
- 対処案: 統合テストの追加、モック実行での確認。

## JP-009 上流マージ時の衝突面が広い

- GitHub Issue: [#9](https://github.com/chemAkipe/last30days-skill/issues/9)
- 優先度: 低 / 状態: open（運用で管理中）
- 症状: pipeline.py の7か所、normalize.py、doctor.py に手を入れており、上流更新のたびに衝突しやすい。
- 対処案: 週次監視 cron（last30days-upstream-watch）が衝突しそうなファイルの変更を先に報告する。取り込みは承認制・手作業。
- 実績: 2026-11-30 に初回取り込み（v4.6.0 → v4.8.1、マージコミット 9ffa7b14）。衝突は想定どおり5ファイル（pipeline / normalize / doctor / SKILL.md / CONFIGURATION.md）で発生し解消済み。上流が _ensure_devto_in_plan を汎用の _ensure_opt_in_source_in_plan へ置き換えていたため、jp-custom 側の _ensure_jp_sources_in_plan は廃止して上流の汎用関数へ寄せた（独自コードが減り、次回以降の衝突面は縮小）。

## JP-010 証拠表示のラベルに空白がない

- GitHub Issue: [#10](https://github.com/chemAkipe/last30days-skill/issues/10)
- 優先度: 低 / 状態: open
- 症状: `[3bookmarks]` のように単位前に空白がない（上流 render のラベル表に bookmarks が無いため）。
- 対処案: 上流側のラベル表に bookmarks を足すかは上流マージ方針と合わせて判断する。
