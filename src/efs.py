import os
import subprocess
from src.config_loader import load_users_config
users = load_users_config("data/users.yaml")
username_list = users.items()
MOUNT_POINT = "/mnt/efs"
EFS_DNS = "fs-0b021f2990de270e4.efs.us-east-1.amazonaws.com"

def run(cmd):
    print(f"[RUN] {cmd}")
    subprocess.run(cmd, shell=True, check=True)

def mount_efs(efs_dns):
    if not os.path.ismount(MOUNT_POINT):
        os.makedirs(MOUNT_POINT, exist_ok=True)
        run(f"sudo mount -t nfs4 -o nfsvers=4.1 {efs_dns}:/ {MOUNT_POINT}")
        print(f"EFS mounted at {MOUNT_POINT}")
    else:
        print(f"EFS already mounted at {MOUNT_POINT}")

def create_local_user(username, uid):
    try:
        subprocess.run(["id", "-u", username], check=True, stdout=subprocess.DEVNULL)
        print(f"User {username} already exists")
    except subprocess.CalledProcessError:
        subprocess.run(["useradd", "-u", str(uid), "-M", "-s", "/sbin/nologin", username], check=True)
        print(f"Created local user {username} (UID {uid})")

# def get_guid(owner_username):
#     for uname, data in username_list:
#         if uname == owner_username:
#             return data["uid"]
#     raise ValueError(f"User {owner_username} not found")


def setup_efs_folders(username, uid, access_list):
    for item in access_list:
        print(access_list)
        rel_path = os.path.normpath(item["path"]).lstrip("/")
        # rel_path = item["path"]
        # access = item["access"]
        full_path = os.path.join(MOUNT_POINT, rel_path)

        os.makedirs(full_path, exist_ok=True)
        path_owner_prefix = rel_path.split('/')[0]
        print(path_owner_prefix)
        
        if path_owner_prefix == username:
            # This is the user's own folder – they are the owner
            run(f"chown {uid}:{uid} {full_path}")
            run(f"chmod 770 {full_path}")
            print(f"🟢 Created owned directory: {rel_path} for {username}")
        else:
            run(f"chown root:{uid} {full_path}")
            run(f"chmod 750 {full_path}")
            print(f"🟡 RO access granted: {rel_path}")

            # This is someone els e's folder – apply RW/RO access
            # if access == "RW":
            #     owner_uid = get_guid(path_owner_prefix)
            #     run(f"chown {uid}:{owner_uid} {full_path}") 
            #     run(f"chmod 770 {full_path}")
            #     print(f"🟢 RW access granted to {username} for {rel_path}")
            # elif access == "RO":
            #     run(f"chown root:{uid} {full_path}")
            #     run(f"chmod 750 {full_path}")
            #     print(f"🟡 RO access granted to {username} for {rel_path}")
            # else:
            #     print(f"⚠️ Invalid access type '{access}' for {rel_path}")

        # if access == "RW":
        #     run(f"chown {uid}:{uid} {full_path}")
        #     run(f"chmod 770 {full_path}")
        #     print(f"🟢 RW access granted: {rel_path}")
        # elif access == "RO":
        #     run(f"chown root:{uid} {full_path}")
        #     run(f"chmod 750 {full_path}")
        #     print(f"🟡 RO access granted: {rel_path}")
        # else:
        #     print(f"⚠️ Invalid access type '{access}' for {rel_path}")

