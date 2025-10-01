import boto3
import json
import pandas as pd
import io
import yaml
from botocore.exceptions import ClientError

# -------------------------------
# 1. Fetch Transfer Family Users
# -------------------------------
def fetch_transfer_family_users(server_id):
    """
    Fetch all users from AWS Transfer Family server.
    """
    client = boto3.client('transfer')
    paginator = client.get_paginator('list_users')
    users = []

    for page in paginator.paginate(ServerId=server_id):
        for user in page.get('Users', []):
            users.append({
                "Username": user['UserName'],
                "Role": user.get('Role', 'N/A'),
                "HomeDirectory": user.get('HomeDirectory', 'N/A'),
                "Arn": user.get('Arn', 'N/A')
            })
    return users


# -------------------------------
# 2. Compare States using Bedrock AI
# -------------------------------
def compare_with_ai(live_users, desired_yaml_content):
    """
    Compare live Transfer Family users with users.yaml using Bedrock AI.
    """
    bedrock_runtime = boto3.client("bedrock-runtime", region_name="us-east-1")

    prompt = f"""
    You are an expert AWS DevOps assistant. Compare these two data sources:

    1. **Desired State (users.yaml):**
    {desired_yaml_content}

    2. **Actual State (AWS Transfer Family):**
    {json.dumps(live_users, indent=2)}

    Your tasks:
    - Identify mismatches between desired and actual states.
    - Highlight duplicates, missing users, incorrect permissions, or wrong paths.
    - Suggest corrective actions.

    Respond strictly in JSON format:
    {{
      "summary": "Summary of analysis",
      "issues": [
        "Issue 1",
        "Issue 2"
      ],
      "recommendations": [
        "Recommendation 1",
        "Recommendation 2"
      ],
      "corrected_users_list": [
        {{
          "Username": "corrected_username",
          "UID": 1001,
          "Path": "/client1",
          "Access": "RW"
        }}
      ]
    }}
    """

    body = {
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": 8000,
        "messages": [
            {
                "role": "user",
                "content": [{"type": "text", "text": prompt}]
            }
        ]
    }

    response = bedrock_runtime.invoke_model(
        modelId="anthropic.claude-3-haiku-20240307-v1:0",
        body=json.dumps(body),
        contentType="application/json"
    )

    output = json.loads(response['body'].read())
    ai_text = output['content'][0]['text']

    try:
        return json.loads(ai_text)  # Convert AI text to Python dict
    except json.JSONDecodeError:
        raise ValueError(f"AI returned invalid JSON:\n{ai_text}")


# -------------------------------
# 3. Generate & Upload Excel to S3
# -------------------------------
def update_excel_in_s3(live_users, ai_output, bucket_name, s3_key="transfer-family/reports/user_audit.xlsx"):
    """
    Generate Excel report with:
    - Live Transfer Family Users
    - AI Issues and Recommendations
    - Corrected User List
    and upload it to S3.
    """
    s3 = boto3.client('s3')

    # Create DataFrames
    live_df = pd.DataFrame(live_users)

    # Safely handle unequal lengths of issues and recommendations
    issues = ai_output.get("issues", [])
    recommendations = ai_output.get("recommendations", [])

    max_len = max(len(issues), len(recommendations))
    # Pad shorter list with empty strings
    issues += [""] * (max_len - len(issues))
    recommendations += [""] * (max_len - len(recommendations))

    issues_df = pd.DataFrame({
        "Issues": issues,
        "Recommendations": recommendations
    })

    corrected_df = pd.DataFrame(ai_output.get("corrected_users_list", []))

    # Generate Excel
    excel_buffer = io.BytesIO()
    with pd.ExcelWriter(excel_buffer, engine='openpyxl') as writer:
        live_df.to_excel(writer, sheet_name="Live_Users", index=False)
        issues_df.to_excel(writer, sheet_name="AI_Issues", index=False)
        corrected_df.to_excel(writer, sheet_name="Corrected_Users", index=False)

    # Upload to S3
    s3.put_object(Bucket=bucket_name, Key=s3_key, Body=excel_buffer.getvalue())
    print(f"📊 Report uploaded to s3://{bucket_name}/{s3_key}")



# -------------------------------
# 4. Master Function
# -------------------------------
def audit_and_update_report(server_id, users_yaml_path, bucket_name):
    """
    Orchestrates:
    - Fetching live state
    - Comparing with AI
    - Uploading Excel to S3
    """
    # Load desired state (users.yaml)
    with open(users_yaml_path, "r") as f:
        desired_yaml = f.read()

    print("📡 Fetching live Transfer Family users...")
    live_users = fetch_transfer_family_users(server_id)

    print("🤖 Comparing actual vs desired state using Bedrock...")
    ai_output = compare_with_ai(live_users, desired_yaml)

    print("📊 Updating Excel report in S3...")
    update_excel_in_s3(live_users, ai_output, bucket_name)

    return ai_output  # Optional: return AI output for logging or notifications

