import boto3
import json
from pathlib import Path

secretsmanager = boto3.client("secretsmanager")

def upload_ssh_keys_to_secrets(username, key_base="data/keys"):
    folder = Path(key_base) / username
    secret_name = f"rs/sftp/{username}/ssh_keys"
    private = (folder / f"rs_sftp_{username}_private_key").read_text()
    public = (folder / f"rs_sftp_{username}_public_key.pub").read_text()

    payload = {
        "private_key": private,
        "public_key": public
    }

    try:
        secretsmanager.create_secret(
            Name=secret_name,
            SecretString=json.dumps(payload)  # JSON instead of YAML
        )
        print(f"✅ Secrets created in AWS Secrets Manager for {username}")
    except secretsmanager.exceptions.ResourceExistsException:
        secretsmanager.put_secret_value(
            SecretId=secret_name,
            SecretString=json.dumps(payload)  # JSON instead of YAML
        )
        print(f"🔄 Secrets updated for {username}")
