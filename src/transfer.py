import boto3
from src.email import send_email
efs_id = "fs-0b021f2990de270e4"

transfer = boto3.client("transfer")

def user_exists_in_transfer(transfer_server_id, username):
    paginator = transfer.get_paginator("list_users")
    for page in paginator.paginate(ServerId=transfer_server_id):
        for user in page["Users"]:
            if user["UserName"] == username:
                return True
    return False


def create_transfer_user(transfer_server_id, transfer_role_arn, username, uid, access_list, pubkey_file=None, email=None):
    if not pubkey_file:
        pubkey_file = f"data/keys/{username}/rs_sftp_{username}_public_key.pub"

    with open(pubkey_file, "r") as f:
        pubkey = f.read().strip()

    # home_dir = access_list[0]["path"].split("/")[0] if access_list else username
    home_dir = f"{efs_id}/{username}"

    try:
        # Step 1: Create user without SSH key
        transfer.create_user(
            ServerId=transfer_server_id,
            UserName=username,
            Role=transfer_role_arn,
            HomeDirectory=f"/{home_dir}",
            PosixProfile={"Uid": uid, "Gid": uid},
        )
        print(f"✅ Transfer Family user created: {username}")

        # Step 2: Add SSH public key
        transfer.import_ssh_public_key(
            ServerId=transfer_server_id,
            UserName=username,
            SshPublicKeyBody=pubkey
        )
        print(f"🔑 SSH public key imported for user: {username}")


        # Send email notificatio

    except transfer.exceptions.ResourceExistsException:
        print(f"ℹ️ Transfer Family user already exists: {username}")



