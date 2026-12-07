"""The two modes:

hybrid  : cloud model sees ONLY the question -> broad candidates
          local model + your notes -> supplement, judge, rank, summarize
offline : local model answers from your notes, nothing leaves the computer
"""
from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field

from . import prompts
from .config import Config
from .knowledge import load_index, personal_context
from .providers import ChatModel, Embedder, ProviderError, make_cloud_chat, make_embedder, make_local_chat
from .schemas import Candidate, CandidateList, JudgementList, RankList, SupplementList


def call_with_deadline(fn, seconds: float):
    """Run fn() with a hard wall-clock limit. A daemon thread is used so a hung network call
    can never keep the process alive. Raises TimeoutError on expiry."""
    box: dict = {}

    def run():
        try:
            box["value"] = fn()
        except BaseException as e:   # re-raised in the caller
            box["error"] = e

    th = threading.Thread(target=run, daemon=True)
    th.start()
    th.join(seconds)
    if th.is_alive():
        raise TimeoutError(f"超过 {seconds:.0f} 秒没有完成")
    if "error" in box:
        raise box["error"]
    return box["value"]


def audit(cfg: Config, event: dict) -> None:
    event = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **event}
    with (cfg.data_dir / "audit.log").open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


@dataclass
class HybridResult:
    question: str
    cloud_label: str
    cloud_is_remote: bool
    local_label: str
    sent_to_cloud: dict
    context_sources: list[str]
    warnings: list[str]
    cloud_candidates: list[Candidate]
    supplements: list[Candidate]
    judged: list[dict]
    ranked: list[dict]
    excluded: list[dict]
    summary: str
    timings: dict = field(default_factory=dict)
    cloud_attempted: bool = False   # True if the question was sent to a remote model (even if it then failed)


class Agent:
    def __init__(self, cfg: Config, log=print):
        self.cfg = cfg
        self.log = log
        self.local: ChatModel = make_local_chat(cfg.local)
        self.embedder: Embedder = make_embedder(cfg.local)
        self.cloud, self.cloud_is_remote = make_cloud_chat(cfg.cloud, self.local)

    # ------------------------------------------------------------------ offline
    def offline(self, question: str, history: list[dict] | None = None) -> tuple[str, list[str]]:
        """Local-only answer from your notes. `history` (earlier turns) never leaves the computer."""
        chunks = load_index(self.cfg)
        ctx, sources, _ = personal_context(self.cfg, chunks, self.embedder, question)
        audit(self.cfg, {"mode": "offline", "privacy_level": "L0", "sent": None})
        turns = list(history or [])[-8:] + [{"role": "user", "content": f"【个人笔记】\n{ctx}\n\n【问题】{question}"}]
        answer = self.local.converse(prompts.OFFLINE_SYSTEM, turns)
        return answer, sources

    # ------------------------------------------------------------------ plain chat
    def plain_chat(self, messages: list[dict]) -> str:
        """Ordinary multi-turn chat with the cloud model; no personal notes are used.
        The caller must only pass turns that were themselves plain-chat turns."""
        turns = messages[-20:]
        audit(self.cfg, {"mode": "chat", "target": self.cloud.label, "remote": self.cloud_is_remote,
                         "privacy_level": "L1", "sent": turns})
        return call_with_deadline(lambda: self.cloud.converse(prompts.CHAT_SYSTEM, turns),
                                  self.cfg.cloud.timeout if self.cloud_is_remote else self.cfg.local.timeout)

    # ------------------------------------------------------------------ hybrid
    def hybrid(self, question: str) -> HybridResult:
        cfg, p, log = self.cfg, self.cfg.pipeline, self.log
        chunks = load_index(cfg)
        t: dict[str, float] = {}

        log(f"[1/5] 云端生成候选（只发送问题本身）· {self.cloud.label}")
        sent = {"system": prompts.CLOUD_SYSTEM, "user": f"用户问题：{question}\n\n请给出 {p.n_candidates} 个候选方案。"}
        audit(cfg, {"mode": "hybrid", "stage": "cloud", "target": self.cloud.label,
                    "remote": self.cloud_is_remote, "privacy_level": "L1", "sent": sent})
        t0 = time.time()
        cloud_label, cloud_remote, warnings_pre = self.cloud.label, self.cloud_is_remote, []
        try:
            cands = call_with_deadline(
                lambda: self.cloud.chat_json(sent["system"], sent["user"], CandidateList).candidates,
                cfg.cloud.timeout if self.cloud_is_remote else cfg.local.timeout)
        except (TimeoutError, ProviderError) as e:
            if not self.cloud_is_remote:
                raise
            msg = f"云端调用失败（{e}），本次改用本地模型生成候选。请检查网络 / VPN 或 config.toml。"
            log(f"      ⚠️ {msg}")
            warnings_pre.append(msg)
            cands = self.local.chat_json(sent["system"], sent["user"], CandidateList).candidates
            cloud_label, cloud_remote = f"{self.local.label}（云端失败后的本地替代）", False
        t["cloud"] = time.time() - t0
        log(f"      {len(cands)} 个候选，用时 {t['cloud']:.0f}s")

        ctx, sources, ctx_warnings = personal_context(cfg, chunks, self.embedder, question)
        warnings = warnings_pre + ctx_warnings   # warnings_pre were already printed above
        for w in ctx_warnings:
            log(f"      ⚠️ {w}")
        log(f"      本地读取的笔记：{', '.join(sources)}")

        log(f"[2/5] 本地补充只适合你的方案 · {self.local.label}")
        t0 = time.time()
        extra = self._supplement(question, ctx, cands)
        t["supplement"] = time.time() - t0
        log(f"      +{len(extra)}：{'、'.join(c.title for c in extra)}（{t['supplement']:.0f}s）")

        all_cands = cands + extra
        log(f"[3/5] 本地逐个评估 {len(all_cands)} 个方案")
        t0 = time.time()
        judged = self._judge(question, ctx, all_cands)
        t["judge"] = time.time() - t0

        ok = sorted([r for r in judged if not r["j"].hard_conflict], key=lambda r: -r["score"])
        excluded = [r for r in judged if r["j"].hard_conflict]
        shortlist = [r for r in ok if r["score"] >= p.min_score]
        log(f"[4/5] {len(shortlist)} 个达标（≥{p.min_score}/20），放在一起比较排序")
        t0 = time.time()
        ranked = self._rank(question, ctx, shortlist)[:p.top_n]
        t["rank"] = time.time() - t0

        log("[5/5] 本地撰写最终建议")
        t0 = time.time()
        summary = self._summarize(question, ctx, ranked, excluded)
        t["summary"] = time.time() - t0

        return HybridResult(question, cloud_label, cloud_remote, self.local.label, sent,
                            sources, warnings, cands, extra, judged, ranked, excluded, summary, t,
                            cloud_attempted=self.cloud_is_remote)

    def _supplement(self, question: str, ctx: str, cands: list[Candidate]) -> list[Candidate]:
        n = self.cfg.pipeline.n_supplement
        if n <= 0:
            return []
        titles = "\n".join(f"- {c.title}" for c in cands)
        user = (f"【用户个人上下文】\n{ctx}\n\n【用户问题】{question}\n\n"
                f"【云端已给出的方案】\n{titles}\n\n请补充 {n} 个方案。")
        out = []
        for s in self.local.chat_json(prompts.SUPPLEMENT_SYSTEM, user, SupplementList).candidates[:n]:
            d = s.model_dump(exclude={"based_on"})
            d["description"] = f"{s.description}（依据：{s.based_on}）"
            out.append(Candidate(**d, origin="本地补充"))
        return out

    def _judge(self, question: str, ctx: str, cands: list[Candidate]) -> list[dict]:
        # Identical prefix across batches lets local servers reuse their KV cache.
        prefix = f"【用户个人上下文】\n{ctx}\n\n【用户问题】{question}\n\n"
        results, b = [], self.cfg.pipeline.batch
        for start in range(0, len(cands), b):
            batch = cands[start:start + b]
            listing = "\n".join(
                f"[{start + i}] {c.title}：{c.description}｜条件：{'、'.join(c.requirements)}"
                f"｜时间：{c.time_requirement}｜投入：{c.cost}｜风险：{c.risks}" for i, c in enumerate(batch))
            user = prefix + f"【待评估的候选方案】\n{listing}\n\n请逐一评估，id 使用方括号中的编号。"
            t0 = time.time()
            js = {j.id: j for j in self.local.chat_json(prompts.JUDGE_SYSTEM, user, JudgementList).judgements}
            self.log(f"      {start}-{start + len(batch) - 1}：{time.time() - t0:.0f}s")
            for i, c in enumerate(batch):
                j = js.get(start + i)
                if j is None:
                    self.log(f"      ⚠️ 本地模型漏评了「{c.title}」，已跳过")
                    continue
                score = j.time_fit + j.skill_fit + j.constraint_fit + j.interest_fit
                results.append({"cand": c, "j": j, "score": 0 if j.hard_conflict else score})
        return results

    def _rank(self, question: str, ctx: str, shortlist: list[dict]) -> list[dict]:
        if len(shortlist) <= 1:
            return shortlist
        # Origin is hidden on purpose, so the local model does not favour its own ideas.
        listing = "\n".join(f"[{i}] {r['cand'].title}：{r['cand'].description}｜初筛理由：{r['j'].reason}"
                            for i, r in enumerate(shortlist))
        user = f"【用户个人上下文】\n{ctx}\n\n【用户问题】{question}\n\n【候选】\n{listing}"
        order = self.local.chat_json(prompts.RANK_SYSTEM, user, RankList).order
        out, seen = [], set()
        for item in order:
            if 0 <= item.id < len(shortlist) and item.id not in seen:
                seen.add(item.id)
                out.append({**shortlist[item.id], "why_rank": item.why_this_rank})
        out += [r for i, r in enumerate(shortlist) if i not in seen]   # never drop silently
        return out

    def _summarize(self, question: str, ctx: str, ranked: list[dict], excluded: list[dict]) -> str:
        if not ranked:
            return "没有找到足够适合你的方案。可以换个问法，或在笔记里补充更多关于你自己的信息后重试。"
        top = "\n".join(f"{n}. {r['cand'].title}（{r['j'].reason}）" for n, r in enumerate(ranked, 1))
        exc = "\n".join(f"- {r['cand'].title}：{r['j'].conflict_reason}" for r in excluded[:5])
        user = (f"【用户个人上下文】\n{ctx}\n\n【用户问题】{question}\n\n"
                f"【入选方案（已排序）】\n{top}\n\n【被排除的方案】\n{exc or '无'}")
        return self.local.chat(prompts.SUMMARY_SYSTEM, user)
