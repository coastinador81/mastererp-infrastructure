"""Read-only verification of the independent Nexus DEV frontend."""
import argparse
import json
import socket
import ssl
import urllib.error
import urllib.request
from pathlib import Path

import boto3

DOMAIN = "nexus-dev.uonify.com"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    session = boto3.Session(profile_name=args.profile, region_name="us-west-1")
    assert session.client("sts").get_caller_identity()["Account"] == "277352717693"
    cf = session.client("cloudformation")
    stack = cf.describe_stacks(StackName="mastererp-dev-nexus-frontend")["Stacks"][0]
    assert stack["StackStatus"] in ("CREATE_COMPLETE", "UPDATE_COMPLETE")
    outputs = {o["OutputKey"]: o["OutputValue"] for o in stack["Outputs"]}
    bucket = outputs["FrontendBucketName"]
    distribution = outputs["FrontendDistributionId"]
    resources = {
        r["LogicalResourceId"]: r["PhysicalResourceId"]
        for r in cf.list_stack_resources(StackName=stack["StackId"])["StackResourceSummaries"]
    }
    report = {"url": "https://" + DOMAIN, "stack": stack["StackId"], "resources": resources}
    report["dns"] = sorted({s[4][0] for s in socket.getaddrinfo(DOMAIN, 443)})
    with socket.create_connection((DOMAIN, 443), timeout=20) as tcp:
        with ssl.create_default_context().wrap_socket(tcp, server_hostname=DOMAIN) as tls:
            report["tls"] = {"version": tls.version(), "subjectAltName": tls.getpeercert()["subjectAltName"]}
    for path in ("/", "/auth/callback"):
        with urllib.request.urlopen("https://" + DOMAIN + path, timeout=30) as response:
            body = response.read().decode("utf-8")
            assert response.status == 200 and '<div id="root"></div>' in body and "dev.uonify.com/espacio/nexus" not in body
            report["frontend" + path.replace("/", "_")] = response.status
    try:
        urllib.request.build_opener(NoRedirect()).open("http://" + DOMAIN + "/", timeout=30)
        raise AssertionError("HTTP did not redirect")
    except urllib.error.HTTPError as error:
        assert error.code in (301, 302, 307, 308) and error.headers["Location"] == "https://" + DOMAIN + "/"
        report["http_redirect"] = error.code
    try:
        urllib.request.urlopen("https://" + bucket + ".s3.us-west-1.amazonaws.com/index.html", timeout=30)
        raise AssertionError("Anonymous S3 object read succeeded")
    except urllib.error.HTTPError as error:
        assert error.code == 403
        report["anonymous_s3"] = error.code
    s3 = session.client("s3")
    report["public_access_block"] = s3.get_public_access_block(Bucket=bucket)["PublicAccessBlockConfiguration"]
    assert all(report["public_access_block"].values())
    assert s3.get_bucket_policy_status(Bucket=bucket)["PolicyStatus"]["IsPublic"] is False
    dist = session.client("cloudfront").get_distribution(Id=distribution)["Distribution"]
    assert dist["Status"] == "Deployed"
    assert dist["DistributionConfig"]["Aliases"]["Items"] == [DOMAIN]
    config = dist["DistributionConfig"]
    assert config["DefaultCacheBehavior"]["ViewerProtocolPolicy"] == "redirect-to-https"
    assert config["DefaultCacheBehavior"].get("FunctionAssociations", {}).get("Quantity", 0) == 0
    origins = {item["Id"]: item for item in config["Origins"]["Items"]}
    assert origins["NexusS3"]["DomainName"] == bucket + ".s3.us-west-1.amazonaws.com"
    behaviors = {item["PathPattern"]: item["TargetOriginId"] for item in config["CacheBehaviors"]["Items"]}
    assert behaviors["/v1/uonify/*"] == "IdentityApi"
    assert behaviors["/v1/companies/*"] == "OperationsApi"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
