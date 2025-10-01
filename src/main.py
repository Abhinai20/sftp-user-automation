import os
import json
import shutil
import subprocess
import pwd
from pathlib import Path
import boto3
from botocore.exceptions import ClientError
import yaml

from src.config_loader import load_users_config
from src.efs import setup_efs_folders
from src.ssh_keys import generate_ssh_keypair
from src.transfer import create_transfer_user, user_exists_in_transfer, transfer
from src.secrets import upload_ssh_keys_to_secrets, secretsmanager
from src.email import send_email
from src.reports import audit_and_update_report

# === Constants ===
PROJECT = "rs"
CONFIG_PATH = "data/users.yaml"
EFS_MOUNT = "/mnt/efs"
S3_BUCKET = "dummy-ceminar"
S3_KEY = "state/provisioned_users.json"
TRANSFER_SERVER_ID = "s-8ef8ceb3a9c842979"

s3_client = boto3.client("s3")
bedrock_client = boto3.client("bedrock-runtime", region_name="us-east-1")
transfer_client = boto3.client("transfer", region_name='us-east-1')


# ====================================================
# HELPER FUNCTIONS
# ====================================================
def check_uid():
    users = load_users_config(CONFIG_PATH)
    for data in users.items():
        uid = data["uid"]
        for user in pwd.getpwall():
            if user.pw_uid == uid:
                raise ValueError(
                    f"❌ UID {uid} is already in use by system user '{user.pw_name}'. "
                    f"Please assign a unique UID."
                )


def list_transfer_users(server_id: str):
    """Fetch all existing users from a given AWS Transfer Family server."""
    paginator = transfer_client.get_paginator("list_users")
    users = []
    for page in paginator.paginate(ServerId=server_id):
        users.extend(page['Users'])
    return [u['UserName'] for u in users]


def create_local_user(username, uid):
    """
    Create a local Linux user with the given UID.
    Includes checks for:
    - Existing username
    - Conflicting UIDs
    """
    # ✅ Check if username already exists
    try:
        pwd.getpwnam(username)
        print(f"ℹ️ Local user '{username}' already exists. Skipping creation.")
        return
    except KeyError:
        pass  # Username not found, safe to continue.

    # ✅ Check if UID is already in use
    for user in pwd.getpwall():
        if user.pw_uid == uid:
            raise ValueError(
                f"❌ UID {uid} is already in use by system user '{user.pw_name}'. "
                f"Please assign a unique UID."
            )

    # ✅ Create the user
    try:
        subprocess.run(
            ["useradd", "-u", str(uid), "-M", "-s", "/sbin/nologin", username],
            check=True
        )
        print(f"✅ Local user '{username}' created with UID {uid}")
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"❌ Failed to create local user '{username}': {e}")


# ====================================================
# AI VALIDATION
# ====================================================
def validate_yaml_with_state(yaml_content: str, server_id: str):
    """
    Validate the users.yaml file using AI against:
    - Static YAML rules
    - Current state of Transfer Family
    - Local system UID conflicts
    """
    # Fetch existing Transfer Family users
    existing_usernames = list_transfer_users(server_id)
    # Fetch system UIDs
    system_uids = {user.pw_uid: user.pw_name for user in pwd.getpwall()}

    prompt = f"""
You are an expert AWS Transfer Family validator.

Current Transfer Family Users:
{existing_usernames}

System Local UIDs:
{system_uids}

YAML Input:
{yaml_content}

Validation Rules:
1. Missing users in Transfer Family are OK. They should be created.
2. Flag a UID conflict if:
   - The same UID appears more than once in this YAML file.
   - OR the UID is already used by an existing system user.
3. UIDs must be numeric and unique across YAML and system users.
4. Each 'path' must start with the corresponding client name.
5. 'access' must only be 'RO' or 'RW'.
6. No missing or null fields in YAML.
7. Each client must have at least one 'access' entry.
8. Suggest alternative UIDs when conflicts occur.

Respond strictly in this JSON format:
{{
    "status": "valid" or "invalid",
    "issues": [
        "Issue description 1",
        "Issue description 2"
    ],
    "suggestions": [
        "Suggestion 1",
        "Suggestion 2"
    ]
}}
"""

    try:
        body = {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 1000,
            "messages": [{"role": "user", "content": prompt}]
        }

        response = bedrock_client.invoke_model(
            modelId="anthropic.claude-3-haiku-20240307-v1:0",
            contentType="application/json",
            accept="application/json",
            body=json.dumps(body)
        )

        # Read Bedrock response
        response_body = response['body'].read().decode('utf-8')
        print("DEBUG: Bedrock raw response:", response_body)
        model_output = json.loads(response_body)

        # Extract AI text
        ai_text = model_output.get('content', [{}])[0].get('text', '')
        if not ai_text:
            raise RuntimeError(f"Unexpected Bedrock response format: {model_output}")

        # Parse AI JSON output
        parsed_output = json.loads(ai_text)
        for key in ["status", "issues", "suggestions"]:
            if key not in parsed_output:
                parsed_output[key] = [] if key != "status" else "invalid"

        return parsed_output

    except ClientError as e:
        raise RuntimeError(f"Bedrock API call failed: {e}")
    except json.JSONDecodeError:
        raise RuntimeError(f"AI returned invalid JSON:\n{ai_text}")
    except Exception as e:
        raise RuntimeError(f"AI State Validation error: {e}")


def run_yaml_validation():
    """Run YAML validation and halt execution on failure."""
    if not os.path.exists(CONFIG_PATH):
        print(f"❌ Users config file not found at {CONFIG_PATH}")
        exit(1)

    with open(CONFIG_PATH, "r") as f:
        yaml_content = f.read()

    print("🤖 Running AI validation with state check...")
    result = validate_yaml_with_state(yaml_content, TRANSFER_SERVER_ID)


    if result['status'] == "valid":
        print("✅ YAML validation passed. Proceeding with user creation.")
    else:
        print("\n❌ Validation failed!")
        print("\nIssues found:")
        for issue in result['issues']:
            print(f"  - {issue}")

        print("\nAI-suggested corrections:")
        for suggestion in result['suggestions']:
            print(f"  - {suggestion}")

        print("\n❌ Fix the issues above and re-run the script.")
        exit(1)


# ====================================================
# USER CREATION WORKFLOW
# ====================================================
def create_users_from_yaml(users):
    """
    Create local users, EFS folders, Transfer Family users, and secrets.
    """
    for username, data in users.items():
        uid = data["uid"]
        access = data.get("access", [])

        exists = user_exists_in_transfer(username)
        if not exists:
            print(f"🔍 User '{username}' not found in Transfer Family. Creating keys and setup.")
            generate_ssh_keypair(username)
            upload_ssh_keys_to_secrets(username)

        # Create system user
        create_local_user(username, uid)

        # Setup EFS folder
        setup_efs_folders(username, uid, access)

        # Create Transfer Family user
        create_transfer_user(username, uid, access, email="sysadmin@riskspan.com")


# ====================================================
# DELETION FUNCTIONS
# ====================================================
def delete_transfer_user(username, email=None):
    try:
        transfer.delete_user(ServerId=TRANSFER_SERVER_ID, UserName=username)
        print(f"🗑️ Deleted Transfer Family user: {username}")
        if email:
            send_email("Deleted", email, username)
    except transfer.exceptions.ResourceNotFoundException:
        print(f"ℹ️ Transfer user not found: {username}")
    except Exception as e:
        print(f"❌ Error deleting Transfer user {username}: {e}")


def delete_secret(username):
    secret_name = f"{PROJECT}/sftp/{username}/ssh_keys"
    try:
        secretsmanager.delete_secret(
            SecretId=secret_name,
            ForceDeleteWithoutRecovery=True
        )
        print(f"🗑️ Deleted AWS Secret: {secret_name}")
    except secretsmanager.exceptions.ResourceNotFoundException:
        print(f"ℹ️ Secret not found: {secret_name}")
    except Exception as e:
        print(f"❌ Failed to delete secret: {e}")


def delete_efs_dirs(username):
    user_dir = Path(EFS_MOUNT) / username
    if user_dir.exists():
        shutil.rmtree(user_dir)
        print(f"🗑️ Deleted EFS directory: {user_dir}")
    else:
        print(f"ℹ️ EFS directory not found for {username}")


def delete_local_user(username):
    try:
        pwd.getpwnam(username)
        subprocess.run(["userdel", "-r", username], check=True)
        print(f"🗑️ Deleted local user: {username}")
    except KeyError:
        print(f"ℹ️ Local user {username} does not exist")
    except subprocess.CalledProcessError as e:
        print(f"❌ Failed to delete local user: {e}")


# ====================================================
# STATE MANAGEMENT (S3)
# ====================================================
def load_previous_users():
    try:
        obj = s3_client.get_object(Bucket=S3_BUCKET, Key=S3_KEY)
        data = obj['Body'].read().decode('utf-8')
        return set(json.loads(data).keys())
    except ClientError as e:
        if e.response['Error']['Code'] == 'NoSuchKey':
            print(f"ℹ️ No previous state file found in S3 at {S3_KEY}")
        else:
            print(f"❌ Error fetching state file from S3: {e}")
        return set()
    except json.JSONDecodeError:
        print(f"⚠️ Warning: state file is invalid JSON. Ignoring.")
        return set()


def save_current_users(users):
    data = json.dumps({u: {} for u in users}, indent=2)
    try:
        s3_client.put_object(Bucket=S3_BUCKET, Key=S3_KEY, Body=data)
        print(f"✅ State file updated in S3 at {S3_KEY}")
    except ClientError as e:
        print(f"❌ Failed to upload state file to S3: {e}")


# ====================================================
# MAIN EXECUTION
# ====================================================
def main():
    # Step 0: Run AI validation
    run_yaml_validation()

    # Step 1: Load user data
    users = load_users_config(CONFIG_PATH)
    current_usernames = set(users.keys())
    previous_usernames = load_previous_users()

    # Step 2: Delete stale users
    to_delete = previous_usernames - current_usernames
    if to_delete:
        print(f"🧹 Users to delete: {', '.join(to_delete)}")
        for username in to_delete:
            delete_transfer_user(username, email="sysadmin@riskspan.com")
            delete_secret(username)
            delete_efs_dirs(username)
            delete_local_user(username)
    else:
        print("✅ No stale users to delete.")

    # Step 3: Create or update users
    create_users_from_yaml(users)

    # Step 4: Generate audit report
    print("🧾 Generating audit report...")
    ai_report = audit_and_update_report(
        server_id=TRANSFER_SERVER_ID,
        users_yaml_path=CONFIG_PATH,
        bucket_name=S3_BUCKET
    )

if __name__ == "__main__":
    main()