import json
import os
from datetime import datetime


def get_base_dir():
    """取得專案根目錄（LeaveApprovalSystem）"""
    current_dir = os.path.dirname(os.path.abspath(__file__))
    if os.path.basename(current_dir) == "src":
        return os.path.dirname(current_dir)
    return current_dir


def load_json(file_path, default_value):
    """安全讀取 JSON 檔案，若不存在則回傳預設值"""
    if not os.path.exists(file_path):
        return default_value
    with open(file_path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(file_path, data):
    """以 UTF-8 與縮排格式儲存 JSON 檔案"""
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def build_approval_chain(applicant, days):
    """
    依請假天數與員工主管設定產生簽核關卡清單：
    - 天數 <= 1 天：僅需直屬主管簽核
    - 天數 > 1 天：先經直屬主管，再經部門主管複核（若無直屬主管或相同則去重）
    """
    chain = []
    direct_mgr = applicant.get("direct_manager")
    dept_mgr = applicant.get("dept_manager")

    if direct_mgr:
        chain.append(direct_mgr)

    if days > 1 and dept_mgr and dept_mgr not in chain:
        chain.append(dept_mgr)

    return chain


def generate_next_id(records, id_key, prefix, width=3):
    """產生下一個流水編號，例如 LV2026003、LOG003"""
    max_num = 0
    for item in records:
        val = str(item.get(id_key, ""))
        if val.startswith(prefix):
            suffix = val[len(prefix):]
            if suffix.isdigit():
                max_num = max(max_num, int(suffix))
    return f"{prefix}{max_num + 1:0{width}d}"


def append_audit_log(logs, leave_id, actor_id, action, comment=""):
    """新增一筆簽核稽核紀錄"""
    new_log = {
        "log_id": generate_next_id(logs, "log_id", "LOG", width=3),
        "leave_id": leave_id,
        "actor_id": actor_id,
        "action": action,
        "comment": comment,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    logs.append(new_log)
    return new_log


def submit_leave_application(
    employees,
    leaves,
    logs,
    applicant_id,
    leave_type,
    days,
    start_date,
    end_date,
    reason,
    deputy_id=None
):
    """建立並送出一張新的請假單"""
    emp_map = {e["emp_id"]: e for e in employees}
    if applicant_id not in emp_map:
        raise ValueError(f"找不到員工編號：{applicant_id}")

    applicant = emp_map[applicant_id]
    days = float(days)
    if days <= 0:
        raise ValueError("請假天數必須大於 0")

    chosen_deputy = deputy_id if deputy_id else applicant.get("default_deputy")
    chain = build_approval_chain(applicant, days)
    leave_id = generate_next_id(leaves, "leave_id", "LV2026", width=3)

    new_leave = {
        "leave_id": leave_id,
        "applicant_id": applicant_id,
        "applicant_name": applicant["name"],
        "department": applicant["department"],
        "leave_type": leave_type,
        "days": days,
        "start_date": start_date,
        "end_date": end_date,
        "deputy_id": chosen_deputy,
        "reason": reason,
        "status": "待簽核" if chain else "已核准",
        "current_approver": chain[0] if chain else None,
        "approval_chain": chain,
        "current_step": 0
    }

    leaves.append(new_leave)
    append_audit_log(
        logs,
        leave_id=leave_id,
        actor_id=applicant_id,
        action="送出申請",
        comment=f"申請 {days} 天{leave_type}，簽核路徑：{chain}"
    )
    return new_leave


def process_approval(leaves, logs, leave_id, actor_id, action, comment=""):
    """
    處理簽核動作：
    - action 可為 "核准"、"退回"、"轉簽"
    - 轉簽時 comment 可帶入目標主管編號（例如 "轉簽至 E003：出差代簽" 或直接呼叫 transfer_leave）
    """
    target_leave = next((lv for lv in leaves if lv["leave_id"] == leave_id), None)
    if not target_leave:
        raise ValueError(f"找不到請假單編號：{leave_id}")

    if target_leave["status"] != "待簽核":
        raise ValueError(f"請假單 {leave_id} 目前狀態為「{target_leave['status']}」，無法簽核")

    if target_leave["current_approver"] != actor_id:
        raise PermissionError(
            f"權限不符：目前待簽核人為 {target_leave['current_approver']}，非 {actor_id}"
        )

    if action == "核准":
        next_step = target_leave["current_step"] + 1
        chain = target_leave["approval_chain"]
        if next_step < len(chain):
            target_leave["current_step"] = next_step
            target_leave["current_approver"] = chain[next_step]
            target_leave["status"] = "待簽核"
            append_audit_log(logs, leave_id, actor_id, "核准", comment or "一階核准，送往下一關")
        else:
            target_leave["current_step"] = next_step
            target_leave["current_approver"] = None
            target_leave["status"] = "已核准"
            append_audit_log(logs, leave_id, actor_id, "核准", comment or "最終核准完成")

    elif action == "退回":
        target_leave["status"] = "已退回"
        target_leave["current_approver"] = None
        append_audit_log(logs, leave_id, actor_id, "退回", comment or "退回申請人修改")

    else:
        raise ValueError(f"不支援的簽核動作：{action}")

    return target_leave


def transfer_leave(employees, leaves, logs, leave_id, actor_id, new_approver_id, comment=""):
    """將目前關卡的待簽核人轉簽給另一位主管/人員"""
    emp_map = {e["emp_id"]: e for e in employees}
    if new_approver_id not in emp_map:
        raise ValueError(f"找不到轉簽對象員工編號：{new_approver_id}")

    target_leave = next((lv for lv in leaves if lv["leave_id"] == leave_id), None)
    if not target_leave:
        raise ValueError(f"找不到請假單編號：{leave_id}")

    if target_leave["status"] != "待簽核":
        raise ValueError(f"請假單 {leave_id} 目前狀態為「{target_leave['status']}」，無法轉簽")

    if target_leave["current_approver"] != actor_id:
        raise PermissionError(
            f"權限不符：目前待簽核人為 {target_leave['current_approver']}，非 {actor_id}"
        )

    old_approver = target_leave["current_approver"]
    step = target_leave["current_step"]
    target_leave["approval_chain"][step] = new_approver_id
    target_leave["current_approver"] = new_approver_id

    append_audit_log(
        logs,
        leave_id,
        actor_id,
        "轉簽",
        comment or f"由 {old_approver} 轉簽給 {new_approver_id}"
    )
    return target_leave


def resubmit_leave(employees, leaves, logs, leave_id, actor_id, new_days=None, new_reason=None):
    """被退回的請假單由申請人修改後重新送出，並重新計算簽核路徑"""
    emp_map = {e["emp_id"]: e for e in employees}
    target_leave = next((lv for lv in leaves if lv["leave_id"] == leave_id), None)
    if not target_leave:
        raise ValueError(f"找不到請假單編號：{leave_id}")

    if target_leave["applicant_id"] != actor_id:
        raise PermissionError("只有原申請人可以重新送出請假單")

    if target_leave["status"] != "已退回":
        raise ValueError(f"只有「已退回」狀態的單據可重新送出，目前為：{target_leave['status']}")

    if new_days is not None:
        target_leave["days"] = float(new_days)
    if new_reason is not None:
        target_leave["reason"] = new_reason

    applicant = emp_map[actor_id]
    chain = build_approval_chain(applicant, target_leave["days"])
    target_leave["approval_chain"] = chain
    target_leave["current_step"] = 0
    target_leave["current_approver"] = chain[0] if chain else None
    target_leave["status"] = "待簽核" if chain else "已核准"

    append_audit_log(
        logs,
        leave_id,
        actor_id,
        "重新送出",
        f"更新天數為 {target_leave['days']} 天，重新產生簽核路徑：{chain}"
    )
    return target_leave


if __name__ == "__main__":
    base_dir = get_base_dir()
    data_dir = os.path.join(base_dir, "data")

    emp_path = os.path.join(data_dir, "employees.json")
    leave_path = os.path.join(data_dir, "leaves.json")
    log_path = os.path.join(data_dir, "audit_logs.json")

    employees = load_json(emp_path, [])
    leaves = load_json(leave_path, [])
    logs = load_json(log_path, [])

    # 測試情境：新增一張 2 天事假（應走 ["E002", "E003"]），再由 E002 核准一階
    created = submit_leave_application(
        employees=employees,
        leaves=leaves,
        logs=logs,
        applicant_id="E001",
        leave_type="事假",
        days=2.0,
        start_date="2026-12-25",
        end_date="2026-12-26",
        reason="家庭事務處理"
    )
    process_approval(
        leaves=leaves,
        logs=logs,
        leave_id=created["leave_id"],
        actor_id="E002",
        action="核准",
        comment="直屬主管同意，轉交部門主管複核"
    )

    save_json(leave_path, leaves)
    save_json(log_path, logs)

    print("簽核核心邏輯執行完成！")
    print(f"最新請假單 {created['leave_id']} 狀態：{created['status']}，目前簽核人：{created['current_approver']}")
