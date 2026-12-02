"""年度总结领域服务：L1链终点+L8链终点(迁徙+研究成果→年度总结)。汇总多模块数据生成年度报告。

发布报告时必须核验“真实佩戴对象”，而不是设备备注里出现的物种字样：
- 只有佩戴对象属于该物种、状态仍有效、部署日期覆盖报告期间的实际部署，才算覆盖；
- 只在备注里提到该物种的设备不算覆盖；
- 仍沿用“缺失覆盖物种超过半数才拦截发布”的口径；
- 发布成功时把当次使用的设备快照写入发布覆盖凭据，后续设备变更不得改写旧凭据。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.services.coverage import (
    report_period,
    scan_species,
    species_list,
    verifications_of,
)
from app.store import store


class AnnualSummaryService(BaseModuleService):
    MODULE = "annual_summary"
    ENTITY = "总结报告"
    LIST_FIELDS = ["报告年份", "覆盖物种", "主要发现", "数据总量", "保护建议", "编制人", "报告状态", "备注说明"]
    REQUIRED_FIELDS = ["报告年份", "覆盖物种", "主要发现"]
    STATUS_ORDER = ["编制中", "已提交", "已审核", "已发布"]
    ACTION_RULES = {"提交报告": "已提交", "审核通过": "已审核", "发布报告": "已发布"}
    NEGATIVE_ACTIONS = []

    REVIEW_ACTIONS = (
        "发起覆盖复核", "发起复核", "申请覆盖复核",
        "接领覆盖复核", "接领复核", "领取覆盖复核",
        "完成覆盖复核", "完成复核",
    )
    START_REVIEW_ACTIONS = ("发起覆盖复核", "发起复核", "申请覆盖复核")
    COMPLETE_REVIEW_ACTIONS = ("完成覆盖复核", "完成复核")

    # ── 覆盖核查 ───────────────────────────────────────────────────────

    def coverage_preview(self, entry_id: int) -> dict[str, Any]:
        """待发布稿的覆盖核查：逐个物种给出缺口和能够使用的设备。"""
        entry = self.get_entry(entry_id)
        if entry is None:
            return {"ok": False, "message": f"{self.ENTITY} {entry_id} 不存在"}
        species = species_list(entry.get("覆盖物种"))
        period = report_period(entry.get("报告年份"))
        if period is None:
            return {"ok": False, "message": "报告年份无法解析，无法核查覆盖期间"}

        verifications = verifications_of(entry)
        items = [scan_species(sp, period, verifications=verifications) for sp in species]
        gaps = [item for item in items if not item["usable"]]
        total = len(species)
        gap_count = len(gaps)
        over_half = gap_count > total / 2 if total else False

        return {
            "ok": True,
            "entry_id": entry_id,
            "报告年份": entry.get("报告年份", ""),
            "报告期间": {"开始": period[0].isoformat(), "结束": period[1].isoformat()},
            "覆盖物种": species,
            "物种总数": total,
            "缺口数": gap_count,
            "缺失超过半数": over_half,
            "可提交": not over_half,
            "可发布": not over_half,
            "拦截口径": "缺失覆盖物种超过半数才拦截",
            "原稿已核设备": [v.get("设备编号", "") for v in verifications],
            "物种核查": [
                {
                    "物种": item["物种"],
                    "已覆盖": bool(item["usable"]),
                    "缺口": not item["usable"],
                    "可用设备": item["usable"],
                    "不可用设备": item["excluded"],
                }
                for item in items
            ],
        }

    def publish_credential(self, entry_id: int) -> dict[str, Any]:
        entry = self.get_entry(entry_id)
        if entry is None:
            return {"ok": False, "message": f"{self.ENTITY} {entry_id} 不存在"}
        credential = entry.get("发布覆盖凭据")
        return {
            "ok": True,
            "entry_id": entry_id,
            "status": entry.get("status"),
            "已发布": entry.get("status") == "已发布",
            "发布覆盖凭据": credential,
            "覆盖证据": (credential or {}).get("证据", []),
            "审核采用设备": entry.get("审核采用设备", []),
            "覆盖复核状态": entry.get("覆盖复核状态", "未发起"),
            "复核现场组": entry.get("复核现场组", ""),
            "复核事项": entry.get("复核事项", []),
            "说明": "凭据为发布当次的设备快照，之后设备更新不会改写旧凭据",
        }

    # ── 动作 ───────────────────────────────────────────────────────────

    def run_action(self, entry_id: int, action: str, context: dict[str, Any] | None = None):
        with store.edit_modules((self.MODULE, "tracking_device")):
            return self._run_action(entry_id, action, context)

    def _run_action(self, entry_id: int, action: str, context: dict[str, Any] | None = None):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        context = context or {}
        if action in self.REVIEW_ACTIONS:
            return self._run_review_action(entry, action, context)

        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        species_covered = str(entry.get("覆盖物种", ""))

        if action == "提交报告":
            if not str(entry.get("数据总量", "")).strip():
                return None, "请先填写数据总量"
            if not str(entry.get("保护建议", "")).strip():
                return None, "请先填写保护建议"
            # 提交前同样按真实佩戴对象核查；原稿若已不再具备资格，编辑能立即看到。
            preview = self.coverage_preview(entry_id)
            if preview.get("ok") and preview.get("缺失超过半数"):
                return None, self._blocking_message(preview, "提交")

        if action == "审核通过":
            # 验证年度总结覆盖的物种数量与实际数据一致
            species = [s.strip() for s in species_covered.split("/") if s.strip()]
            if not species:
                return None, "覆盖物种为空，请填写至少一个物种"
            # 确保每个覆盖物种都有种群普查数据
            missing_census = []
            for sp in species:
                census_rows = store.rows("population_census")
                if not any(r for r in census_rows if sp in str(r.get("目标物种", ""))):
                    missing_census.append(sp)
            if missing_census:
                return None, f"以下物种缺少种群普查数据：{'、'.join(missing_census)}"

        if action == "发布报告":
            return self._publish(entry)

        entry["status"] = target
        entry["pending"] = target not in ("已发布", "已审核")
        entry["abnormal"] = False
        return entry, f"{self.ENTITY}已{action}"

    # ── 发布 ───────────────────────────────────────────────────────────

    def _publish(self, entry: dict[str, Any]):
        entry_id = int(entry["id"])
        preview = self.coverage_preview(entry_id)
        if not preview.get("ok"):
            return None, preview.get("message", "覆盖核查失败，无法发布")

        species = preview["覆盖物种"]
        period = report_period(entry.get("报告年份"))
        if period is None:
            return None, "报告年份无法解析，无法核验覆盖期间"

        # 沿用原口径：只有超过半数物种缺失覆盖才拦截，稿件保留原状态。
        if preview["缺失超过半数"]:
            return None, self._blocking_message(preview, "发布")

        verifications = verifications_of(entry)
        evidence: list[dict[str, Any]] = []
        gaps: list[dict[str, Any]] = []
        for item in preview["物种核查"]:
            if not item["已覆盖"]:
                gaps.append({
                    "物种": item["物种"],
                    "原因": [d.get("原因", "") for d in item["不可用设备"]][:5],
                })
                continue
            chosen = item["可用设备"][0]
            corr = self._pending_correction(str(chosen["设备编号"]))
            evidence_item = {
                "物种": item["物种"],
                "设备编号": chosen["设备编号"],
                "佩戴对象": chosen["佩戴对象"],
                "实际物种": chosen["实际物种"],
                "现场组": chosen.get("现场组", ""),
                "部署代号": chosen.get("部署代号", ""),
                "部署日期": chosen.get("部署日期", ""),
                "设备记录ID": chosen.get("设备记录ID"),
                "原稿已核": chosen.get("原稿已核", False),
            }
            if corr:
                evidence_item["归属更正"] = {
                    "申请ID": corr.get("id"),
                    "状态": "复核中（尚未生效）",
                    "拟更正为": corr.get("新物种", ""),
                    "说明": "更正尚未获准生效，本次仍按设备当前归属采证",
                }
            evidence.append(evidence_item)

        published_at = datetime.now().isoformat(timespec="seconds")
        credential = {
            "凭据编号": f"PUB-{entry_id}-{published_at.replace(':', '').replace('-', '')}",
            "报告ID": entry_id,
            "报告年份": entry.get("报告年份", ""),
            "报告期间": {"开始": period[0].isoformat(), "结束": period[1].isoformat()},
            "发布人": str(entry.get("编制人", "")),
            "发布时间": published_at,
            "覆盖物种": species,
            "物种总数": len(species),
            "缺口数": len(gaps),
            "证据": evidence,
            "缺口": gaps,
            "采证口径": "设备佩戴对象属于该物种、状态仍有效且部署覆盖报告期间；备注提及不计",
        }

        used = [
            {
                "物种": item["物种"],
                "设备编号": item["设备编号"],
                "部署代号": item.get("部署代号", ""),
                "佩戴对象": item["佩戴对象"],
                "现场组": item.get("现场组", ""),
                "原稿已核": item.get("原稿已核", False),
                "归属更正": item.get("归属更正", {}).get("状态", "无"),
            }
            for item in evidence
        ]

        entry["status"] = "已发布"
        entry["pending"] = False
        entry["abnormal"] = False
        entry["发布覆盖凭据"] = credential
        entry["覆盖证据"] = evidence
        entry["审核采用设备"] = used
        entry["发布覆盖设备"] = "；".join(
            f"{item['物种']}→{item['设备编号']}"
            + (f"({item['部署代号']})" if item.get("部署代号") else "")
            for item in evidence
        )
        entry["覆盖复核状态"] = "未发起"
        entry["复核事项"] = list(entry.get("复核事项") or [])
        entry["待复核数"] = 0
        corr_used = [item for item in evidence if item.get("归属更正")]
        entry["发布与更正"] = {
            "发布": "成立",
            "发布凭据编号": credential["凭据编号"],
            "采用设备": used,
            "更正": (
                "存在复核中的归属更正，尚未生效，本次沿用设备当前归属"
                if corr_used else "无待生效更正"
            ),
            "待生效更正": [
                {"设备编号": item["设备编号"], "拟更正为": item["归属更正"]["拟更正为"]}
                for item in corr_used
            ],
        }

        message = (
            f"{self.ENTITY}已发布；覆盖证据：{entry['发布覆盖设备'] or '无'}"
            + (f"；缺口{len(gaps)}个：{'、'.join(g['物种'] for g in gaps)}" if gaps else "")
        )
        if corr_used:
            message += (
                "；归属更正："
                + "、".join(
                    f"{item['设备编号']}({item.get('部署代号') or '—'})拟更正为"
                    f"{item['归属更正']['拟更正为']}，仍在复核中，尚未生效"
                    for item in corr_used
                )
            )
        message += "；凭据已留存，可回查当次设备号与佩戴对象"
        return entry, message

    def _blocking_message(self, preview: dict[str, Any], action: str) -> str:
        gap_items = [item for item in preview["物种核查"] if item["缺口"]]
        gap_text = "、".join(
            f"{item['物种']}"
            + (f"（曾经提及但不算覆盖：{'、'.join(d['设备编号'] for d in item['不可用设备'][:3])}）"
               if item["不可用设备"] else "（无可核设备）")
            for item in gap_items
        )
        usable_text = "、".join(
            f"{item['物种']}→{item['可用设备'][0]['设备编号']}"
            + (f"({item['可用设备'][0]['部署代号']})" if item["可用设备"][0].get("部署代号") else "")
            for item in preview["物种核查"] if item["已覆盖"]
        ) or "无"
        return (
            f"{action}被拒绝：{preview['缺口数']}/{preview['物种总数']}个物种缺失真实追踪覆盖，"
            f"超过半数（口径：超过半数才拦截）。缺口：{gap_text}；可沿用设备：{usable_text}。"
            "稿件已保留，未改变状态"
        )

    def _pending_correction(self, device_code: str) -> dict[str, Any] | None:
        for row in store.rows("tracking_correction"):
            if (str(row.get("设备编号", "")) == device_code
                    and row.get("status") == "复核中"):
                return row
        return None

    # ── 覆盖复核 ───────────────────────────────────────────────────────

    def _run_review_action(self, entry: dict[str, Any], action: str, context: dict[str, Any]):
        if entry.get("status") != "已发布":
            return None, "只有已发布报告可以发起或接领覆盖复核"
        credential = entry.get("发布覆盖凭据") or {}
        evidence = credential.get("证据", [])
        if not evidence:
            return None, "该报告没有发布覆盖凭据，无法复核"
        if action in self.START_REVIEW_ACTIONS:
            return self._start_review(entry, evidence, context)
        if action in self.COMPLETE_REVIEW_ACTIONS:
            return self._complete_review(entry, context)
        return self._accept_review(entry, context)

    def _review_evidence(self, evidence: list[dict[str, Any]], context: dict[str, Any]):
        code = str(context.get("device_code") or context.get("设备编号") or "").strip()
        if code:
            for item in evidence:
                if str(item.get("设备编号", "")) == code:
                    return item
            return None
        return evidence[0]

    def _start_review(self, entry: dict[str, Any], evidence: list[dict[str, Any]], context: dict[str, Any]):
        if entry.get("覆盖复核状态") in ("待接领", "复核中"):
            return None, "该报告已有未完成的覆盖复核，请先完成后再发起"
        item = self._review_evidence(evidence, context)
        if item is None:
            return None, "指定的设备不在本次发布覆盖凭据中，无法发起复核"
        region = str(item.get("现场组", "") or "")
        if not region:
            return None, "采证设备未登记现场组，无法指派覆盖复核"
        # 纠正类复核待接领时，改由本次采证设备所在区处理并刷新汇总现场组。
        if context.get("device_code") or context.get("设备编号"):
            entry["复核现场组"] = region
            entry["复核设备编号"] = item.get("设备编号", "")
        now = datetime.now().isoformat(timespec="seconds")
        review = {
            "类型": "覆盖复核",
            "设备编号": item.get("设备编号", ""),
            "佩戴对象": item.get("佩戴对象", ""),
            "物种": item.get("物种", ""),
            "现场组": region,
            "状态": "待接领",
            "发起人": str(context.get("actor") or entry.get("编制人", "")),
            "发起时间": now,
        }
        entry["覆盖复核状态"] = "待接领"
        entry["复核现场组"] = region
        entry["复核设备编号"] = item.get("设备编号", "")
        entry["复核发起人"] = review["发起人"]
        entry["复核发起时间"] = now
        items = list(entry.get("复核事项") or [])
        items.append(review)
        entry["复核事项"] = items
        entry["待复核数"] = len([i for i in items if i.get("状态") != "已完成"])
        return entry, (
            f"已发起覆盖复核：设备{item.get('设备编号')}"
            f"（{item.get('部署代号') or '—'}，{region}）采证；仅{region}可接领该项复核"
        )

    def _accept_review(self, entry: dict[str, Any], context: dict[str, Any]):
        status = entry.get("覆盖复核状态")
        if status == "复核中":
            return None, "该项覆盖复核已被接领，正在复核中"
        if status not in ("待接领", "待复核", "待处理"):
            return None, "当前没有待接领的覆盖复核"
        region = self._claim_region(context)
        if not region:
            return None, "请注明接领现场组（北区现场组/南区现场组）"
        expected = str(entry.get("复核现场组", "") or "")
        if expected and region != expected:
            return None, (
                f"该项复核由{expected}采证，仅{expected}可接领；"
                f"{region}不是本次采证设备所在区"
            )
        now = datetime.now().isoformat(timespec="seconds")
        entry["覆盖复核状态"] = "复核中"
        entry["复核接领组"] = region
        entry["复核接领人"] = str(context.get("actor") or "")
        entry["复核接领时间"] = now
        items = list(entry.get("复核事项") or [])
        for item in reversed(items):
            if item.get("设备编号") == entry.get("复核设备编号") and item.get("状态") in ("待接领", "待复核", "待处理"):
                item["状态"] = "复核中"
                item["接领组"] = region
                item["接领人"] = str(context.get("actor") or "")
                item["接领时间"] = now
                break
        entry["复核事项"] = items
        return entry, f"覆盖复核已由{region}接领，进入复核中"

    def _complete_review(self, entry: dict[str, Any], context: dict[str, Any]):
        if entry.get("覆盖复核状态") != "复核中":
            return None, "当前没有进行中的覆盖复核，无法完成"
        region = self._claim_region(context)
        expected = str(entry.get("复核接领组") or entry.get("复核现场组") or "")
        if region and expected and region != expected:
            return None, f"该项复核由{expected}接领，{region}不能完成"
        now = datetime.now().isoformat(timespec="seconds")
        items = list(entry.get("复核事项") or [])
        for item in reversed(items):
            if item.get("状态") == "复核中":
                item["状态"] = "已完成"
                item["完成时间"] = now
                break
        entry["复核事项"] = items
        entry["待复核数"] = len([i for i in items if i.get("状态") != "已完成"])
        if entry["待复核数"] == 0:
            entry["覆盖复核状态"] = "已完成"
        return entry, "覆盖复核已完成，发布凭据保持原样可回查"

    @staticmethod
    def _claim_region(context: dict[str, Any]) -> str:
        explicit = str(context.get("region") or "").strip()
        if explicit:
            return explicit
        for text in (str(context.get("remark") or ""), str(context.get("actor") or ""), str(context.get("action") or "")):
            if "北区" in text:
                return "北区现场组"
            if "南区" in text:
                return "南区现场组"
        actor = str(context.get("actor") or "")
        return {"张凤龙": "北区现场组", "王国栋": "北区现场组", "扎西": "北区现场组",
                "李雪茹": "南区现场组", "陈小东": "南区现场组", "刘洋": "南区现场组"}.get(actor, "")
