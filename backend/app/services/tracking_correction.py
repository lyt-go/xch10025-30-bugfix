"""追踪设备归属更正领域服务。

把某台设备的佩戴对象更正为另一物种需要单独申请，复核通过后才生效：
- 提交时只登记“拟更正”，设备归属不变；
- 复核通过后改写设备佩戴对象/备注物种，并给引用该设备作为发布覆盖证据的已发布报告
  新增“待复核事项”（只动用到这台设备的报告，旧凭据始终保留）；
- 被驳回的更正不改设备、不动报告。
"""
from __future__ import annotations

from datetime import datetime
import re
from typing import Any

from app.services.base import BaseModuleService
from app.services.coverage import site_team
from app.store import store


class TrackingCorrectionService(BaseModuleService):
    MODULE = "tracking_correction"
    ENTITY = "归属更正"
    LIST_FIELDS = ["设备编号", "原物种", "新物种", "申请说明", "申请人", "申请日期", "复核人", "复核意见"]
    REQUIRED_FIELDS = ["设备编号", "新物种"]
    STATUS_ORDER = ["复核中", "已生效", "已驳回"]
    ACTION_RULES = {"复核通过": "已生效", "驳回申请": "已驳回"}
    NEGATIVE_ACTIONS = ["驳回申请"]

    def _device(self, device_code: str) -> dict[str, Any] | None:
        for device in store.rows("tracking_device"):
            if str(device.get("设备编号", "")) == device_code:
                return device
        return None

    def run_action(
        self,
        entry_id: int,
        action: str,
        context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit_modules(("tracking_correction", "tracking_device", "annual_summary")):
            return self._apply(entry_id, action, context or {})

    def _apply(self, entry_id: int, action: str, context: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        device_code = str(entry.get("设备编号", ""))
        device = self._device(device_code)
        if action == "复核通过":
            if entry.get("status") != "复核中":
                return None, f"申请当前状态为「{entry.get('status')}」，无法重复复核"
            if device is None:
                return None, f"设备「{device_code}」已不存在，无法生效更正"
            new_species = str(entry.get("新物种", "")).strip()
            if not new_species:
                return None, "请先填写拟更正物种"
            species_rows = store.rows("species_register")
            if not any(str(r.get("物种名称", "")) == new_species for r in species_rows):
                return None, f"物种「{new_species}」未在物种登记中，无法将其作为更正归属"

            entry["原物种"] = entry.get("原物种") or self._worn_species(device)
            # 生效：设备佩戴对象改为新物种，备注中的归约物种同步。
            individual = str(device.get("佩戴对象", "")).split("#")
            suffix = f"#{individual[1]}" if len(individual) > 1 else ""
            device["佩戴对象"] = f"{new_species}{suffix}"
            remark = str(device.get("备注说明", ""))
            remark = re.sub(r"归约物种[:：][^;；，,]*", f"归约物种:{new_species}", remark, count=1)
            if "归约物种" not in remark:
                remark = f"{remark}，归约物种:{new_species}"
            device["备注说明"] = remark
            device["归属更正"] = {
                "申请ID": entry.get("id"),
                "原物种": entry.get("原物种"),
                "新物种": new_species,
                "生效时间": datetime.now().isoformat(timespec="seconds"),
            }

            affected = self._mark_reports(device_code, new_species, entry)
            entry["复核人"] = str(entry.get("复核人") or "系统复核")
            entry["生效时间"] = datetime.now().isoformat(timespec="seconds")
            entry["影响报告"] = affected
            entry["status"] = target
            entry["pending"] = False
            entry["abnormal"] = False
            return entry, (
                f"归属更正已生效：{device_code} 现归属「{new_species}」；"
                f"新增{len(affected)}个报告待复核事项，旧发布凭据保留"
            )

        if action == "驳回申请":
            if entry.get("status") != "复核中":
                return None, f"申请当前状态为「{entry.get('status')}」，无法驳回"
            entry["复核意见"] = str(entry.get("复核意见") or "复核未通过")
            entry["复核人"] = str(entry.get("复核人") or "系统复核")
            entry["status"] = target
            entry["pending"] = False
            entry["abnormal"] = True
            entry["影响报告"] = []
            return entry, "归属更正申请已驳回，设备归属与已发布报告均未改变"

        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

    def _mark_reports(self, device_code: str, new_species: str, correction: dict[str, Any]) -> list[dict[str, Any]]:
        """只给用该设备采证的已发布报告新增待复核事项；不改旧凭据。"""
        affected: list[dict[str, Any]] = []
        for report in store.rows("annual_summary"):
            if report.get("status") != "已发布":
                continue
            credential = report.get("发布覆盖凭据") or {}
            evidence = credential.get("证据", [])
            used = [item for item in evidence if str(item.get("设备编号", "")) == device_code]
            if not used:
                continue
            now = datetime.now().isoformat(timespec="seconds")
            review = {
                "类型": "证据归属更正后复核",
                "设备编号": device_code,
                "佩戴对象": used[0].get("佩戴对象", ""),
                "物种": used[0].get("物种", ""),
                "更正申请ID": correction.get("id"),
                "更正为新物种": new_species,
                "状态": "待复核",
                "原因": "本次发布采证的设备归属已被更正为另一物种",
                "创建时间": now,
                "发布凭据编号": credential.get("凭据编号", ""),
            }
            items = list(report.get("复核事项") or [])
            items.append(review)
            report["复核事项"] = items
            report["待复核数"] = len([i for i in items if i.get("状态") != "已完成"])
            # 只有在没有进行中的区域复核时才改汇总状态/现场组，避免覆盖已接领的复核。
            if report.get("覆盖复核状态") not in ("待接领", "复核中"):
                report["覆盖复核状态"] = "待复核"
                report["复核现场组"] = site_team(
                    next((d for d in store.rows("tracking_device")
                          if str(d.get("设备编号", "")) == device_code), {})
                )
                report["复核设备编号"] = device_code
            if not report.get("覆盖复核原因"):
                report["覆盖复核原因"] = "采证设备归属更正后触发"
            affected.append({"报告ID": report.get("id"), "报告年份": report.get("报告年份", ""),
                             "凭据编号": credential.get("凭据编号", "")})
        return affected

    @staticmethod
    def _worn_species(device: dict[str, Any]) -> str:
        text = str(device.get("佩戴对象", ""))
        for sep in ("#", "＃", "（", "(", " "):
            if sep in text:
                text = text.split(sep, 1)[0].strip()
        return text

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [f for f in self.REQUIRED_FIELDS if not str(values.get(f, "")).strip()]
        if missing:
            return None, missing
        device_code = str(values.get("设备编号", "")).strip()
        device = self._device(device_code)
        if device is None:
            return None, [f"设备编号「{device_code}」在追踪设备中不存在，无法申请归属更正"]
        new_species = str(values.get("新物种", "")).strip()
        species_rows = store.rows("species_register")
        if not any(str(r.get("物种名称", "")) == new_species for r in species_rows):
            return None, [f"物种「{new_species}」未在物种登记中"]
        if self._worn_species(device) == new_species:
            return None, [f"设备「{device_code}」当前已归属「{new_species}」，无需更正"]
        if any(str(r.get("设备编号", "")) == device_code and r.get("status") == "复核中"
               for r in store.rows(self.MODULE)):
            return None, [f"设备「{device_code}」已有复核中的归属更正申请"]

        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["原物种"] = self._worn_species(device)
        entry["status"] = "复核中"
        entry["pending"] = True
        entry["abnormal"] = False
        entry["申请日期"] = entry.get("申请日期") or datetime.now().date().isoformat()
        rows.append(entry)
        return entry, []
