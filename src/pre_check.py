import os
import json
import boto3
from botocore.exceptions import ClientError
from src.config_loader import load_users_config

# Initialize Bedrock client
bedrock_client = boto3.client('bedrock-runtime')

# AWS Transfer Family client
transfer_client = boto3.client('transfer')


def list_transfer_users(transfer_server_id):
    """Fetch all existing AWS Transfer Family users for a given Transfer Server ID."""
    try:
        paginator = transfer_client.get_paginator('list_users')
        users = []

        for page in paginator.paginate(ServerId=transfer_server_id):
            for user in page.get('Users', []):
                users.append({
                    "username": user.get("UserName"),
                    "uid": user.get("PosixProfile", {}).get("Uid") if user.get("PosixProfile") else None
                })

        return users
    except ClientError as e:
        print(f"❌ Error fetching Transfer Family users: {e}")
        return []


# def check_uid(config_path, transfer_server_id):
#     """Validate UIDs: duplicates in YAML and conflicts with Transfer Family."""
#     errors = []
#     users = load_users_config(config_path)
#     transfer_users = list_transfer_users(transfer_server_id)
#     transfer_uids = {user["uid"] for user in transfer_users if user.get("uid") is not None}

#     seen_uids = set()
#     for username, data in users.items():
#         uid = data.get("uid")
#         if uid is None:
#             errors.append(f"❌ UID missing for user '{username}' in YAML.")
#             continue
#         if uid in seen_uids:
#             errors.append(f"❌ Duplicate UID {uid} found in YAML for user '{username}'.")
#         else:
#             seen_uids.add(uid)
#         if uid in transfer_uids:
#             errors.append(f"❌ UID {uid} for '{username}' is already in use by Transfer Family.")
#     return errors  # return list of UID issues
def check_uid(config_path, transfer_server_id, return_errors=False):
    """
    Validate UIDs to ensure:
    1. No duplicate UIDs exist within the YAML file.
    2. UIDs in YAML do not conflict with existing AWS Transfer Family users.
    """
    errors = []

    users = load_users_config(config_path)
    transfer_users = list_transfer_users(transfer_server_id)
    transfer_uids = {user["uid"] for user in transfer_users if user.get("uid") is not None}

    seen_uids = set()

    for username, data in users.items():
        uid = data.get("uid")
        if uid is None:
            errors.append(f"❌ UID missing for user '{username}' in YAML config.")
            continue

        if uid in seen_uids:
            errors.append(f"❌ Duplicate UID {uid} found in YAML for user '{username}'.")
        else:
            seen_uids.add(uid)

        if uid in transfer_uids:
            errors.append(f"❌ UID {uid} for '{username}' is already in use by an existing Transfer Family user.")

    if return_errors:
        return (len(errors) == 0, errors)

    if errors:
        print("\n❌ UID validation failed with the following issues:")
        for error in errors:
            print(f" - {error}")
        return False

    print("✅ UID validation passed: No conflicts found between YAML and Transfer Family.")
    return True



def validate_yaml_with_state(yaml_content: str, server_id: str):
    """
    AI-based YAML validation using Bedrock.
    Checks paths, access rules, missing fields, duplicates, etc.
    """
    try:
        body = {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 1000,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": f"""
You are an expert AWS Transfer Family validator.
Current Transfer Family Users: {list_transfer_users(server_id)}
YAML Input: {yaml_content}

VALIDATION RULES:
1. CLIENT-PATH MATCHING: Each client name must exactly match the first part of all their access paths
   - Format: {{client-name}}/{{subdirectory}}
   - Example: If client is "abhi", all paths must start with "abhi/*"
   - Example: If client is "john-doe", all paths must start with "john-doe/*"
   - Example: If client is "company123", all paths must start with "company123/*"
   - CLIENT NAME CAN BE ANYTHING - no naming restrictions

2. USER STATUS ANALYSIS:
   - If users not in Transfer Family = WILL BE CREATED (this is expected)

3. ACCESS PERMISSIONS: Only "RW" (Read-Write) or "RO" (Read-Only) are allowed


Respond strictly in JSON:
{{
  "status": "valid" or "invalid",
  "issues": [...],
  "suggestions": [...]
}}
"""
                        }
                    ]
                }
            ]
        }

        response = bedrock_client.invoke_model(
            modelId="anthropic.claude-3-haiku-20240307-v1:0",
            contentType="application/json",
            accept="application/json",
            body=json.dumps(body)
        )

        response_body = response['body'].read().decode('utf-8')
        # Debug: print raw Bedrock response
        print("DEBUG: Bedrock raw response:", response_body)

        model_output = json.loads(response_body)
        ai_text = model_output.get('content', [{}])[0].get('text', '{}')
        parsed_output = json.loads(ai_text)

        # Ensure keys exist
        for key in ["status", "issues", "suggestions"]:
            if key not in parsed_output:
                parsed_output[key] = [] if key != "status" else "invalid"

        return parsed_output

    except Exception as e:
        print(f"❌ AI State Validation error: {e}")
        return {
            "status": "invalid",
            "issues": [str(e)],
            "suggestions": []
        }


# def run_yaml_validation(transfer_server_id, config_path):
#     """Run UID validation and AI validation, consolidate all issues."""
#     if not os.path.exists(config_path):
#         print(f"❌ Users config file not found at {config_path}")
#         return False

#     with open(config_path, "r") as f:
#         yaml_content = f.read()

#     print("🤖 Running validations...")

#     uid_issues = check_uid(config_path, transfer_server_id)
#     ai_result = validate_yaml_with_state(yaml_content, transfer_server_id)
#     ai_issues = ai_result.get("issues", [])

#     all_issues = {}
#     if uid_issues:
#         all_issues["UID validation issues"] = uid_issues
#     if ai_issues:
#         all_issues["AI validation issues"] = ai_issues

#     if all_issues:
#         print("\n📌 Consolidated validation issues:")
#         for section, issues in all_issues.items():
#             print(f"{section}:")
#             for issue in issues:
#                 print(f" - {issue}")
#         print("\n❌ Fix the issues above and re-run the script.")
#         return False

#     print("✅ All validations passed. Proceeding with downstream operations.")
#     return True
def run_yaml_validation(transfer_server_id, config_path):
    """
    Orchestrates UID validation and AI validation,
    and prints a single consolidated list of all issues.
    """
    if not os.path.exists(config_path):
        print(f"❌ Users config file not found at {config_path}")
        return False

    with open(config_path, "r") as f:
        yaml_content = f.read()

    print("🤖 Running validations...")

    # Collect all issues
    all_issues = []

    # Run UID validation
    uid_valid, uid_errors = check_uid(config_path, transfer_server_id, return_errors=True)
    if not uid_valid:
        all_issues.extend(uid_errors)

    # Run AI-based validation
    ai_result = validate_yaml_with_state(yaml_content, transfer_server_id)
    if ai_result['status'] != "valid":
        all_issues.extend(ai_result['issues'])

    # Final consolidated reporting
    if all_issues:
        print("\n📌 Validation issues:")
        for issue in all_issues:
            print(f" - {issue}")
        print("\n❌ Fix the issues above and re-run the script.")
        print("❌ Validation failed. Exiting without executing downstream operations.")
        return False

    print("✅ All validations passed. Proceeding with downstream operations.")
    return True
