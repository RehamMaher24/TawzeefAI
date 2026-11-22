import argparse
import os
import sys
from getpass import getpass

import httpx


def main():
    parser = argparse.ArgumentParser(description="Check login and source-grounded employee policy chat.")
    parser.add_argument("--base-url", default=os.getenv("API_BASE_URL", "http://localhost:8000"))
    parser.add_argument("--email", required=True)
    parser.add_argument("--question", default="What is the vacation policy?")
    args = parser.parse_args()
    password = getpass("Password: ")
    with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=60, trust_env=False) as client:
        token_response = client.post("/api/v1/auth/token", data={"username": args.email, "password": password})
        if token_response.status_code != 200:
            print("Login failed. Check the account and API configuration.", file=sys.stderr)
            return 1
        token = token_response.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        response = client.post("/api/v1/chat/policy", headers=headers, json={"question": args.question})
        if response.status_code != 200:
            print(f"Policy chat returned HTTP {response.status_code}.", file=sys.stderr)
            return 1
        result = response.json()
        print(result["answer"])
        for source in result.get("sources", []):
            print(f"Source: {source['title']} — {source.get('section', '')} — {source.get('source_uri', '')}")
        if result.get("is_demo"):
            print("Demo corpus: this is not your employer's approved HR policy.")
        return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except httpx.HTTPError:
        print("The API is unavailable or timed out.", file=sys.stderr)
        raise SystemExit(1) from None
