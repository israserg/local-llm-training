# Setup (CPU-only VM)

No billing upgrade or GPU quota needed. Run commands one line at a time.

## 1. Project and APIs (once)
    source ~/work/local-llm-training/env.sh
    gcloud projects create $GCP_PROJECT_ID
    gcloud billing projects link $GCP_PROJECT_ID --billing-account=016397-9BEB0D-238CC0
    gcloud services enable compute.googleapis.com iap.googleapis.com
    gcloud auth application-default login

## 2. Create the VM
    cd ~/work/local-llm-training/terraform
    terraform init
    terraform plan -out=tfplan
    terraform apply tfplan

The VM starts running (and billing) immediately.

## 3. Wait for the first-boot setup
    cd ~/work/local-llm-training
    ./scripts/vm.sh ssh
    sudo journalctl -u google-startup-scripts | grep "vm-setup finished"
    exit

Repeat the journalctl line until it prints a result.

## 4. Deploy the app and download the model
    ./scripts/vm.sh deploy

## 5. Chat
    ./scripts/vm.sh tunnel

Open http://localhost:8888. The first answer is slower, because the model is loaded into memory.

Try: "What is a kubelet?", "What is the capital of Argentina?", then choose a photo of a car and press "Detect objects".

## Daily use
    ./scripts/vm.sh start      # containers start again by themselves
    ./scripts/vm.sh tunnel
    ./scripts/vm.sh stop

GCP also stops the VM 6 hours after each start.

## Another model
    MODEL=qwen3.5:9b ./scripts/vm.sh deploy

Then reload the page and pick it in the list.

## Later: GPU
Upgrade the billing account, get a "GPUs (all regions)" quota of 1, set `TF_VAR_gpu=true` in env.sh,
`source env.sh`, then `terraform apply` (rebuilds the VM) and deploy again with `MODEL=qwen3.8:27b`.

## Cleanup
    cd ~/work/local-llm-training/terraform && terraform destroy
