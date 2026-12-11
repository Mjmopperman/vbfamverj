# Run from the birthday-app folder in PowerShell. Requires AWS CLI v2 (recent) and `aws configure` done.
$ErrorActionPreference = "Stop"

$Region    = "eu-west-1"            # change if you prefer another region
$Table     = "Birthdays"
$ApiKey    = ""CHANGE-ME-to-a-long-random-string
$Account   = aws sts get-caller-identity --query Account --output text
$env:AWS_DEFAULT_REGION = $Region

# 1. DynamoDB table (on-demand billing)
aws dynamodb create-table `
  --table-name $Table `
  --attribute-definitions AttributeName=id,AttributeType=S `
  --key-schema AttributeName=id,KeyType=HASH `
  --billing-mode PAY_PER_REQUEST | Out-Null
aws dynamodb wait table-exists --table-name $Table

# 2. IAM roles (one per function, least privilege)
Set-Content trust.json '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}'

function New-LambdaRole($RoleName, $Actions) {
  aws iam create-role --role-name $RoleName --assume-role-policy-document file://trust.json | Out-Null
  aws iam attach-role-policy --role-name $RoleName --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
  $policy = @{
    Version = "2012-10-17"
    Statement = @(@{ Effect = "Allow"; Action = $Actions; Resource = "arn:aws:dynamodb:${Region}:${Account}:table/$Table" })
  } | ConvertTo-Json -Depth 5
  Set-Content "$RoleName-policy.json" $policy
  aws iam put-role-policy --role-name $RoleName --policy-name dynamo --policy-document file://$RoleName-policy.json
}
New-LambdaRole "birthday-get-role" @("dynamodb:Scan")
New-LambdaRole "birthday-add-role" @("dynamodb:PutItem", "dynamodb:BatchWriteItem")
Start-Sleep -Seconds 10   # let IAM propagate

# 3. Package and create the functions
Compress-Archive -Path get_next_birthday.py -DestinationPath get.zip -Force
Compress-Archive -Path add_birthday.py      -DestinationPath add.zip -Force

aws lambda create-function --function-name birthday-get `
  --runtime python3.12 --handler get_next_birthday.lambda_handler `
  --role arn:aws:iam::${Account}:role/birthday-get-role `
  --zip-file fileb://get.zip `
  --environment "Variables={TABLE_NAME=$Table,TZ_NAME=Africa/Johannesburg}" | Out-Null

aws lambda create-function --function-name birthday-add `
  --runtime python3.12 --handler add_birthday.lambda_handler `
  --role arn:aws:iam::${Account}:role/birthday-add-role `
  --zip-file fileb://add.zip `
  --environment "Variables={TABLE_NAME=$Table,API_KEY=$ApiKey}" | Out-Null

aws lambda wait function-active-v2 --function-name birthday-get
aws lambda wait function-active-v2 --function-name birthday-add

# 4. Function URLs with CORS (set CORS here, not in the code).
#    Replace "*" with your site's origin once the page is hosted.
Set-Content cors-get.json '{"AllowOrigins":["*"],"AllowMethods":["GET"],"MaxAge":3600}'
Set-Content cors-add.json '{"AllowOrigins":["*"],"AllowMethods":["POST"],"AllowHeaders":["content-type","x-api-key"],"MaxAge":3600}'

$GetUrl = aws lambda create-function-url-config --function-name birthday-get --auth-type NONE --cors file://cors-get.json --query FunctionUrl --output text
$AddUrl = aws lambda create-function-url-config --function-name birthday-add --auth-type NONE --cors file://cors-add.json --query FunctionUrl --output text

# Public invoke permissions (both are needed for new Function URLs)
foreach ($fn in "birthday-get", "birthday-add") {
  aws lambda add-permission --function-name $fn --statement-id url-public `
    --action lambda:InvokeFunctionUrl --principal "*" --function-url-auth-type NONE | Out-Null
  aws lambda add-permission --function-name $fn --statement-id url-public-invoke `
    --action lambda:InvokeFunction --principal "*" --invoked-via-function-url | Out-Null
}

Write-Host "`nPaste these into index.html:"
Write-Host "GET_URL = $GetUrl"
Write-Host "ADD_URL = $AddUrl"
