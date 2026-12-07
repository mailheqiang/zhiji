"""Structured outputs exchanged with the models."""
from __future__ import annotations

from typing import List

from pydantic import BaseModel, Field


class Candidate(BaseModel):
    title: str
    description: str
    requirements: List[str] = Field(description="需要的技能、资源或条件")
    time_requirement: str = Field(description="何时、每周多少小时、是否需要固定时段或外出")
    cost: str = Field(description="启动成本 / 投入")
    payoff: str = Field(description="预期收益或回报周期")
    risks: str
    origin: str = "云端"


class CandidateList(BaseModel):
    candidates: List[Candidate]


class Supplement(BaseModel):
    title: str
    description: str
    requirements: List[str]
    time_requirement: str
    cost: str
    payoff: str
    risks: str
    based_on: str = Field(description="利用了用户的哪项独特资源/经历/已验证的反馈（引用笔记文件名）")


class SupplementList(BaseModel):
    candidates: List[Supplement]


class Judgement(BaseModel):
    id: int
    hard_conflict: bool = Field(description="是否与用户的硬性约束冲突（时间、家庭、能力、预算、性格）")
    conflict_reason: str = Field(description="若冲突，说明冲突点；否则为空字符串")
    time_fit: int = Field(ge=1, le=5)
    skill_fit: int = Field(ge=1, le=5)
    constraint_fit: int = Field(ge=1, le=5)
    interest_fit: int = Field(ge=1, le=5)
    reason: str = Field(description="80字以内；必须包含至少一条笔记中的具体事实")
    citations: List[str] = Field(description="引用的笔记文件名")


class JudgementList(BaseModel):
    judgements: List[Judgement]


class RankItem(BaseModel):
    id: int
    why_this_rank: str = Field(description="一句话说明为什么排在这个位置（与其他候选相比）")


class RankList(BaseModel):
    order: List[RankItem] = Field(description="从最推荐到最不推荐")
