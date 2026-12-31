"""
scripts/test_pipeline.py
Run against a live backend (DEMO_MODE=true recommended).

Usage:
    python scripts/test_pipeline.py [--api http://localhost:8000] [--person path] [--garment path]
"""
import sys, time, argparse, urllib.request, os
from pathlib import Path

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--person",  default=None, help="Path to person image")
    parser.add_argument("--garment", default=None, help="Path to garment image")
    args = parser.parse_args()

    import requests  # pip install requests

    api = args.api.rstrip("/")

    # Health check
    r = requests.get(f"{api}/api/health", timeout=10)
    print("Health:", r.json())

    # Use tiny placeholder images if none provided
    def _placeholder(path, colour):
        from PIL import Image
        img = Image.new("RGB", (400, 600), colour)
        img.save(path)

    person_path  = args.person  or "/tmp/test_person.jpg"
    garment_path = args.garment or "/tmp/test_garment.jpg"

    if not args.person:
        _placeholder(person_path,  (200, 180, 160))
        print(f"Created placeholder person image: {person_path}")
    if not args.garment:
        _placeholder(garment_path, (100, 149, 237))
        print(f"Created placeholder garment image: {garment_path}")

    # Submit job
    with open(person_path, "rb") as pf, open(garment_path, "rb") as gf:
        resp = requests.post(
            f"{api}/api/generate",
            files={"person": pf, "garment": gf},
            data={"category": "upper", "desc": "a blue shirt",
                  "background_preset": "studio", "motion": "zoom_pan"},
            timeout=30,
        )

    if not resp.ok:
        print("ERROR submitting job:", resp.status_code, resp.text)
        sys.exit(1)

    job_id = resp.json()["job_id"]
    print(f"Job submitted: {job_id}")

    # Poll
    for _ in range(60):
        time.sleep(5)
        r = requests.get(f"{api}/api/jobs/{job_id}", timeout=10)
        data = r.json()
        print(f"  status={data['status']}  stage={data['stage']}")
        if data["status"] in ("done", "error"):
            break

    print("\nFinal result:")
    for k, v in data.items():
        print(f"  {k}: {v}")

    if data["status"] == "done":
        print("\n✅ Pipeline completed successfully.")
    else:
        print("\n❌ Pipeline failed:", data.get("error"))
        sys.exit(1)

if __name__ == "__main__":
    main()
