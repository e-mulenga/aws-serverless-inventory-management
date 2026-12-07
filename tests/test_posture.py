"""Static posture checks for the repository (no AWS access, no Terraform needed)."""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKIP_DIRS = {"__pycache__", ".git", "tests", ".terraform"}


def text_files():
    for p in ROOT.rglob("*"):
        if p.is_file() and not (set(p.relative_to(ROOT).parts) & SKIP_DIRS):
            if p.suffix in {".tf", ".md", ".sh", ".py", ".yml", ".yaml", ".example", ".json"} or p.name == "Dockerfile":
                yield p


def tf_files():
    return [p for p in ROOT.rglob("*.tf") if ".terraform" not in p.parts]


def read(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read()


class Posture(unittest.TestCase):
    def test_provider_file_and_pins(self):
        t = read(ROOT / "provider.tf")
        self.assertIn('version = ">= 6.27.0, < 7.0"', t)
        self.assertIn('required_version = ">= 1.10.0"', t)
        self.assertIn('backend "s3" {}', t)
        self.assertFalse((ROOT / "versions.tf").exists())
        self.assertFalse((ROOT / "backend.tf").exists())

    def test_contract_version_two(self):
        t = read(ROOT / "landing_zone.tf")
        self.assertIn('default     = "2"', t)
        self.assertIn("contract_schema_version", t)
        self.assertIn("terraform_data", t)

    def test_only_approved_regions(self):
        for p in tf_files() + list((ROOT / "environments").rglob("*.example")):
            for m in re.findall(r'"((?:us|eu|ap|sa|ca|me|af)-[a-z]+-\d)"', read(p)):
                self.assertIn(m, {"af-south-1", "eu-west-1"}, p)

    def test_no_ireland_alias_needed(self):
        # Every service used is available in af-south-1 (docs/regional-availability.md)
        self.assertIsNone(re.search(r"^\s*alias\s*=", read(ROOT / "provider.tf"), re.M))

    def test_no_generative_ai_dependencies(self):
        for p in tf_files():
            self.assertNotIn("bedrock", read(p).lower(), p)

    def test_sign_in_is_enforced_at_the_load_balancer(self):
        t = read(ROOT / "modules/service/main.tf")
        self.assertIn("authenticate-cognito", t)
        self.assertIn("authenticate_cognito", t)
        self.assertIn("cognito = {", read(ROOT / "main.tf"))
        self.assertIn("InvokeInventoryApi", read(ROOT / "main.tf"))

    def test_functions_are_scoped_and_modes_are_separate(self):
        t = read(ROOT / "lambda.tf")
        self.assertNotIn('resources = ["*"]', t)
        self.assertIn('api = "alb"', t)
        self.assertIn('api_jwt = "jwt"', t)
        self.assertIn("AUTH_MODE", t)
        api_tf = read(ROOT / "api.tf")
        self.assertIn('aws_lambda_function.api["api_jwt"]', api_tf)
        self.assertNotIn('aws_lambda_function.api["api"]', api_tf)
        main = read(ROOT / "main.tf")
        self.assertIn('aws_lambda_function.api["api"].arn', main)
        self.assertNotIn("api_jwt", main)

    def test_table_is_one_partition_per_owner_with_stream_and_ttl(self):
        t = read(ROOT / "dynamodb.tf")
        self.assertIn('hash_key     = "PK"', t)
        self.assertIn("NEW_AND_OLD_IMAGES", t)
        self.assertIn("expiresAt", t)
        self.assertIn("OWNER#", read(ROOT / "backend/repository.py"))

    def test_alert_pipeline_is_resilient(self):
        t = read(ROOT / "lambda.tf")
        self.assertIn("ReportBatchItemFailures", t)
        self.assertIn("destination_config", t)
        self.assertIn("filter_criteria", t)
        self.assertIn("aws_sqs_queue", read(ROOT / "alerts.tf"))
        self.assertIn("aws:SecureTransport", read(ROOT / "alerts.tf"))

    def test_no_real_addresses_in_examples(self):
        for p in (ROOT / "environments").rglob("*.example"):
            for m in re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", read(p)):
                self.assertTrue(m.endswith("@example.com"), (p, m))

    def test_environments_are_dev_test_prod(self):
        self.assertEqual(sorted(p.name for p in (ROOT / "environments").iterdir() if p.is_dir()), ["dev", "prod", "test"])

    def test_shared_values_live_once(self):
        common = read(ROOT / "environments/common.tfvars.example")
        self.assertIn("landing_zone_state_bucket", common)
        for e in ["dev", "test", "prod"]:
            self.assertFalse((ROOT / "environments" / e / "common.tfvars.example").exists(), e)
            t = read(ROOT / "environments" / e / "terraform.tfvars.example")
            self.assertRegex(t, rf'environment\s+= "{e}"')
            self.assertIn(f"landing-zone/{e}/terraform.tfstate", t)

    def test_prod_requires_cmk_and_protection(self):
        t = read(ROOT / "environments/prod/terraform.tfvars.example")
        self.assertRegex(t, r"require_cmk\s+= true")
        self.assertRegex(t, r"alb_deletion_protection\s+= true")
        self.assertRegex(t, r"table_deletion_protection\s+= true")
        self.assertRegex(t, r"az_count\s+= 2")

    def test_readme_has_encryption_statement(self):
        self.assertIn("Dev/Test use AWS-managed keys, Prod uses CMK where governance requires, following the LZ key_strategy.",
                      read(ROOT / "README.md"))

    def test_readme_has_author_section(self):
        t = read(ROOT / "README.md")
        self.assertIn("## 👤 Author", t)
        self.assertIn("**Emmanuel Mulenga** — Multi-Cloud Engineer", t)
        self.assertIn("https://www.linkedin.com/in/emmanuel-mulenga", t)
        self.assertIn("https://github.com/e-mulenga", t)

    def test_only_terraform_is_referenced(self):
        word = "".join(["to", "fu"])
        for p in text_files():
            self.assertNotIn(word, read(p).lower(), p)

    def test_no_account_ids(self):
        for p in text_files():
            self.assertIsNone(re.search(r"(?<![0-9a-zA-Z])\d{12}(?![0-9a-zA-Z])", read(p)), p)

    def test_workflows_do_not_store_aws_keys(self):
        for p in (ROOT / ".github/workflows").glob("*.yml"):
            t = read(p)
            self.assertNotIn("AWS_SECRET_ACCESS_KEY", t, p)
            self.assertNotIn("AWS_ACCESS_KEY_ID", t, p)

    def test_images_are_not_tagged_latest(self):
        for p in (ROOT / ".github/workflows").glob("*.yml"):
            self.assertNotIn(":latest", read(p), p)

    def test_web_image_runs_as_non_root(self):
        t = read(ROOT / "frontend/Dockerfile")
        self.assertIn("USER 10001", t)
        self.assertNotIn("USER root", t)

    def test_no_secrets_in_frontend(self):
        self.assertFalse((ROOT / "frontend/.streamlit/secrets.toml").exists())
        self.assertNotIn("execute-api", read(ROOT / "frontend/api_client.py"))

    def test_identity_defences_present(self):
        self.assertIn("ES256", read(ROOT / "backend/identity.py"))
        self.assertIn("_KID_PATTERN", read(ROOT / "backend/identity.py"))
        self.assertIn("AUTH_MODE", read(ROOT / "backend/lambda_function.py"))

    def test_input_rules_present(self):
        t = read(ROOT / "backend/models.py")
        self.assertIn("_TEXT_PATTERN", t)
        self.assertIn("MAX_PRICE", t)

    def test_required_docs_exist(self):
        for n in ["BUSINESS-CASE.md", "ISSUES-RESOLVED.md", "DECISIONS.md", "threat-model.md", "dr-and-resilience.md",
                  "finops-and-kms.md", "testing-strategy.md", "roadmap.md", "regional-availability.md",
                  "landing-zone-integration.md", "runbook.md"]:
            self.assertTrue((ROOT / "docs" / n).exists(), n)

    def test_eight_diagrams(self):
        self.assertEqual(len(list((ROOT / "architecture/diagrams").glob("*.png"))), 8)

    def test_readme_embeds_diagrams_that_exist(self):
        for rel in re.findall(r"!\[[^\]]*\]\(([^)]+)\)", read(ROOT / "README.md")):
            if rel.startswith(("http://", "https://")):
                continue  # remote badges, for example the author section
            self.assertTrue((ROOT / rel).exists(), rel)


if __name__ == "__main__":
    unittest.main()
