import boto3 


transfer_client = boto3.client("transfer", region_name='us-east-1')

def delete_transfer_user(username, sftp_server_id, email=None, ):
    try:
        transfer.delete_user(ServerId=sftp_server_id, UserName=username)
        print(f"🗑️ Deleted Transfer Family user: {username}")
        if email:
            send_email("Deleted", email, username)
    except transfer.exceptions.ResourceNotFoundException:
        print(f"ℹ️ Transfer user not found: {username}")
    except Exception as e:
        print(f"❌ Error deleting Transfer user {username}: {e}")

def delete_secret(username, project):
    secret_name = f"{project}/sftp/{username}/ssh_keys"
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

def delete_efs_dirs(username, efs_mount_path):
    user_dir = Path(efs_mount_path) / username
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