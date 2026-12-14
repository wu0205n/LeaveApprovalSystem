import json
import os
from workflow_engine import (
    get_base_dir,
    load_json,
    save_json,
    submit_leave_application,
    process_approval,
    transfer_leave,
    resubmit_leave,
)


def print_header(title):
    print("\n" + "=" * 60)
    print(title)
    print("=" * 60)


def show_employees(employees):
    print_header("員工與主管名冊")
    for emp in employees:
        print(
            f"- {emp['emp_id']} {emp['name']}｜部門：{emp['department']}｜角色：{emp['role']}"
            f"｜直屬主管：{emp.get('direct_manager')}｜部門主管：{emp.get('dept_manager')}｜預設代理人：{emp.get('default_deputy')}"
        )


def show_leaves(employees, leaves, filter_status=None, approver_id=None, applicant_id=None):
    emp_map = {e["emp_id"]: e["name"] for e in employees}
    title = "請假單列表"
    if approver_id:
        title = f"我的待辦（簽核人：{approver_id} {emp_map.get(approver_id, '')}）"
    elif applicant_id:
        title = f"我的申請（申請人：{applicant_id} {emp_map.get(applicant_id, '')}）"
    elif filter_status:
        title = f"請假單列表（狀態：{filter_status}）"

    print_header(title)
    matched = []
    for lv in leaves:
        if filter_status and lv["status"] != filter_status:
            continue
        if approver_id and lv.get("current_approver") != approver_id:
            continue
        if applicant_id and lv.get("applicant_id") != applicant_id:
            continue
        matched.append(lv)

    if not matched:
        print("目前沒有符合條件的請假單。")
        return

    for lv in matched:
        curr_app = lv.get("current_approver")
        curr_app_name = emp_map.get(curr_app, "無") if curr_app else "無"
        chain_names = [f"{uid}({emp_map.get(uid, '')})" for uid in lv.get("approval_chain", [])]
        print(
            f"[{lv['leave_id']}] {lv['applicant_name']}({lv['applicant_id']})｜{lv['leave_type']} {lv['days']} 天"
            f"｜{lv['start_date']} ~ {lv['end_date']}｜狀態：{lv['status']}"
        )
        print(
            f"    關卡進度：第 {lv.get('current_step', 0) + 1}/{len(lv.get('approval_chain', []))} 關"
            f"｜目前待簽核：{curr_app}({curr_app_name})｜簽核路徑：{' -> '.join(chain_names) if chain_names else '無'}"
        )
        print(f"    代理人：{lv.get('deputy_id')}({emp_map.get(lv.get('deputy_id'), '')})｜事由：{lv.get('reason')}")


def show_audit_logs(employees, logs, leave_id=None):
    emp_map = {e["emp_id"]: e["name"] for e in employees}
    title = f"簽核稽核歷程（單號：{leave_id}）" if leave_id else "全部簽核稽核歷程"
    print_header(title)

    target_logs = [lg for lg in logs if not leave_id or lg["leave_id"] == leave_id]
    if not target_logs:
        print("查無稽核紀錄。")
        return

    for lg in target_logs:
        actor = lg["actor_id"]
        actor_name = emp_map.get(actor, "")
        print(
            f"- [{lg['timestamp']}] {lg['log_id']}｜單號：{lg['leave_id']}"
            f"｜操作者：{actor}({actor_name})｜動作：{lg['action']}｜說明：{lg['comment']}"
        )


def prompt_input(label, required=True):
    while True:
        val = input(f"{label}：").strip()
        if val or not required:
            return val
        print("此欄位不可為空白，請重新輸入。")


def interactive_menu(employees, leaves, logs, emp_path, leave_path, log_path):
    while True:
        print_header("請假簽核管理系統 - 互動操作台")
        print("1. 查看員工名冊")
        print("2. 查看所有請假單")
        print("3. 查看指定主管的『我的待辦』")
        print("4. 查看指定員工的『我的申請』")
        print("5. 新增並送出請假單")
        print("6. 執行簽核（核准 / 退回）")
        print("7. 執行轉簽")
        print("8. 退回單據修改並重新送出")
        print("9. 查看簽核稽核歷程（可依單號篩選）")
        print("0. 儲存並離開系統")

        choice = input("請選擇操作項目（0-9）：").strip()

        try:
            if choice == "1":
                show_employees(employees)

            elif choice == "2":
                show_leaves(employees, leaves)

            elif choice == "3":
                approver_id = prompt_input("請輸入主管員工編號（例如 E002 或 E003）")
                show_leaves(employees, leaves, approver_id=approver_id)

            elif choice == "4":
                applicant_id = prompt_input("請輸入申請人員工編號（例如 E001）")
                show_leaves(employees, leaves, applicant_id=applicant_id)

            elif choice == "5":
                applicant_id = prompt_input("申請人員工編號（例如 E001）")
                leave_type = prompt_input("假別（例如 特休、病假、事假）")
                days_str = prompt_input("請假天數（例如 0.5、1、2、3）")
                start_date = prompt_input("開始日期（YYYY-MM-DD）")
                end_date = prompt_input("結束日期（YYYY-MM-DD）")
                reason = prompt_input("請假事由")
                deputy_id = prompt_input("職務代理人編號（留空則用預設代理人）", required=False) or None

                created = submit_leave_application(
                    employees=employees,
                    leaves=leaves,
                    logs=logs,
                    applicant_id=applicant_id,
                    leave_type=leave_type,
                    days=float(days_str),
                    start_date=start_date,
                    end_date=end_date,
                    reason=reason,
                    deputy_id=deputy_id,
                )
                save_json(leave_path, leaves)
                save_json(log_path, logs)
                print(
                    f"建立成功！單號：{created['leave_id']}，狀態：{created['status']}，"
                    f"簽核路徑：{created['approval_chain']}，目前待簽核：{created['current_approver']}"
                )

            elif choice == "6":
                show_leaves(employees, leaves, filter_status="待簽核")
                leave_id = prompt_input("請輸入要簽核的請假單號")
                actor_id = prompt_input("請輸入目前簽核人員工編號")
                action = prompt_input("請輸入動作（核准 / 退回）")
                comment = prompt_input("請輸入簽核意見（可留空）", required=False)

                updated = process_approval(
                    leaves=leaves,
                    logs=logs,
                    leave_id=leave_id,
                    actor_id=actor_id,
                    action=action,
                    comment=comment,
                )
                save_json(leave_path, leaves)
                save_json(log_path, logs)
                print(
                    f"簽核完成！單號：{updated['leave_id']}，最新狀態：{updated['status']}，"
                    f"目前待簽核：{updated['current_approver']}"
                )

            elif choice == "7":
                show_leaves(employees, leaves, filter_status="待簽核")
                leave_id = prompt_input("請輸入要轉簽的請假單號")
                actor_id = prompt_input("請輸入目前簽核人員工編號")
                new_approver_id = prompt_input("請輸入轉簽目標主管編號（例如 E003）")
                comment = prompt_input("請輸入轉簽原因（可留空）", required=False)

                updated = transfer_leave(
                    employees=employees,
                    leaves=leaves,
                    logs=logs,
                    leave_id=leave_id,
                    actor_id=actor_id,
                    new_approver_id=new_approver_id,
                    comment=comment,
                )
                save_json(leave_path, leaves)
                save_json(log_path, logs)
                print(f"轉簽成功！單號：{updated['leave_id']} 目前交由 {updated['current_approver']} 簽核。")

            elif choice == "8":
                show_leaves(employees, leaves, filter_status="已退回")
                leave_id = prompt_input("請輸入要重新送出的已退回單號")
                actor_id = prompt_input("請輸入申請人員工編號")
                new_days_str = prompt_input("修改後請假天數（留空則維持原天數）", required=False)
                new_reason = prompt_input("修改後請假事由（留空則維持原事由）", required=False)

                updated = resubmit_leave(
                    employees=employees,
                    leaves=leaves,
                    logs=logs,
                    leave_id=leave_id,
                    actor_id=actor_id,
                    new_days=float(new_days_str) if new_days_str else None,
                    new_reason=new_reason if new_reason else None,
                )
                save_json(leave_path, leaves)
                save_json(log_path, logs)
                print(
                    f"重新送出成功！單號：{updated['leave_id']}，新狀態：{updated['status']}，"
                    f"新簽核路徑：{updated['approval_chain']}"
                )

            elif choice == "9":
                filter_id = prompt_input("請輸入要查詢的單號（留空則顯示全部）", required=False) or None
                show_audit_logs(employees, logs, leave_id=filter_id)

            elif choice == "0":
                save_json(leave_path, leaves)
                save_json(log_path, logs)
                print("資料已儲存，系統結束。")
                break

            else:
                print("無效的選項，請輸入 0 到 9 之間的數字。")

        except Exception as exc:
            print(f"[操作失敗] {exc}")


if __name__ == "__main__":
    base_dir = get_base_dir()
    data_dir = os.path.join(base_dir, "data")

    emp_path = os.path.join(data_dir, "employees.json")
    leave_path = os.path.join(data_dir, "leaves.json")
    log_path = os.path.join(data_dir, "audit_logs.json")

    employees = load_json(emp_path, [])
    leaves = load_json(leave_path, [])
    logs = load_json(log_path, [])

    interactive_menu(employees, leaves, logs, emp_path, leave_path, log_path)
