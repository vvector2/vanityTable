# Shared by build-api-image.ps1 and build-scan-images.ps1: builds a container image and,
# with -Push, pushes it to the ECR repository named by a Terraform output. Prints the tag.
# -Context is a folder of the repository; with -Dockerfile (a path from the repository root)
# the context is the repository root instead, for images that also copy syncCommon/.
param(
    [Parameter(Mandatory)][string]$Context,
    [Parameter(Mandatory)][string]$LocalName,
    [Parameter(Mandatory)][string]$RepositoryOutput,
    [Parameter(Mandatory)][string]$TagVariable,
    [string]$Dockerfile,
    # Use this tag instead of a new one (build-scan-images.ps1 gives its three images one tag).
    [string]$Tag,
    [switch]$Push
)
$ErrorActionPreference = "Stop"
$root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent

$sha = git -C $root rev-parse --short HEAD
$tag = if ($Tag) { $Tag } else { "$sha-$(Get-Date -Format 'yyyyMMddHHmmss')" }

# Lambda and Lightsail run x86_64; Lambda also rejects multi-platform manifests, hence --provenance=false.
$buildArgs = if ($Dockerfile) { @("-f", "$root/$Dockerfile", $root) } else { @("$root/$Context") }
docker build --platform linux/amd64 --provenance=false -t "${LocalName}:$tag" -t "${LocalName}:latest" @buildArgs
if ($LASTEXITCODE -ne 0) { throw "docker build failed" }

if ($Push) {
    $repo = terraform -chdir="$root/infra" output -raw $RepositoryOutput
    if ($LASTEXITCODE -ne 0) { throw "Could not read $RepositoryOutput from Terraform" }
    # <account>.dkr.ecr.<region>.amazonaws.com/<name>: the region follows the Terraform stack.
    $registry = $repo.Split("/")[0]
    $region = $registry.Split(".")[3]
    aws ecr get-login-password --region $region | docker login --username AWS --password-stdin $registry
    if ($LASTEXITCODE -ne 0) { throw "ECR login failed" }
    docker tag "${LocalName}:$tag" "${repo}:$tag"
    if ($LASTEXITCODE -ne 0) { throw "docker tag failed" }
    docker push "${repo}:$tag"
    if ($LASTEXITCODE -ne 0) { throw "docker push failed" }
}

Write-Host "Image tag: $tag"
Write-Host "Next: terraform -chdir=infra apply -var-file=environments/<env>.tfvars -var $TagVariable=$tag (plus the other images' tags)"
