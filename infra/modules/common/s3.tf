# Reference images of the searches (docs/feature/AiSearch.Feature.md, section 5), separate from
# the UI bucket. Private: the API writes them and the UI shows them through presigned URLs.
resource "aws_s3_bucket" "search_images" {
  bucket_prefix = "${var.name}-search-images-"
  # nuke-env.sh removes the whole environment, images included.
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "search_images" {
  bucket                  = aws_s3_bucket.search_images.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "search_images" {
  bucket = aws_s3_bucket.search_images.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "search_images" {
  bucket = aws_s3_bucket.search_images.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}
