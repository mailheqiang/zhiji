"""Markdown reports written to data/results/."""
from __future__ import annotations

import json
import time
from pathlib import Path

from .config import Config
from .pipeline import HybridResult


def _results_dir(cfg: Config) -> Path:
    d = cfg.data_dir / "results"
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_hybrid(cfg: Config, r: HybridResult, out_dir: Path | None = None) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    t = r.timings
    local_total = t.get("supplement", 0) + t.get("judge", 0) + t.get("rank", 0) + t.get("summary", 0)
    passed = len([x for x in r.judged if not x["j"].hard_conflict and x["score"] >= cfg.pipeline.min_score])
    md = [
        "# 知己 Zhiji 报告\n",
        f"- 时间：{stamp}",
        f"- 问题：**{r.question}**",
        f"- 云端：{r.cloud_label}{'' if r.cloud_is_remote else '（未配置云端，由本地模型代替）'}",
        f"- 本地：{r.local_label}",
        f"- 使用的笔记：{', '.join(r.context_sources)}",
        f"- 耗时：云端 {t.get('cloud', 0):.0f}s ｜ 本地 {local_total:.0f}s",
        f"- 候选：云端 {len(r.cloud_candidates)} + 本地补充 {len(r.supplements)} ｜ 冲突剔除 {len(r.excluded)}"
        f" ｜ 达标 {passed}",
    ]
    md += [f"- ⚠️ {w}" for w in r.warnings]

    md.append("\n## 最终建议\n")
    md.append(r.summary)

    md.append(f"\n## 推荐排序（≥{cfg.pipeline.min_score}/20）\n")
    for n, x in enumerate(r.ranked, 1):
        j, c = x["j"], x["cand"]
        tag = " 🏠本地补充" if c.origin == "本地补充" else ""
        md.append(f"{n}. **{c.title}**{tag}（{x['score']}/20：时间{j.time_fit} 技能{j.skill_fit} "
                  f"约束{j.constraint_fit} 兴趣{j.interest_fit}）")
        if x.get("why_rank"):
            md.append(f"   - 排序理由：{x['why_rank']}")
        md.append(f"   - 评估：{j.reason}")
        md.append(f"   - 引用：{', '.join(j.citations)}")

    md.append("\n## 对照：如果云端不了解你（云端前 5 个）\n")
    by_cand = {id(x["cand"]): x for x in r.judged}
    for n, c in enumerate(r.cloud_candidates[:5], 1):
        x = by_cand.get(id(c))
        note = ""
        if x and x["j"].hard_conflict:
            note = f" ⚠️ 不适合你：{x['j'].conflict_reason}"
        elif x:
            note = f"（本地评分 {x['score']}/20）"
        md.append(f"{n}. **{c.title}** — {c.description}{note}")

    md.append("\n## 被排除的方案\n")
    md += [f"- ~~{x['cand'].title}~~：{x['j'].conflict_reason}" for x in r.excluded] or ["- 无"]

    md.append("\n## 隐私审计：本次发送到云端的全部内容\n")
    if r.cloud_attempted:
        md.append("```json\n" + json.dumps(r.sent_to_cloud, ensure_ascii=False, indent=2) + "\n```")
        if not r.cloud_is_remote:
            md.append("\n> ⚠️ 以上内容已发送给云端，但云端没有成功返回，候选方案改由本地模型生成。")
        md.append("\n> 个人笔记 0 字节外发。补充、评估、排序、总结均在本机完成。")
    else:
        md.append("> 未配置云端，本次没有任何内容离开你的电脑。")

    md.append("\n## 全部候选评分\n\n| # | 方案 | 来源 | 冲突 | 分数 |\n|---|---|---|---|---|")
    for n, x in enumerate(r.judged):
        md.append(f"| {n} | {x['cand'].title} | {x['cand'].origin} | {'是' if x['j'].hard_conflict else ''} | {x['score']} |")

    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        # Reports may land inside the vault: tag them so they are never indexed as personal context.
        md.insert(0, "---\ntags: [zhiji-chat]\n---")
    out = (out_dir or _results_dir(cfg)) / f"{stamp}.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    return out


def write_offline(cfg: Config, question: str, answer: str, sources: list[str], out_dir: Path | None = None) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    head = ""
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        head = "---\ntags: [zhiji-chat]\n---\n"
    out = (out_dir or _results_dir(cfg)) / f"{stamp}-offline.md"
    out.write_text(f"{head}# 离线问答\n\n**问题**：{question}\n\n{answer}\n\n"
                   f"> 使用的笔记：{', '.join(sources)}\n> 发送到云端：无\n", encoding="utf-8")
    return out
