#!/usr/bin/env python3
"""Cardinal MOD コア

正本 sim（sim/world.py の validate / validate_rule、sim/bridge.py の
proposal_to_element / apply_proposals / revive_quarantined）の検証・昇格
ロジックを、ゲーム非依存・外部依存なしの単体モジュールとして抽出したもの。

- 標準ライブラリのみ。sim からは import しない（自己完結）。
- 理由文字列・判定順序は正本と完全一致させる（観測可能な契約、SPEC 第6節）。
- print は行わない。結果は戻り値の dict で返す。
- 設計の正本は mod/SPEC.md。判定が正本 sim／Unison 側と食い違う場合は
  正本側を正とし、本モジュールを直す（言語原則）。
"""
from collections import Counter
import hashlib
import json
import re

# 種別ごとのパワーバジェット（正本 world.py BUDGETS と同一）
BUDGETS = {"item": 50, "skill": 80, "quest": 30, "monster": 100}
COST_CAP = 100

# --- rule proposals: repeated patterns promoted to explicit rules ---
RULE_THRESHOLD = 2
SIGNIFICANCE_THRESHOLD_P3_INSTANCE = 5
RULE_CONTEXT = {
    "P1": "登録済み要素の素材利用",
    "P2": "同一製作者・種別の登録",
    "P3": "要素からの参照",
    "P4": "隔離理由",
}


def rule_statement(subject, count, pattern_id):
    """Fixed statement template for a rule proposal (no free-form rules)."""
    return (f"{subject} は {count} 件の {RULE_CONTEXT[pattern_id]} に現れる。"
            "この反復をルールとして明示するかはゲートで判定する。")


def validate_rule(prop, registry, rules=None, *, restore=False):
    """Validation gate for type=rule proposals. Empty list = pass.

    Recomputes the pattern from world state; never trusts the candidate's
    own count/evidence/statement claims. （正本 world.validate_rule の移植）
    """
    errs = []
    if not isinstance(prop, dict):
        return ["malformed: rule proposal must be an object"]
    pid = prop.get("pattern_id")
    subject = prop.get("subject")
    count = prop.get("count")
    evidence = prop.get("evidence")
    proposed = prop.get("proposed_rule") or {}
    if not isinstance(pid, str) or pid not in RULE_CONTEXT:
        return [f"malformed: unknown pattern_id {pid!r}"]
    if pid == "P4":
        return ["not-a-world-rule: P4 is gate-observation"]
    if not isinstance(subject, str):
        return [f"malformed: rule subject must be a string, got {type(subject).__name__}"]
    if not subject or not isinstance(evidence, list) or not evidence:
        return ["malformed: rule missing subject/evidence"]
    if not isinstance(proposed, dict):
        return ["malformed: proposed_rule must be an object"]
    if not all(isinstance(n, str) for n in evidence):
        return ["malformed: rule evidence must be strings"]
    if isinstance(count, bool) or not isinstance(count, int):
        return ["malformed: rule count must be int"]
    missing = [n for n in evidence if n not in registry.by_name]
    for n in missing:
        errs.append(f"missing-evidence: {n}")
    occurrences = Counter(evidence)
    for name, frequency in occurrences.items():
        if frequency > 1:
            errs.append(f"duplicate-evidence: {name}")
    effective_count = len(occurrences)
    if count != effective_count:
        errs.append(f"count-mismatch: count={count} != evidence={effective_count}")
    if effective_count < RULE_THRESHOLD:
        errs.append(f"below-threshold: count={effective_count} < threshold={RULE_THRESHOLD}")
    significance_subject = subject.partition("/")[0] if pid == "P2" and isinstance(subject, str) else subject
    if (pid in ("P1", "P2", "P3") and isinstance(significance_subject, str)
            and re.search(r"-\d+$", significance_subject)
            and effective_count < SIGNIFICANCE_THRESHOLD_P3_INSTANCE):
        errs.append(f"significance-below-threshold: count={effective_count} < "
                    f"significance-threshold={SIGNIFICANCE_THRESHOLD_P3_INSTANCE} for numbered-instance subject")
    if not missing:
        if pid == "P1":
            expected = [n for n, e in registry.by_name.items()
                        if subject in (e["params"].get("materials") or [])]
        elif pid == "P2":
            maker, _, kind = str(subject).partition("/")
            expected = [n for n, e in registry.by_name.items()
                        if e["params"].get("maker") == maker and e["kind"] == kind]
        else:  # P3
            expected = [n for n, e in registry.by_name.items()
                        if subject in (e.get("refs") or [])]
        saved_names, expected_names = set(evidence), set(expected)
        matches = saved_names <= expected_names if restore else saved_names == expected_names
        if not matches:
            errs.append(f"pattern-mismatch: {pid} recomputed evidence for "
                        f"{subject} is {sorted(expected)}")
    if proposed.get("scope") != subject:
        errs.append(f"scope-mismatch: scope={proposed.get('scope')!r} != subject={subject!r}")
    if proposed.get("statement") != rule_statement(subject, count, pid):
        errs.append("statement-mismatch")
    if any(r.get("pattern_id") == pid and r.get("subject") == subject
           for r in (rules or [])):
        errs.append(f"duplicate-rule: {pid}/{subject}")
    return errs


def content_hash(element):
    """要素の内容ハッシュ: 正規化JSON(sort_keys + 区切り固定)の sha256"""
    payload = {
        "kind": element["kind"],
        "name": element["name"],
        "params": element["params"],
        "refs": sorted(element["refs"]),
        "origin": element["origin"],
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def make_element(kind, name, power, cost=0, refs=None, origin="procedural", extra=None):
    params = {"power": power, "cost": cost}
    if extra:
        params.update(extra)
    return {"kind": kind, "name": name, "params": params,
            "refs": list(refs or []), "origin": origin}


class Registry:
    """内容ハッシュで要素を登録するレジストリ"""

    def __init__(self):
        self.by_name = {}
        self.hashes = set()

    def names(self):
        return list(self.by_name.keys())

    def get(self, name):
        return self.by_name.get(name)

    def register(self, element):
        h = content_hash(element)
        element["hash"] = h
        self.by_name[element["name"]] = element
        self.hashes.add(h)
        return h


_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def name_error(name):
    """要素名の検証。問題があれば malformed 理由文字列、無ければ None。"""
    if name is None or (isinstance(name, str) and name == ""):
        return "malformed: missing name"
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        return f"malformed: invalid element name {name!r}"
    return None


def validate_element(element, registry, npcs=None, *, materials_consumed=False):
    """検証ゲート（正本 world.validate の移植）。エラーメッセージのリストを
    返す(空 = 合格)。

    観点: パワーバジェット / 重複(ハッシュ・同名) / 参照整合 /
          世界状態との整合(NPC発言、または params に maker・materials のいずれかがある場合)
    """
    if not isinstance(element, dict):
        return [f"malformed: element must be an object, got {type(element).__name__}"]
    missing = [key for key in ("kind", "name", "refs", "origin") if key not in element]
    if missing:
        return [f"malformed: element missing keys: {', '.join(missing)}"]
    errs = []
    origin_ok = isinstance(element["origin"], str)
    if not origin_ok:
        errs.append(f"malformed: origin must be a string, got {type(element['origin']).__name__}")
    kind, name = element["kind"], element["name"]
    nerr = name_error(name)
    if nerr:
        errs.append(nerr)
    if not isinstance(kind, str) or kind not in BUDGETS:
        errs.append(f"malformed: unknown kind {kind!r}")
    params = element.get("params")
    params_ok = isinstance(params, dict)
    if not params_ok:
        errs.append(f"malformed: params must be an object, got {type(params).__name__}")
        params = {}
    power = params.get("power", 0)
    cost = params.get("cost", 0)
    power_ok = isinstance(power, int) and not isinstance(power, bool) and power >= 0
    cost_ok = isinstance(cost, int) and not isinstance(cost, bool) and cost >= 0
    if not power_ok:
        errs.append(f"malformed: power must be a non-negative integer, got {power!r}")
    if not cost_ok:
        errs.append(f"malformed: cost must be a non-negative integer, got {cost!r}")
    if power_ok and isinstance(kind, str) and kind in BUDGETS and power > BUDGETS[kind]:
        errs.append(f"over-budget: power={power} > budget={BUDGETS[kind]}")
    if cost_ok and cost > COST_CAP:
        errs.append(f"over-cost: cost={cost} > cap={COST_CAP}")
    refs = element["refs"]
    refs_ok = isinstance(refs, list) and all(isinstance(ref, str) for ref in refs)
    if not refs_ok:
        errs.append("malformed: refs must be a list of strings")
    if nerr is None:
        if origin_ok and params_ok and refs_ok and isinstance(kind, str) and kind in BUDGETS and content_hash(element) in registry.hashes:
            errs.append("duplicate-hash")
        if name in registry.by_name:
            errs.append(f"duplicate-name: {name}")
    if refs_ok:
        for ref in refs:
            if ref not in registry.by_name:
                errs.append(f"missing-ref: {ref}")
    # 主張と世界状態(職業・所持素材)の整合を照合する
    if npcs is not None and params_ok and (
            element["origin"] == "npc_utterance" or "maker" in params or "materials" in params):
        maker = params.get("maker")
        if not isinstance(maker, str):
            errs.append(f"malformed: invalid maker {maker!r}")
            return errs
        materials = params.get("materials")
        materials_ok = materials is None or (
            isinstance(materials, list)
            and all(isinstance(mat, str) for mat in materials))
        if not materials_ok:
            errs.append(f"malformed: materials must be a list of strings, got {materials!r}")
        # 経済が世界の物理学。素材ゼロの item の主張は検証ゼロで通ってしまう。
        if materials_ok and element["kind"] == "item" and not materials_consumed and not materials:
            errs.append(f"no-materials: {maker} item claim has no materials")
        npc = npcs.get(maker)
        if npc is None:
            errs.append(f"unknown-maker: {maker}")
        else:
            if element["kind"] == "item" and npc["profession"] != "blacksmith":
                # パン屋は food カテゴリの item だけ焼ける(職業規則の拡張)
                is_food = params.get("category") == "food"
                if not (npc["profession"] == "baker" and is_food):
                    errs.append(f"maker-not-blacksmith: {maker} is {npc['profession']}")
            if materials_ok and not materials_consumed:
                for mat, required in Counter(materials or []).items():
                    if required > npc["inventory"].get(mat, 0):
                        errs.append(f"maker-lacks-material: {maker} has no {mat}")
    return errs


def proposal_to_element(prop):
    """提案(dict)を要素(dict)へ変換する（正本 bridge.proposal_to_element の移植）。

    戻り値: (element, error)。構造的に不正な提案は element=None で error を返す。
    """
    if not isinstance(prop, dict):
        return None, f"malformed: proposal must be an object, got {type(prop).__name__}"
    ptype = prop.get("type")
    if ptype == "element":
        spec = prop
        origin = spec.get("origin", "proposal")
        maker = None
    elif ptype == "claim":
        spec = prop.get("element") or {}
        if not isinstance(spec, dict):
            return None, f"malformed: element must be an object, got {type(spec).__name__}"
        origin = "npc_utterance"
        maker = prop.get("speaker")
    else:
        return None, f"malformed: unknown type {ptype!r}"
    params = spec.get("params")
    if params is not None and not isinstance(params, dict):
        return None, f"malformed: params must be an object, got {type(params).__name__}"
    refs = spec.get("refs")
    if refs is not None and (not isinstance(refs, list)
                             or not all(isinstance(r, str) for r in refs)):
        return None, "malformed: refs must be a list of strings"
    if ptype == "element":
        extra = dict(params or {})
    else:
        materials = prop.get("materials")
        if materials is not None and (not isinstance(materials, list)
                                       or not all(isinstance(m, str) for m in materials)):
            return None, "malformed: materials must be a list of strings"
        extra = dict(params or {})
        # 発言の実体化: 発言者と必要素材を照合用パラメータとして埋め込む。
        # profession は自己申告であり信用しない(照合は世界状態の職業で行う)。
        extra["maker"] = prop.get("speaker")
        extra["materials"] = list(materials or [])
    kind = spec.get("kind")
    if not isinstance(kind, str) or kind not in BUDGETS:
        return None, f"malformed: unknown kind {kind!r}"
    nerr = name_error(spec.get("name"))
    if nerr:
        return None, nerr
    if ptype == "claim" and not maker:
        return None, "malformed: claim missing speaker"
    element = make_element(
        kind, spec["name"],
        power=spec.get("power", 0), cost=spec.get("cost", 0),
        refs=list(spec.get("refs") or []), origin=origin, extra=extra)
    return element, None


def _rule_exact_duplicate(prop, rules):
    """登録済みルールと内容まで完全一致する場合のみ duplicate とする。
    改変された再提案は duplicate で隠さず validate_rule で理由つき隔離する。"""
    if not isinstance(prop, dict):
        return False
    prop_rule = prop.get("proposed_rule")
    prop_evidence = prop.get("evidence")
    if not isinstance(prop_rule, dict) or not isinstance(prop_evidence, list) \
            or not all(isinstance(n, str) for n in prop_evidence):
        return False
    for r in rules:
        r_rule = r.get("proposed_rule") if isinstance(r, dict) else None
        r_evidence = r.get("evidence") if isinstance(r, dict) else None
        if not isinstance(r_rule, dict) or not isinstance(r_evidence, list) \
                or not all(isinstance(n, str) for n in r_evidence):
            continue
        if (r.get("pattern_id") == prop.get("pattern_id")
                and r.get("subject") == prop.get("subject")
                and r.get("count") == prop.get("count")
                and sorted(r_evidence) == sorted(prop_evidence)
                and r_rule.get("statement") == prop_rule.get("statement")):
            return True
    return False


class CardinalCore:
    """ゲーム非依存の Cardinal コア。

    registry / npcs / rules / quarantine を保持し、提案の適用
    （apply_proposals）と隔離の復活（revive_quarantined）を提供する。
    判定・ステータス・理由は正本 bridge と同一。print は行わない。
    hooks は任意の dict で、on_promoted(element) / on_rule_promoted(rule) /
    on_quarantined(entry) / on_duplicate(result) / on_revived(result) を
    呼ぶ（SPEC 第3.3節のイベントフック）。
    """

    def __init__(self, npcs=None, hooks=None):
        self.registry = Registry()
        self.npcs = npcs if npcs is not None else {}
        self.rules = []
        self.quarantine = []
        self.tick = 0
        self.hooks = hooks or {}

    def _hook(self, name, *args):
        fn = self.hooks.get(name)
        if fn is not None:
            fn(*args)

    def register_seed(self, element):
        """検証なしの直接登録（初期要素用。正本 World の seed 登録相当）。"""
        return self.registry.register(element)

    def _promote(self, element, *, materials_consumed=False):
        """登録＋素材消費（正本 World.try_add の成功側の移植）。

        origin は自己申告のラベルなので、素材消費は maker の有無で決める。
        """
        h = self.registry.register(element)
        if not materials_consumed and element["params"].get("maker") is not None:
            maker = element["params"].get("maker")
            npc = self.npcs.get(maker)
            if npc:
                for mat in element["params"].get("materials", []):
                    npc["inventory"][mat] = npc["inventory"].get(mat, 0) - 1
        self._hook("on_promoted", element)
        return h

    def apply_proposals(self, props, *, claim_materials_consumed=False):
        """Resolve proposals across passes and return results in input order.

        （正本 bridge.apply_proposals の移植。print の代わりに結果 dict を返す）
        """
        q_keys = {json.dumps(e["proposal"], sort_keys=True, ensure_ascii=False)
                  for e in self.quarantine
                  if isinstance(e, dict) and isinstance(e.get("proposal"), dict)}

        def attempt(prop):
            if not isinstance(prop, dict):
                _, error = proposal_to_element(prop)
                return {"label": "?", "reasons": [error]}
            label = prop.get("type", "?")
            result = {"label": label, "reasons": []}
            if label == "rule":
                subject = result["name"] = prop.get("subject")
                if _rule_exact_duplicate(prop, self.rules):
                    dup = dict(result, status="duplicate", reasons=["duplicate"])
                    self._hook("on_duplicate", dup)
                    return dup
                errs = validate_rule(prop, self.registry, self.rules)
                if errs:
                    return dict(result, reasons=errs)
                rule = {"pattern_id": prop["pattern_id"], "subject": subject,
                        "count": prop["count"],
                        "evidence": list(prop["evidence"]),
                        "proposed_rule": dict(prop["proposed_rule"]),
                        "origin": prop.get("origin", "proposal")}
                self.rules.append(rule)
                self._hook("on_rule_promoted", rule)
            else:
                element, error = proposal_to_element(prop)
                if error is not None:
                    return dict(result, reasons=[error])
                name = result["name"] = element["name"]
                if (content_hash(element) in self.registry.hashes
                        or name in self.registry.by_name):
                    dup = dict(result, status="duplicate", reasons=["duplicate"])
                    self._hook("on_duplicate", dup)
                    return dup
                consumed = claim_materials_consumed and label == "claim"
                errs = validate_element(element, self.registry, self.npcs,
                                        materials_consumed=consumed)
                if errs:
                    return dict(result, reasons=errs)
                self._promote(element, materials_consumed=consumed)
            return dict(result, status="accepted")

        pending = list(enumerate(props))
        results = [None] * len(pending)
        while pending:
            deferred = []
            for index, prop in pending:
                results[index] = attempt(prop)
                if "status" not in results[index]:
                    deferred.append((index, prop))
            if len(deferred) == len(pending):
                break
            pending = deferred

        for index, prop in pending:
            result = results[index]
            key = json.dumps(prop, sort_keys=True, ensure_ascii=False)
            reasons = result["reasons"]
            if key in q_keys:
                result["status"] = "duplicate"
                self._hook("on_duplicate", result)
            else:
                q_keys.add(key)
                entry = {"proposal": prop, "reasons": reasons,
                         "world_tick": self.tick, "status": "quarantined"}
                self.quarantine.append(entry)
                result["status"] = "quarantined"
                self._hook("on_quarantined", entry)
        return results

    def revive_quarantined(self, only_name=None):
        """隔離エントリを現在の世界状態で再判定する（正本 bridge の移植）。

        通れば登録し(claim なら素材も消費)、隔離から除く。
        通らなければ理由を最新化して隔離に残す(削除しない)。
        戻り値: 結果 dict のリスト(status: revived / kept / duplicate)。
        """
        results = []
        remaining = []
        for entry in self.quarantine:
            if not isinstance(entry, dict) or not isinstance(entry.get("proposal"), dict):
                if isinstance(entry, dict):
                    entry["reasons"] = ["malformed-quarantine-entry"]
                remaining.append(entry)
                results.append({"status": "kept",
                                "reasons": ["malformed-quarantine-entry"], "name": None})
                continue
            prop = entry["proposal"]
            if prop.get("type") == "rule":
                if only_name and prop.get("subject") != only_name:
                    remaining.append(entry)
                    continue
                errs = validate_rule(prop, self.registry, self.rules)
                if _rule_exact_duplicate(prop, self.rules):
                    results.append({"status": "duplicate", "reasons": ["duplicate"],
                                    "name": prop.get("subject")})
                    continue
                if errs:
                    entry["reasons"] = errs
                    remaining.append(entry)
                    results.append({"status": "kept", "reasons": errs,
                                    "name": prop.get("subject")})
                    continue
                rule = {"pattern_id": prop["pattern_id"], "subject": prop["subject"],
                        "count": prop["count"], "evidence": list(prop["evidence"]),
                        "proposed_rule": dict(prop["proposed_rule"]),
                        "origin": prop.get("origin", "proposal")}
                self.rules.append(rule)
                self._hook("on_rule_promoted", rule)
                res = {"status": "revived", "reasons": [], "name": prop.get("subject")}
                results.append(res)
                self._hook("on_revived", res)
                continue
            element, error = proposal_to_element(prop)
            name = element["name"] if element else None
            if only_name and name != only_name:
                remaining.append(entry)
                continue
            if error is not None:
                entry["reasons"] = [error]
                remaining.append(entry)
                results.append({"status": "kept", "reasons": [error], "name": name})
                continue
            if (content_hash(element) in self.registry.hashes
                    or name in self.registry.by_name):
                results.append({"status": "duplicate", "reasons": ["duplicate"],
                                "name": name})
                continue
            errs = validate_element(element, self.registry, self.npcs)
            if errs:
                entry["reasons"] = errs
                remaining.append(entry)
                results.append({"status": "kept", "reasons": errs, "name": name})
                continue
            self._promote(element)
            res = {"status": "revived", "reasons": [], "name": name}
            results.append(res)
            self._hook("on_revived", res)
        self.quarantine[:] = remaining
        return results
