# Listings API (listingApi/): FastAPI container on Lightsail, see docs/awsArchitecture.md.

terraform {
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
  }
}
