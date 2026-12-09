# Glossary of core terms (EN / JA)

One-to-two-line definitions of Cardinal's core vocabulary, in English
and Japanese. Definitions follow the usage in `docs/SPEC.md` and
`docs/PHILOSOPHY.md`; the source section for each term is given at the
end of its entry.

---

**Proposal**
A first-class value created by `propose` or `invent`: a claim about the
world that is not yet a fact. It becomes one only by passing evidence
verification.
`propose`／`invent` で作られる一級の値。世界についての主張だが、まだ事実ではない。証拠検証を通って初めて事実になる。
(SPEC §1.1, §4.6)

**Fact**
A proposal that passed the promotion gate and is registered in the
world. It is held as the canonical form of the promoted expression
together with its provenance records.
昇格の関門を通り、世界に登録された提案。昇格した式の正規表記と、その provenance 記録として保持される。
(SPEC §1.1, §4.6, §4.24)

**Evidence**
Registered support for a proposal, of four kinds: `witness`, `log_ref`,
`backing`, and `material`. Evidence must be bound host-side to its
target (`about`, optionally an exact expression match); unbound
evidence and the proposer's own testimony do not count.
提案を裏付ける登録済みの根拠。`witness`／`log_ref`／`backing`／`material` の4種。根拠は対象への束縛（`about`、任意で式の完全一致）が必要で、無束縛な証拠と提案者自身の証言は数えない。
(SPEC §4.1, §4.23)

**promote**
The operation that turns a `proposed` proposal into a fact when its
evidence reaches the threshold. On failure the proposal is quarantined
instead.
証拠が閾値に達した `proposed` な提案を事実にする操作。失敗すると、提案は代わりに隔離される。
(SPEC §1.2, §4.6)

**quarantine**
The state that isolates a proposal whose verification failed, or that
was explicitly quarantined, with its reasons kept on record. Nothing is
deleted, and revival remains possible.
検証に失敗した提案、または明示的に隔離された提案を、理由の記録つきで隔てる状態。何も削除されず、復活の余地が残る。
(SPEC §1.6, §4.6)

**revive**
Re-verification of a `quarantined` (or `retracted`) proposal with
evidence: success promotes it, failure returns it to quarantine.
Reviving a retracted fact requires fresh evidence.
`quarantined`（または `retracted`）な提案を証拠で再検証する操作。成功すれば昇格し、失敗すれば隔離に戻る。撤回済みの事実の復活には新しい証拠が要る。
(SPEC §4.6, §4.24)

**retract**
The evidence-gated withdrawal of a promoted fact. The fact leaves the
world, but its history — provenance and the retraction record — is
kept.
昇格済みの事実を、証拠ゲートつきで取り下げる操作。事実は世界から外れるが、履歴（provenance と撤回記録）は残る。
(SPEC §4.24)

**author time**
The phase in which an author (human or AI) writes and amends the
world. Generation (LLM) effects exist only here, inside `author`
blocks; runtime can never reach them.
著者（人間・AI）が世界を書き、改正する時間。生成（LLM）効果はこの時間の `author` ブロック内にだけ存在し、実行時からは到達できない。
(SPEC §1.4, §4.9)

**gate**
The evidence threshold a promotion must reach. A world declares at
most one `gate threshold` (default 2); a call site may demand more,
never less.
昇格に必要な証拠数の閾値。世界に1つだけ `gate threshold` を宣言でき（既定は2）、呼び出し側はそれ以上を要求できても、下回ることはできない。
(SPEC §4.1 and the gate-threshold section, v5.0)

**layer**
The weight class of an amendment: L1 world law (heaviest procedure),
L2 behavior, L3 surface (lightest). A patch's layer is computed from
its effects; declaring a lighter layer than the effects require is
quarantined.
改正の重さの区分。L1＝世界法（最も重い手続き）、L2＝振る舞い、L3＝表層（最も軽い）。層は効果から計算され、必要より軽い層の宣言は隔離される。
(SPEC §6; PHILOSOPHY)

**provenance**
The recorded origin of a fact or resource — who proposed it, on what
evidence, through which amendments. It is readable in the language via
`origin of` and is never erased, not even by retraction.
事実や資源の出所の記録。誰が提案し、どの証拠で、いくつの改正を経たか。言語内では `origin of` で読め、撤回でも消えない。
(SPEC §1.6, §4.11)

**forge**
Creating a resource by consuming real stock, exactly as a declared
recipe prescribes. Creation without backing is a type error.
宣言済みレシピのとおりに実在庫を消費して資源を作ること。裏付けのない生成は型エラーになる。
(SPEC §1.3, §4.22)

**recipe**
A declaration that fixes what a `forge` consumes and produces.
Forging is possible only by referring to a recipe.
`forge` が消費・産出するものを固定する宣言。鍛造はレシピへの参照でのみ可能。
(SPEC §4.22)

**worth**
A declared per-unit value of a material. For recipes involving
worth-declared materials, the type checker enforces conservation:
total worth produced never exceeds total worth consumed.
素材に宣言する単位あたりの価値。worth 宣言済み素材を含むレシピでは、産出 worth の合計が消費 worth の合計を超えないことが型検査で強制される。
(SPEC §4.22)

**amend**
A live patch to a running world, proposed with a layer and an origin
(`user` / `ai`), tried on a copy of the world, and promoted only after
its layer's procedure — evidence, trial, effect check, regression —
passes. Failures are quarantined, and a promotion can be rolled back.
稼働中の世界へのライブパッチ。層と発案元（`user`／`ai`）つきで提案され、世界の複製上で試行し、その層の手続き（証拠・試行・効果確認・回帰）を通って初めて昇格する。失敗は隔離され、昇格は巻き戻せる。
(SPEC §6)

**borrow (view)**
A read-only loan of a resource inside a `view` block. While borrowed,
the resource can be neither consumed nor produced, and the borrowed
name cannot escape the block; both are checked statically.
`view` ブロック内での資源の読み取り専用の貸借。借用中はその資源を消費も生成もできず、借用名をブロック外へ持ち出すこともできない。どちらも静的に検査される。
(SPEC §4.2)
