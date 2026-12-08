"""商业化增长服务：评分策略与指标回流任务骨架。"""

from __future__ import annotations

from datetime import datetime
from typing import Any
import json
import re

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import settings
from ..core.logger import logger
from ..models.commercial_policy import CommercialScorePolicy
from ..models.metrics_sync_job import MetricsSyncJob, MetricsSyncStatus


DEFAULT_POLICY = {
    "click_weight": 0.35,
    "value_weight": 0.65,
    "click_threshold": 80.0,
    "value_threshold": 85.0,
    "total_threshold": 84.0,
    "auto_rewrite_title": True,
    "auto_rewrite_content": True,
    "is_active": True,
}


QUALIFICATION_DISPLAY_MAP = {
    "internet_news_license": "互联网新闻信息服务许可",
    "medical_ad_review": "医疗/药械/保健食品广告审查与相关经营资质",
    "religion_info_license": "互联网宗教信息服务许可证",
    "finance_advisor_license": "证券/期货/基金投顾或相关金融业务许可",
}


PUBLISH_COMPLIANCE_RULES = [
    {
        "rule_key": "internet_news_service",
        "label": "互联网新闻信息服务",
        "severity": "block",
        "keyword_groups": [
            ["新闻播报", "头条新闻", "每日新闻", "突发新闻", "新闻快讯", "今日要闻"],
        ],
        "min_group_hits": 1,
        "qualification_keys": ["internet_news_license"],
        "guidance": "涉及向公众持续提供新闻信息服务，建议先确认许可范围。",
    },
    {
        "rule_key": "medical_advertising",
        "label": "医疗/药械/保健食品营销",
        "severity": "block",
        "keyword_groups": [
            ["处方药", "疗效", "治愈", "治疗", "医疗器械", "保健食品", "药品", "医生推荐"],
            ["购买", "下单", "咨询", "私信", "扫码", "预约", "链接", "优惠"],
        ],
        "min_group_hits": 2,
        "qualification_keys": ["medical_ad_review"],
        "guidance": "医疗与药械营销内容风险较高，需满足广告审查与资质要求。",
    },
    {
        "rule_key": "religion_information_service",
        "label": "互联网宗教信息服务",
        "severity": "block",
        "keyword_groups": [
            ["传教", "宗教培训", "皈依", "法会", "福音传播", "祈福法事", "宗教课程"],
        ],
        "min_group_hits": 1,
        "qualification_keys": ["religion_info_license"],
        "guidance": "宗教信息发布与活动组织通常需要专项许可。",
    },
    {
        "rule_key": "financial_promotion",
        "label": "金融投顾营销",
        "severity": "warning",
        "keyword_groups": [
            ["荐股", "带单", "保本收益", "稳赚", "内幕消息", "高收益"],
            ["加群", "私聊", "咨询", "报名", "购买"],
        ],
        "min_group_hits": 2,
        "qualification_keys": ["finance_advisor_license"],
        "guidance": "金融推荐类内容建议补充合规披露并核验资质。",
    },
]

# 预编译每组关键词为单个 alternation 正则:原实现对每个关键词各做一次
# `kw in text` 子串扫描(O(组内关键词数 × 文本长度)),现每组一次 finditer
# 遍历即可收集全部命中,把发布前合规检查的调用次数与扫描遍数降为常数级。
_RULE_GROUP_PATTERNS = [
    [
        re.compile("|".join(re.escape(k) for k in group))
        for group in rule.get("keyword_groups", [])
    ]
    for rule in PUBLISH_COMPLIANCE_RULES
]


class CommercialGrowthService:
    """商业化规则与数据回流服务。"""

    async def get_or_create_policy(self, db: AsyncSession) -> CommercialScorePolicy:
        result = await db.execute(
            select(CommercialScorePolicy)
            .where(CommercialScorePolicy.is_active == True)
            .order_by(CommercialScorePolicy.id.desc())
        )
        policy = result.scalar_one_or_none()

        if policy:
            return policy

        policy = CommercialScorePolicy(**DEFAULT_POLICY)
        db.add(policy)
        await db.commit()
        await db.refresh(policy)
        return policy

    async def update_policy(self, db: AsyncSession, updates: dict[str, Any]) -> CommercialScorePolicy:
        policy = await self.get_or_create_policy(db)

        for field in [
            "click_weight",
            "value_weight",
            "click_threshold",
            "value_threshold",
            "total_threshold",
            "auto_rewrite_title",
            "auto_rewrite_content",
            "is_active",
        ]:
            if field in updates and updates[field] is not None:
                setattr(policy, field, updates[field])

        await db.commit()
        await db.refresh(policy)
        return policy

    @staticmethod
    def evaluate_score(
        click_score: float,
        value_score: float,
        policy: CommercialScorePolicy,
    ) -> dict[str, Any]:
        total_score = round(
            click_score * float(policy.click_weight)
            + value_score * float(policy.value_weight),
            2,
        )

        click_pass = click_score >= float(policy.click_threshold)
        value_pass = value_score >= float(policy.value_threshold)
        total_pass = total_score >= float(policy.total_threshold)
        publish_ready = click_pass and value_pass and total_pass

        recommended_actions: list[str] = []
        if not click_pass and policy.auto_rewrite_title:
            recommended_actions.append("rewrite_title")
        if not value_pass and policy.auto_rewrite_content:
            recommended_actions.append("rewrite_content")
        if not publish_ready:
            recommended_actions.append("hold_publish")

        return {
            "click_score": click_score,
            "value_score": value_score,
            "total_score": total_score,
            "thresholds": {
                "click_threshold": policy.click_threshold,
                "value_threshold": policy.value_threshold,
                "total_threshold": policy.total_threshold,
            },
            "checks": {
                "click_pass": click_pass,
                "value_pass": value_pass,
                "total_pass": total_pass,
            },
            "publish_ready": publish_ready,
            "recommended_actions": recommended_actions,
        }

    @staticmethod
    def _normalize_text(*segments: str) -> str:
        text = "\n".join(segment for segment in segments if segment)
        return re.sub(r"\s+", " ", text).strip().lower()

    @staticmethod
    def _detect_marketing_without_disclosure(normalized_text: str) -> list[str]:
        promo_keywords = ["优惠", "折扣", "团购", "返利", "佣金", "购买链接", "立即下单", "私信领取"]
        hits = [keyword for keyword in promo_keywords if keyword in normalized_text]

        if not hits:
            return []

        has_ad_disclosure = any(mark in normalized_text for mark in ["#广告", "广告", "推广"])
        if has_ad_disclosure:
            return []

        return hits

    def check_publish_compliance(
        self,
        title: str,
        content: str,
        summary: str = "",
        declared_qualifications: list[str] | None = None,
    ) -> dict[str, Any]:
        if not settings.PUBLISH_COMPLIANCE_GATE_ENABLED:
            return {
                "gate_enabled": False,
                "pass_gate": True,
                "block_publish": False,
                "risk_level": "low",
                "blocking_issues": [],
                "warnings": [],
                "required_qualifications": [],
                "declared_qualifications": [],
                "triggered_rules": [],
                "recommended_actions": [],
            }

        normalized_text = self._normalize_text(title, summary, content)

        env_qualifications = settings.PUBLISH_DECLARED_QUALIFICATIONS or []
        requested_qualifications = declared_qualifications or []
        qualification_set = {
            str(item).strip().lower()
            for item in [*env_qualifications, *requested_qualifications]
            if str(item).strip()
        }

        blocking_issues: list[str] = []
        warnings: list[str] = []
        required_qualification_keys: set[str] = set()
        triggered_rules: list[dict[str, Any]] = []

        for rule_idx, rule in enumerate(PUBLISH_COMPLIANCE_RULES):
            matched_keywords: list[str] = []
            matched_groups = 0

            patterns = _RULE_GROUP_PATTERNS[rule_idx]
            for pattern in patterns:
                # 单个 alternation 正则一次扫描;finditer 命中的文本即原关键词,
                # 无需回查 group 列表(避免把匹配起点的字符索引误当列表下标)。
                group_hits = [
                    m.group(0)
                    for m in pattern.finditer(normalized_text)
                ]
                # 去重并保序(同一关键词多处命中只计一次)
                group_hits = list(dict.fromkeys(group_hits))
                if group_hits:
                    matched_groups += 1
                    matched_keywords.extend(group_hits)

            required_group_hits = int(rule.get("min_group_hits", 1))
            if matched_groups < required_group_hits:
                continue

            qualification_keys = {
                str(item).strip().lower()
                for item in rule.get("qualification_keys", [])
                if str(item).strip()
            }
            qualification_covered = (not qualification_keys) or bool(qualification_keys & qualification_set)

            triggered_rules.append(
                {
                    "rule_key": rule["rule_key"],
                    "label": rule["label"],
                    "severity": rule["severity"],
                    "matched_keywords": sorted(set(matched_keywords)),
                    "qualification_keys": sorted(qualification_keys),
                    "qualification_covered": qualification_covered,
                    "guidance": rule.get("guidance", ""),
                }
            )

            if rule["severity"] == "block" and not qualification_covered:
                required_qualification_keys.update(qualification_keys)
                blocking_issues.append(
                    f"命中【{rule['label']}】风险，发布前需补充对应资质或调整内容。"
                )
            else:
                warnings.append(f"命中【{rule['label']}】信号，建议补充合规说明后发布。")

        marketing_hits = self._detect_marketing_without_disclosure(normalized_text)
        if marketing_hits:
            warnings.append("疑似营销内容未标注广告，建议补充“广告/推广”标识。")

        required_qualifications = [
            QUALIFICATION_DISPLAY_MAP.get(key, key)
            for key in sorted(required_qualification_keys)
        ]

        block_publish = len(blocking_issues) > 0
        risk_level = "high" if block_publish else ("medium" if warnings else "low")

        recommended_actions: list[str] = []
        if block_publish:
            recommended_actions.extend(["request_qualification_review", "rewrite_for_compliance", "hold_publish"])
        if warnings:
            recommended_actions.append("add_compliance_disclosure")

        return {
            "gate_enabled": True,
            "pass_gate": not block_publish,
            "block_publish": block_publish,
            "risk_level": risk_level,
            "blocking_issues": blocking_issues,
            "warnings": warnings,
            "required_qualifications": required_qualifications,
            "declared_qualifications": sorted(qualification_set),
            "triggered_rules": triggered_rules,
            "recommended_actions": recommended_actions,
        }

    async def create_sync_job(
        self,
        db: AsyncSession,
        source: str,
        payload: dict[str, Any],
    ) -> MetricsSyncJob:
        job = MetricsSyncJob(
            source=source,
            status=MetricsSyncStatus.PENDING,
            request_payload=json.dumps(payload, ensure_ascii=False),
        )
        db.add(job)
        await db.commit()
        await db.refresh(job)
        return job

    async def get_sync_job(self, db: AsyncSession, job_id: int) -> MetricsSyncJob | None:
        result = await db.execute(select(MetricsSyncJob).where(MetricsSyncJob.id == job_id))
        return result.scalar_one_or_none()

    async def run_sync_job(self, db: AsyncSession, job: MetricsSyncJob) -> MetricsSyncJob:
        job.status = MetricsSyncStatus.RUNNING
        job.started_at = datetime.utcnow()
        await db.commit()

        try:
            payload = json.loads(job.request_payload or "{}")
            result_payload = await self._fetch_external_metrics(payload)

            job.result_payload = json.dumps(result_payload, ensure_ascii=False)
            job.status = MetricsSyncStatus.COMPLETED
            job.finished_at = datetime.utcnow()
            await db.commit()
            await db.refresh(job)
            return job
        except Exception as exc:
            job.status = MetricsSyncStatus.FAILED
            job.error_message = str(exc)
            job.finished_at = datetime.utcnow()
            await db.commit()
            await db.refresh(job)
            return job

    async def _fetch_external_metrics(self, payload: dict[str, Any]) -> dict[str, Any]:
        """外部指标回流骨架：已支持鉴权和请求，业务映射留给后续 API 文档接入。"""
        if not settings.METRICS_SYNC_API_URL:
            logger.info("未配置 METRICS_SYNC_API_URL，返回模拟回流结果")
            return {
                "mode": "mock",
                "items": [],
                "note": "请配置 METRICS_SYNC_API_URL 与 METRICS_SYNC_API_KEY 后启用真实回流",
            }

        headers = {"Content-Type": "application/json"}
        if settings.METRICS_SYNC_API_KEY:
            headers["Authorization"] = f"Bearer {settings.METRICS_SYNC_API_KEY}"

        async with httpx.AsyncClient(timeout=settings.METRICS_SYNC_TIMEOUT_SECONDS) as client:
            response = await client.post(settings.METRICS_SYNC_API_URL, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()
            return {
                "mode": "remote",
                "request_payload": payload,
                "response": data,
            }


commercial_growth_service = CommercialGrowthService()
