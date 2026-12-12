# SPEC — Positioning (opening section, bilingual)

*This file translates only the opening positioning of `SPEC.md` (v10.0).
The full specification is currently Japanese-only; the Japanese text is the
original and governs. A full English translation of the SPEC is a known,
wanted contribution — see the good-first-issues list.*

---

## English

**A language for worlds an AI keeps running.**
(Catchphrase, decided 2026-12-06.)

**Positioning.** Cardinal is a dedicated language built on the premise of a
world whose operator (master) is an AI. A game is one application of it; the
target is worlds an AI keeps running in general — simulations, virtual
spaces, communities, and the like. Cardinal presents itself as a recreation
of the Cardinal System from *Sword Art Online*, as a language in which the
AI remains the resident master *inside* the law (for details, see the
2026-12-06 decision in `PHILOSOPHY.md`).

An author (AI or human) writes the world and its stories in Cardinal; the
runtime does nothing but verification and promotion. LLM calls exist only at
authoring time and are unreachable from the runtime loop at the type level.

### The six principles, in brief (SPEC §1)

1. **Proposals.** A statement or claim is a first-class value, and is not a
   fact. `propose` produces a `Proposal<T>`; it cannot be implicitly
   converted to a `Fact<T>`. The only path is `promote`.
2. **Promotion.** Evidence and thresholds are built into the syntax.
   `promote … when evidence >= <threshold> with <proof…>` is the only route
   to facthood. A promotion below threshold fails loudly at verification
   time — it never passes silently.
3. **Resources are conserved (linear).** A `Resource` cannot be duplicated
   or silently discarded. Creation is written only as transformation of
   existing resources (`forge consumes … produces …`). Forging without
   material backing is rejected as `unbacked-forge` by type checking before
   execution, and stock is also checked at runtime.
4. **Author time and runtime are separate.** Only `author { … }` blocks and
   procedures declared as author procedures may carry LLM effects
   (`narrate`, `invent`, …). Using them in a runtime context is the type
   error `author-effect-in-runtime`.
5. **Determinism.** `rng(seed)` is the only source of randomness. There is
   no implicit access to the clock or the environment. Every state change
   is recorded in the event log via `log`, and must be replayable.
6. **Quarantine and provenance.** A proposal that fails verification goes
   to `quarantine` — it is not silently dropped. The provenance of proposals
   and borrowed resources can be read with `origin of`.

*Honesty note (not part of the SPEC text): principles 2, 3, and 6 state the
design as specified. The current reference implementation enforces them
partially — the gaps an external review found (S1–S4) have since been
closed — see the README's Status section — and the remaining limits are
listed in `docs/known-limitations.md`. They are not softened in translation.*

---

## 日本語（原文）

**AIが運営し続ける世界のための言語。**（キャッチフレーズ、2026-12-06 決定）

位置づけ：Cardinal は「AIが運営者（マスター）である世界」を前提にした専用
言語。ゲームはその応用の一つであり、対象はAIが運営し続ける世界一般
（シミュレーション、仮想空間、コミュニティ等）に広がる。SAOのカーディナル・
システムの再現を掲げ、AIが法の内側で常駐のマスターであり続ける言語とする
（詳細は PHILOSOPHY.md の2026-12-06決定）。

著者（AI／人間）は Cardinal で世界と物語を書き、実行時ランタイムは検証と
昇格だけを行う。LLM 呼び出しは著者時間にのみ存在し、実行時ループからは
型レベルで到達できない。

### 中核原則の要約（SPEC §1）

1. **提案（propose）**：発言・主張は一級の値であり、事実ではない。
   `Proposal<T>` は `Fact<T>` へ暗黙変換できず、変換は `promote` 経由のみ。
2. **昇格（promote）**：証拠と閾値が構文に組み込まれる。閾値未満の promote
   は検証時に loud に失敗する（silent に通さない）。
3. **資源は保存型（線形型）**：複製・暗黙の破棄ができず、生成は既存資源の
   変換（`forge consumes … produces …`）でのみ書ける。素材裏付けのない生成は
   型検査で `unbacked-forge` として拒否し、実行時にも在庫を照合する。
4. **著者時間と実行時間の分離**：LLM呼び出しを含む効果を持てるのは
   `author` ブロックと author 宣言付き手続きだけ。実行時文脈では型エラー
   `author-effect-in-runtime` になる。
5. **決定性**：`rng(seed)` はシード付き乱数の唯一の源。時刻・環境への暗黙
   アクセスは無い。全ての状態変化は `log` で記録され、再生可能でなければ
   ならない。
6. **隔離（quarantine）と出所（provenance）**：検証に失敗した Proposal は
   隔離へ送られ、黙って捨てられない。出所は `origin of <ident>` で読める。

（注記：上記は仕様としての記述です。現行の参照実装での強制は部分的であり、
外部レビューで見つかった不足（S1〜S4）は解消済みで（README の Status 参照）、
残る制限は docs/known-limitations.md に明記してあります。翻訳でもこの
注記を省略しません。）
