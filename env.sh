# Load once per terminal (do not execute): source ~/work/local-llm-training/env.sh
export GCP_PROJECT_ID=llm-training-e529c2
export GCP_REGION=europe-west1
export GCP_ZONE=europe-west1-b
export VM_NAME=llm-gpu
export CLOUDSDK_CORE_PROJECT=$GCP_PROJECT_ID
export TF_VAR_project_id=$GCP_PROJECT_ID
export TF_VAR_region=$GCP_REGION
export TF_VAR_zone=$GCP_ZONE
export TF_VAR_vm_name=$VM_NAME
export TF_VAR_gpu=false   # true needs GPU quota; run terraform apply after changing
