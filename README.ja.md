# Cardinal

**AIが運営し続ける世界のための言語。**

> マスターは、いつもAI。ただし、そのAIにも例外はない。

[English](README.md) | 日本語

> **状況バナー — 最初に読んでください。** Cardinal は**研究プロトタイプ
> （v0.x）**です。以下の原則は**設計目標**です。現行実装が実際に強制
> できている範囲は、下の「主張台帳」に主張ごとに明記し、不足は
> 「現在の位置づけ」に列挙します。（「Cardinal」という名のプロジェクトは
> 複数あります。これはAIが運営する世界のための言語です。）

Cardinal は、AIが運営者（マスター）であり続ける世界のための、小さく実験的な
プログラミング言語です。対象はゲームに限らず、AIがGMとして常駐する
シミュレーション、仮想空間、コミュニティまで広がります。

Cardinal が解こうとしている問題は単純です。流暢なAIは、語るだけで何でも
存在させることができます。NPCが「伝説の剣を作った」と言えば、その剣は
存在したことになってしまう — 世界の側が検証しない限り。Cardinal はその
検証を運用者の善意ではなく、言語そのものの中に置きます。

- **語ることは、存在させることではない。** すべての主張はまず `Proposal`
  （提案）であり、事実ではありません。証拠ゲートを通った `promote` だけが
  それを `Fact`（事実）に変えます。
- **世界は帳簿でできている。** 資源は線形で、鍛冶は実在庫を消費します。
  実行前と実行時の両方で照合され、物語と帳簿が食い違ったら帳簿が勝ちます。
- **AIは著者であって、実行時計ではない。** LLM呼び出し（`narrate`、`invent`）は
  著者時間にだけ存在します。実行時、世界は決定的な機械として回り、
  AIが眠っていても規則は変わりません。
- **マスターにも例外はない。** パラメータは宣言部にだけ置けます。
  世界を運営するAI自身も、宣言された法に縛られます。
- **間違いは消さず、隔離する。** 棄却された提案は出所つきで残り、
  証拠が揃えば `revive` で復活できます。削除の操作は言語に存在しません。

これらは設計原則です。現行実装がそのどこまでを実際に強制できているかは、
下の「現在の位置づけ」に正直に書きます。

思想の全文：[docs/PHILOSOPHY.md](docs/PHILOSOPHY.md)（日本語原文）
言語仕様（ドラフト）：[docs/SPEC.md](docs/SPEC.md)（日本語原文）

Cardinal の帳簿は、世界の中の素材と通貨の素朴な勘定です。
**ブロックチェーンではありません** — チェーンもトークンも合意形成もありません。

## なぜライブラリではなく言語なのか

「Pythonライブラリと型で足りるのでは」という反論は妥当です。ライブラリは、
呼び忘れなければ検査できます。Cardinal の関門は文法と型システムの中に
あります。`Proposal` が `Fact` になる経路は `promote` だけ、LLM効果は
実行時コードに**書くこと自体**ができず、裏付けのない `forge` は型検査を
通りません。保証が「飛ばせない場所」にあること — それが言語にする理由の
すべてです。現行実装がそれをどこまで果たせているかは、下の主張台帳の
仕事です。

## 主張台帳 — 実際に強制できていること

信条2は「帳簿が勝つ」。この README 自身にもそれを適用します。

| 主張 | 現状 | 根拠 |
|---|---|---|
| 主張が事実になるのは証拠つき `promote` 経由のみ | **強制できている**（機構として） | 状態機械＋型検査。シナリオ `pip`、`quest`、`stray` |
| 証拠がその命題の内容を裏付けている | **強制できている** | 証拠はホスト側の登録簿で対象の提案への束縛（`about`、任意で式の完全一致）を持ち、無束縛な証拠と提案者自身の証言は拒否される（`unbound-evidence:`／`self-evidence:`）（S1） |
| 鍛冶は実在庫を消費し、無裏付けの生成は起きない | **強制できている** | `forge` は宣言済み `recipe` に従い、生成は予算つきで宣言された `source` からの引き出しのみ（S2） |
| 資源の移動で出所が減らないことはない | **強制できている** | `transfer` は保持者間で在庫を移し、破棄は `discard` のみ。宣言された `worth` の保存は静的に検査される（`conservation-violation:`）（S2） |
| AIマスターにも例外はない | **強制できている** | 宣言部のゲート閾値が下限となり呼び出し側はそれを下回れず、`amend` の層は効果から計算され、軽い層の宣言は隔離される（`insufficient-layer:`）（S3） |
| 著者時間と実行時間の分離、実行時LLM到達不能 | **強制できている** | 型エラー `author-effect-in-runtime`、`test_author.py` |
| 間違いは隔離され、削除されない | **強制できている** | 削除に相当する遷移が存在せず、そのこと自体をテストで確認 |
| 全ての事実に出所があり `origin of` で読める | **強制できている**（インタプリタ内の提案・事実について） | `test_view_rng_origin.py`、シナリオ `origin_chain` |
| 決定性（シードつき乱数、イベントログ、再生） | コアは**強制できている**／LLM生成分は**部分的** | プロバイダ出力が再生入力としてまだ記録されていない |
| 型健全性 | **主張しない** | あるのは型検査器のプロパティベーステスト基盤であり、健全性の証明ではない。そのようにも呼ばない |

## Cardinal が守らないもの（脅威モデル）

Cardinal の検証は、証人・イベント・裏付けの**登録簿をホストが供給する**
ところから始まります。ホストが捏造した証人を登録すれば、ゲートはそれを
数えます。つまり信頼の根は現在、**言語の外**にあります。Cardinal が保証
するのは「登録簿が与えられれば、ゲートを通らずに事実になるものはない」
ことで、登録簿自体の正直さは保証しません。行為者（`by <actor>`）も著者の
宣言であり、宣言との照合はしますが認証はしません。これは未解決の欠陥
としてではなく、現在の設計の前提として明記します。ホスト境界の仕様化（誰が証拠を登録できるか、行為者をどう認証するか）が、
このプロジェクト自身の問題リストの最上位です。

---

## コードの味見

裏付けのない主張は、事実になりません。

```cardinal
propose claim("mithril-blade exists") by pip as c1
promote c1 when evidence >= 1 with backing(c1)
quarantine c1 because "no material backing"
```

鍛冶には実在庫が要ります。これは語りではなく、照合されます。

```cardinal
setup {
    hold goron mithril-ore x1
}
forge consumes mithril-ore x1 produces mithril-blade by goron
```

クエストが事実になるのは、独立した証拠が閾値に達したときだけです。

```cardinal
propose quest("deliver wheat") by tom as q1
promote q1 when evidence >= 2 with witness(milla), log_ref(#event42)
```

削除はありません。あるのは隔離と復活です。

```cardinal
propose entity("wisp") by system as e1
quarantine e1 because "foreign-entity: no provenance in this world"
revive e1 when evidence >= 2 with witness(ren), log_ref(#salvage-log)
```


## 提案のライフサイクル

すべての提案は下の状態機械を通ってだけ移動します。図は SPEC §4.6 の規範的な遷移表（§4.24 で追加された `retracted` 状態を含む）をそのまま映したもので、表が許さない遷移は含みません。検証に失敗した場合はエラーとして記録され、実行は続きます。削除への遷移は存在しません。

```mermaid
stateDiagram-v2
    [*] --> proposed: propose / invent
    proposed --> promoted: promote — verification passes
    proposed --> quarantined: promote — verification fails
    proposed --> quarantined: quarantine
    quarantined --> promoted: revive — verification passes
    quarantined --> quarantined: revive — verification fails
    quarantined --> quarantined: quarantine (reason appended)
    promoted --> promoted: enact (state unchanged)
    promoted --> promoted: retract — gate fails, fact stays
    promoted --> retracted: retract — gate passes
    retracted --> promoted: revive with new evidence — verification passes
    retracted --> quarantined: revive — verification fails
```

## クイックスタート

必要なもの：Python 3.11+（標準ライブラリのみ、依存なし）。

```bash
git clone https://github.com/imonoonoko/cardinal-lang.git
cd cardinal-lang

# 参照シナリオを実行し、期待結果と照合する
python3 run_scenarios.py

# インタプリタのセルフテスト
python3 selftest.py
```

自分のプログラムを Python から実行する例：

```python
from cardinal import run

source = open("scenarios/quest.cardl").read()
world = run(source, witnesses=["milla"], events=["event42"])
print(world.facts)                       # {'q1': 'quest("deliver wheat")'}
print(world.proposals["q1"].status)      # 'promoted'
```

外の世界 — 誰が何を目撃したか、どの外部イベントが存在するか、何に裏付けが
あるか — は、ホストが `run(...)` の引数で供給します。Cardinal プログラムの
内側からは、時計・環境・ネットワークには到達できません。

同梱シナリオはすべて決定的な**モック**生成プロバイダで動くため、
クイックスタートにAPIキーもネットワークも要りません。実LLMプロバイダとの
接続は開発ツリーにはありますが、このリリースには**同梱しません**。

*作り方についての注記：Cardinal はAIの支援を受けて開発され、設計は外部の
AIモデルによるレビューも受けています。「AIの出力を鵜呑みにしない言語」が
作り方を隠すのは筋が通らないので、明記します。それらのレビューは作業材料
であって品質の証明ではなく、証拠として提示するのは上のテストとシナリオです。*

## リポジトリ構成

| パス | 内容 |
|---|---|
| `cardinal.py` | 参照インタプリタ：字句解析・構文解析・型検査・実行時 |
| `livepatch.py` | 層構造つきライブパッチ（`amend`）：試行実行・回帰ゲート・失敗時の隔離 |
| `persistence.py` | 世界の保存／復元と、イベントログからの再生 |
| `scenarios/*.cardl` | 例示プログラム。各ファイルがそのまま適合テストを兼ねる |
| `test_*.py`、`selftest.py`（リポジトリ直下） | インタプリタのテスト群 |
| `run_scenarios.py` | 上のクイックスタートで使うシナリオランナー |
| `docs/SPEC.md` | 言語仕様（v10.0、日本語） |
| `docs/PHILOSOPHY.md` | 仕様が従う思想（日本語） |

## 現在の位置づけ

**研究プロトタイプ — 完成した言語ではなく、「検証機構の骨格」の段階です。**

外部レビュー（2026年12月）が中核の主張を実装と突き合わせて検証し、
重大な穴を4件（S1〜S4）確認しました。4件ともその後、実装で塞ぎ、
テストで固定しました。盛らずに現況を書きます。

- **証拠と命題内容の結合（S1、解消済み）。** 証拠は登録簿側で対象の提案へ
  束縛され（`about`＋任意の式一致）、無束縛な証拠と提案者自身の証言は
  昇格に使えません。残る前提は登録簿自体の正直さで、これは言語の外の
  話です（脅威モデルの節）。
- **保存則（S2、解消済み）。** `forge` は宣言済みレシピに従い、宣言された
  `worth` の保存は型検査で担保されます。`transfer`／`discard` が正規の
  移動と破棄で、生成は予算つき `source` からの引き出しのみです。
- **マスターの例外（S3、解消済み）。** 昇格閾値には宣言部の下限があり、
  `amend` の層は効果から計算されます。効果に対して軽すぎる層の宣言は
  隔離されます。
- **事実の撤回と矛盾（S4、解消済み）。** 昇格済みの事実も同じ証拠ゲートを
  通す `retract` で撤回でき（履歴は残ります）、著者が `opposes` で宣言
  した対立ペアは事実として共存できません。ただし矛盾検出は宣言ベースで、
  v8.0 から主張は構造化された（型つきの）値を持てますが、検出の対象は
  宣言された対立ペアに限られ、意味的な矛盾の自動発見はしません。

一方で、実装とテストが済んでいるものもあります。`propose → promote /
quarantine → revive` の状態機械、著者時間と実行時間の分離（`author`
ブロックの外でLLM効果を使うと型エラー）、裏付けのない鍛冶と借用中資源に
対する静的検査、シードつき決定性乱数、出所の読み出し（`origin of`）、
モジュール、手続き、実行制限、コレクション、tick／イベント意味論、
そして複製世界で試行実行して失敗すれば隔離するライブパッチの経路です。

仕様は v10.0 で、まだ動いています。インタプリタは性能のためでは
なく、精読と照合のための Python 参照実装です。今の Cardinal の上に、
壊れて困るものは載せないでください。

先行する考え方も正直に挙げておきます（着想のすべてが新しいわけでは
ありません）。線形論理による資源システムの Ceptre、Move の資源型、
正当化つき真理維持（TMS/ATMS）、証明を伴うコード（proof-carrying code）。
Cardinal の賭けは組み合わせにあります。AIの出力を型つきの未信頼値として
扱い、昇格を事実化の唯一の関門にし、帳簿と層の規則まで同じ言語に収める
ことです。

## 背景

名前と出発点は『ソードアート・オンライン』のカーディナル・システム —
人間の運営者なしに世界を回し続けるAI — から取っています。ただし一点で
決別します。こちらのマスターは到達不能な絶対者ではありません。法は宣言
され、読め、検証でき、その法はAIマスター自身をも縛ります。また、無限の
クエスト自動生成と、人の内面の監視は、意図的に持ちません。

## ライセンス

Apache License, Version 2.0 です。[LICENSE](LICENSE) と
[NOTICE](NOTICE) を参照してください。

## 参加について

協力の入口は [CONTRIBUTING.ja.md](CONTRIBUTING.ja.md) にあります。
Issue と Pull Request を歓迎します。着手しやすい課題には
`good first issue` のラベルが付いています。
