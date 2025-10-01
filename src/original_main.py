import os
import json
import shutil
import subprocess
import pwd
from pathlib import Path
import boto3
from botocore.exceptions import ClientError

from src.config_loader import load_users_config
from src.efs import setup_efs_folders, create_local_user
from src.ssh_keys import generate_ssh_keypair
from src.transfer import create_transfer_user, user_exists_in_transfer, transfer, TRANSFER_SERVER_ID
from src.secrets import upload_ssh_keys_to_secrets, secretsmanager
from src.email import send_email

PROJECT = "rs"
CONFIG_PATH = "data/users.yaml"
# STATE_FILE = "data/provisioned_users.json"
EFS_MOUNT = "/mnt/efs"
S3_BUCKET = "sftp-state-test"
S3_KEY = "state/provisioned_users.json"
s3_client = boto3.client("s3")

# === Deletion Functions ===
def delete_transfer_user(username, email=None):
    try:
        transfer.delete_user(ServerId=TRANSFER_SERVER_ID, UserName=username)
        print(f"🗑️ Deleted Transfer Family user: {username}")
        
        # Send email notification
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

# def load_previous_users():
#     if os.path.exists(STATE_FILE):
#         with open(STATE_FILE) as f:
#             try:
#                 data = json.load(f)
#                 return set(data.keys())
#             except json.JSONDecodeError:
#                 print(f"⚠️ Warning: {STATE_FILE} is empty or invalid. Ignoring previous users.")
#                 return set()
#     return set()

# def save_current_users(users):
#     with open(STATE_FILE, "w") as f:
#         json.dump({u: {} for u in users}, f, indent=2)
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



# === Main Execution ===

def main():
    if not os.path.exists(CONFIG_PATH):
        print(f"❌ Users config file not found at {CONFIG_PATH}")
        exit(1)

    users = load_users_config(CONFIG_PATH)
    current_usernames = set(users.keys())
    previous_usernames = load_previous_users()

    # 1. Delete stale users
    to_delete = previous_usernames - current_usernames
    if to_delete:
        print(f"🧹 Users to delete: {', '.join(to_delete)}")
        for username in to_delete:
            delete_transfer_user(username, email="sysadmin@riskspan.com")
            delete_secret(username)
            delete_secret(username)
            delete_efs_dirs(username)
            delete_local_user(username)
    else:
        print("✅ No stale users to delete.")

    # 2. Create or update users
    for username, data in users.items():
        uid = data["uid"]
        access = data.get("access", [])

        exists = user_exists_in_transfer(username)

        if not exists:
            print(f"🔍 User {username} not found in Transfer Family. Creating keys and setting up.")
            generate_ssh_keypair(username)  
            upload_ssh_keys_to_secrets(username)

        create_local_user(username, uid)
        setup_efs_folders(username, uid, access)
        create_transfer_user(username, uid, access, email="sysadmin@riskspan.com")

    # 3. Update state
    save_current_users(current_usernames)


if __name__ == "__main__":
    main()



# from src.config_loader import load_users_config
# from src.efs import mount_efs, setup_efs_folders
# from src.efs import create_local_user
# from src.ssh_keys import generate_ssh_keypair
# from src.transfer import create_transfer_user, user_exists_in_transfer
# from src.secrets import upload_ssh_keys_to_secrets



# def main():
#     users = load_users_config("data/users.yaml")
#     mount_efs()

#     for username, data in users.items():
#         uid = data["uid"]
#         access = data.get("access", [])

#         # Check if user exists in AWS Transfer
#         exists = user_exists_in_transfer(username)

#         # If user does not exist, generate SSH key first
#         if not exists:
#             print(f"🔍 User {username} not found in Transfer Family. Creating keys and setting up.")
#             generate_ssh_keypair(username)  # ✅ This must happen first
#             upload_ssh_keys_to_secrets(username)  # ✅ Now the file will exist

#         create_local_user(username, uid)
#         setup_efs_folders(username, uid, access)
#         create_transfer_user(username, uid, access)

# if __name__ == "__main__":
#     main()