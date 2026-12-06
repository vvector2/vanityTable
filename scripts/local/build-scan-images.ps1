# Builds the three scan pipeline Lambda images (jobOrchestrator, olxScraper, listingPublisher)
# with one tag and pushes them to ECR. Prints the tag to pass to Terraform.
# Usage: ./scripts/local/build-scan-images.ps1 [-Push]
# Needs Docker, and for -Push the AWS CLI plus one `terraform apply` (creates the ECR repositories).
# Each image is built from the repository root, since it also copies syncCommon/.
param([switch]$Push)
$ErrorActionPreference = "Stop"
$root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$tag = "$(git -C $root rev-parse --short HEAD)-$(Get-Date -Format 'yyyyMMddHHmmss')"

foreach ($image in @(
        @{ Project = "jobOrchestrator"; Name = "job-orchestrator"; Variable = "job_orchestrator" },
        @{ Project = "olxScraper"; Name = "olx-scraper"; Variable = "olx_scraper" },
        @{ Project = "listingPublisher"; Name = "listing-publisher"; Variable = "listing_publisher" })) {
    & "$PSScriptRoot/build-image.ps1" -Context $image.Project -Dockerfile "$($image.Project)/Dockerfile" -Tag $tag `
        -LocalName "toaletka-$($image.Name)" -RepositoryOutput "$($image.Variable)_repository_url" `
        -TagVariable "$($image.Variable)_image_tag" -Push:$Push
}
