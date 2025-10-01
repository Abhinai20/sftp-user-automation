import boto3


ses = boto3.client("ses", region_name="us-east-1")  # change region if needed

def send_email(status, to_address, username):
    subject = f"SFTP User {status}: {username}"
    body_text = f"The SFTP user '{username}' has been successfully {status} on AWS Transfer Family."
    
    response = ses.send_email(
        Source="no-reply@riskspan.org",  # Replace with your verified sender email
        Destination={"ToAddresses": [to_address]},
        Message={
            "Subject": {"Data": subject},
            "Body": {
                "Text": {"Data": body_text}
            }
        }
    )
    print(f"📧 Email sent to {to_address} (Message ID: {response['MessageId']})")