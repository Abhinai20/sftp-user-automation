from pathlib import Path
import subprocess
import shutil

def run(cmd):
    print(f"[RUN] {cmd}")
    subprocess.run(cmd, shell=True, check=True)

def generate_ssh_keypair(username, key_dir="data/keys"):
    user_key_dir = Path(key_dir) / username
    user_key_dir.mkdir(parents=True, exist_ok=True)

    base_key = user_key_dir / f"rs_sftp_{username}_private_key"
    original_pub = base_key.with_suffix(".pub")
    custom_pub = user_key_dir / f"rs_sftp_{username}_public_key.pub"

    if base_key.exists() and custom_pub.exists():
        print(f"🔑 SSH key already exists for {username}")
    else:
        run(f"ssh-keygen -t rsa -b 2048 -f {base_key} -N ''")
        print(f"✅ SSH key pair generated for {username}")

        # Copy original .pub to custom-named .pub key (retain both)
        if original_pub.exists():
            shutil.copyfile(original_pub, custom_pub)
            print(f"📄 Copied public key to {custom_pub.name}")

    return str(custom_pub)
