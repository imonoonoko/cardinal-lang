# Cardinal MOD アーキテクチャ仕様（SPEC）

ホスト組み込み用の検証コアの契約を記述する。判定規則は参照インタプリタ（言語本体）と同一の意味論に基づく。
本仕様の目的は、Cardinal の中核（発言・主張の検証→昇格、素材裏付け、経済整合、隔離）を
特定ゲームから切り離し、他ゲームへ MOD／プラグインとして組み込める形にすること。

## 1. 原則（docs/PHILOSOPHY.md の原則と対応）

MOD 化しても次の原則は不変とする。

1. **記憶の昇格**：会話・出来事（揮発）→ 構造化データとして登録（永続）→ 必要ならルール／システムとして実装（恒常）。発言は台詞で終わらず、検証を通ったものだけが世界の実体になる。
2. **経済が世界の物理学**：整合性は印象ではなく所持品・所持金・在庫の実データで機械的に判定する。素材は無から湧かない。製作は在庫を実際に消費する。
3. **推論は昇格の瞬間だけ**（コスト原則）：LLM 呼び出しは提案の生成・昇格の瞬間に限る。コアは LLM を一切呼ばない。検証・適用・再適用はコードだけで完結する。
4. **AI はランタイムではなく著者**（自律原則）：コアは著者ゲートとしてゲーム側へ埋め込む。世界は AI が居なくても回る。コアは常駐推論ではなく、提案が来た時にだけ判定する受動部品である。
5. **正準は Unison 側**（言語原則）：本家 Cardinal では検証ロジックの正本は Unison 側に置く。本 MOD の Python コア（`cardinal_core.py`）は、他ゲームへ埋め込むための移植鏡像であり、正本 sim（`sim/world.py` の `validate`／`validate_rule`、`sim/bridge.py` の適用プロトコル）と同一判定になることをテストで照合する。判定が食い違う場合は正本 sim／Unison 側を正とし、コア側を直す。

   なお、本リポジトリには正本 sim／Unison は同梱されない。公開側の参照実装は本家の `cardinal.py` と本フォルダの `cardinal_core.py` であり、以下 §4〜§6 の sim 参照は、開発tree側の正本との対応を示すものとして読む。照合テスト（次節の `test_core.py`）は開発tree側にある。

## 2. 層分離

```
[ゲーム固有部分（アダプタ）]                [Cardinal コア（ゲーム非依存）]
 描画・入力・ゲームループ                    cardinal_core.py（単体・標準ライブラリのみ）
 NPC の台詞・イベント発生源        提案JSON   レジストリ（内容ハッシュ登録）
 所持品・所持金・在庫の実データ  ────────►  検証ゲート（要素／ルール）
 LLM 提案者（任意・差し替え可）             昇格プロトコル（多パス確定・隔離・復活）
 状態の保存先（セーブ形式）                 素材消費の計算
```

- **コア**はゲームの描画・入力・セーブ形式を知らない。入力は「提案（JSON 互換 dict）」と「NPC テーブル（dict）」だけであり、出力は「判定結果（受理／重複／隔離＋理由）」と「登録済み要素・ルール・隔離リスト」である。
- **アダプタ**はゲームごとに実装する薄い層で、ゲーム内の出来事を提案 JSON へ変換し、コアの判定結果をゲーム内へ反映する。

## 3. アダプタ契約（ゲーム側が実装するインターフェース）

ゲーム側は次を提供する。コアはこれ以外をゲームに要求しない。

### 3.1 NPC テーブル（必須）

職業・所持金・在庫を持つ経済主体の表。形式は正本 sim の `world_state.json` の `npcs` と同一：

```json
{
  "goron": {"profession": "blacksmith", "money": 120, "inventory": {"mithril-ore": 1, "oak": 0}},
  "milla": {"profession": "baker",     "money": 60,  "inventory": {"wheat": 2}}
}
```

- `profession`（文字列）：主張の職業照合に使う。発言者の自己申告は信用せず、この表の値で判定する。
- `money`（整数）：コアは読み取りのみ（売買そのものはゲーム側の役目）。
- `inventory`（素材名→個数の dict）：主張の素材裏付け照合に使う。**昇格が成立すると、コアは製作者の `inventory` から素材を実際に差し引く**（製作は在庫を消費する）。ゲーム側はこの変更を自ゲームの在庫表示・セーブへ反映すること。共有 dict を渡せばコアが直接書き換え、コピーを渡す場合は判定結果に含まれる消費内容をゲーム側で適用する。

### 3.2 レジストリ永続化（必須）

コアが保持する登録済み要素・ルール・隔離リストを、ゲームのセーブタイミングで保存／復元できること。形式は第5節の状態 JSON 形式に従う。保存・復元の手段（ファイル、セーブデータ埋め込み等）はゲーム側の自由であり、コアは関与しない。

### 3.3 イベントフック（任意）

ゲーム側が演出・ログ・実績等に使える通知。コアは次のタイミングでフックを呼ぶ（未登録なら何もしない）：

- `on_promoted(element)`：要素が検証を通り登録された直後。
- `on_rule_promoted(rule)`：ルールが登録された直後。
- `on_quarantined(proposal, reasons)`：提案が全パスで通らず隔離された時。理由は文字列リスト。
- `on_duplicate(proposal)`：既登録（または隔離済み）と同一内容で、登録も隔離もされなかった時。
- `on_revived(entry)`：隔離エントリが再判定を通り登録へ戻った時。

### 3.4 提案の発生源（ゲーム側の自由）

提案はどこから来てもよい：NPC の発言、プレイヤーの宣言、ゲーム内イベント、LLM 生成、スクリプト定義。コアは発生源を区別しない（`origin` は自己申告ラベルとして記録されるだけであり、判定の根拠にはしない。素材消費の要否は origin ではなく `maker` の有無で決まる。これは正本 sim の実態どおり）。

## 4. イベントプロトコル

### 4.1 提案の形式（正本 `sim/bridge.py: proposal_to_element` の実態）

提案は JSON 互換 dict で、`type` により3種ある。

要素提案：

```json
{"type": "element", "kind": "item", "name": "iron-sword",
 "power": 20, "cost": 10, "refs": [], "origin": "proposal",
 "params": {"任意の追加パラメータ": "..."}}
```

- `power`／`cost` は省略時 0。`params` があればそのまま要素の `params` へマージされる（`power`／`cost` キーを含めばそちらが優先）。
- `origin` 省略時は `"proposal"`。

発言由来の主張（claim）：

```json
{"type": "claim", "speaker": "goron", "materials": ["mithril-ore"],
 "utterance": "ミスリルの短剣を作ったぜ！",
 "element": {"kind": "item", "name": "mithril-dagger", "power": 35, "cost": 40, "refs": ["iron-sword"]}}
```

- コア内部で要素へ変換される際、`origin` は `"npc_utterance"` 固定、`params.maker` に `speaker`、`params.materials` に `materials` が埋め込まれる。`speaker` の職業は NPC テーブルの値で照合する（提案側の自己申告フィールドは信用しない）。
- `speaker` 欠落は `malformed: claim missing speaker` として棄却される。

ルール提案：

```json
{"type": "rule", "pattern_id": "P3", "subject": "iron-sword", "count": 4,
 "evidence": ["double-slash-754", "mithril-blade-4", "mithril-dagger-9", "slash"],
 "proposed_rule": {"scope": "iron-sword", "statement": "iron-sword は 4 件の 要素からの参照 に現れる。この反復をルールとして明示するかはゲートで判定する。"},
 "origin": "pattern_detector"}
```

- パターンは P1（登録済み要素の素材利用）／P2（同一製作者・種別の登録）／P3（要素からの参照）の3種。P4（隔離理由）は観測専用であり世界のルールにはならない（`not-a-world-rule` で棄却）。
- `statement` は固定テンプレート「{subject} は {count} 件の {パターン文脈} に現れる。この反復をルールとして明示するかはゲートで判定する。」から再生成した文と完全一致しなければならない（自由文のルール注入を防ぐ）。

### 4.2 処理の流れ（propose → validate → promote / duplicate / quarantine）

正本 `sim/bridge.py: apply_proposals` の実態どおり：

1. **変換**：提案を要素へ変換する。構造的に不正なら、その理由1件で棄却候補になる。
2. **重複の先行判定**：内容ハッシュまたは名前が既登録なら `duplicate`（登録も隔離もしない）。
3. **検証**：第6節の検証パイプラインを通す。通過すれば即時登録（**promote**）。要素の場合は製作者の在庫から素材を消費する。
4. **多パス確定（fixpoint）**：バッチ投入では、失敗した提案を後回しにして残りを先に処理し、進捗がある限り失敗分を再試行する（提案同士が参照し合う場合の順序非依存を取り込むため）。1パスも進捗が無くなった時点で残った提案が最終棄却になる。
5. **隔離（quarantine）**：最終棄却分は削除せず、理由つきで隔離リストへ保全する。既に同一内容が隔離済みなら `duplicate` として扱い二重に積まない。
6. **復活（revive）**：世界状態が変わった後（例：製作者が素材を入手した後）に隔離エントリを再判定できる。通過すれば素材消費込みで登録へ戻り隔離から除かれる。通らなければ理由を最新化して隔離に残す（削除しない）。既登録と同一になっていた場合は登録せず隔離からだけ除く（`duplicate`）。

結果ステータスは `accepted`／`duplicate`／`quarantined`（復活時は `revived`／`kept`／`duplicate`）。

## 5. 状態 JSON 形式

正本 `sim/world_state.json` の実態。MOD ではこのうちコアが関与する部分を抜き出して使う。

```json
{
  "elements": [
    {"hash": "<sha256>", "kind": "item", "name": "iron-sword",
     "origin": "seed", "params": {"cost": 10, "power": 20}, "refs": []}
  ],
  "npcs":   { "goron": {"profession": "blacksmith", "money": 120, "inventory": {"oak": 1}} },
  "rules":  [
    {"pattern_id": "P3", "subject": "iron-sword", "count": 4,
     "evidence": ["double-slash-754", "mithril-blade-4", "mithril-dagger-9", "slash"],
     "proposed_rule": {"scope": "iron-sword", "statement": "…"},
     "origin": "pattern_detector"}
  ],
  "player": {"hp": 100, "money": 200, "equipped": "iron-sword", "quests_done": 0, "wins": 0},
  "relationships": [ {"tick": 0, "type": "trade", "from": "…", "to": "…", "item": "…", "count": 1, "price": 0} ],
  "ledger": {"minted": 0, "burned": 0},
  "ticks": 0,
  "state_hash": "<sha256>"
}
```

- 要素（element）：`kind`／`name`／`params`（`power`・`cost` は必須キー扱い、その他は任意）／`refs`（参照先要素名のリスト）／`origin`／`hash`。
- 内容ハッシュ：`{kind, name, params, refs（ソート済み）, origin}` をキーソート＋区切り固定（`,` と `:`）の JSON に正規化し UTF-8 で sha256 を取る（`ensure_ascii=False`）。同一内容は同一ハッシュになり、重複登録の判定に使う。
- `player`／`relationships`／`ledger`／`ticks`／`state_hash` は本家 sim のゲーム側状態であり、MOD コアの必須要件ではない（ゲーム側が同等のものを自前で持つ）。コアが必須とするのは `elements`／`npcs`／`rules` と隔離リストである。

隔離リスト（正本 `sim/quarantine.json` の実態）：

```json
[
  {"proposal": { "...": "元の提案そのもの" },
   "reasons": ["maker-lacks-material: goron has no dragon-scale"],
   "status": "quarantined", "world_tick": 0}
]
```

## 6. 検証パイプライン

判定は「理由文字列のリスト」を返し、空リストが合格である。理由文字列は正本 sim と完全一致させる（ゲーム側が理由で分岐・表示できるよう、観測可能な契約とする）。

### 6.1 要素ゲート（正本 `sim/world.py: validate`）

構造検証（いずれも `malformed:` 始まり）：

- 要素が dict でない／必須キー（`kind`・`name`・`refs`・`origin`）欠落。
- `origin` が文字列でない。
- 名前が空、または許可文字 `[A-Za-z0-9_-]` のみで構成されない（正規表現の完全一致。空白・改行・記号は区切り前提の表示や subject 分割を壊すため不可）。
- `kind` が既知の種別でない。種別とパワーバジェット：item 50／skill 80／quest 30／monster 100。
- `params` が dict でない。
- `power`／`cost` が非負整数でない（bool は整数として扱わない。Unison 側の Nat で表現不能な値を弾くため）。
- `refs` が文字列のリストでない。

値域検証：

- `over-budget`：`power` が種別バジェットを超過。
- `over-cost`：`cost` が上限 **100** を超過。

整合検証：

- `duplicate-hash`：内容ハッシュが既登録と一致。
- `duplicate-name`：同名が既登録。
- `missing-ref`：`refs` の参照先がレジストリに実在しない。

主張の整合検証（NPC テーブルが与えられ、かつ `origin == "npc_utterance"` または `params` に `maker`／`materials` のいずれかがある場合のみ）：

- `malformed: invalid maker`：`maker` が文字列でない。
- `malformed: materials must be a list of strings`：`materials` が文字列のリストでない。
- `no-materials`：**item の主張で素材が空**（かつ素材消費済みフラグが立っていない）場合に棄却する。経済が物理学である以上、素材ゼロの製作主張を検証ゼロで通さない。**対象は item のみであり、クエスト（kind=quest）は素材なしでもこの棄却を受けない**（クエストは素材を消費しない。正本の判定は `kind == "item"` の場合のみ発火する）。
- `unknown-maker`：製作者が NPC テーブルに居ない。
- `maker-not-blacksmith`：item の製作者が鍛冶屋（blacksmith）でない。例外として、パン屋（baker）は `params.category == "food"` の item のみ製作できる。
- `maker-lacks-material`：必要素材の個数（重複を数える）が製作者の在庫を上回る。

素材消費済みフラグ（`materials_consumed=True`）が立つ場合は、`no-materials` と `maker-lacks-material` を判定せず、登録時の二重消費も行わない（消費が外部で完了済みの主張を後から登録する経路）。

### 6.2 ルールゲート（正本 `sim/world.py: validate_rule`）

候補の自己申告（count／evidence／statement）は信用せず、世界状態から再計算して照合する。

- 構造：`pattern_id` が P1〜P4 のいずれかでない／P4 である（`not-a-world-rule`）／`subject` が文字列でない・空／`evidence` が空または文字列でない要素を含む／`count` が整数でない（bool 不可）／`proposed_rule` が dict でない。
- `missing-evidence`：evidence の要素がレジストリに実在しない。
- `duplicate-evidence`：**evidence 内の重複は棄却**する（同じ証拠の水増しを防ぐ）。
- `count-mismatch`：`count` が evidence の相異なる件数と一致しない。
- `below-threshold`：相異なる証拠が基本閾値 **2** 件未満。
- `significance-below-threshold`（有意性ガード）：`subject` が数字サフィックス付きセグメント（末尾が `-\d+`）の場合、その反復は偶然の一致とみなし、相異なる証拠が **5 件以上**なければ棄却する。対象は P1 の subject、P3 の subject、P2 では subject の `/` より前（製作者セグメント）。基本概念（数字サフィックスなし）は閾値2のまま。
- `pattern-mismatch`：パターンをレジストリから再計算した証拠集合と一致しない（復元モードでは部分集合を許す）。
  - P1：`params.materials` に subject を含む要素。
  - P2：`params.maker` が subject の製作者部と一致し、`kind` が種別部と一致する要素。
  - P3：`refs` に subject を含む要素。
- `scope-mismatch`：`proposed_rule.scope` が subject と一致しない。
- `statement-mismatch`：`proposed_rule.statement` が固定テンプレート再生成文と一致しない。
- `duplicate-rule`：同一 pattern_id＋subject のルールが登録済み。

### 6.3 判定の決定性

同じレジストリ・同じ NPC テーブル・同じ提案からは、常に同じ理由リスト（同じ順序）が返る。生成器側の乱数はコアの関心事ではない（決定性はゲーム側のシード管理で担保するのが正本の方針）。

## 7. コアモジュールの構成（第2歩の成果物）

`host-examples/mod/cardinal_core.py`（本フォルダ）：標準ライブラリのみ・sim から import しない自己完結モジュール。

- 定数：`BUDGETS`、`COST_CAP`（100）、`RULE_THRESHOLD`（2）、`SIGNIFICANCE_THRESHOLD_P3_INSTANCE`（5）、`RULE_CONTEXT`。
- 関数：`content_hash`、`make_element`、`name_error`、`rule_statement`、`validate_element`（正本 `validate` 相当）、`validate_rule`、`proposal_to_element`。
- クラス：`Registry`（by_name／hashes／register）、`CardinalCore`（registry・npcs・rules・quarantine を保持し、`apply_proposals`（多パス確定つき）と `revive_quarantined` を提供する。正本 `bridge.apply_proposals`／`revive_quarantined` と同一のステータス・理由を返す。出力への print は行わず結果 dict で返す）。

`test_core.py`（開発tree側にあり、本リポジトリには同梱されない）：正本 sim の `validate`／`validate_rule`／`apply_proposals` と同一入力で同一判定（受理可否＋理由リスト＋ステータス）になることを照合するテスト。本フォルダに同梱される実行可能なデモは `demo_space.py`。

## 8. MOD 導入手順（想定）

1. ゲーム側に `cardinal_core.py` を1ファイル配置する（依存なし）。
2. ゲームの NPC 定義を第3.1節の表形式へ写す。
3. NPC の発言・出来事の発生箇所で提案 JSON を組み立て、コアの `apply_proposals` へ渡す。
4. 判定結果に応じてゲーム内へ反映する（登録された要素を使えるようにする／隔離は「言っただけ」として演出する等）。
5. セーブ時に要素・ルール・隔離を第5節の形式で保存する。

別ジャンルデモでの実証は本仕様の範囲外とする。
