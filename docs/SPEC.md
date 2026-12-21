# Cardinal 言語仕様 SPEC v10.0

**AIが運営し続ける世界のための言語。**（キャッチフレーズ、2026-12-06 決定）

位置づけ：Cardinal は「AIが運営者（マスター）である世界」を前提にした専用言語。ゲームはその応用の一つであり、対象はAIが運営し続ける世界一般（シミュレーション、仮想空間、コミュニティ等）に広がる。SAOのカーディナル・システムの再現を掲げ、AIが法の内側で常駐のマスターであり続ける言語とする（詳細は PHILOSOPHY.md の2026-12-06決定）。
著者（AI／人間）は Cardinal で世界と物語を書き、実行時ランタイムは検証と昇格だけを行う。
LLM 呼び出しは著者時間にのみ存在し、実行時ループからは型レベルで到達できない。

## 1. 中核原則の言語化（6項目）

### 1.1 提案（propose）：発言・主張は一級の値であり、事実ではない
- `propose <expr> by <actor> as <id>` は `Proposal<T>` 型の値を生む。
- 提案の対象には一般式を使える。値と評価規則は §4.8 を参照。
- `Proposal<T>` は世界の事実（`Fact<T>`）へ暗黙変換できない。変換は `promote` 経由のみ。
- 例：NPCの発言、プレイヤーの主張、クエスト提案はすべてまず Proposal になる。

### 1.2 昇格（promote）：証拠と閾値が構文に組み込まれる
- `promote <proposal> when evidence >= <threshold> with <proof...>` が唯一の Fact 化経路。
- 証拠は `Evidence` 型の蓄積（素材の実在、第三者の裏付け、イベントログ参照）でなければならない。
- 閾値未満の promote はコンパイル時ではなく検証時に loud に失敗する（silent に通さない）。

### 1.3 資源は保存型（線形型）：経済が物理学
- 資源型 `Resource` は線形型：複製・暗黙の破棄ができない。生成は `mint` ではなく
  宣言部で定義したレシピによる変換（`forge <recipe> by <actor>`、§4.22）でのみ書ける。
- 素材裏付けのないアイテム・通貨の生成は実行前の型検査で `unbacked-forge` として拒否する。実行時にも在庫を照合する。借用は §4.2 の規則に従って静的に検査する。
- 資源の移動・消滅・新規生成は §4.22 の transfer／discard／draw（源泉予算内）だけが正規経路であり、amend 内の hold は `hold-in-amend:` で拒否する。

### 1.4 著者時間と実行時間の分離
- `author { ... }` ブロックと author 宣言付き手続きの本文だけが LLM 呼び出し（`narrate`、`invent` 等）を含む効果を持てる。
- 実行時文脈での narrate／invent は型エラー `author-effect-in-runtime` になる。tick と amend の本文も実行時の文脈に属する。
- 生成時の呼び出しと証拠による昇格の関係は §4.9 を参照。

### 1.5 決定性
- `rng(seed)` はシード付き乱数の唯一の源で、種ごとに独立した決定的な列を持つ（§4.10）。時刻・環境への暗黙アクセスは無い。
- 全ての状態変化は `log` プリミティブでイベントログへ記録され、再生可能でなければならない。

### 1.6 隔離（quarantine）と出所（provenance）
- 検証に失敗した Proposal は `quarantine` へ送られる構文があり、黙って捨てられない。
- 提案と借用中の資源の出所は `origin of <ident>` で読める（§4.11）。

## 2. 文法（EBNF）

構文解析は文と式の形を決め、型検査は配置・名前・型・効果を検査する。例えば裸の `hold` と `narrate` はどちらも文として解析できる。型検査まで通る配置は §2.3 に示す。amend の試行時に行う検証は §6 に従う。

### 2.1 字句

| 種別 | 正規表現 | 読み方 |
|---|---|---|
| IDENT | `[A-Za-z_](?:[A-Za-z0-9_]\|-[A-Za-z_])*` | 大文字小文字を区別する。ハイフンは直後が英字または `_` の場合だけ名前に含める。 |
| NUM | `[0-9]+` | 十進の非負整数。符号は別トークン。小数リテラルはない。 |
| STRING | `"(?:[^"\\]\|\\[\s\S])*"` | 二重引用符。改行も内容に含む。バックスラッシュは次の1文字と組になる。式で値に変換するときは CR・LF を保存し、JSON のエスケープを解釈する。 |
| 空白・コメント | `\s+`、`//[^\r\n]*` | ともに読み飛ばす。改行をまたぐ文、同一行の連続した文を許す。 |

`my-count-1` は名前 `my-count`、減算記号、整数 `1` に分かれる。`x-val-y-val` は単一の名前になるため、名前同士の減算は `x-val - y-val` と書く。

導出句の `:-` は1トークン。比較記号 `>= <= == !=` は2文字で1トークン。単独記号は `{ } ( ) [ ] , # + - * / % < >`。残る文字はその文字自身を種別とする1文字トークンになり、これにより `=`、`:`、version の `.` も読める。閉じない二重引用符は字句エラー。未知文字を文頭に置くと `unknown statement` となる。セミコロンによる区切り、単引用符文字列、ブロックコメントはない。最後に EOF を置く。

### 2.2 生成規則

引用符は端末、角括弧は省略可、波括弧は0回以上の反復を表す。ident・integer・string はそれぞれ IDENT・NUM・STRING を1個消費する。

    program        := { stmt } EOF
    block          := "{" { stmt } "}"
    stmt           := version_decl | limits_decl | requires_decl | module_decl | import_stmt | export_decl
                    | declaration | setup_block | hold_stmt | opposes_decl | propose_stmt
                    | invent_stmt | promote_stmt | revive_stmt | retract_stmt | quarantine_stmt
                    | forge_stmt | transfer_stmt | discard_stmt | draw_stmt | enact_stmt
                    | log_stmt | narrate_stmt | author_block | tick_block | repeat_stmt
                    | emit_stmt | on_decl | if_stmt | view_stmt | let_stmt | call_stmt | amend_block
    declaration    := world_decl | actor_decl | rule_decl | recipe_decl | worth_decl
                    | source_decl | gate_decl | proc_def | func_def | type_decl
    version_decl   := "version" integer "." integer
    requires_decl  := "requires" capability_name { "," capability_name }
    capability_name := "generation" | "witnesses" | "events" | "backing"
    limits_decl    := "limits" "{" [ limit { "," limit } ] "}"
    limit          := ident ":" expr
    module_decl    := "module" ident
    import_stmt    := "import" ident [ "(" ident { "," ident } ")" ]
    export_decl    := "export" declaration
    world_decl     := "world" ident
    actor_decl     := "actor" ident
    rule_decl      := "rule" ident string [ derive_block ]
    derive_block   := "{" derive_clause { derive_clause } "}"
    derive_clause  := relation_atom ":-" clause_body
    clause_body    := clause_item { "," clause_item }
    clause_item    := [ "not" ] relation_atom | guard_expr
    guard_expr     := expr
    relation_atom  := ident "(" [ atom_arg { "," atom_arg } ] ")"
    atom_arg       := ident | "_" | integer | "-" integer | string | "true" | "false"
    recipe_decl    := "recipe" ident "consumes" resource_list "produces" resource_list
    worth_decl     := "worth" ident "=" positive_integer
    source_decl    := "source" ident "budget" positive_integer
    gate_decl      := "gate" "threshold" positive_integer
    positive_integer := integer                      (* 数値 > 0。先行ゼロ可 *)
    proc_def       := "proc" ident "(" [ param { "," param } ] ")" [ "author" | effects_clause ] block
    effects_clause := "effects" "{" [ effect_name { "," effect_name } ] "}"
    effect_name    := "author" | "forge" | "propose" | "promote" | "rng"
    func_def       := "func" ident "(" [ param { "," param } ] ")" ":" value_type "=" expr
    param          := ident ":" value_type
    type_decl      := "type" ident "=" variant { "|" variant }
    variant        := ident [ "(" field { "," field } ")" ]
    field          := ident ":" value_type
    value_type     := scalar | type_name | "list" "[" (scalar | type_name) "]"
    type_name      := ident
    scalar         := "int" | "bool" | "str"
    setup_block    := "setup" block
    hold_stmt      := "hold" ident ident required_count
    required_count := fused_count | "x" count_digits
    fused_count    := IDENT                          (* 全体が x[1-9][0-9]* *)
    count_digits   := NUM                            (* 全体が [1-9][0-9]* *)
    resource_list  := recipe_resource { "," recipe_resource }
    recipe_resource:= ident [ required_count ]
    resource       := ident [ fused_count ]
    opposes_decl   := "opposes" expr "," expr
    propose_stmt   := "propose" expr "by" ident "as" proposal_id
    proposal_id    := ident [ "[" expr "]" ]
    invent_stmt    := "invent" expr "by" ident "as" proposal_id
    promote_stmt   := "promote" evidence_clause
    revive_stmt    := "revive" evidence_clause
    retract_stmt   := "retract" evidence_clause
    evidence_clause:= ident "when" "evidence" [ ">=" expr ] "with" proof_list
    proof_list     := proof { "," proof }
    proof          := ("backing" | "material" | "witness") "(" ident ")" | "log_ref" "(" "#" ident ")"
    quarantine_stmt:= "quarantine" ident "because" string
    forge_stmt     := "forge" ident "by" ident
    transfer_stmt  := "transfer" resource "from" ident "to" ident
    discard_stmt   := "discard" resource "by" ident
    draw_stmt      := "draw" resource "from" "source" "by" ident
    enact_stmt     := "enact" ident
    log_stmt       := "log" string
    narrate_stmt   := "narrate" string
    author_block   := "author" block
    tick_block     := "tick" [ expr ] block
    repeat_stmt    := "repeat" expr [ "as" ident ] block
    emit_stmt      := "emit" ident
    on_decl        := "on" ident block
    if_stmt        := "if" expr block [ "else" ( block | if_stmt ) ]
    view_stmt      := "view" ident ident "as" ident "in" block
    let_stmt       := "let" ident "=" expr
    call_stmt      := "call" ident "(" [ expr { "," expr } ] ")"
    amend_block    := "amend" ident "layer" layer "by" ident "origin" ("user" | "ai") [ "with" proof_list ] block
    layer          := "L0" | "L1" | "L2" | "L3"
    expr           := and_expr { "or" and_expr }
    and_expr       := not_expr { "and" not_expr }
    not_expr       := "not" not_expr | comparison
    comparison     := additive [ ("==" | "!=" | "<" | "<=" | ">" | ">=") additive ]
    additive       := multiplicative { ("+" | "-") multiplicative }
    multiplicative := unary { ("*" | "/" | "%") unary }
    unary          := "-" unary | postfix
    postfix        := atom { "[" expr "]" | "." ident }
    atom           := integer | string | "(" expr ")" | "[" [ expr { "," expr } ] "]"
                    | ("origin" | "status") "of" ident | "rng" "(" expr ")" | "len" "(" expr ")"
                    | "count" "(" ident "," ident ")" | ident "(" string ")" | apply | combinator | "true" | "false" | ident
                    | construction | match_expr | "listof" ident
    construction   := ident "(" named_arg { "," named_arg } ")"
    named_arg      := ident ":" expr
    match_expr     := "match" expr "{" arm { "," arm } "}"
    arm            := pattern "=>" expr
    pattern        := "_" | integer | "-" integer | string | "true" | "false"
                    | ident [ "(" [ pattern { "," pattern } ] ")" ]

    apply          := ident "(" [ expr { "," expr } ] ")"
    combinator     := ("map" | "filter") "(" expr "," ident ")"
                    | "fold" "(" expr "," expr "," ident ")" | ("sum" | "max") "(" expr ")"

- version・worth・source・gate の末尾の NUM に続けられるのは EOF、閉じ波括弧、または and／or 以外の IDENT。version の成分は先行ゼロを取り除いて比較する。limits の値は構文上は式で、型検査では既知の制限キーと、正の整数を表す単一の NUM を要求する。
- 個数は `hold sam ore x3` と `hold sam ore x 3` の両形がある。recipe も両形を受理する。transfer・discard・draw の個数は融合形のみ。省略可能な個数の既定値は1。
- 回数つき `tick n { … }` の AST は `repeat n { tick { … } }`。amend の本文以下には、ブロックを介しても別の amend を書けない。
- 原子の名前に続く `of` は origin／status のときだけ消費する。括弧つきの rng は常に式1個、len は引数が単一の STRING トークンなら従来の汎用呼出し、それ以外は式1個。count は先頭引数が IDENT なら識別子2個、それ以外では単一 STRING の汎用呼出しを優先する。残る括弧つきの名前は combinator の綴りなら特殊形式、それ以外は apply。裸の true／false は真偽値、not は not_expr の先頭で単項演算子となる。and／or は中置位置で演算子、原子位置では名前となる。添字は連鎖でき、負の式も構文上は添字になる。型と範囲は §4.26 に従う。

### 2.3 配置（構文解析＋型検査）

○ はその位置で受理される例があること、× は配置による棄却を示す。列は直接の親を表し、if はトップレベル直下の場合。内側の if は外側の実行文脈を引き継ぐ。module は import で読み込むソース、proc は呼び出して本文も検査した結果。amend 列は外側のプログラムの型検査時点であり、試行・昇格の結果は §6 で定める。

| 文 | トップレベル | setup | author | tick | view | if | repeat | on | proc | amend 本文 | module |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `version` | ○ | × | × | × | × | × | × | × | × | × | × |
| `limits` | ○ | × | × | × | × | × | × | × | × | × | × |
| `requires` | ○ | × | × | × | × | × | × | × | × | × | × |
| `module` | × | × | × | × | × | × | × | × | × | × | ○ |
| `import` | ○ | × | × | × | × | × | × | × | × | × | ○ |
| `export` | ○ | × | × | × | × | ○ | × | × | × | ○ | ○ |
| `world` | ○ | × | × | × | × | ○ | × | × | × | ○ | ○ |
| `actor` | ○ | × | × | × | × | ○ | × | × | × | ○ | ○ |
| `rule` | ○ | × | × | × | × | ○ | × | × | × | ○ | ○ |
| `recipe` | ○ | × | × | × | × | × | × | × | × | ○ | ○ |
| `worth` | ○ | × | × | × | × | × | × | × | × | ○ | ○ |
| `source` | ○ | × | × | × | × | × | × | × | × | ○ | ○ |
| `gate` | ○ | × | × | × | × | × | × | × | × | ○ | ○ |
| `type`（§4.30） | ○ | × | × | × | × | ○ | × | × | × | ○ | ○ |
| `func` | ○ | × | × | × | × | ○ | × | × | × | ○ | ○ |
| `proc` | ○ | × | × | × | × | × | × | × | × | ○ | ○ |
| `setup` | ○ | × | × | × | × | ○ | × | × | × | ○ | ○ |
| `hold` | × | ○ | × | × | × | × | × | × | × | ○ | × |
| `opposes` | ○ | × | × | × | × | × | × | × | × | ○ | ○ |
| `propose` | ○ | × | × | ○ | ○ | ○ | ○ | ○ | ○ | ○ | × |
| `invent` | × | × | ○ | × | × | × | × | × | ○ | ○ | × |
| `promote` | ○ | × | × | ○ | ○ | ○ | ○ | ○ | ○ | ○ | × |
| `revive` | ○ | × | × | ○ | ○ | ○ | ○ | ○ | ○ | ○ | × |
| `retract` | ○ | × | × | ○ | ○ | ○ | ○ | ○ | ○ | ○ | × |
| `quarantine` | ○ | × | × | ○ | ○ | ○ | ○ | ○ | ○ | ○ | × |
| `forge` | ○ | × | × | ○ | × | ○ | ○ | ○ | ○ | ○ | × |
| `transfer` | ○ | × | × | ○ | × | ○ | ○ | ○ | ○ | ○ | × |
| `discard` | ○ | × | × | ○ | × | ○ | ○ | ○ | ○ | ○ | × |
| `draw` | ○ | × | × | ○ | × | ○ | ○ | ○ | ○ | ○ | × |
| `enact` | ○ | × | × | ○ | ○ | ○ | ○ | ○ | ○ | ○ | × |
| `log` | ○ | × | × | ○ | ○ | ○ | ○ | ○ | ○ | ○ | × |
| `narrate` | × | × | ○ | × | × | × | × | × | ○ | ○ | × |
| `author` | ○ | × | × | × | × | ○ | × | × | × | ○ | × |
| `tick` | ○ | × | × | ○ | ○ | ○ | ○ | ○ | ○ | ○ | × |
| `repeat` | ○ | × | × | ○ | ○ | ○ | ○ | ○ | ○ | ○ | × |
| `emit` | ○ | × | × | ○ | ○ | ○ | ○ | ○ | ○ | ○ | × |
| `on` | ○ | × | × | × | × | × | × | × | × | × | × |
| `if` | ○ | × | × | ○ | ○ | ○ | ○ | ○ | ○ | ○ | × |
| `view` | ○ | × | × | ○ | ○ | ○ | ○ | ○ | ○ | ○ | × |
| `let` | ○ | × | × | ○ | ○ | ○ | ○ | ○ | ○ | ○ | × |
| `call` | ○ | × | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | × |
| `amend` | ○ | × | × | ○ | × | ○ | ○ | × | × | × | × |

- version は主プログラム先頭に1回、module はモジュール先頭に読み込み名と同名で置ける。limits は主プログラムに1回。setup は検査対象の文列の先頭に置く（宣言の収集と先行する on の扱いは §4 参照）。その本文は hold のみ。
- export は対象の宣言と同じ配置条件を持ち、独立の AST 種別を作らない。if 内では world・actor・rule の配置が外側の program 文脈を引き継ぐ。proc の effects 句は引数列の直後に置く。著者効果には author 標識または author を含む句と author 文脈からの呼出しが必要。view の借用中は手続き経由も資源変更を制限する。
- amend の本文検査の多くは試行まで遅延するため、例えば裸の hold も外側の型検査を通る。author は L1・L2 の本文ではこの段階で拒否される。

本体つき rule の配置は rule 行に従う。

### 2.4 文脈キーワードと予約パターン

予約語は無い。以下の綴りはすべて IDENT であり、文法が名前を要求する位置では識別子として使える。例えば `actor tick`、`actor promote`、`rule if "s"`、`let count = 1`、`actor true`、素材名 and、`proc log() {}` は受理される。

| 綴り | キーワードとして使う位置 | 識別子として使える位置 |
|---|---|---|
| `match` | 式の原子位置（§4.30） | 宣言名・裸の参照など |
| `effects` | proc の引数列直後 | 宣言名など |
| `requires` | 主プログラムの文頭 | 宣言名など |
| `version` `limits` `module` `import` `export` | 版・制限・モジュール指示の文頭 | 宣言名など |
| `world` `actor` `rule` `recipe` `worth` `gate` `proc` `func` `type` `opposes` | 宣言の文頭 | 宣言名など |
| `source` | 宣言の文頭、draw の from の直後 | 宣言名など |
| `setup` `hold` `propose` `invent` `promote` `revive` `retract` `quarantine` `forge` `transfer` `discard` `draw` `enact` | 各文の先頭 | 宣言名など |
| `log` `narrate` `tick` `repeat` `emit` `on` `view` `let` `call` `amend` | 各文の先頭 | 宣言名など |
| `if` `else` | 分岐の開始、後続分岐 | 宣言名など |
| `author` | ブロックの先頭、proc の後置標識 | 宣言名など |
| `by` `as` `in` `from` `to` | 主体・別名・view 本文・資源の移動元と移動先の導入 | 宣言名・素材名など |
| `when` `evidence` `with` `because` | 証拠条件、証拠列、隔離理由の導入 | 宣言名など |
| `listof` | 関係を列に変換する式の先頭 | 識別子 |
| `consumes` `produces` `budget` `threshold` `x` | recipe・source・gate の句、hold・recipe の分離形個数 | 宣言名・素材名など |
| `layer` `L0` `L1` `L2` `L3` `user` `ai` | amend の層指定と発案元 | 宣言名など |
| `origin` `status` `of` | amend の origin、式の origin of／status of | 宣言名など |
| `count` `rng` `len` `map` `filter` `fold` `sum` `max` | 式の呼出し（§2.2 の振り分け） | 宣言名・裸の参照など |
| `true` `false` `and` `or` `not` | 真偽リテラル、論理演算子 | 宣言名など。式位置は §2.2 に従う |
| `backing` `material` `witness` `log_ref` | proof の先頭 | 宣言名など |
| `int` `bool` `str` `list` | proc・func の型注釈 | 宣言名など |
| `line<N>`（予約パターン） | `line[0-9]+` に完全一致する内部イベント名。emit／on は reserved-event:。外部イベントとして登録しても log_ref の証拠から除外する | actor line3 などの宣言名 |

## 3. 既存シナリオの Cardinal 表現（照合対象、第2歩で同一結果を検証する）

### 3.1 ピップの主張棄却
    propose claim("mithril-blade exists") by pip as c1
    promote c1 when evidence >= 1 with backing(c1)   // 裏付けなし -> 検証失敗
    quarantine c1 because "no material backing"

### 3.2 ゴロンの素材裏付け鍛冶
    recipe make-mithril-blade consumes mithril-ore x1 produces mithril-blade
    forge make-mithril-blade by goron
    // mithril-ore を所持していない場合、この文は型検査で書けない

### 3.3 クエスト昇格
    propose quest("deliver wheat") by tom as q1
    promote q1 when evidence >= 2 with witness(milla), log_ref(#event42)

### 3.4 ユイの隔離と復活（2026-12-05 追加、オノコ承認）
SAO作中でカーディナルがユイを「余分な異物」と判定し削除しようとした件に対応する検証シナリオ。Cardinalでは削除ではなく隔離→復活で扱う（信条5：間違いは消さず、隔離する）。なお、本リポジトリに同梱する対応シナリオのファイル名は stray.cardl／stray_pending.cardl である。
    propose entity("yui") by system as y1        // 世界に属さない出所の実体が現れる
    quarantine y1 because "foreign-entity: no provenance in this world"
    // 削除の構文は存在しないため、y1 は出所つきで隔離され続ける
    revive y1 when evidence >= 2 with witness(kirito), log_ref(#console-save)
    // 裏付け（目撃と保存ログ）が揃えば、世界の事実として復活できる
合格条件：隔離までは自動で進み、証拠が揃うまで復活せず、揃えば復活すること。削除に相当する遷移が言語に存在しないこと自体も確認対象とする。

## 4. 決定事項（第1歩後半で確定、2026-12-05。正本 sim の実態に即す）

### 4.1 Evidence の合成規則

登録簿の各項目には対象 ID の集合 `about` と実際の登録者を表す空でない文字列 `registrar` を指定する。witness／log_ref は ID をキーとし、backing は対象名から登録への辞書とする。backing の出所 ID は `source`、省略時は対象名とする。登録者がない登録（従来の素の ID 列・出所文字列を含む）は登録エラーになる。

- 閾値は実際に算入された相異なる registrar の数で判定する。同じ registrar が別 ID を発行しても、適格な最初の一件だけを数える。解決済み出所 ID の重複は種類をまたいでも `duplicate-evidence:`。
- 任意の `claim` は評価済みの値を束縛する。整数・真偽値・文字列は型も一致すること。ADT は変種名と全フィールドを再帰的に照合し、未指定フィールドのある登録を拒否する。提案の `expression` を指定した登録は、式の正規表記に加えて評価値に一致する claim が算入に必要である。L1 amend の対象は正規化した本文ブロックである（§6.1）。
- `direction` は `supports`（省略時）か `refutes`。promote と revive には支持、retract には反証を数える。以前にその提案の状態変更に算入した出所 ID は再利用できない。Fact の来歴と改正のログには算入された証拠ごとの registrar・種類・束縛内容・評価値のハッシュを記録する。
- `material(x)` は提案者が x を所持し、提案式と評価値が素材名全体を用いた `claim("x exists")` に一致するときのみ支持として数える。所持品は消費しない。setup の観測源は予約名 `@setup`、操作由来の素材は資源来歴の actor を登録者とする。同じ登録者からは一件までで、自己由来の素材は拒否する。素材を改正本文の承認には使えない。
- promote／revive の明示閾値は1以上とする。リテラル 0 は著者時間に拒否し、計算した閾値は実行時に検査する（§4.8）。
- 閾値：一般の promote は宣言された gate（無宣言時2）を下限とし、番号付き個体（numbered-instance）を対象とする
  主張は有意性閾値 `>= 5` を適用する（正本 sim の significance-threshold と同一）。
  閾値未満は `below-threshold: count=<n> < threshold=<m>` で loud に失敗する。
- 存在しない対象を指す証拠は `missing-evidence: <id>` で失敗する（捏造証拠の受理禁止）。
- `log_ref` の証拠対象は、ホストが `run(events=...)` で登録した外部イベントに限る。
  文の実行時に残る行番号は `world.log` の記録専用である。`line<N>`（N は ASCII 数字1文字以上）は予約名であり、
  ホストが登録しても `log_ref` は `missing-evidence` で失敗する。
- 登録が対象 ID を含まなければ `unbound-evidence:`、出所 ID または registrar が提案者（改正では actor）なら `self-evidence:` で失敗する。log_ref にも同じ規則を適用する。

### 4.2 線形型の借用（borrow）規則
- `view <holder> <material> as <name> in { ... }` は、所有者と素材の組を読み取り専用で借用する。
  式中の name は int 型で、評価のたびに現在の在庫数（未所持なら 0）を読む。スナップショットは作らない。
- 在庫のキーは (holder, material) なので、同じ素材でも所有者が違えば別資源となる。view 本文では、入れ子の tick や分岐も含め、forge と amend をそれぞれ `borrow-violation: forge`、`borrow-violation: amend` の型エラーとして拒否する。forge を含む手続きの呼び出しも §4.15 に従って拒否する。
- 同じ資源に異なる名前で同時に view を開ける。入れ子で同名を使うと内側の借用が優先され、内側を抜けると外側の借用が再び見える。閉じた借用名は式の文脈に従って解決する。対応する宣言がなければ、提案対象全体の裸の名前は `undeclared rule: <name>`、rng の引数などに現れる裸の名前は `borrow-escape: <name>`、`origin of` の参照は `proposal unavailable: <name>` となる。
- 提案に保存されるのは読み取った個数であり、借用参照の寿命は延びない。

### 4.3 エラー形式
位置情報はエラーの構造化フィールドに保持する。位置つき表示と互換文字列の使い分けは §4.16 に従う。
- 検証失敗は構造化された `VerifyError { code, proposal, detail }` として提案の理由とイベントログに記録し、実行を続ける。
  証拠の検証に失敗した提案は隔離する。正本 sim と共通のコードは `missing-evidence:`／`duplicate-evidence:`／`below-threshold:`。
- `invalid-state:` は状態に合わない操作を示す言語固有の拡張である（4.6参照）。正本 sim は提案を状態機械として公開していないため、対応するコードを持たない。
- `unbound-evidence:`／`self-evidence:` も言語固有の拡張である（§4.1、v3.0 で新設）。正本 sim の証拠モデルは無束縛であり対応するコードを持たない。照合ハーネスは各ケースの意図どおりの束縛を登録して受理／棄却・主 code の一致を保つ（§4.4）。
- `count-mismatch:` は sim／mod-core 側だけで発生する。言語には証拠リストと別に件数を宣言する欄がなく、インタプリタにこのコードの生成経路はない。
  証拠から算出した件数を閾値と比較し、不足は `below-threshold:` とする。
- トップレベルの型エラーは実行開始前に `TypeError`（`ProgramError` のサブクラス）として送出する。amend 本文の型エラーはパッチの先頭の理由に記録し、試行前にパッチを隔離する。

### 4.4 Unison 検証オラクル／正本 sim との対応表
| Cardinal | 正本 sim（検証オラクル） |
|---|---|
| `propose ... as <id>` | PROPOSALS.md の提案エントリ／proposals-*.jsonl の1行 |
| `promote ... when evidence >= n with ...` | bridge の昇格ゲート（evidence 照合・count 一致検査） |
| Evidence 集合・count | rule の `evidence: [str]` と `count = len(evidence)` |
| `forge consumes ... produces ...` | world／npc_econ の素材裏付け鍛冶（所持なしは受理不可） |
| `quarantine <id> because ...` | World2.quarantine（隔離と revive の経路） |
| `author { ... }`（narrate／invent） | llm_proposer／quest_proposer の生成入口のみ |
| `rng(seed)`／`log` | persistence の rng ハッシュ照合つき決定性／イベントログ |
| VerifyError の code | sim の検証エラー文字列（missing-evidence 等） |
- Unison は当面この対応表の検証オラクルとして残し、Cardinal インタプリタ v0 の照合は
  「同一シナリオで sim と同一の受理／棄却・同一 code」を合格条件とする。
- v3.0 の束縛意味論（§4.1）について、正本 sim は無束縛モデルであるため、照合ハーネス
  （crosscheck_sim）は各ケースの意図どおりの束縛を言語側へ登録した上で従来の受理／棄却・主 code の
  一致を保つ。束縛を欠く登録が言語側で `unbound-evidence:` になるのは、sim より厳しい意図的な
  乖離であり、照合の対象外としてここに明記する（黙って照合を外すことはしない）。

### 4.5 hold の位置づけ（宣言文）
`hold` は初期在庫の宣言であり、プログラムまたは amend 本文の最初の文として置く `setup {` ブロック内でのみ使える。
本文には hold 宣言を並べ、`}` で閉じる。ブロック外の hold は著者時間のハードエラー（`ProgramError`）となる。
各宣言はその行番号と文面で `world.log` に残り、amend の出所は `patch_log` に残る。
4.1 の予約名とこの宣言規則により、REVIEW_20261206 の F1・F2 を解消した。

### 4.6 状態遷移とエラー意味論

| 操作 | proposed から | quarantined から | promoted から | retracted から |
|---|---|---|---|---|
| promote | 昇格検証 | `invalid-state:` | `invalid-state:` | `invalid-state:` |
| revive | `invalid-state:` | 昇格検証 | `invalid-state:` | 昇格検証（新しい証拠） |
| retract | `invalid-state:` | `invalid-state:` | 成功で retracted、失敗で promoted のまま | `invalid-state:` |
| quarantine | quarantined、理由追記 | 理由追記 | `invalid-state:` | `invalid-state:` |
| enact | `invalid-state:` | `invalid-state:` | 消費位置を確認、状態不変 | `invalid-state:` |

昇格検証は成功で promoted、失敗で quarantined となる。状態違反は VerifyError を記録して実行を続ける。未知の提案IDは ProgramError とする。enact には従来どおり静的な昇格可能性の検査も適用する。

### 4.7 型検査

裸の rule 名による提案対象は本体の有無を問わず従来どおり名前の文字列になる。

手続きは定義を先に分類し、呼び出しごとに本文を展開して型検査する（§4.15）。

- rule と actor の宣言はトップレベル全体で有効。裸の名前による propose は宣言済みの rule を参照し、その名前が提案の式になる。未宣言なら `undeclared rule: <name>`。actor 宣言が一つでもあれば、propose／invent／forge／amend の by は宣言済み actor に限る。
- propose・invent の ID `q[e]` は純粋な int 式 e の非負値を先頭ゼロなしの十進表記で q に連結する。手書きの ID と同じ名前空間に登録する。添字は世界の steps・乱数列を進めない。実行時の入力を含む場合は非負性を著者時間に確認できる式を使う。負値・型違いは著者時間に `proposal-index:` で拒否する。
- rule 名、提案 ID、パッチ ID の再定義はそれぞれ `repeated rule`、`repeated proposal`、`repeated patch`。提案は文順に登録し、未登録の参照は `line {n}: proposal unavailable: {pid}`、1未満の整数リテラルによる閾値は `line {n}: invalid threshold: {literal}` とする。
- setup はプログラムまたは amend 本文の先頭だけに置ける。中身は hold 宣言に限り、外側の hold は型エラーになる。
- forge は actor ごとに素材の消費と生成を順に追跡する。他者の在庫や消費済みの素材は裏付けにならない。amend の後は在庫が静的に不明となり、以降の forge も `unbacked-forge` になる。
- enact に先立ち、同じ提案への promote または revive が必要。試みがなければ `implicit-conversion`。実行時に昇格済みなら enact を記録し、他の状態なら `invalid-state:` を記録する。
- author ブロックはトップレベルに限り、本文には narrate、invent、著者手続きへの call を書ける。invent の ID はプログラム全体の提案として登録し、後続の promote／revive／enact／quarantine から参照できる。実行時文脈の著者効果は `author-effect-in-runtime`。amend 本文内の author ブロックは世界の状態に依存せず静的に判定できるため、パッチの隔離ではなくプログラム検査時点の TypeError とする（amend ヘッダの検査が即時であるのと同列）。view の静的検査は §4.2 に定める。
- tick は前後の在庫・提案状態を共有し、各文を順に処理する。world／actor／rule の宣言はトップレベルに限る。
- amend 本文は宣言位置の在庫と提案状態のコピーで検査する。本文で登録した提案は後続文の型検査からは見えない。L0 は本文の型検査に進む前に隔離する。

### 4.8 式と値の体系（Expressions and values）

可視な let 変数は式の原子として使え、宣言時の型と値を持つ（§4.14）。

式の値は整数（`int`）、真偽値（`bool`）、文字列（`str`）、宣言済みの名目型（§4.30）、同種リスト（`list[T]`、§4.26）。名目型の等値比較は同一型の値に限り、コンストラクタと全フィールドを再帰的に比較する。順序比較は型エラー。`rng(seed)` は通常の評価では種ごとの列から次の値を取り、条件式内では列を進めず最初の値を返す（§4.10）。
文は記述順に実行し、`count(holder, material)` はその文の実行時点の在庫数を整数で返す。在庫がなければ 0 となる。
文字列リテラルはエスケープを復号する。`name("引数")` の値は呼び出しの正規表記を表す文字列。
宣言済み rule の裸の名前は propose／invent の対象全体にだけ使え、値はその名前の文字列となる。未宣言なら `undeclared rule` となる。

演算子の優先順位は次の表の下ほど高い。括弧で評価順を指定できる。同じ優先順位の二項演算は左結合で、比較は1回まで。

| 演算子 | オペランドと結果 |
|---|---|
| `or` | bool 同士の論理和。左が true なら右を評価しない。 |
| `and` | bool 同士の論理積。左が false なら右を評価しない。 |
| `not` | bool の否定。 |
| `== != < <= > >=` | 等値・不等値は同じ型同士、順序比較は int 同士に適用し、bool を返す。 |
| `+ -` | int 同士の加減算。+ は str 同士、または list[T] 同士の連結にも使える（§4.26）。 |
| `* / %` | int 同士の積・商・余り。商はゼロ方向に丸め、余りは `a - (a / b) * b` とする。 |
| 単項 `-` | int の符号反転。 |
| 後置 `[i]` | list[T] の int 添字にある要素 T を返す。 |

著者時間に両オペランドを型検査する。型の不一致や式の一部での rule 参照は `type-mismatch` の TypeError、
除算・剰余の除数がリテラル 0 なら `division by zero` の TypeError となる。実行時に除数が 0 なら ProgramError となる。
promote／revive の閾値は int に限る。リテラル 0 は著者時間の TypeError、動的な式には実行時に gate の下限を適用する。

propose は評価値を `Proposal.value` に、式の正規表記を `Proposal.expression` に保存する。invent の保存規則は §4.9 で定める。
正規表記では単項・二項演算を括弧で囲み、文字列を Unicode を保った JSON 文字列として表す。
たとえば `1 + 2 * 3` の値は 7、正規表記は `(1 + (2 * 3))` となる。昇格した事実には提案の `Proposal.expression` を保存する。

### 4.9 author ブロックの実行意味論と生成プロバイダ

- 生成は「生成プロバイダ」を通じて行う。プロバイダは `name` 属性と `narrate(seed) -> str`、
  `invent(seed, actor) -> str` を持つ差し替え可能なインターフェース（`GenerationProvider`）である。
  `run`／`resume` のキーワード引数 `provider` で渡し、省略時の既定は決定的なモックプロバイダ
  （`MockProvider`、name は "mock"、種をそのまま返す）である。回帰テストはモックだけで再現可能でなければならない。
- `author { ... }` 内の文は記述順に実行する。`narrate "文字列"` は種文字列をプロバイダへ渡し、
  生成文をログ項目の `narration` に、出所（`provider` 名と `generated` フラグ）とともに記録する。
  narrate は提案も事実も作らない（語ることは存在させることではない）。
- `invent 式 by actor as ID` は式の正規表記を種としてプロバイダへ渡し、生成文を `expression` とする
  Proposal を登録する。`value` は種式の評価値である。出所として `origin="author"`、`generated=True`、
  `provider` 名を Proposal とログの双方に記録する。invent の ID はプログラム全体の提案名前空間に
  登録され（§4.7）、後続の promote／revive／quarantine／enact から参照できる。
  生成された提案も通常の Proposal であり、事実への昇格には既存の証拠ゲート（promote／revive）を
  通らなければならない。裏付けを欠く生成提案は昇格時に隔離され、事実にならない。
- v9.0（R1-c）：生成文を同じ環境で単一の式として解釈・評価し、種の評価値と型・値が一致する場合だけ採用する。生成文の検査による乱数の進行は世界に反映しない。旧 test_author の自由文を採用する期待を、異なる表記で同じ値を返す場合の採用に変更した。解釈・評価の失敗や不一致は生成失敗として記録し、失敗した invent の提案は revive でも昇格できない。
- 生成失敗の意味論：プロバイダが `GenerationError` を送出した場合、実行は継続する。
  invent の失敗は、種の正規表記を expression とする Proposal を `generation-failed:` の
  VerifyError つきで隔離し、理由とともに記録する。narrate の失敗は `generation-failed:` の
  VerifyError を世界エラーとログに記録する。どちらの場合も生成の試みを黙って捨てない
  （信条5）。`GenerationError` 以外の例外はプロバイダの欠陥として伝播し、loud に失敗する。
- 構造的保証：プロバイダへ到達できるのは author ブロックの実行経路だけである。型検査は
  ブロック外の narrate／invent と、tick／amend 本文内の author ブロック自体を
  `author-effect-in-runtime` で拒否し（amend の試行実行で生成が二重に走ることも防ぐ）、
  実行器もブロック外へ漏れた著者効果を ProgramError で拒否する（二重の防御）。
  プロバイダ呼び出しは著者文の実行瞬間だけに起き、通常の文・tick・amend の試行と適用・
  証拠検証では呼ばれない（コスト原則：推論は昇格・生成の瞬間だけ）。
- 実LLM接続はアダプタとして分離する。`lang/gemini_provider.py` の `GeminiProvider`
  （name は "gemini"）は Gemini コネクタのヘルパーをサブプロセスで呼び出す。
  コア（cardinal.py）は通信処理を持たず、APIキーにも触れない。

### 4.10 決定的な乱数

`rng(seed)` は int 型の種に対応する決定的な乱数列から、0 以上 2⁶³ 未満の int を返す。int 以外の種は `type-mismatch` の型エラーとなる。

- 通常の評価では `rng_state[str(seed)]` に保存された前回の状態を使う。初回の前回状態は種そのものとする。状態に `0x9E3779B97F4A7C15` を加えて 2⁶⁴ を法とした値を次の状態とし、SplitMix64 の最終化を施した値の下位 63 ビットを結果とする。
- 次の状態を保存し、`rng_log` に `seed`、種ごとに 1 から数える `draw`、結果の `value`、式の位置を示す `line` を記録する。同じ種を再評価するたびに列が進む。新規実行で同じ種の列を再現できる。
- 条件式内では種を前回状態として計算し、常にその種の最初の値を返す。`rng_state` と `rng_log` は更新しない（§4.13）。

### 4.11 出所の参照と保持

- `origin of <name>` は提案の出所を str で返す。通常の提案は `proposed by <actor> at line <line>; status: <status>`、author 由来の提案は `generated by <actor> via provider <provider> at line <line>; status: <status>` となる。昇格済みなら、ソート済みの証拠 ID をコンマと空白で連結し、末尾に `; evidence: <ids>` を付ける。
- 有効な借用名にも参照可能な提案名にも該当しない名前（未知名や前方参照）は、`run` 内の型検査で `TypeError`（`ProgramError` の派生型）となる。提案が未実行の分岐にある場合など、型検査を通過しても実行時の世界に提案がなければ `ProgramError` となる。どちらも診断は `proposal unavailable: <name>`。
- `facts[id]` は式文字列を保持する。promote／revive 成功時は `fact_provenance[id]` に提案の `actor`、`line`、`origin`（`propose` または `author`）、`generated`、`provider`、証拠 ID のリスト `evidence`、式文字列 `expression` を記録する。
- 有効な借用名の出所は `resource_provenance[(holder, material)]` から読む。hold は `source="hold"` と `line` を記録し、`held by <holder> (declared at line <line>)` を返す。forge は生成した各素材に `source="forge"`、`actor`、`line`、消費素材と個数の辞書 `consumes` を記録し、`forged by <actor> at line <line>` を返す。記録がなければ `unrecorded origin: <holder> <material>` を返す。

### 4.12 永続化と再生

形式版1の値タグ `{"type":"adt","adt":"型名","ctor":"名前","fields":[["フィールド名",タグつき値],...]}` は宣言順と再帰構造を保存する。復元はタグ・形・フィールド名の一意性を検査し、不正な文書は ValueError とする。世界は型宣言を含まない。名目型のリストでは elem が型名となる。


`persistence.serialize_world` は世界を JSON 文書 `{"format":"cardinal-lang-world","version":2,"world":{…}}` に変換する。オブジェクトのキーをソートし、区切りをコンマとコロンに固定し、非 ASCII 文字をエスケープしない。`world_hash` はこの文字列を UTF-8 にしたバイト列の SHA-256（小文字の16進表記）。`save_world` と `load_world` は同じ UTF-8 表現をファイルに書き、読み戻す。

world_hash は保存済みの世界状態と世界の法則を識別する。法則は numbered_instances、oppositions、rule_definitions とその関数・型依存、source の予算、recipe、worth、gate を含む。resume はこれらを継承し、同一内容の再宣言のみを受理する。新しい経済法則・対立・ルールは L1 改正の証拠ゲートを通す。番号付き分類は生成時にホストが固定する。外部登録簿、grants、provider、limits、次のプログラム本文は hash の対象外で、同じ世界からでも異なる入力を与えれば結果が変わる。

| 世界フィールド | ワイヤ表現 |
|---|---|
| `inventory`, `resource_provenance` | 各項目を `[holder, material, 件数または由来辞書]` とする行配列。行の正規化 JSON 順にソートする。在庫は件数が 0 の行も保存し、復元時に Counter に戻す。 |
| `proposals`, `patches` | ID をキーに全フィールドを持つレコードを保存する。本文の raw 文字列と順序を保持する。tuple フィールドは配列で表し、スキーマに従い tuple に戻す。Proposal.value は `{"type":タグ,"value":値}` とし、スカラと null のタグは int、bool、str、null。list タグには elem を加える（§4.26）。 |
| `facts`, `fact_provenance` | ID をキーとする文字列または由来辞書。由来辞書の evidence はリスト。 |
| `errors` | VerifyError の順序付き配列。各要素は code、proposal、detail を持つレコード。 |
| `log`, `patch_log`, `rng_log` | ログ辞書の順序付き配列。 |
| `rng_state` | シードの文字列表現から現在の整数状態への辞書。 |
| `snapshots` | patch ID ごとに inventory、proposals、facts、errors、log、fact_provenance、resource_provenance、rng_state、rng_log を上と同じ形式で保存する。復元後も §6.4 の巻き戻しを実行できる。 |

ログや由来辞書のように値の型が固定されない場所では、tuple・VerifyError・Counter を `{"$type":タグ,"data":内容}` で識別する。タグはそれぞれ tuple、error、counter で、内容は配列、エラーレコード、ソート済みのキーと値の行配列。通常の辞書が `$type` キーを含む場合は dict タグで包む。この規則は入れ子にも適用する。プロバイダ実体や checker 等の実行時内部状態は保存対象外とする。

`deserialize_world` は不正な JSON、重複キー、形式名やバージョンの不一致、必須キーの欠落、余分なトップレベルキー、不正な型・型タグを ValueError とする。既定値で補完せず、部分復元した世界も返さない。

`run_with_replay` は最初の実行区間を記録し、世界と再生ログを返す。`resume_with_replay` は同じ世界で継続し、成功した区間をログ末尾に追記する。再生ログは `{"format":"cardinal-lang-replay","version":1,"segments":[…]}`。各区間は原文 source、witnesses・events・numbered_instances、backing を持つ。witnesses・events は素の登録では文字列配列、束縛つき登録では ID→束縛情報の辞書とし、backing の値は出所ID文字列または束縛つき辞書とする（§4.1）。配列入力は重複を除いてソートし、未指定時は空配列・空辞書とする。区間の順序は実行順を保持する。`serialize_replay_log` は世界と同じ JSON 正規化を使い、`deserialize_replay_log` は形式・区間の必須項目・型を検査し、不正または空の区間列を ValueError とする。

v9.0（R1-e・R1-f）では、初期在庫の `setup` は最初の実行区間に限る。継続区間に直接または import 先に `setup` がある場合、`resume` は区間の実行前に `setup-in-resume:` として拒否する。在庫は変化せず、`resume_with_replay` は失敗した区間を記録しない。導出ルールの基礎関係は、Fact・提案は ID 順、在庫は（所有者、素材名）順、レシピはレシピ名・各側の素材名順に行を登録する。文字列の順序はコードポイント順とする。これにより保存復元の前後でガードが最初に返すエラー、隔離理由、世界ハッシュが一致する。

`replay_world` は先頭区間を cardinal.run、残りを順に cardinal.resume で実行する。全区間で決定的な MockProvider を使う。外部 LLM プロバイダで生成した世界は再生の対象外とし、serialize_world で生成結果を保存する。

### 4.13 条件分岐

- 構文は §2 の `if 式 { 文列 }`。任意で `else { 文列 }` または `else if …` が続く。
  `else if` は else 側に if 文を一つ置く形と同じ。トップレベル、tick、view、amend、分岐内に置ける。
  setup は hold のみ、author は narrate／invent／著者手続きへの call のみを受け付ける。
- 条件は bool 型でなければならない（`non-bool-condition:`）。リテラル（int／str／bool）、
  `count(actor, material)`、`rng(式)`、`origin of`、`status of`、view 内の裸の借用名、let 変数を原子として使える。
  rng の種にも同じ制約を再帰的に適用する。これらに通常の算術・比較・論理・単項演算子と括弧を使える。
  主張 call は提案の内容を表し、世界の状態や検証結果を表さないため、条件では `condition-claim:` で拒否する。
  裸の rule 参照も提案対象を指すため、条件では `condition-rule:` で拒否する。
- 両分岐を同じ突入時点の在庫と提案集合から独立に型検査する。後続文の提案集合は両分岐の和集合、
  在庫は資源ごとの最小値とする。else を省略した場合、else 側の結果は突入時点の状態とする。
  分岐は外側の文脈と有効な借用を引き継ぐ。分岐内で新たに開いた借用はその view 本文内に閉じる。
- 実行時には現在の世界と借用で条件を評価し、true なら then、false なら else だけを実行する。
  bool 以外の評価結果は ProgramError とする。if のログには条件式の正規表記と選択した分岐を記録する。
  選ばれなかった分岐からは提案登録、在庫の変更、ログ出力を含め、いかなる実行効果も生じない。
- 条件式は現在の在庫・提案状態・出所・乱数の種から決まり、評価で世界を変更しない。
  条件内の rng は種に対応する最初の値を返し、乱数列を進めたり draw を記録したりしない。
  時刻、実行環境、グローバルな乱数状態には依存しない。
- `status of <ident>`（§2）は提案の現在状態 `proposed`、`quarantined`、`promoted`、`retracted` のいずれかを str として返す。
  条件以外の一般式でも使える。§4.11 の `origin of` は出所を読む式で、`status of` の参照先は提案に限る。
  propose／invent で宣言されていない名前は `unknown-proposal:` となる。宣言を含む分岐が選ばれなかった場合など、
  実行時に対象の提案が世界に存在しなければ ProgramError を送出する。

### 4.14 変数束縛とスコープ

`let name = expr` は初期化式を宣言時点で評価し、そのスカラ・リスト・名目型の値を不変の名前に束縛する。
初期化式は新しい束縛が見える前に評価する。後で在庫が変わっても束縛値は変化しない。
代入・複合代入は設けない。線形資源と提案状態は文で変更し、乱数列の状態は通常の `rng(seed)` の評価で進める（§4.10）。

| 名前 | 可視範囲 |
|---|---|
| world／actor／rule 宣言 | プログラム全体。位置に依存しない。 |
| 提案 ID・パッチ ID | 宣言以降のフロー。分岐の提案集合は合流時に和集合を取る。amend 本文で宣言した提案は本文外から参照できない。 |
| view の借用名 | その view 本文。外側の同名の借用や let より優先する。 |
| repeat の添字 | 本文内の int。各反復で値が決まり、外側の同名変数は退出時に復元する。 |
| let 変数 | 宣言点からトップレベル・tick・view・repeat・if の各分岐・amend 本文の各ブロック末尾まで。 |

内側のブロックは外側の let を参照でき、同名の let で隠すこともできる。退出すると外側の値に戻る。
amend 本文は空の変数環境で開始し、外側の let を参照できない。setup と author では let を宣言できない。
count の保持者名・素材名には文字列の let 変数を使える。forge の数量は引き続き数値リテラルに限る。

型エラーには `line <N>: ` が付く。

- `undefined-name: <name>` は部分式の未定義名を示す。提案対象全体の未宣言名は従来どおり `undeclared rule:` となる。
- `scope-escape: <name>` は閉じたブロックの let を外から参照したことを示す。条件式にも適用する。
- `repeated-binding: <name>` は同じブロックでの再 let、または宣言済み rule・有効な借用・登録済み提案 ID と let の衝突を示す。

let 文は行と原文をログに残す。束縛環境はプログラム局所で保存対象外とし、再生時に初期化式から再計算する。

### 4.15 手続き抽象

`proc` は文列に名前を付けるトップレベル宣言で、前方参照できる。`call` は戻り値を持たない文である。引数の型は int／bool／str／宣言済み型／list[T] とする。by の actor は宣言に従うリテラル識別子で、引数では置換しない。手続き名は他の手続き名・rule 名と重複できない。分類時に呼び出しグラフを調べ、未使用でも自己再帰と相互再帰を拒否する。ループはなく、全域性を保つ。

narrate／invent やその推移的な呼び出しには定義時に `author` 標識または author を含む effects 句が要る。一般の効果宣言と推論は §4.29 に従う。著者手続きの本文は narrate／invent／著者手続きへの call に限る。呼び出せるのは author ブロック・著者手続きからのみで、そこから実行時手続きは呼べない。invent の提案にも通常の証拠ゲートを適用する。

構文と分類（循環、効果、著者本文の種別）は未使用の定義にも適用する。引数・式・在庫・提案の検査は call の位置で本文を展開して行う。実行時手続き内の world／actor／rule／setup／amend／proc は展開の先頭で拒否する。amend 内の call はパッチの検証時に検査する。提案 ID・パッチ ID は世界全体で一意で、ID を登録する手続きは一世界につき一度だけ実体化できる。

引数式は呼び出し側で左から順に評価する。本文の字句スコープには引数と本文の let、プログラムの宣言が見える。呼び出し側の let・借用名は引き継がない。引数同士、引数と rule、引数と同一スコープの let の同名束縛は拒否する。view 内では forge を推移的に含む手続きを呼べない。

呼び出すたびに新しい束縛で本文を実行する。call 自体を本文の前に記録し、著者 call のログには provider を付ける。本文のログ順序・在庫などの世界遷移・rng 列はその場に展開した実行と等価である。定義はプログラム局所で World の永続化形式に加えない。resume 断片から呼ぶ手続きはその断片で定義する。

### 4.16 診断形式

コードは失敗の種類を表す。互換性のため `str(error)` の従来形式を維持し、コードの文字列照合にはこの形式を使う。
amend の隔離理由（`patch.reasons`）にも従来の文字列を格納する。

行・列は 1 始まりで、列は行頭から文字単位で数える。スパンは開始位置
(`line`, `column`) から終了位置 (`end_line`, `end_column`) の直前までとする。
`start` と `end` は同じ区間のソース先頭からの文字オフセット（0 始まり）である。
字句・構文エラーはトークン、型・実行エラーは文、検証エラーは対象文（amend はヘッダ）を指す。
提案の宣言行は `Proposal.line` に保持する。CapabilityError は requires の位置を指し、省略時は位置を持たない（§4.29）。

`error.diagnostic(source=None)` と `format_diagnostic(error, source)` は次の形式で表示する。

```text
line {line}, column {column} (span {line}:{column}-{end_line}:{end_column}): {str(error)}
{excerpt}
{列の直前までの空白}{スパンを示す ^}
```

`excerpt` は開始行の全文で、未設定なら渡されたソースから補う。キャレットは開始列から
その行にある該当部分を覆い、空のスパンにも一つ表示する。位置がなければ従来の文字列を返す。
§4.12 の永続化形式は `VerifyError` の行・列、終了行・列、開始・終了オフセット、excerpt の全フィールドを保存・復元する。

### 4.17 モジュールと名前空間

ホストは `run`／`resume`／`typecheck` の `modules` 引数に、モジュール名からソース文字列への辞書を渡す。
解決と可視性の検査は著者時間に行い、ファイルシステムにはアクセスしない。
モジュールソースの先頭に任意で `module 名前` を置ける。名前は辞書キーと一致させる。
`module` と `import` はトップレベル専用である。

`world`／`actor`／`rule`／`proc` は定義元に対して可視で、既定では外部に非公開（private）である。
`export` 前置で公開し、`import 名前` は直接の依存先の公開名をすべて、`import 名前 (a, b)` は列挙した公開名だけを可視にする。
複数回の選択的 import は和集合になり、依存先が import した名前は自動では可視にならない。
宣言名はプログラム全体で一意であり、メイン自身の宣言はメイン内で可視である。
proc の本文は定義元の可視性に従い、呼び出しの引数は呼び出し元で検査する。
著者 proc にも同じ可視性と従来の author 効果規則を適用する。
宣言以外への `export` は構文エラーとなる。

モジュールにはトップレベルの `module`／`import`、宣言、最大一つの `setup` を置ける。
`setup` は `hold` のみを含み、`module` と宣言的な取り込みである `import` を除いた文列の先頭に置く。
メインでも `import` を除いた文列で `setup` の先頭判定を行う。
取り込んだモジュールの `setup` は、依存先を先にして出現順に一度ずつ、メインの実行前に実行する。
ダイヤモンド型の依存関係でも同一モジュールの宣言の取り込みと `setup` の実行は一度だけである。
`resume` では渡された断片の import を解決し、同じ規則で既存世界に適用する。

モジュール解決と可視性のエラーは `TypeError` である。

| コード | 条件 |
|---|---|
| `unknown-module:` | import 先が辞書にない |
| `module-name-mismatch:` | 宣言名と辞書キーが一致しない |
| `module-statement:` | モジュールのトップレベルに許されない文、または不正な位置の `module` 宣言 |
| `circular-import:` | 自己 import を含む循環依存。検出時の import 先を示す |
| `private-name:` | 不可視の rule／actor／proc の参照、または選択的 import で非公開の名前を指定 |

すべてのモジュールエラーは `line <N>:` の行接頭辞を持つ。
`circular-import:` は検出した import 文の位置を構造化診断に保持する。

import は、依存順の setup と宣言を取り込んだ単一ファイルへの展開と等価である。
同一性は `facts`、`proposals` の状態・値・証拠、`inventory`、`errors` で確認する。
`world.log` の行番号は各ソースに相対的なので比較から除く。
再生ログはモジュールソースを含まないため、v9.0（R1-j）では、ホストが `run_with_replay`、`resume_with_replay`、`replay_world` に同じ `modules=` 辞書を渡す。再生器は各区間の import をこの辞書で解決する。

モジュールは著者時間の分離単位であり、実行時の amend の層（§6）とは独立している。

| 層 | モジュールに置く定義の例 |
|---|---|
| L1 世界法 | rule／actor／閾値を担う手続きの法モジュール |
| L2 振る舞い | NPC やクエストの proc |
| L3 表層 | narrate の種文などを担う著者手続き |

モジュールに分けた定義への amend にも、従来どおり対象の層の改正手続きを適用する。

### 4.18 実行制限と資源会計

`run`・`resume`・`typecheck` のキーワード引数 `limits=None` はホスト上限を指定する。
辞書で省略したキーには既定値（steps=100000、author=1000、evidence=100000）を使う。
プログラムはメインのトップレベルに一度だけ、例えば `limits { steps: 50, author: 2 }` と宣言できる。
キーは任意の部分集合で、空の宣言も有効。型検査時に各キーのホスト上限と宣言値の小さい方を採用する。
未知キー・正の整数リテラル以外の値は `invalid-limit:`、複数宣言は `repeated-limits:` で拒否する。

演算別のコスト表の正本は §4.33 とする。実行器は次の3カウンタに集計する。

| カウンタ | 加算する出来事 |
|---|---|
| steps | 文、反復、文字列連結の結果長、多倍長演算、amend の世界コピーと本文、func 適用、match、要素処理・走査、rng 評価、リスト連結の結果要素、導出の部分束縛と新規タプル。条件・ガードにも通常の単価を適用する。 |
| author | narrate／invent のプロバイダを呼ぶ直前に1。生成の失敗も計上する。 |
| evidence | promote／revive／retract／amend ヘッダで verify に渡した証拠の件数。検証に失敗しても全件を計上する。 |
| 加算なし | リテラル・スカラ演算・参照・定数時間アクセス等の根拠と例外は §4.33 B に従う。 |

加算後に上限を超えると、対象文の位置を伴う `LimitError`（`limit-exceeded: <counter> exceeded <limit>`）で
run／resume は中断する。author 超過時はプロバイダ呼び出し前に中断する。
amend 本体の試行は世界のコピー上で行い、超過したパッチを同じ理由で隔離する。
実世界には amend 文・ヘッダ検証・世界コピーの課金が残る。隔離時も試行本文の usage を引き継ぎ、超過分も返金しない。以後の同じカウンタへの加算は上限超過となる。試行に成功した本体は、同じ開始会計・同じ文列で実行するため、
実世界での消費量は試行の予測と一致する。ホストは昇格時に本文を試行と適用の2回実行する。

並列実行戦略（§4.32）を選んでも会計は逐次実行と一致する。並列単位の確定は固定順序で要素を1件ずつ数える前置規則（§4.32）に従い、上限超過の帰属と、その時点までの usage も逐次と同一になる。導出の課金は §4.31 の層単位の中断規則に従う。

`World.usage` は3カウンタを0から保持し、resume は復元済みの世界でも累積する。
rollback は本体適用直前の会計を復元する。保存・復元では usage と world_hash が一致する。
再生ログは明示したホスト上限を区間ごとに保持し、同じ文列の再実行で usage を再現する。

### 4.19 バージョニングと互換性方針

言語版は SPEC と同じ major.minor の2成分とする。後方互換な追加は minor を、非互換な意味論変更は major を進める。patch 成分は設けず、文面だけの訂正では版を変えない。v1.7 で版宣言と互換性検査を追加した。ホストは `cardinal.LANGUAGE_VERSION` と `cardinal.language_version()` で現行版を取得できる。

`version 5.0` のように非負の整数2個をピリオドで区切る。宣言は任意で、主プログラムの先頭（module・import を含むすべての文より前）に1回だけ置ける。モジュール内・ブロック内には置けない。宣言は実行せず、steps に数えない。

| プログラムの宣言 | 型検査の結果 |
|---|---|
| 無宣言 | 現行版として受理 |
| major が異なる | `incompatible-version:` で拒否 |
| 同じ major、宣言 minor ≦ 現行 minor | 受理 |
| 同じ major、宣言 minor ＞ 現行 minor | `incompatible-version:` で拒否 |

保存文書の版2・再生文書の版1 はそれぞれの形式版で、言語版から独立している。世界は実行結果であり、言語版はプログラム側で管理するため、保存文書には埋め込まない。

言語の非互換変更には amend を準用しない。amend の対象は世界の法であり、その法を記述する言語の意味論は手続きの外にある。また、証拠・回帰・隔離のゲートは共通の意味論を前提とするため、意味論自体の変更を検証できない。

非互換変更では SPEC の major を進め、変更点と移行手順を SPEC の版履歴に記録する。明記した移行例外を除き、新ランタイムは旧 major を宣言したプログラムを実行前に `incompatible-version:` で明示的に拒否する。著者（人間・AI）が変更点に従いプログラムと版宣言を移行し、回帰一式で検証する。本歩では自動変換を提供しない。後方互換な minor 追加は通常どおり brief・実装・回帰の順で進める。複数版のランタイムとホストによる版選択は将来課題とする。

版履歴：v10.0 は証拠の独立性・評価値・方向の検証と世界法則の永続化を導入した。v9.x のプログラムは登録・主張・改正経路を移行してから版宣言を更新し、回帰を確認する。世界形式1は法則を完全に復元できないため読み込み時に明示拒否する。元の宣言・登録・実行区間から移行済みプログラムで世界を再構築する（§4.40）。 同じ v10.0 改訂に区間の原子性、改正ゲートの統一、資源会計と保存則の変更を含める。状態変更の判断を fact に移し、全素材の worth を宣言し、上限を再評価する。保存済みの資源記録は §4.22 に従って移行する。

v9.3 で任意の登録者IDと、宣言されたIDに対する自己証拠判定を追加した（§4.1）。欄のない登録の意味を保つため minor とし、移行は不要である。v9.2 で repeat の添字束縛と提案 ID の添字式を追加した（§4.25）。v9.1 では listof を多項関係に拡張した（§4.26）。

v9.0（R1 単位1）では L1 改正の閾値を、本文に束縛された独立証拠で満たす必要がある（§6.1）。移行時は著者の material や ID のみの登録を独立した出所の本文束縛へ置き換え、版宣言を `version 9.0` に更新して回帰を実行する。

v8.0 は §4.33 の課金により usage と LimitError の発生が変わるため major を進めた。§2 の文法・定義ハッシュは v7.6 と同一で、保存・再生形式は版1を維持する。7.6 を含む旧 major 宣言は実行前に拒否する。移行時は宣言を `version 8.0` に更新し、条件・rng・導出探索・リスト連結を含むプログラムの limits と usage 期待値を見直して回帰一式を実行する。無宣言でも現行版の課金を適用する。再生互換の対象は同一 major 内とする。

v7.6 は決定的並列を実行戦略として追加した（§4.32）。プログラムの構文・型規則・意味論と定義ハッシュは v7.5 から不変であり、追加はホスト実行戦略とその決定性保証だけであるため minor とする。7.5 以前の同一 major も受理する。

v7.5 は読み取り専用の導出ルール層を追加した（§4.31）。7.4 以前の同一 major も受理する。

v7.4 は構造化された主張とデータ型を追加した（§4.30）。7.3 以前の同一 major の宣言も受理する。

v7.3 は効果宣言・能力宣言とホスト認可を後方互換に追加した（§4.29）。7.0・7.1・7.2 の版宣言を引き続き受理する。

v7.2 は後方互換な式・宣言の追加（§4.28）のため minor を進めた。7.0・7.1 宣言も受理する。

v7.1 は proc・rule・recipe の内容アドレスと amend の変更記録を追加した（§4.27）。既存プログラムに対する後方互換な追加なので minor を進めた。

v7.0 は §2.1 の識別子の字句規則を変更した。旧版で有効な `let ore-1 = 3` のトークン列が変わり、宣言が拒否されるため major を進めた。移行時は宣言と参照をともに `ore_1` 等へ改名し、版宣言を `version 7.0` に更新する。v7.0 に移行例外はない。

### 4.20 型健全性の検証基盤

`test_soundness.py` は次の性質を検証する。

- well 群では型検査が成功し、`run()` はいかなる例外も送出しない。生成時に除数と閾値を正に保ち、実行時に正当に発生する `ProgramError` を除く。`world.errors` に記録される `VerifyError` は世界の出来事として扱う。
- ill 群では、構成上含まれる型エラーを著者時間の `cardinal.typecheck` が `cardinal.TypeError` と期待する診断コードで拒否する。受理、別の例外、診断コードの不一致はいずれも反例とする。
- 同じシードで生成したソース列は一致する。well 群の各プログラムを2回実行すると `facts`、`proposals`、`inventory`、`errors` が一致する。

標準ライブラリの `random.Random` を固定シード 10 で初期化し、文法に沿ったテンプレートのパラメータを選ぶ。実行には固定の証人 `("milla",)`、イベント `("event42",)` と決定的な `MockProvider` を使う。

| カテゴリ | well | ill |
|---|---:|---:|
| expressions | 40 | 20 |
| let | 40 | 20 |
| conditionals | 40 | 20 |
| view | 40 | 20 |
| procedures | 40 | 20 |
| lifecycle | 40 | 20 |
| author | 40 | 20 |
| tick | 40 | 20 |
| collections | 40 | 20 |
| functions | 40 | 20 |
| effects | 40 | 20 |
| datatypes | 40 | 20 |
| derived | 40 | 20 |
| 合計（13カテゴリ・780件） | 520 | 260 |

反例が見つかった場合は、反例の性質を保つ文の除去を繰り返して最小化する。シード、カテゴリ、元のソース全文と最小化したソースをテスト出力に残し、実反例は記録する。真の意味論上の穴は、反例を記録したうえで意味論を修正し、回帰テストに加える。

v1.8 の実走では生成した480件が合格し、実反例は0件だった。合成した述語を使うテストで、ブロック内を含む不要な文の除去を確認した。

### 4.21 ツール基盤（REPL・フォーマッタ）

`formatter.format_source(source)` はパーサーで構文を検証し、字句解析のトークンを
元の行ごとに再構成する。正準化するのは行内の間隔と字下げであり、すべてのソーストークンの
行番号を保存する。1行ブロックは1行のままとし、複数行のブロックも元の行構成を保つ。
`//` コメントは取り除き、空白行やコメントだけの行は空行として残す。
字下げは行頭時点の波括弧の深さにつきスペース4つとし、`}` で始まる行は深さを1つ下げてから
字下げする。

トークン間は原則として空白1つとし、コンマの前、開き丸括弧の後、閉じ丸括弧の前、
呼び出し名と開き丸括弧の間、`#` の後には空白を入れない。二項演算子の前後には空白を1つ入れ、
単項の負号は同じ行の直後のトークンに続けて書く。識別子内のハイフンと文字列リテラル
（改行やエスケープを含む）は原文のままとする。整形は冪等であり、トークン列と文構造、
行番号を保存する。整形前後で受理と判定は一致し、`origin of` が返す宣言行番号や
診断に含まれる行番号も一致する。構文エラーでは `ProgramError` をそのまま送出する。

`repl.ReplSession` は受理した断片を蓄積し、空白以外を含む `feed` のたびに、
蓄積した全断片と新しい断片を改行で連結して `run` で再実行する。
成功した場合にだけ新しい断片を蓄積に加え、`world` を実行結果に更新する。
例外はそのまま呼び出し側へ伝播し、蓄積と `world` は失敗前の状態を保つ。
文脈引数は `run` / `resume` と同じであり、1回の `feed` に複数文を渡せる。
開始前の `world` は `None` とする。空文字列や空白だけの入力は現在の世界を返し、
世界がまだなければ `run("")` で作る。

再生結果を同じソースの一括実行と一致させるため、プロバイダーには決定性が必要となる
（既定の `MockProvider` は決定的）。空白以外を含む入力ごとに全履歴を再実行するため、
同程度の断片では1回の再実行費用は蓄積長に比例する。
`split_statements(source)` はパーサーの文の範囲で原文をトップレベル文ごとに切り分ける。
対話ループは標準入力から文を受け取り、EOF または `:quit` で終了する。
対話ループは既定のプロバイダーを使用し、LLM を呼び出さない。

どちらのツールも Cardinal の構文と意味論を変更しない。

### 4.22 経済の保存則（S2、v2.0 で新設）

- レシピ宣言：`recipe <name> consumes <list> produces <list>` は宣言部（トップレベル／モジュール）でのみ定義できる。`forge` は宣言済みレシピの名前参照 `forge <name> by <actor>` でのみ書け、従来のインライン形式は TypeError `inline-forge:`、未宣言名は `unknown-recipe:` で拒否する。産出量は宣言された変換比に拘束される。消費側の静的在庫検査は従来どおり `unbacked-forge:`。
- 価値保存：すべてのレシピで消費側・産出側の全素材に `worth <material> = <正整数>` の明示宣言を要する。宣言が一つもない場合、一部が欠ける場合、産出側の価値合計（worth×個数の和）が消費側を超える場合はいずれも型検査で `conservation-violation:` とする。
- 数量内訳：所持者・素材ごとの resource_provenance は直近の記録に加えて lots を持つ。hold・source・forge で生成した各ロットは source と quantity を持つ。譲渡は古いロットから必要量を分割して生成源ごと移し、破棄・加工は同じ順で取り除く。残量の合計は在庫に等しい。
- 形式版2の移行：原本を保存し、deserialize_world で世界と各スナップショットを読み直す。lots がない旧記録は残量を legacy としてまとめ、元の辞書を last_record に残す。残量ゼロなら空列とし、正の在庫に記録がない場合は unknown と明示する。既存の内訳で数量が一致しない場合は拒否する。legacy・unknown が混じる在庫は material の証拠に算入しない。serialize_world で別に保存し、新しい world_hash を採る。失われた内訳の復元や形式版1からの移行には元の実行記録からの再構築を要する。
- 譲渡と破棄：`transfer <material> [x<n>] from <actor> to <actor>` は総量不変の移動で、送信元＝受信先は `invalid-transfer:`、在庫不足は `unbacked-transfer:`。`discard <material> [x<n>] by <actor>` は所持分を消す唯一の構文で、在庫不足は `unbacked-discard:`。破棄はログに `discarded` 記録として残り、provenance にも「破棄された」出来事として残る。どちらも view 内では `borrow-violation:`。
- 源泉と draw：`source <material> budget <正整数>` を宣言した素材だけが、`draw <material> [x<n>] from source by <actor>` で実行時に新規生成できる唯一の経路である。未宣言素材の draw は `undeclared-source:`。消費した予算は World.sources（budget／drawn）へ記録され、永続化・スナップショット・再生の対象になる。予算超過は loud な ProgramError `source-budget-exceeded:` とする（静的には累積を確定できないため実行時判定を正とする）。
- amend 内 hold の廃止：amend 本文の setup／hold は `hold-in-amend:` で隔離される。amend でレシピ・worth・source を新設できるのは L1 の法改正として証拠ゲートを通した場合のみで、他層では `declaration-in-amend:` で隔離される。L1 でも既存 source の再定義による予算の補充はできない。
- 不変条件：源泉予算と初期 hold を除き、素材総量は宣言済み変換以外で増えない。worth 宣言素材では worth 総和が初期総和＋源泉くみ上げ分を超えない。amend 経由でも崩れない。これらは test_economy.py のプロパティテストで固定する。
- 版の扱い：本節は意味論の非互換変更（インライン forge の廃止）を含むため、§4.19 の手続きにより SPEC を v2.0（major）へ進めた。版履歴：v2.0＝S2 経済の保存則（本節）。旧版プログラム（`version 1.x` 宣言）は major 不一致として `incompatible-version:` で拒否され、移行は著者がレシピ宣言を追記して行う。

### 4.23 証拠の束縛と脅威モデル（S1、v3.0 で新設）

- §4.29 によりプログラムの要求とホストの認可を明示し監査できる。登録簿の真実性と actor 認証は引き続きホストの責務である。
- 保証条件：言語が保証するのは「登録簿が固定された後の世界では、閾値件数以上の、相異なり、
  自己でなく、対象へ束縛された証拠なしに昇格は起きない」ことである。
  別名義の witness・backing でも、登録者IDが提案者（amend ではパッチの actor）と一致すれば自己証拠として排除する。
  material は §4.1 の素材存在命題・所持・来歴を照合する。登録証拠の束縛は §4.1 の `about`（対象ID）と、指定された claim・expression・方向で判定する。
  L1 改正の閾値に算入する登録では `expression` が必須であり、material は算入しない（§6.1）。
  同一の登録は、その `about` に明示されない対象の昇格には一切使えない。
- 信頼の根は登録簿を供給する単一ホストにある。§4.38 の経路分離と実際の登録者IDの記録により、著者が証人名だけを変えて自己証拠を供給することを防ぐ。複数登録者の記録は監査に使える。悪意あるホストや侵害されたホストによる偽造は保証の外にある。認証で確認できるのは登録主体の身元までで、証言の正しさは別途判断を要する。
- 保証の外：登録簿の内容の真実性（その証人が本当にその主張を裏付けるか）は言語の保証の外であり、
  登録するホストの責任である。ホストが意図して複数対象へ束縛した登録は、ホストの表明として扱う。
- 登録簿の不変性：プログラム本文からは登録簿を追加・変更できない。witnesses／events／backing／
  numbered_instances を操作する文は言語に存在しない。実行はホストが渡した登録簿オブジェクトを
  変更しない（test_evidence_binding.py で固定）。
- actor の認証：`by <actor>` の actor 名は著者の自己申告であり、言語は認証しない。actor の認証と、
  AI生成世界から証人を供給しない運用はホスト境界の責務である。
- 「GMにも例外なし」の範囲：この主張は、登録簿が固定された後の言語内手続きについて成り立つ。
  登録簿の管理者には例外があり得ることを隠さない。
- 版の扱い：本節と §4.1 の束縛意味論は意味論の非互換変更（素の登録が昇格に使えなくなる）を含むため、
  §4.19 の手続きにより SPEC を v3.0（major）へ進めた。版履歴：v3.0＝S1 証拠の対象束縛と
  自己証拠の排除（本節・§4.1）。旧版プログラム（`version 2.x` 宣言）は major 不一致として
  `incompatible-version:` で拒否される。移行はホストが登録を束縛つき形式へ書き換えて行い、
  プログラム本文の変更は不要である。

### 4.24 Fact のライフサイクル（撤回と矛盾）

主プログラムまたはモジュールのトップレベルで `opposes <expr>, <expr>` を宣言できる。両式の正規表記で照合し、順序は問わない。同一式との対立は `invalid-opposition:`、逆順を含む重複は `repeated-declaration:` の TypeError とする。promote／revive の証拠検証後、対立する式が現存する Fact なら `contradiction:` を記録し、昇格対象を隔離する。先行 Fact は保持する。未宣言の対立を推論しない。

`retract <pid> when evidence [>= <n>] with <evidence...>` は promoted のみを対象とする。閾値（省略時は gate 値）、束縛、自己証拠排除、本人の在庫は §4.1 に従う。失敗は log と errors に残り、Fact は維持される。成功時は facts から除き、状態を retracted とし、log と fact_provenance に記録する。provenance の retractions は撤回ごとの行番号、証拠ID列、直前の昇格証拠を保持する。撤回後の revive に過去の昇格・撤回で使用済みの証拠を含めると `duplicate-evidence:` で隔離される。

対立宣言は世界に属し、resume は世界が保持するすべての対を検査する。保存と再生は retracted とその履歴を保持する。amend 内の retract は試行世界で検証し、パッチ昇格時に実世界へ反映する。L0 の保護は従来どおりで、rollback_patch は適用前スナップショットを復元するため、撤回した Fact が復活し得る。

版履歴：v4.0 は状態遷移と昇格検証を改訂した。§4.19 により version 3.x は拒否する。明示版を持つプログラムは移行時に version 4.0 へ更新する。既存の無宣言シナリオはそのまま実行できる。

### 閾値の宣言と改正（v5.0）

主プログラムと読み込むモジュールの宣言部を通じて、世界に一つだけ `gate threshold <正整数リテラル>` を置ける。無宣言時は2。promote・revive・retract の閾値省略時は gate 値を使い、指定時は式の評価値と gate 値の大きい方を使う。番号付き個体にはさらに下限5を適用する。明示された gate と呼び出し側の正整数リテラルを静的に比較でき、後者が小さい場合は TypeError `threshold-below-gate:`。動的な閾値では log と検証失敗の detail に実効閾値を記録する。

gate の変更は L1 改正で行う。適用前の gate で証拠を検証し、昇格時に新しい値を反映する。保存・継続・巻き戻しは gate 値を引き継ぐ。

版履歴：v5.0 は §4.19 に従う非互換改訂。版宣言は省略または `version 5.0` を受理し、4.x を含む他 major と 5.1 以降の minor を拒否する。移行時は証拠数を見直すか、単独証拠で足りる世界では gate 1 を明示し、状態変更を行う L3 パッチを L2 以上へ変更する。

### 4.25 tick／イベントと制限付き反復

世界は単一の書き手が文順に更新する。この単一書き手意味論は並列実行戦略（§4.32）によって変更されない：並列単位は tick 本文の文の内側の式に閉じ、tick をまたがず、効果の確定は単一の手続きが固定順序で行う。論理時刻 `World.tick_count` は初期値 0。tick 本文が完了するたびに 1 を加え、ログに `line`・`statement="tick"`・`tick_count` を記録してから配送する。入れ子では内側が先に完了する。トップレベルの通常文では時刻は進まない。

`repeat N { B }` は進入時に N を一度だけ評価し、世界の状態を共有して B を N 回実行する。回数式には §4.13 の条件式と同じ原子と演算を使い、rng は純粋評価する。int 以外または負の整数リテラルは TypeError、実行時に得た負値は ProgramError（いずれも `repeat-count:`）。0 回でも本文を型検査する。任意の `as i` は本文だけで 0 から N−1 の int を束縛し、内側の反復では同名の外側の束縛を遮蔽する。束縛自体の steps は 0。各反復の let 環境は進入時の環境から開始し、外側の view の借用制限を引き継ぐ。トップレベル、tick、view、分岐、実行時 proc、amend、ハンドラで使える。`tick N { B }` は `repeat N { tick { B } }` の糖衣である。

各反復の開始前に本文とは別に 1 step を課金する。空の本文も同額で、0回なら反復分は0となる。通常の tick は本文のほかに 1 step を消費する。回数形の事前展開は行わない。上限超過は §4.18 の LimitError で、amend の試行中なら理由とともに隔離する。while と proc 再帰は引き続き認めない。

`emit name` は 1 step で発生をログに記録し、配送待ちの列に加える。setup、宣言部、author 内では使えず、author 内の診断は `runtime-effect-in-author: emit` とする。`on name { B }` は主プログラムのトップレベル宣言で、同名の二重登録は `repeated-handler:`。本文は tick と同じ実行時文脈で、宣言、setup、amend、author 効果を禁止する。宣言自体は steps を消費しない。

導出ビューの境界は実行開始、最外 tick 完了、トップレベル文完了である（§4.31）。したがって、同じ tick（または amend の試行ブロック）の中では、そのブロックで起きた変更は導出クエリからはまだ見えない。例えば `tick { forge r by a  propose listof has by a as v }` の listof は forge 前の在庫から導出し、forge の結果を見たい場合は `tick { forge r by a }` と `tick { propose listof has by a as v }` のように tick を分けなければならない。同じ理由で、提案関係への listof が含むのは、その文より前に完了した文の提案までであり、直前の文が listof 自身の提案だった場合はそれも含まれる。

配送点は tick 完了時とトップレベル終了時。各ラウンドは開始時に待っていたイベントを FIFO 順に一度ずつ処理する。ハンドラの emit は次のラウンドに追加し、ハンドラ内の tick でも再入しない。列が空になるまで続ける。ハンドラ本文には通常の steps を課金し、VerifyError は通常の検証・隔離経路で記録して配送を続ける。未登録イベントは発生ログだけを残す。内部イベントは §4.23 のホスト証拠登録簿に追加しない。log_ref の証拠にはホストからの明示的な対象束縛が必要である。emit と on の `line<N>`（N は十進数字列）は予約名として TypeError にする。

版履歴：v6.0 候補（T1）は tick 完了を観測可能にする。版宣言は省略、5.0、6.0 を受理する。移行時は tick ログを読む側で完了エントリを扱い、版宣言を 6.0 に更新できる。保存形式は独立の version 1 を維持し、旧世界・旧スナップショットに序数がない場合は 0 から開始する。resume は序数を累積し、再生は各セグメントの実行で復元する。

### 4.26 複合型・コレクション（リスト）

`[expr, ...]` は要素を左から順に評価する。同じスカラ型または宣言済み型 T からなる列の型は list[T] であり、混在・入れ子は `type-mismatch:`、末尾カンマは構文エラーとなる。空列 `[]` の型は list[never]。連結（+）と要素順を含む等価比較（==、!=）では空列の要素型を相手に合わせる。それ以外の要素型の不一致や順序比較は拒否する。連結は新しい値を返す。

`listof R` は一項関係 R の要素を、その正規表記のコードポイント順で並べた list[T] を返す。二項以上では各タプルを Fact と同じ正規表記の行文字列（例：`["umi", "fish", 2]`）に変換し、行文字列をコードポイント順に並べた list[str] を返す。

`len(xs)` は要素数（int）を返す。文字列リテラル1個を直接渡す `len("abc")` は従来の汎用 call として正規表記の文字列を返す。`xs[i]` は最優先の後置演算で、int の添字は 0 以上かつ要素数未満とする。リストリテラルに対する整数リテラル（負号を含む）の範囲外は著者時間の TypeError、動的な範囲外は実行時の ProgramError で、診断は共に `list-index:`。条件式でも各部分式に §4.10 の純粋評価を適用する。

let・propose・invent はリスト値を扱い、proc の引数は要素型まで照合する。リテラルの正規表記は `[1, 2]` の形で文字列要素は JSON 表記となる。要素の更新はできない。借用名は評価時の個数を保存する。素材名は文字列であり、在庫・証拠は従来の文と登録簿で扱う。resource_list と proof_list の文法は独立している。

保存形式 version 1 の提案値に `{"type":"list","elem":"int","value":[{"type":"int","value":1}]}` を追加する。空列は elem が never となる。スナップショットにも同じ形式を使い、再生は元のソースを評価する。§4.19 に基づき後方互換な追加として v6.1 候補とする。

リストに対する combinator の型・評価・会計は §4.28 に定める。

### 4.27 定義の内容アドレス

モジュール解決後の type・func・proc・rule・recipe は、名前に加えて内容アドレスを持つ。型検査器は著者時間に (種別, 名前) → ハッシュと、ハッシュ → (種別, 名前, 正規形) の台帳を構築する。ハッシュは正規形文字列の UTF-8 に対する SHA-256 の小文字16進表記とする。同じハッシュに異なる正規形が対応すれば ProgramError（`definition-hash-collision:`）とする。計算は steps や limits を消費しない。`cardinal.definition_hashes(source, modules=None)` は型検査に成功したときに前者の辞書を返し、失敗時は通常の例外を送出する。

正規形は構文木から作り、コメント・字下げ・改行位置・ソース位置を含めない。構成要素は空白1個で連結し、ブロックは `{`、記述順の各文、`}` を同様に連結する（空なら `{ }`）。式は §4.8 の render_expr、文字列は復号値の Unicode を保つ JSON 表記、整数は10進表記とする。

- type の正規形は `type <name> = Ctor(field: type, ...) | Empty`。変種とフィールドは宣言順。
- func は `func <name>(<param>: <type>, ...) : <rettype> = <render_expr(body)>`。
- proc は `proc <name>(<param>: <type>, ...)`、任意の `author` または `effects { a, b }`、本文ブロックを順に連結する。引数がないときも括弧を書く。効果原子は名前順に `, ` で連結し、空句は `effects { }` とする。句を省けば v7.2 のハッシュを保つ。requires は定義に含めない。
- rule は `rule <name> <json-string>` とする。
- 本体つき rule は `rule <name> <json-string> { <clause>; <clause> }`。句は宣言順、ヘッドと本体の間は ` :- `、項目と引数の間は `, `。否定は `not `、ガードは render_expr で描画する。
- recipe は `recipe <name> consumes <reslist> produces <reslist>` とする。各列は素材名のコードポイント順に整列し、`<material> x<count>` を `, ` で連結する。個数1も明示する。

| 文 | 正規形 |
|---|---|
| propose／invent | `<kind> <expr> by <actor> as <id>`（添字式は `<id>[<expr>]`） |
| promote／revive／retract | `<kind> <id> when evidence [>= <expr> ]with <proof, ...>`（proof は `<kind>(<name>)`、log_ref は `log_ref(#<name>)`） |
| quarantine | `quarantine <id> because <json-string>` |
| forge | `forge <recipe> by <actor>` |
| transfer | `transfer <material> x<count> from <a> to <b>` |
| discard／draw | `discard <material> x<count> by <actor>`／`draw <material> x<count> from source by <actor>` |
| enact | `enact <id>` |
| log／narrate | `<kind> <json-string>` |
| let | `let <name> = <expr>` |
| call | `call <name>(<expr>, ...)` |
| if | `if <expr> <block>`、else がある場合は続けて `else <block>`（else if はネストした if 文としてレンダリングする） |
| view | `view <holder> <material> as <name> in <block>` |
| tick | `tick <block>` |
| repeat | `repeat <expr> [as <ident>] <block>` |
| emit | `emit <name>` |

表にない文が本文のレンダリング対象になれば ProgramError とする。名前も正規形に含むので改名でアドレスが変わる。同一プログラム内の重複宣言は内容が一致しても従来の TypeError とする。編集後のプログラムにはその版の台帳のみが属し、以前のハッシュは引き継がない。

amend が宣言した定義について、昇格時に本文順の `{kind, name, before, after}` を Patch.definition_changes（tuple）と patch_log の昇格エントリに記録する。before は外側のプログラムでのハッシュ（新規なら None）、after は本文の定義のハッシュである。apply_live_patch の外側は program_source とする。隔離時の tuple は空で、patch_log には reasons のみが理由として残り、変更記録は付かない。宣言を含む amend の必要層は L1 のままである。

§4.12 の保存形式は版1のまま変更記録を往復する。古い Patch にフィールドがない場合は空の tuple とする。台帳は World に格納せず、run・resume・再生で各プログラムから再計算する。§6.4 の巻き戻しは世界のスナップショットを復元し、著者時間の台帳を操作しない。

world・actor は名前のみの宣言なので対象外とする。名前非依存ハッシュ、worth・source・gate・opposes のアドレス化、ハッシュをピン留めする構文、ハッシュ単位の検査キャッシュは将来の拡張とする。

### 4.28 純粋関数とコレクション combinator

`func f(x: int): int = x + 1` の本文は単一の式で、引数と戻り値の型を明記する。宣言済み型とそのリストも指定できる。関数は二級で、名前で適用または combinator から参照する。let の値・引数値・要素・提案値にはできない。呼出し元の let や借用は本文に入らない。本文ではパラメータ、リテラル、演算子、リスト・len・添字、純粋関数適用と combinator が使える。count・rng・origin of・status of・主張 call は `impure-func:`。分類時に未使用の定義にも戻り値の照合と循環検査を行い、直接・相互再帰は `recursive-func:`。前方参照を許す。

引数式は左から評価する。単一 STRING トークンの `greet("hi")` は従来の主張 call となる。文字列変数や連結式で渡せば func の適用となる。combinator と同じ名前の func を宣言しても、式原子では特殊形式が優先される。map・filter・fold の最後の識別子は宣言を直接参照し、同名の let の影響を受けない。

| 形式 | 入力 | 関数 | 結果と評価 |
|---|---|---|---|
| map(xs, f) | list[T] | (T) → U（スカラまたは宣言済み型） | list[U]、順に写像 |
| filter(xs, p) | list[T] | (T) → bool | list[T]、真の要素を順序通りに残す |
| fold(xs, init, f) | list[T], A | (A, T) → A | A、init から左畳み込み。A はリストも可 |
| sum(xs) | list[int] | ― | int、空なら 0 |
| max(xs) | list[int] | ― | int、最大値 |

空リストの型統一は §4.26 に従う。map・filter の空入力は空、fold は初期値を返す。入力値は不変。`max([])` は著者時間の TypeError、動的な空入力は実行時の ProgramError（ともに `empty-max:`）。本文の評価エラーはそのまま伝播する。

§4.18 の steps は通常の適用ごとに1、五つの combinator は処理要素ごとに1を加算する。要素関数の起動はその1に含み、本文内の適用・要素処理は別途加算する。上限超過はその式の位置の LimitError。if 条件・repeat 回数には通常と同じ課金を適用し、超過は条件を含む文に帰属する。ゼロコスト combinator の定義は §4.33 に従う。

宣言位置は §2.3 に従い、トップレベル直下の if の直接の子も分類時に登録する。モジュールの export と private-name: は proc と同じで、本文は定義元の可視性で検査する。amend の置換は §4.27 の台帳・変更記録の対象となる。定義はプログラム局所で、保存形式は版1を保つ。let を含むブロック本文、min 等の追加集約、名前非依存の内容ハッシュは将来の拡張とする。

### 4.29 効果とケイパビリティ

提案を根拠に状態を変更するには昇格済みの Fact を参照する。型検査では status of・origin of・proposal 関係とその導出先に依存する if 条件・反復回数で状態変更を制御すること、およびその値を証拠閾値に使うことを `proposal-condition:` で拒否する。let と手続き引数の束縛もたどる。promoted との比較だけでも許可しない。観測用の log・乱数列を進めない let とそれらを囲む if・repeat・view は許す。

proc の本文を次の閉じた集合で分類する。

| 原子 | 効果を持つ構文 |
|---|---|
| author | narrate、invent、著者手続きへの call |
| forge | forge、transfer、discard、draw |
| propose | propose |
| promote | promote、revive、retract、quarantine、enact |
| rng | 条件を含む式位置の rng 原子。変数名・素材名は数えない |

分類は再帰を拒否した呼出しグラフで推移的に和を取る。if の両分岐と入れ子の本文を調べ、emit からイベントハンドラへは辿らない。未使用の proc とモジュール内の proc も検査し、amend 内の定義は試行時に検査する。func の効果集合は空で、適用と combinator 自体には効果がない。

句を省略すると本文の推論集合を用いる。明示した effects 句の集合だけを上限として照合し、過大宣言は許される。未知名は `unknown-effect:`、重複は `repeated-effect:`、不足は宣言行で名前順の先頭について `undeclared-effect:` とする。推論した author に明示宣言がなければ先に `author-effect-in-runtime:` とする。従来の author 標識は明示宣言の要件を満たし、その proc を著者手続きに分類する。標識だけなら invent の種式に rng を使える。標識と effects 句の併記は `repeated-effect-declaration:` とする。著者手続きには §4.15 の本文・呼出し制限がある。effects 句による過大宣言だけでは著者手続きにならない。必要層・証拠ゲート・回帰判定には従来通り文種別と呼出し先の本文を使う。

モジュール解決後、amend のヘッダと本文、on ハンドラ、未使用の定義を含めて能力を推論する。author ブロック、著者手続き、narrate、invent は generation を要する。promote／revive／retract と amend の証拠列では witness が witnesses、log_ref が events、backing が backing を要する。material は在庫で完結し、numbered_instances を参照する証明構文はない。

主プログラムのトップレベルに requires を1回置ける。省略時は推論集合を要求し、明示時は宣言集合全体を要求する。型検査は未知名、重複名、再宣言をそれぞれ `unknown-capability:`、`repeated-capability:`、`repeated-requires:` とし、漏れは宣言行で名前順の先頭について `undeclared-capability:` とする。各句の名前は宣言名前空間に登録しない。

ホストは `required_capabilities(source, modules=None)` で型検査済みの要求を名前順のタプルとして取得できる。run／resume は型検査後、世界を変更する前に1回だけ grants の名前を照合する。**警告：grants の渡し忘れ＝全許可。** 省略または None で許可し、空集合で全拒否する。未知の認可名は ProgramError（`unknown-capability:`）、不足はそのサブクラス CapabilityError（`missing-capability:` に続き不足名を名前順に「, 」で連結）とする。後者の位置は requires の宣言行、省略時は None。typecheck 自体は認可を照合しない。

効果推論・宣言照合・認可検査には steps を消費せず、生成と証拠検証には従来の author／evidence カウンタを使う。要求と認可は世界の保存形式（版2）の外にあり、再生時は区間ごとの記録済み grants を適用する（末尾の P1 追補）。能力はプログラムの宣言とホストの認可の対である。プログラムはホスト対象を値として参照できず、能力を生成・コピー・文字列化する操作もない。帳簿と証拠ゲートの意味を再解釈する効果ハンドラは設けない。読み取り効果の原子化、actor 単位の認可、能力の細分化は将来課題とする。

### 4.30 構造化された主張とデータ型

`type quest = Deliver(item: str, dest: str) | Cancelled` は名目型を宣言する。変種が1個ならレコードになる。型を分類時に収集するため、フィールドは前方の型や自分自身も参照できる。値は明示的に構築した有限木である。型名はスカラや既存の宣言名と衝突できず（`repeated-type:`）、コンストラクタ名はモジュールを通じて一意で、func・proc・rule 名とも衝突できない。後発のコンストラクタは `repeated-constructor:`、未知の注釈は `unknown-type:` とする。export された型とその変種は通常の import 可視性に従う。宣言は効果を持たず、amend による置換は L1 として台帳に記録する。署名を置換する試行では後続文とイベントハンドラも検査し、既存の match が非網羅になる変更は隔離する。

`Deliver(dest: "mill", item: "wheat")` の名前つき引数は全フィールドを1回ずつ指定する。正規表記は宣言順の `Deliver(item: "wheat", dest: "mill")`。未知の変種・フィールド、欠落、重複はそれぞれ unknown-constructor・unknown-field・missing-field・repeated-field とする。引数なしの変種は裸の名前で構築する。フィールドつき変種の裸の使用は constructor-arity。後置参照 `v.f` はすべての変種が同じ型の f を持つときに限り全域であり、添字と連鎖できる。

`match task { Deliver(_, d) => d, Cancelled => "home" }` は対象を1回評価し、記述順で最初に一致した腕の式だけを評価する。match 自体に steps を1課金し、対象と選択した式には通常の会計・rng 規則を適用する。if の条件・repeat の回数では condition-match、func 本文では全腕が純粋性検査の対象になる。条件位置から呼ばれた関数内でも match と評価した部分式を通常どおり課金する。match の直後が開き丸括弧なら従来の呼出しであり、対象と腕が続かない裸の match は識別子となる。

パターンの位置引数は宣言順のフィールドに対応し、型と個数を再帰的に検査する。裸の名前は対象型の引数なし変種を優先し、その他はその腕だけに見える束縛子になる。外側の let は遮蔽できる。同じパターンでの名前の重複は repeated-binding。`_` は束縛を作らない。リテラルは対象と同型に限り、リストは束縛子とワイルドカードでのみ照合できる。各腕の結果は同じ型とし、空列は §4.26 に従い統一する。

著者時間に Maranget の有用性検査を行う。既出の行を先頭の変種で特殊化し、部分パターンをフィールド列へ展開する。完全な署名なら全見出しを検査し、不完全ならワイルドカードの既定行列を検査する。名目型の署名は全変種、bool は true と false、int と str の有限個のリテラルでは署名は常に不完全。各腕を順に検査して有用でない腕を redundant-arm（1始まりの腕番号）とする。最後にワイルドカードが有用なら non-exhaustive-match とし、宣言順で最初に被覆が欠けた変種名（スカラでは型名）を報告する。

propose は評価値を Proposal.value に、正規表記を expression と昇格後の Fact に保持する。証拠の `{"ctor":"Deliver","fields":{"item":"wheat","dest":"mill"}}` は変種と全フィールドを照合する。引数のない変種だけは fields を省略できる。フィールドにはスカラ、スカラ列、再帰的な claim を指定できる。let を介しても評価値で照合する。不正な束縛形は登録時に失敗し、再生区間には claim を JSON として保存する。invent は従来どおり生成文を expression、種式の評価値を value とするので、型つきの種式は構造照合できる。

対象外は文の match、or・ガード・リストパターン、生成文の型つきスキーマ、フィールド感応な opposes、ジェネリクス、フィールドの既定値と省略である。opposes は引き続き正規表記の対で照合する。

### 4.31 導出ルール層

本体を持つ rule は同名の読み取り専用の関係を宣言する。各句のヘッドの名前・項数は一致する。引数は句局所の変数、定数、または独立な無名変数 `_` で、ヘッドには無名変数を置けない。ヘッド、否定原子、ガードに現れる変数は肯定原子に現れる必要がある（unsafe-rule）。変数の列型は関係の列、定数の型、全句のヘッドを統一して求める。矛盾は type-mismatch。関係は module の可視性に従う。

基礎関係は有効な Fact の正規表記 fact(str)、全提案の表記・提案者・状態 proposal(str,str,str)、正数の在庫 stock(str,str,int)、recipe の宣言名・素材・個数 consumes(str,str,int) と produces(str,str,int)。これらの名前の導出宣言は reserved-relation。各非零項コンストラクタも有効な型つき Fact のフィールドを宣言順に並べた関係となる。ADT とリストの列値は構造的等値で比較する。未知関係は unknown-relation、項数違い・引数なしコンストラクタの関係参照は rule-arity。

肯定原子の結合、否定原子による除外、純粋な bool ガードの順に束縛を絞る。func の適用はガードとして解決する。ガードの自由名は句の変数に限り、世界読み取り・rng・主張は impure-rule。評価エラーは伝播する。未使用の定義も著者時間に検査する。負辺を含む強連結成分は unstratified-rule（成分で宣言順が最初の名前）。層の昇順に重複なしの集合へタプルを加え、最小不動点まで繰り返す。ヘッドで値を構築しないので領域は有限である。

式の関係原子は所属を bool で返す。listof は基礎関係と導出関係を §4.26 の順序付きリストへ変換し、未知の関係は著者時間に `unknown-relation:` とする。run／resume 開始・トップレベル文完了・最外 tick 完了でスナップショットを更新する。tick 内の入れ子・手続きも開始時の世界を参照する。配送時は各ハンドラの開始時点を参照する。試行はコピー世界で独立に計算する。最初の問い合わせで全層を計算し、新規の導出タプルごとに steps を1課金する。条件位置も同様で、同一スナップショットへの再問い合わせは無課金。肯定原子を宣言順に結合し、各接頭部の行の組が初めて揃う時点で部分束縛1件を数える。不動点反復の再走査は数えない。否定検査を通った束縛のガード内は通常課金し、偽でも探索・評価分を保持する。句の宣言順に探索・ガード分を確定してから新規タプルを固定順で課金する。超過時はその層の結果を公開せず、問い合わせ文で LimitError とする。入力が同一なら基礎関係を再利用できる。観測の境界と各スナップショットの実体化課金は保つ。

導出は Fact・提案・証拠を生成しない。集約・値の構築・本体内での問い合わせ式・増分評価は対象外。ビューは実行器だけが保持し、保存形式（版1）・世界ハッシュ・ログには含めない。復元・再生では世界から計算し直す。

並列実行戦略（§4.32）では、同一層内の各句の結合計算は層開始時点の関係集合に対する読み取り専用計算として並行実行できる。候補タプルは句の宣言順・句内の確定順で回収し、確定時に集合へ追加する。新規タプルの判定と課金は確定時に行うため、同一タプルを複数句が同時に産んでも二重課金にならない。最小不動点は一意であり、最終的な関係集合と新規タプルと生成された部分束縛の総数は反復の切り方に依存しない。課金の確定は層ごとに行い、層内では候補タプルを §4.32 の固定順序で1件ずつ数えて加算し、上限を超えた時点でその層の確定を中断して LimitError とする。中断した層のタプルは関係集合へ追加しない。

### 4.32 決定的並列（実行戦略）

並列は実行戦略としてのみ導入する。プログラムの構文・型規則・意味論は一切変えず、新しい文・式・宣言・文脈キーワードは追加しない（§2 の文法は v7.5 から変更なし）。著者が書くものは従来と完全に同じであり、並列かどうかはホストが実行時に選ぶ戦略の差でしかない。正しさは逐次参照意味論との一致で定義する：並列実行の観測可能な結果（直列化された世界のバイト列、`world.log`、`world.errors`、`World.usage`、送出される例外の種別と位置）は、逐次実行とバイト単位で一致しなければならない。

並列単位と認定条件：並行実行してよいのは、静的に独立性が示せる純粋評価だけである。対象は (a) combinator（map／filter）の要素評価、(b) 並列単位として認定された式の部分評価（func 適用の引数列・リストリテラルの要素列・二項演算の被演算子。ただし短絡評価が意味論である `and`／`or` と、選択的評価である match の腕は対象にしない）、(c) 導出ルール層の層内不動点計算（§4.31）、の3系統に限る。文列の実行そのものは並列化しない。部分木が並列単位の要素になれるのは、静的走査で次のすべてが示せる場合に限る：rng 原子を含まない（func 適用を経由する場合は到達するすべての func 本文を推移的に走査する）、関係問い合わせを含まない、主張 call を含まない、世界の読み取りは `count`／`origin of`／`status of` に限る、要素間に環境への書き込みを介した依存がない。認定できない要素が混ざる単位は単位全体を逐次経路で評価する。認定に失敗することはエラーではなく、常に安全側（逐次）へ倒れる。`fold` は蓄積子が次の要素の入力になる本質的に逐次な計算であるため並列単位にしない。`sum`／`max` は要素値の計算を並行化できるが、集約は添字順の逐次畳み込みで確定する。条件位置の式は並列単位にしない。

対象にしないもの：文列の実行、昇格系の検証（verify・矛盾検査・証拠照合）、在庫変更文、emit と配送、author 生成呼び出し（外部効果であり、呼び出し順がログ・提案の expression・失敗時の隔離順を決める）、rng を含む評価（draw の番号と値は評価順序そのものに依存する状態つき評価である）、関係問い合わせを含む式の部分評価、型検査・分類フェーズ。

固定順序と確定手続き：効果の確定（commit）は宣言された固定順序で行う。固定順序とは逐次参照意味論が効果を発生させる順序であり、文の間ではプログラムの実行順、式の内では部分式の出現順（引数列は宣言順、リスト要素は出現順、二項演算は左→右、combinator の要素は添字順）、導出の内では層の昇順→句の宣言順→同一句内では候補タプルの正規表記順とする。作業者（worker）は純粋な計算だけを行い、値・その要素に対する課金額・発生したエラーの候補を要素の位置（固定順序における序数）と組で返す。作業者は `World` への参照を持たず、開始時点の世界の読み取り専用スナップショットと固定された環境だけを受け取り、世界を直接変更することは構造的に禁止する。確定だけが世界を書く単一の逐次手続きであり、序数の昇順に値を並べ、課金を加算し、エラー候補があれば最も小さい序数のものを採用する。

エラー意味論：並列単位内で複数の要素がエラーを起こした場合、固定順序で最も小さい序数のエラーを採用し、それ以外は捨てる。採用されるエラーは逐次実行が送出するものと一致し、位置情報は採用されたエラー要素自身のものを用いる。エラーより後の要素について作業者が既に計算を終えていても、その結果と課金は確定しない。作業者側の予期しない例外は実行全体へ伝播し、公開実行境界で §4.34 の fault に変換する。

会計の前置規則：会計は「決定的な出来事の個数」で定義されるため、並列化は出来事を数える方法を変えるだけで総量は逐次と一致する。並列単位の確定では要素を固定順序に並べ、逐次実行が課金するのと同じ順序で1件ずつ加算する。途中で上限に達した場合はその要素の位置を伴う LimitError を送出し、それより後の要素の課金は行わない。これにより上限超過で止まった時点の usage まで含めて逐次と一致する。導出の課金と LimitError の層単位の中断規則は §4.31 に定める。author／evidence カウンタは並列対象の経路に現れないため従来どおり逐次に加算される。

条件・rng は逐次経路で通常課金する。並列単位内のリスト連結、導出の部分束縛・ガードにも同じ前置規則を適用する。

ホスト面：`run`／`resume` にキーワード引数 `parallel`（既定 False）と作業者数の `workers` を追加する。`parallel=True` のとき認定された並列単位を並行実行し、False のとき従来の逐次経路だけで実行する。作業者数は結果に影響しない。並列戦略の選択と作業者数は、世界の保存形式・world_hash・再生ログ・内容アドレス（定義ハッシュ）のいずれにも含めない。逐次で記録した区間の再生を並列で実行しても、並列で得た世界の再生を逐次で実行しても、最終状態は一致する。世界に並列実行由来のフィールドは追加しない。定義ハッシュはプログラムの構文が変わらないため v7.5 と同一値を保つ。

含めないもの：言語機能としてのスレッド／共有状態／async／await／チャネル／ロック等は導入しない。著者が並行性を書く構文は一切追加しない。文列・tick・配送の並列化、プロバイダ呼び出しの並列化・先行生成、並列度に依存する意味論（先に終わった分岐の採用、タイムアウトによる結果の切り捨て等）は一切導入しない。速度の保証はしない：合格条件は一致性であり、並列で遅くなるプログラムが存在しても意味論上の欠陥とは扱わない。

### 4.33 軽さとコストモデル

「隠れコストなし」を言語の原則とする。評価経路を下表の A（資源会計）、B（追加課金なし）、C（著者時間・ホスト時間）のいずれかに分類する。未分類の経路は仕様の欠陥である。A の単価はプログラムと開始世界から決まる出来事の個数で表す。壁時計時間・バイト数・索引の有無・作業者数は計量に用いない。

| クラス | 演算・経路 | 課金単位または根拠 |
|---|---|---|
| A | 文・宣言・setup・proc 呼出し・tick・ハンドラ本文 | 実行文につき steps 1。setup の hold は内包し、引数式・実行した子文は通常課金。 |
| A | 整数演算（v9.0、R1-i） | 各整数オペランドの語数は絶対値のビット長を64で割って切り上げ、最小1とする。乗算・除算・剰余は両辺の語数の積から1を引いた steps、その他の整数二項演算・単項負号は最大語数から1を引いた steps を演算前に加算する。整数の sum・max も各要素で累積値と要素の最大語数から1を引いて追加する。 |
| A | func・match | 適用・照合につき1。本文・対象・選択した腕は通常課金。 |
| A | map・filter・fold、sum・max | それぞれ処理・走査した要素につき1。 |
| A | リスト連結、rng | コピーする結果要素ごとに1。draw または条件プレビュー1回につきシードの語数分。絶対値が十進4300桁を超えるシードやホストで十進変換できないシードは integer-too-large: で中断する。プレビューは列・ログを進めない。 |
| A | 導出の実体化 | 部分束縛と重複を除いた新規タプル各1。ガード内の出来事も加算（§4.31）。 |
| A | if 条件・repeat 回数・導出ガード | 評価した式に通常単価を適用。短絡で省略した側は0。 |
| A | author 呼出し・証拠提出 | §4.18 の author・evidence へそれぞれ呼出し数・提出数を加算。 |
| A | repeat、文字列連結 | 反復ごとに1。連結の前に結果の Unicode コードポイント数を加算する。 |
| A | amend の世界コピー | 試行前に世界を起点に辞書の値・列の要素・オブジェクトの属性値を再帰走査する。ログ・既存スナップショットも含め、訪問64件ごとに64 steps（超過時は残り予算＋1まで）。端数は切り捨てる。昇格用保存を含むコピー費用の見積もりとして試行ごとに一度課金する。 |
| B | limits・requires・version・on、配送 | 宣言登録には実行課金がなく、配送の本文は実行文で計上する。 |
| B | リテラル・変数・上記の追加課金を除くスカラ単項／二項演算・リスト構築・変種構築 | ノード数・構築欄数は本文で固定される。要素式・フィールド式は通常課金。 |
| B | len・添字・フィールド・count・origin of・status of | 単一値へのアクセスで、要素ごとの走査課金はない。 |
| B | 文字列・リスト／ADT 等値 | 値サイズによる追加課金を免除する。等値は構築済みの値を比較する。文字列長・構造の深さに比例するホスト作業は残存事項。 |
| B | 関係所属・listof・同一スナップショットへの再問い合わせ、否定原子 | 実体化済みの結果を読み取る。否定検査は探索で計上済み。 |
| C | 字句・構文・型検査・分類・効果推論・内容アドレス | 著者時間の仕事。 |
| C | EDB 構築・索引化・listof の整列・作業者のスナップショットと並列基盤、保存・再生の駆動、区間開始・参照回帰・rollback 用のホスト側コピー | ホスト時間の仕事。再生区間と昇格後の本文は通常課金。 |

コピー課金直前の steps 残額を R とすると、amend の試行に進める世界の訪問数は最大 64×floor(R/64)＋63。ホストが保管する世界自体のバイト数には上限を設けない。

整数の語数は多倍長演算が扱うデータ量を表し、乗除算の積は語の組合せに対する保守的な見積もりである。これにより反復二乗は値が大きくなるほど早く上限に達し、1語の整数は従来の単価を保つ。

**ゼロコスト combinator** は、同じ要素処理を個別に並べたときと課金が一致する。引数評価後の `map(xs,f)` は各要素について「適用1＋その要素で実行した本文の課金」の総和を取る。filter の述語と fold の蓄積子も同じ規則に従う。要素関数の起動はこの1に含み、ノード自体の上乗せは0、空列の要素課金も0。sum／max の基本走査は1要素1であり、len・添字は単一アクセスである。

新しい演算には、データ量で仕事が増える経路を列挙し、経路ごとの出来事と単価、または本文サイズで抑えられる等の免除根拠を brief と SPEC に明記する。上記の値サイズに関する例外にも、新たな増幅経路を加える際はこの規則を適用する。

### 4.34 エラー意味論と回復経路

| 分類 | 発生時点 | 送出・記録 | 世界への影響 | 正規の回復経路 |
|---|---|---|---|---|
| TypeError | 主に著者時間（例：`1 + true`） | トップレベルの型検査で送出 | 実行前のため世界は不変 | 型・宣言を修正して再実行する |
| VerifyError | 実行中の検証時（証拠不足、状態違反など） | 世界の errors とログに記録し、後続文へ進む | 昇格検証の失敗は対象提案を隔離する。状態違反では元の状態を保つ（§4.6） | `status of` と理由を確認し、証拠不足で隔離された提案には追加証拠を添えて `revive` する |
| ProgramError | 著者時間（未知の文など）または実行時（値に依存するゼロ除算など） | 通常は呼び出し側へ送出 | 実行前の拒否では世界は不変。実行中なら当該 run／resume の変更を破棄し errors に診断を追記する | 原因となった文・入力を修正し、初期状態または保存済みの世界から再実行する |
| LimitError | 実行時（steps 等の上限超過） | 通常は `limit-exceeded:` を送出 | 実行を中断し当該区間の変更を破棄、errors に診断を追記する | 処理量を減らすか、プログラムの宣言とホストの上限を見直して再実行する |
| CapabilityError | 実行前（ロード時の認可） | 不足する能力を `missing-capability:` で送出 | 認可は文の実行に先立つため世界は不変 | 必要な能力を減らすか、ホストで許可を見直して再実行する |
| amend 内の検証・試行失敗 | 改正処理中（本文の LimitError を含む） | patch.reasons、patch_log と world.errors に記録 | 本文を隔離し、試行会計を残す。区間全体が中断した場合は区間の原子性が優先する | 理由と残予算を確認し別 ID で改正する |

run は新しい世界を作り、実行が正常に終わってから返す。resume は区間全体の成功時に呼び出し元の世界へ反映する。実行時の中断では開始世界の errors に runtime-fault: を1件追加し、診断を含む世界を送出例外の world に保持する。run の開始世界は空である。amend はパッチの検査・試行中の ProgramError（TypeError 等の派生型を含む）を理由に記録してパッチを隔離し、失敗した試行世界を採用しない（§6）。 run／resume は準備中の言語外例外を ProgramError に変換する。実行中の言語外例外も ProgramError として区間を中断する。中断までの累積使用量は例外の attempted_usage に保持し、世界の usage は開始時の値を保つ。

author 内でプロバイダが送出した GenerationError はランタイムが捕捉し、`generation-failed:` の VerifyError として記録して後続文へ進む。narrate は提案を作らず、invent は対象提案を隔離する。生成に失敗した提案は revive でも昇格できない（§4.9）。

**設計決定。** 一般の try/catch 捕捉構文は導入しない。言語充足度の項目25を「思想上持たない」に分類する。

1. 著者コード・入力の誤りやホストの上限・認可違反を言語内で握り潰すと、部分実行された世界が正史として残る。これは失敗を明示する信条5と、決定性・再生の前提に反する。
2. 世界側の検証失敗と生成失敗は、状態遷移と理由の記録で表現できる。証拠不足からは `status of` と `revive` で回復でき、一般の捕捉構文を必要としない。
3. 世界単位の回復には、昇格済みパッチの `rollback_patch`（§6.4）と保存済みスナップショットの復元（§4.12）がある。部分実行の巻き戻しを加えるには、どの文までを正史とするか新たに定義する必要があり、その複雑さは利点を上回る。

部分実行の世界を正史化せずに回復できる意味論が提示された場合に限り、この決定を再検討する。

### 4.35 分割コンパイルとライブラリ配布

バイナリ形式の分割コンパイルは導入しない。理由は次の3点である。

1. ソースから型検査を経て実行する経路を一本に保つ。別経路で成果物を受理すると、ソースとの等価性、§4.19 の言語版への適合、成果物の改変の有無をそれぞれ検証する必要が生じる。
2. 実行時 LLM 予算ゼロの決定的な実行と、§4.12 のソース再実行による再生を維持する。キャッシュ自体が決定的でも、成果物からの再現手順を別に維持する必要が生じる。
3. 現行規模では著者時間の解決・型検査がメモリ内で完結し、回帰一式は秒単位で走る。コンパイル時間が実測上の問題になった場合に限り、型検査済み AST の決定的な直列化をソースハッシュに束縛する方式を再検討する。

配布単位は §4.17 の `modules` 辞書（モジュール名からソース文字列への写像）とマニフェストの組である。マニフェストの `name` は空白以外を含む配布名、`language_version` は受理可能な処理系の版の閉区間である。`min` と `max` はそれぞれ非負整数の配列 `[major, minor]` で、同じ major 内で min ≦ max とする。`modules` はモジュール名ごとに、ソースを改行も含めそのまま UTF-8 にしたバイト列の `sha256`（小文字16進）と、公開名の一覧 `exports`（重複を除く文字列昇順）を記録する。

受け入れ側のホストは次の順で検証する（参照実装 `library_manifest.py`）。

1. 配布名と版範囲の形式を検査する。§4.19 を下限に準用し、現行の `cardinal.LANGUAGE_VERSION` が同じ major で、minor が下限以上かつ配布者の指定した上限以下であることを確認する。
2. ソース辞書とマニフェストのモジュール名集合の完全一致を確認する。各モジュールの SHA-256 を再計算して照合し、そのソースを Cardinal の構文解析器で読み、トップレベルの export 宣言から得た一覧を照合する。
3. 不一致はコード付きの `ValueError` で拒否する。全件合格後、ホストは同じソース辞書を §4.17 の著者時間解決へ渡す。import の解決、可視性検査と型検査は従来どおりそこで行う。

U1 の `definition_hashes` は定義単位の内容を識別する。配布時の SHA-256 はコメント・空白も含むモジュール全文を識別し、個々の定義ハッシュと用途を分ける。配布メタデータの追加による言語版の変更はない。

### 4.36 テスト可能性の分業

項目45の判定は「言語内テスト構文＝思想上持たない／ホスト側テスト基盤＝実装済み」とする。`assert` 等の言語内テスト構文は導入しない。

- **言語内**では、証拠ゲートが証拠の充足を、状態機械が遷移の可否を実行時に検証する。この役割は既に両者が担っており、追加の `assert` を必要としない。著者は `if` と `status of` で隔離を検知し、証拠を補って `revive` した後も状態を確認できる（§4.34）。
- **著者時間**では、型検査でプログラムの型の整合性を実行前に確認する。
- **ホスト側**では、シナリオ照合、正本 sim との crosscheck、プロパティ検証（§4.20）で結果を判定する。世界の外で合否を判定することで、「AI はランタイムではなく著者」という分業を保つ。

実行時 `assert` が条件不成立で実行を中断すると、それまでに部分実行された世界の扱いが問題になる。これは部分実行の世界を正史化しないという §4.34 の決定と衝突する。

§4.35 のライブラリ配布が発展し、ホストを介さず `.cardl` 単体で配布・実行する形態が生まれた時に、この決定を再検討する。

### 4.37 ランタイム API の安定性

ホストが Cardinal を埋め込む際、次の名前と呼び出し規約を安定対象とする。

- **cardinal.py** の関数は `run`、`resume`、`typecheck`、`definition_hashes`、`required_capabilities`、`language_version`、`format_diagnostic`。データ型は `World`、`Proposal`、`Patch`、`ADT`、`VerifyError`。例外は `ProgramError` とその派生型 `TypeError`、`LimitError`、`CapabilityError`、および `Exception` を直接継承する `GenerationError`。生成プロバイダは `GenerationProvider` と `MockProvider`。このモジュールでは `__all__` が安定対象の全名を列挙する。
- **livepatch.py** の関数は `apply_live_patch`、`rollback_patch`。
- **persistence.py** の世界の保存・復元・照合には `serialize_world`、`deserialize_world`、`save_world`、`load_world`、`world_hash` を用いる。再生には `run_with_replay`、`resume_with_replay`、`replay_world`、`serialize_replay_log`、`deserialize_replay_log` を用いる。

内部実装の `Parser`、`Token`、`Statement`、`evaluate`、`verify`、`render_expr` や、import 由来の名前（`copy`、`json`、`hashlib`、`re`、`sys` 等）は安定対象外であり、予告なく変更できる。

- **major**：安定対象の削除、既存の呼び出しと互換性のないシグネチャ変更、§4.12 で保存・復元する `World` フィールドの削除。これらは §4.19 の言語版 major の更新と同時にのみ行う。
- **minor**：既存の呼び出しと互換性のある引数の追加、新しい安定 API の追加。
- **その他**：文書や診断文言の変更。

公開リポジトリで RimWorld MOD 等の外部ホスト実装がこの API に依存し始めた時に、`World` の各フィールドを個別に保証するかを含め、保証範囲を再検討する。

### 4.38 入出力とホスト境界

**警告：grants の渡し忘れ＝全許可。** 登録簿、World の保管と直接変更を含むホスト全体が信頼境界である。resume はホストが直接書き換えた facts・提案状態・在庫・usage の正当性を再検証しない。ホストは世界への書き込み権限と保存元を管理する。区間の原子性は World に限り、外部プロバイダの副作用は取り消せない。

`rng(seed)` のシードは著者が選べる。結果を事前に探索して好都合な値だけを提出できるため、再生可能性は公平性を保証しない。言語はシードの事前確約も公平性の束縛も持たず、ホスト由来のエントロピーを注入しない。

Cardinal は言語内に IO 構文を持たない。外部の証言や出来事を事実の根拠にするには、ホストが登録した証拠を証拠ゲートで検証する。文が実行の途中で外部状態を読み取ると、同じプログラムと開始世界から同じ結果を再生できなくなる。外部との接点は次のとおりとする。

| 向き | 接点 | ホストの責務 |
|---|---|---|
| 入力 | `run(source)`、`resume(world, source)`、`modules` | プログラムとモジュールを渡し、再開時は開始世界を渡す。版の受理範囲は §4.19 に従う。 |
| 入力 | `witnesses`、`events`、`backing`、`numbered_instances` | 証拠・裏付け・番号付き実体を登録する。登録内容の真実性と actor の認証はホストが担う（§4.23）。 |
| 入力 | `provider` | 外部生成は著者時間に限り、生成物の昇格は証拠ゲートを通す（§4.9）。生成失敗時の隔離と継続は §4.34 に従う。 |
| 入力 | `limits`、`grants` | 資源上限と認可を渡す。プログラムの要求（`requires`）を許可するかはホストが決める（§4.29）。 |
| 入力 | `parallel`、`workers` | 決定的並列の実行戦略を選ぶ（§4.32）。 |
| 出力 | 戻り値の `World` と送出例外 | ホストが `log`、`errors`、`patch_log`、`usage` を参照し、世界の保存・再生（§4.12）や例外処理（§4.34）を行う。 |

ホストは証拠登録を認証済みの経路からのみ受け付け、その経路を著者側（生成パイプラインを含む）から分離する。witnesses・events・backing の各登録には、認証した実際の登録主体を `registrar` として記録する。

`emit`／`on` の配送は世界内で完結する。言語の文から外部へ直接書き出す経路は設けない。開始世界・プログラム・ホスト入力（著者時間の生成結果を含む）を同じにすれば、再生した世界を同じ `world_hash` で照合できる（§4.12）。

対話的入力・ストリーミング・実行中の外部応答待ちも「持たない」に含める。再検討するのは、再生可能な入力記録（入力ログ）を伴う形でのみとする。

### 4.39 デバッグとトレース

Cardinal は対話的デバッガを持たない。ブレークポイント、ステップ実行とその専用 UI、実行途中の状態検査 API・状態改変を含む。途中で状態を書き換えて再開すると、同じ開始世界と入力から同じ結果を得る決定性が崩れ、§4.12 の手続きログから正史を再現できない。直接の改変は証拠ゲートも迂回できる。これは、部分実行の結果を正史とすることを退けた E1（§4.34）と同じ判断である。

| 事後トレースの構成要素 | 実行後に確認できること |
|---|---|
| `World.log` | 実行順に文の痕跡をたどる。例えば `let` は行番号と原文を残す。 |
| `World.errors` | 構造化された検証エラーと位置情報から失敗の理由を調べる（§4.16）。 |
| `World.patch_log` | パッチの試行と昇格・隔離の経緯をたどる（§6）。 |
| `World.rng_log` | 乱数の種、抽選回数、結果、行番号を照合する。 |
| `World.snapshots` | パッチ ID ごとに巻き戻し用の状態を参照する（§6.4）。 |
| `persistence` の再生手続き | `run_with_replay` と `resume_with_replay` が記録した区間を `replay_world` で再実行し、最終状態の `world_hash` を照合する。外部 LLM 世界は §4.12 に従い `serialize_world` で保存する。 |

対話的デバッグを再検討するのは、再生ログに基づく事後検査で不足が実証された時、その範囲に限る。

### 4.40 移行の仕組み

非互換変更では、§4.19 の互換性規則と §4.37 の公開 API の変更区分に従い、次の手続きで移行する。

| 手続き | 内容 |
|---|---|
| major の更新 | 非互換変更を導入する版で major を進める。 |
| 版履歴への記録 | SPEC の版履歴に変更点と、旧版からの移行手順を記す。 |
| 旧 major の明示拒否 | 旧 major を宣言したプログラムは型検査時に `incompatible-version:` で拒否する。 |
| 著者による移行と回帰検証 | 著者は版履歴に沿って本文と入力を修正し、版宣言を更新する。回帰テストで意図した結果を確かめる。 |

自動変換は提供しない。版宣言だけを自動で書き換えるツールもこれに含む。例えば v9.0 への移行では、どの独立した出所が命題を裏付けるかを著者が判断し、証拠をその命題に束縛する必要がある。宣言だけを付け替えると旧 major の明示拒否を迂回し、本文の移行が済んでいないまま現行の意味論で実行される。

非推奨警告は設けない。§4.19 の受理表で互換性は受理か拒否に決まる。同じ major の旧 minor は後方互換の範囲であり、移行を促す対象ではない。

自動変換を再検討するのは、同一の機械的な移行手順が複数の major 変更で繰り返し必要になったことが実証された時、その手順の範囲に限る。

### 4.41 形式保証と実証的検証

Cardinal は型健全性の形式証明を持たない。理由は次の3点である。

1. 著者時間に型エラーを拒否し、型検査を通ったプログラムを安全に実行できることが実務上の目的である。生成テストと正本 sim との照合で、改訂ごとにその根拠を確かめられる。
2. 現行の意味論は SPEC の散文と実装で定めている。機械証明には、まず型付け規則と実行規則を機械可読な形式意味論として定義する必要がある。
3. v9.0 まで意味論の改訂が続き、規則が変わるたびに証明の更新が必要になる。生成テストは各改訂で再実行できる。

| 検証基盤 | 確かめる性質 | 検証の限界 |
|---|---|---|
| well 群（§4.20） | 型検査を通った生成例が例外なく実行できること（進行性に相当） | 固定シードで生成したテンプレートの範囲に限る。全プログラムの進行性は証明しない。 |
| ill 群（§4.20） | 生成例の型エラーを期待する診断で著者時間に拒否すること | 同じ生成範囲に限る。実行の各ステップで型が保たれるという保存定理は証明しない。 |
| 決定性（§4.20） | 同じシードでの生成結果と、同じ well 例の実行結果が再現すること | 生成範囲外の入力に対する決定性は保証しない。 |
| 正本 sim との照合（§4.36） | 共通のシナリオで言語と正本 sim の判定・拒否理由が一致すること | 照合した入力に限る。両実装の全入力での同値性や型健全性の証明にはならない。 |

言語の意味論が安定して改訂頻度が下がった時、または外部の検証者が形式意味論を要求した時に、形式意味論の新設から再検討する。

### 4.42 型注釈と型推論の分業

Cardinal は let への型注釈、一般の型推論、多相を導入しない。理由は次の3点である。

1. 署名に型を明記するため、呼び出し境界で著者の意図を読み取り、入出力の型を監査できる。
2. 式の型は構文とその場の束縛から局所的・決定的に決まる。let の右辺の型を再び書く必要も、一般の型推論で解くべき曖昧さもない。
3. 手続きの効果は呼び出し先にも依存し、署名だけでは分からない。本文と呼び出し先をたどって効果を列挙する手間は、効果推論が既に担う。

| 対象 | 型付け・検査の規則 |
|---|---|
| 署名 | 注釈必須。proc の引数（§4.15）、func の引数と戻り値（§4.28）に型を明記する。 |
| 式 | 局所型付け。let は右辺の型を束縛に保持し、使用箇所で照合する。 |
| 効果 | 推論は §4.29 の効果集合に限る。effects 句を明記した場合は宣言集合を上限とし、推論集合がその範囲に収まることを検査する。 |

型変数を要する再利用可能なライブラリ手続きの需要が、署名の複製では賄えないと実証された時に限り、その手続きに必要な範囲で再検討する。

## 5. 次の歩

U7 は v8.0 で完了した（§4.33）。

U6 は v7.6 で完了した（§4.32）。

U5 は v7.5 で完了した（§4.31）。

U4 は v7.4 で完了した（§4.30）。

U3 は v7.3 で完了した（§4.29）。

U2 は v7.2 で完了した（§4.28）。

N1〜N11、S2、S1 に続き、v4.0 で S4「Fact の撤回・矛盾検出」が完了した。公開準備 A1 の版表記は公開実行時に同期する。v5.0 で S3 の gate 宣言と amend の必要層検査を追加した。

## 6. 層構造と amend（ライブパッチ）

| 層 | 対象 | 改正の条件 |
|---|---|---|
| L0 核 | 検証ゲート、帳簿と資源保存、決定性、隔離機構 | 言語の内側からは改正できない。 |
| L1 世界法 | ルール・予算・閾値 | 最も重い手続き：証拠ゲート（下記）＋試行実行＋効果確認＋候補世界回帰の全合格。 |
| L2 振る舞い | NPC・クエスト・イベントのロジック | ライブパッチの主な対象。試行実行＋効果確認＋候補世界回帰の合格で昇格し、失敗時は隔離する。 |
| L3 表層 | テキスト・表示用パラメータ | 最も軽い手続き：試行実行＋効果確認のみ（回帰は行わない）。 |

| 必要層 | 本文の静的効果 |
|---|---|
| L1 | recipe、worth、source、gate、opposes、world、actor、rule、proc などの宣言 |
| L2 | forge、draw、transfer、discard、promote、revive、retract、enact、quarantine、propose、invent などの状態変更。式が乱数列を進める場合も含む |
| L3 | log、状態を変えない let、内側がすべて L3 のブロック |

検証時には if の両分岐、view・tick の内側、call 先の手続きをたどり、最も重い必要層を採る。申告が軽い場合は本文を試行する前に VerifyError で隔離し、必要層と原因を記録する。宣言の不足は `declaration-in-amend:`、実行文の不足は `insufficient-layer:` とする。重い層の申告は許可し、証拠ゲートとライブ回帰は申告層に従う。

上位層は下位層の保証を書き換えられない。下位層の不変条件に触れるパッチは隔離する。
試行実行（原子性）と効果確認は全層共通の保証であり、層の軽重は証拠ゲートと回帰の要否でのみ分化する。
巻き戻しのために変更履歴を保持する。各 amend のログ（patch_log）にはパッチ ID、対象層、著者（actor）、
発案元（origin は user または ai）、昇格・隔離の結果に加え、その理由（reasons）を必ず記録する。

amend の生成規則と配置は §2 に従う。本文の setup／hold は許可しない（§4.22）。
構文上は `layer L0` も書けるが、検証時に必ず
`layer-violation:` で隔離され、本文は一度も実行されず、証拠ゲートも型検査も行われない。

v9.0（R1-g）では、改正で関数・手続きのシグネチャ、型定義、または関係の列型が変わる場合、試行時に改正後の宣言環境で後続文とイベントハンドラを再検査する。型が整合しない場合は理由を記録して改正を隔離し、元の宣言で実行を続ける。

v9.0（R1-h）では、全層で試行・適用のそれぞれが空の配送待ち列から始まる。本文の tick はその列のイベントを配送する。本文終了時に残ったイベントは破棄する。主プログラムの保留イベントは元の順で次の通常配送点まで保持し、改正内の tick は世界の tick_count を進めず、時刻の完了ログも追加しない。

### 6.1 証拠ゲート（L1 必須、他層は宣言時に検証）

- amend ヘッダの `with` 句は証拠（§4.1 の proof_list）を宣言する。L1 では必須であり、
  欠落した場合は `missing-evidence:` の VerifyError で隔離される（型エラーではない。証拠の成否は
  世界の状態に依存する検証事項であり、§4.3 の区分どおり隔離で処理する）。
- 宣言された証拠は層を問わず必ず検証される（黙って捨てない）。閾値は L1 が改正前の `max(2, gate)` 件、L2／L3 は1件（宣言した証拠全件の実在と相異性）。
  material 証拠はパッチの著者（actor）に束縛される（§4.6 の F7 決定と同一）。
- 全層で登録の `expression` は §4.27 の本文ブロックの正規形（例：`{ gate threshold 3 }`）と照合する。L1 の閾値に数えるのは、対象 ID と本文の両方に束縛された独立した出所のみ。著者の在庫である material と `about` のみの登録は検証するが、L1 の件数に含めない。L2／L3 では registrar と対象の束縛のみでも登録証拠を数える。material はどの層の改正にも算入しない。
- 検証に成功した証拠の出所 ID は Patch.evidence_ids に保持される。ゲートは本文の試行実行より先に評価される。

### 6.2 昇格手続き（インタプリタ内）と効果確認

amend はまず提案に相当する値 Patch を作る。インタプリタは（L0 を除き）証拠ゲートを通した後、
現在の世界の複製で本文を試行し、型エラー・文の実行エラー・新たな検証エラーがあれば、
その理由を記録して隔離する。試行に成功した場合のみ本文を実世界へ実行して昇格とし、
昇格の直前に適用前世界のスナップショット（在庫・提案・事実・エラー・ログ・事実と資源の出所）を保持する（6.4 の巻き戻し用）。

inline amend とライブ適用（`apply_live_patch`）は共通の効果確認と §6.3 の回帰判定を通す。パッチ本文から導かれる
期待（draw・transfer・discard・forge の正味の在庫差分、propose した提案の存在、promote／revive した事実の存在、
quarantine した提案の状態）が適用後世界に一致しなければ `effect-mismatch:` として隔離する。
どの段階で失敗しても、本文の変更は元の世界に残らない。検証・試行失敗は
patch.reasons と patch_log に加えて world.errors にも残す。ライブで指定する追加回帰は共通判定に合格した L1／L2 をさらに拒否できる。

### 6.3 候補世界回帰（L1／L2 のみ）

回帰は参照シナリオを独立に再実行することではない。参照シナリオ群（pip／goron／quest／yui／yui_pending）を
候補世界への継続（`resume`：既存世界の状態を種にした型検査＋実行）として複製世界で実行する。
goron の初期在庫は回帰用の複製に用意し、forge を継続区間で実行する。
シナリオの期待が差分として成立すること（例：goron シナリオは mithril-blade が +1、mithril-ore が ±0、
pip シナリオは c1 が missing-evidence で隔離される）を確認する。継続実行が例外で失敗するか
期待が崩れた場合、そのパッチは `regression-failure` で隔離される。L3 では回帰を行わない（6. 表参照）。

### 6.4 巻き戻し（rollback）

昇格済みパッチは `rollback_patch(world, patch_id)` で巻き戻せる。巻き戻しは昇格時に保持した
スナップショットから在庫・提案・事実・エラー・世界ログ・事実と資源の出所を適用前の状態へ復元した新しい世界を返す
（入力世界は変更しない）。規律は後入れ先出し（LIFO）：最後に昇格したパッチ以外は巻き戻せず、
順序違反・未昇格・未知のパッチは ProgramError で loud に失敗する。
livepatch モジュールのこの操作は、昇格後の通常活動を跨げない。昇格時の usage・エラー件数・ログ長と照合し、消費・撤回・隔離・実行時診断が介在すれば `rollback crosses subsequent activity` で拒否して記録を保持する。連続した昇格は途中に通常活動がない場合のみ逆順に戻せる。復元対象には法則・源泉・時刻・乱数列・本文適用前の usage も含む。昇格時の検査・コピーまでの会計はそのスナップショットに含まれる。
patch_log は巻き戻しの対象外で、昇格・隔離・巻き戻し（status = rolled-back）の全記録が履歴として残る。

v9.0（R1-k）では、十進整数リテラルは4300桁（ホストの変換上限がさらに低ければその桁数）までとし、超過は `integer-literal-too-large:` で拒否する。デコード後にサロゲートが残る文字列は字句段階で `invalid-unicode:` とする。公開 API の verify は backing、material、witness、log_ref 以外を `invalid-proof:` とする。

**P1 追補（2026-12-15、§4.1・§4.12・§4.29・§4.31・§6.2）**

- **証拠対象の順序。** 登録された `about` は ID の昇順に正規化して照合・来歴記録する。入力の並び・ホストの集合反復順は世界ハッシュに影響しない。登録者・対象・方向・閾値の意味は変えない。
- **再生の認可。** 明示された `grants` は再生ログの各区間に正規順の配列として保存し、その区間に適用する。空配列（許可なし）とフィールドなし（None、従来の既定）を区別する。旧ログの欠落項目から、当時明示された認可を復元・証明することはできない。世界ファイル自体にホスト認可を保存しない。
- **単列関係の射影。** リスト型の列の `listof` で得られる入れ子の行も保存・復元できる。同じ型の行を既存のリストタグで個別に表し、外側の要素タグは `list[T]` とする。内側の行がすべて空なら `list[never]`。通常のリストの既存表現や著者が直接書くリストの型検査は変えない。
- **改正の効果確認。** 試行で実行した反復回数と分岐、および改正自身の配送待ち列から実行されたハンドラを辿り、本文と同じ規律で在庫・提案・事実の期待差分を照合する。親区間の配送待ち列や未配送イベントを候補の効果に含めない。確認用の情報を世界の永続ログには追加しない。
- **証拠束縛の回帰。** 無登録者の旧形式を登録エラーとして検査する。登録者があっても束縛されない証拠の拒否と、登録者・方向・型付き束縛の既存検査は別に保持する。直接起動でも登録者の検査を含む。
- **互換性と範囲。** 版番号の扱いは受理時に判断する。未正規化の来歴を再生成した世界や、改正の判定が訂正された世界ではハッシュが変わり得る。旧スナップショットや run の証跡は旧ハッシュのまま保全し、上書きしない。過去の受理状態や未較正・未完の項目は変更しない。v10.0の完了認定保留は継続する。
