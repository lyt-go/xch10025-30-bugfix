"""年度报告覆盖核查的共享规则。

“覆盖”只认设备详情里的真实佩戴对象：
- 佩戴对象属于报告中的物种；
- 设备状态仍是有效部署（已部署 / 信号正常）；
- 部署日期覆盖报告期间。
备注里提到该物种、但佩戴对象是别的物种的设备，一律不算覆盖。
"""
from __future__ import annotations

from datetime import date, datetime
import re
from typing import Any

from app.store import store

# 仍处于有效部署状态的设备；已回收/待部署都不算当前可用的追踪依据。
VALID_DEPLOY_STATUSES = ("已部署", "信号正常")


def parse_date(raw: Any) -> date | None:
    text = str(raw or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    return None


def report_period(year_text: Any) -> tuple[date, date] | None:
    """把「2026年度 / 2026半年度 / 2026季度一」解析成报告期间。"""
    text = str(year_text or "")
    match = re.search(r"(19|20)\d{2}", text)
    if not match:
        return None
    year = int(match.group(0))
    if "季度" in text:
        tail = text.split("季度", 1)[1]
        quarter = None
        for marker, value in (("一", 1), ("二", 2), ("三", 3), ("四", 4),
                              ("1", 1), ("2", 2), ("3", 3), ("4", 4)):
            if marker in tail:
                quarter = value
                break
        quarter = quarter or 1
        start_month = (quarter - 1) * 3 + 1
        end_month = start_month + 2
        start = date(year, start_month, 1)
        end = (date(year, 12, 31) if end_month == 12 else
               date.fromordinal(date(year, end_month + 1, 1).toordinal() - 1))
        return start, end
    if "下半年" in text:
        return date(year, 7, 1), date(year, 12, 31)
    if "半年度" in text or "上半年" in text:
        return date(year, 1, 1), date(year, 6, 30)
    return date(year, 1, 1), date(year, 12, 31)


def species_list(raw: Any) -> list[str]:
    return [part.strip() for part in str(raw or "").split("/") if part.strip()]


def worn_species(worn_object: Any) -> str:
    """从「大熊猫#WL087」这样的佩戴对象中取出真实物种名。"""
    text = str(worn_object or "").strip()
    for sep in ("#", "＃", "（", "(", " "):
        if sep in text:
            text = text.split(sep, 1)[0].strip()
    return text


def species_matches(report_species: str, actual_species: str) -> bool:
    """只比对登记物种名本身或明确的简称关系，不做备注文本匹配。"""
    left = str(report_species or "").strip()
    right = str(actual_species or "").strip()
    if not left or not right:
        return False
    if left == right:
        return True
    return len(left) >= 2 and (right.startswith(left) or right.endswith(left))


def mentions_species(device: dict[str, Any], species: str) -> bool:
    """设备备注/名称里是否出现过该物种。仅用于解释为何不算覆盖。"""
    if not species:
        return False
    for field in ("备注说明", "设备类型"):
        if species in str(device.get(field, "")):
            return True
    return False


def site_team(device: dict[str, Any]) -> str:
    """设备所属现场组；缺字段时从备注里的北区/南区补齐。"""
    explicit = str(device.get("现场组", "") or "").strip()
    if explicit:
        return explicit
    text = f"{device.get('备注说明', '')} {device.get('存放位置', '')}"
    if "北区" in text:
        return "北区现场组"
    if "南区" in text:
        return "南区现场组"
    return ""


def deployment_label(device: dict[str, Any]) -> str:
    """部署代号（甲/乙…），先看字段，再看设备编号与备注中的标识。"""
    explicit = str(device.get("部署代号", "") or "").strip()
    if explicit:
        return explicit
    text = f"{device.get('设备编号', '')} {device.get('备注说明', '')}"
    for marker in ("甲", "乙", "丙", "丁"):
        if marker in text:
            return marker
    return ""


def device_covers_period(device: dict[str, Any], period: tuple[date, date]) -> tuple[bool, str]:
    status = str(device.get("status", ""))
    deployed = parse_date(device.get("部署日期"))
    start, end = period
    if status not in VALID_DEPLOY_STATUSES:
        return False, f"设备状态为「{status or '未知'}」，不是当前有效部署"
    if deployed is None:
        return False, "尚未部署（缺少部署日期）"
    if deployed > end:
        return False, "部署日期晚于报告期间"
    return True, ""


def verifications_of(entry: dict[str, Any]) -> list[dict[str, Any]]:
    """原稿审核时已核验过的设备清单（兼容字符串/列表两种写法）。"""
    raw = entry.get("核验设备")
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    if isinstance(raw, str):
        codes = [code.strip() for code in re.split(r"[、,，/\s]+", raw) if code.strip()]
        return [{"设备编号": code} for code in codes]
    return []


def scan_species(
    species: str,
    period: tuple[date, date],
    *,
    verifications: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """扫描某物种的真实覆盖情况。

    usable: 可作发布证据的实际部署（原稿已核的排前，便于沿用同一次采证）
    excluded: 备注提及却不算覆盖、或状态/期间不满足的设备，附原因
    """
    devices = store.rows("tracking_device")
    corrections = [
        row for row in store.rows("tracking_correction")
        if isinstance(row, dict) and row.get("status") == "复核中"
    ]
    used_codes = {
        str(item.get("设备编号", ""))
        for item in (verifications or [])
        if not item.get("物种") or str(item.get("物种", "")) == species
    }
    # 原稿核验清单的顺序即审核当时的采证顺序；沿用同一份原稿时优先沿用先核的设备。
    verify_order = {
        str(item.get("设备编号", "")): index
        for index, item in enumerate(verifications or [])
    }
    usable: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for device in devices:
        code = str(device.get("设备编号", ""))
        worn = str(device.get("佩戴对象", ""))
        actual = worn_species(worn)
        covers, reason = device_covers_period(device, period)

        if species_matches(species, actual):
            if covers:
                item = {
                    "设备记录ID": device.get("id"),
                    "设备编号": code,
                    "佩戴对象": worn,
                    "实际物种": actual,
                    "现场组": site_team(device),
                    "部署代号": deployment_label(device),
                    "部署日期": device.get("部署日期", ""),
                    "设备状态": device.get("status", ""),
                    "原稿已核": code in used_codes,
                    "原稿核验序": verify_order.get(code),
                }
                for corr in corrections:
                    if str(corr.get("设备编号", "")) == code:
                        item["待生效更正"] = {
                            "申请ID": corr.get("id"),
                            "拟更正为": corr.get("新物种", ""),
                            "状态": "复核中（尚未生效）",
                        }
                        break
                usable.append(item)
            else:
                excluded.append({
                    "设备编号": code,
                    "佩戴对象": worn,
                    "实际物种": actual,
                    "设备状态": device.get("status", ""),
                    "原因": reason,
                })
            continue

        if mentions_species(device, species):
            excluded.append({
                "设备编号": code,
                "佩戴对象": worn,
                "实际物种": actual,
                "设备状态": device.get("status", ""),
                "原因": f"备注提及「{species}」，但实际佩戴对象为「{worn or '空'}」，不算实际覆盖",
            })

    usable.sort(key=lambda item: (
        0 if item["原稿已核"] else 1,
        item.get("原稿核验序") if item.get("原稿核验序") is not None else 10**6,
        parse_date(item["部署日期"]) or date.max,
        int(item["设备记录ID"] or 0),
    ))
    return {"物种": species, "usable": usable, "excluded": excluded}
