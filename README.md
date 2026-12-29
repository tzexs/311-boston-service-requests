# Boston 311 service requests: ingestion to Azure Data Lake

Loads the City of Boston's public 311 service requests (2015 to 2020) into the Bronze
layer of an Azure Data Lake, with Python for extraction and Azure Data Factory for the copy.

![Architecture](https://github.com/tzexs/311-boston-service-requests/assets/102391213/d8f58e8e-c624-4613-9087-657a5858e00b)

1. `src/extract.py` streams each year from [data.boston.gov](https://data.boston.gov/dataset/311-service-requests),
   checks it, and zips the files.
2. The zip goes to Blob Storage.
3. Data Factory unzips it and writes the CSVs to `data-boston/bronze` in Data Lake Gen2,
   on a schedule that runs every two weeks.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
python src/extract.py --years 2020
```

To upload, copy `.env.example` to `.env`, fill it in, run `az login`, and add `--upload`.
Your identity needs the *Storage Blob Data Contributor* role on the account.

For the Data Factory part, connect a factory to this repository and replace the
`<storage-account>` and `<datalake-account>` placeholders in `linkedService/`. The factory's
managed identity needs the same role on both accounts. The trigger is committed as stopped.

## A bug worth telling

The first version of this project downloaded from the portal's `/resource/<id>` pages. The
server answered 200 and the files were named `.csv`, but every one of them was an HTML page,
and they went all the way to the lake without an error.

Now a file only gets its final name after its header and row count are checked, and a test
feeds the extractor that same HTML to prove it is rejected. **A successful download is not
the same as valid data.**

## Layout

| Path | Role |
| --- | --- |
| `src/extract.py` | Download, check, zip, upload |
| `tests/` | Extractor tests, plus a check that the Data Factory references exist |
| `pipeline/`, `dataset/`, `linkedService/`, `trigger/`, `factory/` | Data Factory definitions |

Data: City of Boston, [ODC PDDL](https://opendatacommons.org/licenses/pddl/). Not stored in this repository.
