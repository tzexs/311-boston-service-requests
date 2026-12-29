import json
import zipfile
from pathlib import Path

import pytest
import requests

import extract

ROOT = Path(__file__).parents[1]
CSV = b"_id,case_enquiry_id,open_dt,case_status\n1,101,2020-01-01,Closed\n2,102,2020-01-02,Open\n"
HTML = b"<!DOCTYPE html>\n<html><body>311 Service Requests</body></html>\n"


class FakeResponse:
    def __init__(self, body, status=200):
        self.body, self.status = body, status

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def raise_for_status(self):
        if self.status >= 400:
            raise requests.HTTPError(str(self.status))

    def iter_content(self, chunk_size):
        yield self.body


class FakeSession:
    def __init__(self, response):
        self.response = response

    def get(self, url, **_):
        self.url = url
        return self.response


def test_download_keeps_a_valid_csv(tmp_path):
    session = FakeSession(FakeResponse(CSV))
    path = extract.download(2020, tmp_path, session)
    assert path.read_bytes() == CSV
    assert session.url.endswith(extract.RESOURCES[2020])


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (FakeResponse(HTML), extract.InvalidDataError),  # the bug in the first version
        (FakeResponse(CSV.split(b"\n")[0] + b"\n"), extract.InvalidDataError),
        (FakeResponse(b""), extract.InvalidDataError),
        (FakeResponse(CSV, status=503), requests.HTTPError),
    ],
)
def test_bad_download_leaves_nothing_behind(tmp_path, response, error):
    with pytest.raises(error):
        extract.download(2020, tmp_path, FakeSession(response))
    assert list(tmp_path.iterdir()) == []


def test_zip_has_flat_names(tmp_path):
    path = extract.download(2020, tmp_path, FakeSession(FakeResponse(CSV)))
    archive = extract.zip_files([path], tmp_path / extract.ZIP_NAME)
    assert zipfile.ZipFile(archive).namelist() == ["data_2020.csv"]


def test_data_factory_reads_the_file_we_upload():
    source = json.loads((ROOT / "dataset/ds_boston_src.json").read_text())
    assert source["properties"]["typeProperties"]["location"]["fileName"] == extract.ZIP_NAME


def test_data_factory_references_exist():
    names = {
        json.loads(path.read_text())["name"]
        for folder in ("dataset", "linkedService", "pipeline")
        for path in (ROOT / folder).glob("*.json")
    }

    def references(node):
        if isinstance(node, dict):
            if "referenceName" in node:
                yield node["referenceName"]
            for value in node.values():
                yield from references(value)
        elif isinstance(node, list):
            for value in node:
                yield from references(value)

    for folder in ("dataset", "pipeline", "trigger"):
        for path in (ROOT / folder).glob("*.json"):
            assert set(references(json.loads(path.read_text()))) <= names, path
