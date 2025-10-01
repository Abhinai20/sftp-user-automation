import boto3
import json

s3_client = boto3.client("s3")
def load_previous_users(s3_bucket, s3_key):
    try:
        obj = s3_client.get_object(Bucket=s3_bucket, Key=s3_key)
        data = obj['Body'].read().decode('utf-8')
        return set(json.loads(data).keys())
    except Exception:
        return set()

def save_current_users(users, s3_bucket, s3_key):
    data = json.dumps({u: {} for u in users}, indent=2)
    try:
        s3_client.put_object(Bucket=s3_bucket, Key=s3_key, Body=data)
        print(f"✅ State file updated in S3 at {s3_key}")
    except Exception as e:
        print(f"❌ Failed to upload state file to S3: {e}")