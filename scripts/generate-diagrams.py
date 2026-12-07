#!/usr/bin/env python3
"""Generate architecture/diagrams/*.png (pip install diagrams; needs graphviz `dot`).

Colour convention:
  blue  = consumed from the AWS Enterprise Landing Zone (read via remote state, never recreated)
  amber = created by this repository
  green = disaster recovery
"""
import os
from diagrams import Diagram, Cluster, Edge
from diagrams.aws.compute import Fargate, ECS, Lambda
from diagrams.aws.network import APIGateway, ELB, VPC, Endpoint, Route53, InternetGateway, PrivateSubnet, PublicSubnet
from diagrams.aws.security import KMS, IAMRole, IAM, CertificateManager, Cognito
from diagrams.aws.database import Dynamodb
from diagrams.aws.management import Cloudwatch, Organizations, SystemsManager
from diagrams.aws.integration import SNS, SQS
from diagrams.aws.storage import S3
from diagrams.aws.general import Users
from diagrams.aws.devtools import Codebuild
from diagrams.onprem.vcs import Github
from diagrams.onprem.ci import GithubActions
from diagrams.aws.compute import ECR

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "architecture", "diagrams")
os.makedirs(OUT, exist_ok=True)
LZ = {"bgcolor": "#E8F0FE", "pencolor": "#1A73E8", "style": "rounded", "fontsize": "13"}
NEW = {"bgcolor": "#FFF4E0", "pencolor": "#FF9900", "style": "rounded", "fontsize": "13"}
DR = {"bgcolor": "#EAF7EA", "pencolor": "#2E7D32", "style": "rounded", "fontsize": "13"}
G = {"fontsize": "20", "pad": "0.5", "nodesep": "0.6", "ranksep": "0.9"}


def d(name, title, direction="LR"):
    return Diagram(title, filename=os.path.join(OUT, name), show=False, direction=direction, graph_attr=G, outformat="png")


with d("executive-architecture", "Smart Inventory Assistant - Executive view"):
    users = Users("Shop owners\nand staff")
    dev = Github("Developers\npush to main")
    with Cluster("Landing Zone (consumed)", graph_attr=LZ):
        lz = Organizations("Network, shared ECR, DNS,\ncertificate, OIDC roles, alerts")
    with Cluster("af-south-1 (created)", graph_attr=NEW):
        auth = Cognito("Sign-in")
        web = Fargate("Streamlit web")
        fn = Lambda("Inventory API")
        db = Dynamodb("Inventory table\n(one partition per shop)")
        al = Lambda("Low-stock alerts")
        topic = SNS("E-mail alerts")
    users >> auth >> web >> fn >> db
    db >> Edge(label="stream") >> al >> topic
    dev >> Edge(label="pipeline") >> web
    lz - Edge(style="dotted") - web

with d("landing-zone-integration", "Landing Zone integration: consumed vs created"):
    with Cluster("Landing Zone (consumed - never recreated)", graph_attr=LZ):
        net = VPC("VPC, private and\npublic subnets")
        ecr = ECR("Shared ECR\nshared-applications")
        oidc = IAM("GitHub OIDC\nprovider and roles")
        dns = Route53("Hosted zone")
        acm = CertificateManager("ACM certificate")
        kms = KMS("Key strategy\n(aws-managed or CMK)")
        mon = SNS("Monitoring topic")
        state = S3("Remote state\n(contract_schema_version 2)")
    with Cluster("This repository (created)", graph_attr=NEW):
        clu = ECS("ECS cluster")
        alb = ELB("ALB with\nCognito sign-in")
        svc = Fargate("Web service")
        fn = Lambda("Functions")
        ddb = Dynamodb("Inventory table")
        ep = Endpoint("Endpoints if the\nVPC lacks them")
    state >> Edge(label="terraform_remote_state") >> clu
    net >> svc
    net >> alb
    net >> ep
    acm >> alb
    dns >> alb
    ecr >> svc
    kms - Edge(style="dotted", label="CMK mode") - ddb
    mon << Edge(label="alarms") << fn
    fn >> ddb

with d("identity-and-request-flow", "Core mechanism: whose inventory a request may touch", direction="TB"):
    user = Users("1. Browser")
    cog = Cognito("2. Cognito\nhosted sign-in")
    alb = ELB("3. ALB authenticates,\nadds x-amzn-oidc-data\n(signed, ES256)")
    web = Fargate("4. Streamlit forwards the\ntoken, never trusts it")
    ep = Endpoint("5. Lambda interface\nendpoint (PrivateLink)")
    fn = Lambda("6. API function verifies signature,\nsigner ARN and expiry,\nthen takes the owner")
    db = Dynamodb("7. Every read and write uses\nPK = OWNER#sub")
    user >> cog >> alb >> web >> ep >> fn >> db
    api = APIGateway("Optional: HTTP API\nCognito JWT authorizer")
    fn2 = Lambda("Separate API function\n(AUTH_MODE=jwt)")
    api >> fn2 >> db

with d("low-stock-alert-flow", "Low-stock alert flow", direction="LR"):
    sale = Fargate("Sale recorded")
    fn = Lambda("API function:\natomic stock update\n+ movement record")
    db = Dynamodb("Inventory table\n+ stream")
    al = Lambda("Alerts function:\nalert only when stock\ncrosses the threshold")
    topic = SNS("SNS topic\n(encrypted)")
    mail = Users("Shop owner\ne-mail")
    dlq = SQS("Dead-letter queue")
    cw = Cloudwatch("Alarm to the\nLanding Zone topic")
    sale >> fn >> db >> Edge(label="NEW_AND_OLD_IMAGES") >> al >> topic >> mail
    al >> Edge(label="after 3 tries", style="dashed", color="red") >> dlq >> cw

with d("ci-cd-flow", "CI/CD flow: pull request to production"):
    gh = Github("Pull request\nor push to main")
    with Cluster("GitHub Actions", graph_attr=NEW):
        t = GithubActions("Unit tests\nBandit, pip-audit")
        b = GithubActions("Docker build\nTrivy image scan")
        p = GithubActions("Push\nweb-<sha>")
    with Cluster("Landing Zone (consumed)", graph_attr=LZ):
        ecr = ECR("Shared ECR")
    with Cluster("Environments (approval gates)", graph_attr=NEW):
        e1 = ECS("dev")
        e2 = ECS("test")
        e3 = ECS("prod")
    gh >> t >> b >> p >> ecr
    p >> Edge(label="LZ OIDC deploy role") >> e1 >> Edge(label="approve") >> e2 >> Edge(label="approve") >> e3

with d("security-architecture", "Security architecture"):
    net = Users("Internet")
    with Cluster("Public subnets", graph_attr=NEW):
        alb = ELB("ALB: TLS 1.3 policy,\nsign-in before any page,\ninvalid headers dropped")
    with Cluster("Private subnets - no NAT, no public IP", graph_attr=NEW):
        sg = Fargate("Tasks: read-only root,\nnon-root user,\nonly lambda:InvokeFunction\non one function")
        ep = Endpoint("ECR, Logs, S3,\nLambda endpoints")
    with Cluster("Functions (least privilege)", graph_attr=NEW):
        fn = Lambda("API: items in one table\nAlerts: stream read, one topic")
        db = Dynamodb("Table: owner partitions,\nPITR, encryption")
    with Cluster("Landing Zone (consumed)", graph_attr=LZ):
        ci = IAMRole("CI role:\nmain branch, ECR push")
        dp = IAMRole("Deploy role:\nenvironment, ECS update")
        kms = KMS("Key strategy\n(aws-managed or CMK)")
    net >> alb >> sg >> ep >> fn >> db
    ci - Edge(style="dotted") - dp
    kms - Edge(style="dotted") - db

with d("disaster-recovery-diagram", "Disaster recovery: rebuild in Ireland from the same code"):
    with Cluster("af-south-1 (primary)", graph_attr=NEW):
        prim = Fargate("Web and functions")
        img = ECR("Shared ECR images")
        tbl = Dynamodb("Inventory table\n(PITR)")
    with Cluster("eu-west-1 (DR)", graph_attr=DR):
        dr = Fargate("Same stack,\nzero tasks until failover")
        dimg = ECR("Images pushed on\nfailover")
        dtbl = Dynamodb("Table restored\nfrom PITR export")
    dns = Route53("Landing Zone\nhosted zone")
    dns >> Edge(label="serves") >> prim
    dns >> Edge(label="record switch", style="dashed", color="#2E7D32") >> dr
    img >> Edge(label="re-run the pipeline\nagainst eu-west-1", style="dashed") >> dimg
    tbl >> Edge(label="export and import", style="dashed") >> dtbl

with d("network-architecture", "Network architecture"):
    net = Users("Internet")
    with Cluster("Landing Zone VPC (consumed)", graph_attr=LZ):
        with Cluster("Public subnets", graph_attr=NEW):
            alb = ELB("ALB")
        with Cluster("Private subnets", graph_attr=NEW):
            f = Fargate("Fargate tasks")
        with Cluster("Endpoints (only if missing)", graph_attr=NEW):
            ep = Endpoint("ECR api, ECR dkr,\nLogs, Lambda,\nS3 gateway")
    fn = Lambda("API function\n(outside the VPC)")
    db = Dynamodb("DynamoDB")
    net >> alb >> f >> ep >> fn >> db
