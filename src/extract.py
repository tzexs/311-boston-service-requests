"""Download Boston 311 service requests, check them, zip them and upload the zip to Blob Storage.

Usage:
    python src/extract.py --years 2019 2020            # download and zip only
    python src/extract.py --years 2019 2020 --upload   # also upload to Azure
"""

import argparse
import csv
import os
import sys
import zipfile
from pathlib import Path

import requests
from dotenv import load_dotenv

# CKAN serves the full table of a resource as CSV at this path. The /resource/<id>
# page used by the first version of this project returns HTML, not data.
DUMP_URL = "https://data.boston.gov/datastore/dump/{resource_id}"

RESOURCES = {
    2015: "c9509ab4-6f6d-4b97-979a-0cf2a10c922b",
    2016: "b7ea6b1b-3ca4-4c5b-9713-6dc1db52379a",
    2017: "30022137-709d-465e-baae-ca155b51927d",
    2018: "2be28d90-3a90-4af1-a3f6-f28c1e25880a",
    2019: "ea2e4696-4a2d-429c-9807-d02eb92e0222",
    2020: "6ff6a6fd-3141-4440-a880-6f60a37fe789",
}
REQUIRED_COLUMNS = {"case_enquiry_id", "open_dt", "case_status"}
ZIP_NAME = "data_boston.zip"


class InvalidDataError(ValueError):
    pass


def check_csv(path: Path) -> int:
    """Return the number of rows, or raise if the file is not the 311 table."""
    with path.open(newline="", encoding="utf-8-sig") as file:
        reader = csv.reader(file)
        header = {name.strip().lower() for name in next(reader, [])}
        missing = REQUIRED_COLUMNS - header
        if missing:
            raise InvalidDataError(f"{path.name} is not a 311 CSV: missing {sorted(missing)}")
        rows = sum(1 for _ in reader)
    if rows == 0:
        raise InvalidDataError(f"{path.name} has no rows")
    return rows


def download(year: int, folder: Path, session: requests.Session) -> Path:
    """Stream one year to disk. The final file only appears once it passes the check."""
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / f"data_{year}.csv"
    partial = final.with_suffix(".part")
    try:
        with session.get(
            DUMP_URL.format(resource_id=RESOURCES[year]), stream=True, timeout=120
        ) as response:
            response.raise_for_status()
            with partial.open("wb") as file:
                for chunk in response.iter_content(chunk_size=1 << 20):
                    file.write(chunk)
        rows = check_csv(partial)
        partial.replace(final)
    finally:
        partial.unlink(missing_ok=True)
    print(f"{final.name}: {rows:,} rows")
    return final


def zip_files(files: list[Path], target: Path) -> Path:
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for file in files:
            archive.write(file, arcname=file.name)
    return target


def upload(path: Path) -> None:
    """Upload with the caller's Azure identity (`az login`), so no account key is needed."""
    from azure.identity import DefaultAzureCredential
    from azure.storage.blob import BlobServiceClient

    account = os.environ["STORAGE_ACCOUNT_NAME"]
    container = os.environ["BLOB_CONTAINER_NAME"]
    service = BlobServiceClient(
        f"https://{account}.blob.core.windows.net", credential=DefaultAzureCredential()
    )
    with path.open("rb") as file:
        service.get_blob_client(container, path.name).upload_blob(file, overwrite=True)
    print(f"uploaded {path.name} to {account}/{container}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract Boston 311 service requests")
    parser.add_argument("--years", nargs="+", type=int, choices=RESOURCES, default=list(RESOURCES))
    parser.add_argument("--output", type=Path, default=Path("data"))
    parser.add_argument("--upload", action="store_true")
    args = parser.parse_args(argv)
    load_dotenv()

    try:
        with requests.Session() as session:
            files = [download(year, args.output, session) for year in args.years]
        archive = zip_files(files, args.output / ZIP_NAME)
        if args.upload:
            upload(archive)
    except (requests.RequestException, InvalidDataError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
