import os
import json
import shutil
import subprocess
import pwd
from pathlib import Path
import boto3
import yaml
from src.delete import delete_transfer_user, delete_local_user, delete_efs_dirs, delete_secret
from src.config_loader import load_users_config
from src.efs import setup_efs_folders, create_local_user
from src.ssh_keys import generate_ssh_keypair
from src.transfer import create_transfer_user, user_exists_in_transfer, transfer
from src.secrets import upload_ssh_keys_to_secrets, secretsmanager
from src.email import send_email
from src.reports import audit_and_update_report
from src.pre_check import run_yaml_validation
from src.state import load_previous_users



# === Constants ===
PROJECT = "rs"
CONFIG_PATH = "data/users.yaml"
EFS_MOUNT = "/mnt/efs"
S3_BUCKET = "dummy-ceminar"
S3_KEY = "state/provisioned_users.json"
TRANSFER_SERVER_ID = "s-8ef8ceb3a9c842979"
TRANSFER_ROLE_ARN = "arn:aws:iam::183295435445:role/sftp-efs-poc"


# def create_local_user(username, uid):
#     try:
#         pwd.getpwnam(username)
#         print(f"ℹ️ Local user '{username}' already exists. Skipping creation.")
#         return
#     except KeyError:
#         pass

#     try:
#         subprocess.run(
#             ["useradd", "-u", str(uid), "-M", "-s", "/sbin/nologin", username],
#             check=True
#         )
#         print(f"✅ Local user '{username}' created with UID {uid}")
#     except subprocess.CalledProcessError as e:
#         raise RuntimeError(f"❌ Failed to create local user '{username}': {e}")


def create_users_from_yaml(users):
    for username, data in users.items():
        uid = data.get("uid")
        access = data.get("access", [])
        print(f"🔍 User '{username}' not found in Transfer Family. Creating keys and setup.")
        generate_ssh_keypair(username)
        upload_ssh_keys_to_secrets(username)
        create_local_user(username, uid)
        setup_efs_folders(username, uid, access)
        create_transfer_user(TRANSFER_SERVER_ID, TRANSFER_ROLE_ARN, username, uid, access, email="sysadmin@riskspan.com")

# ====================================================
# MAIN EXECUTION
# ====================================================
def main():
    valid = run_yaml_validation(TRANSFER_SERVER_ID, CONFIG_PATH)
    
    if not valid:
        print("❌ Validation failed. Exiting without executing downstream operations.")
        return

    users = load_users_config(CONFIG_PATH)
    current_usernames = set(users.keys())
    previous_usernames = load_previous_users(S3_BUCKET, S3_KEY)

    # Delete stale users
    to_delete = previous_usernames - current_usernames
    if to_delete:
        print(f"🧹 Users to delete: {', '.join(to_delete)}")
        for username in to_delete:
            delete_transfer_user(username, TRANSFER_SERVER_ID, Seremail="sysadmin@riskspan.com")
            delete_secret(username, PROJECT)
            delete_efs_dirs(username, EFS_MOUNT)
            delete_local_user(username)
    else:
        print("✅ No stale users to delete.")

    # Create/update users
    create_users_from_yaml(users)

    # Audit report
    print("🧾 Generating audit report...")
    audit_and_update_report(
    server_id=TRANSFER_SERVER_ID,
    users_yaml_path=CONFIG_PATH,
    bucket_name=S3_BUCKET
    )

if __name__ == "__main__":
    main()