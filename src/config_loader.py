import yaml
from pathlib import Path

def load_users_config(file_path):
    with open(file_path) as f:
        return yaml.safe_load(f)