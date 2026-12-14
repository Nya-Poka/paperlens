"""Read-only scholarly metadata adapters. The caller bounds total search time."""
import gzip
from io import BytesIO
import json
import os
import re
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from manage import _crossref_item, _plain

MAX_BYTES = 6 * 1024 * 1024


def _request(endpoint, params, key=None, timeout=7):
    headers = {"User-Agent": "PaperLens/2.0 (+https://github.com/Nya-Poka/paperlens)",
               "Accept": "application/json", "Accept-Encoding": "gzip"}
    req = Request(endpoint + "?" + urlencode(params), headers=headers)
    if key:
        req.add_unredirected_header("Authorization", "Bearer " + key)
    with urlopen(req, timeout=timeout) as response:
        if not response.geturl().startswith("https://"):
            raise ValueError("文献来源地址无效")
        payload = response.read(MAX_BYTES + 1)
        if len(payload) > MAX_BYTES:
            raise ValueError("来源返回过多数据")
        if response.headers.get("Content-Encoding", "").lower() == "gzip":
            with gzip.GzipFile(fileobj=BytesIO(payload)) as stream:
                payload = stream.read(MAX_BYTES + 1)
            if len(payload) > MAX_BYTES:
                raise ValueError("来源返回过多数据")
    return json.loads(payload)


def _text(value, n=1000):
    if not isinstance(value, str):
        return None
    return (_plain(value[:n * 2]) or "")[:n] or None


def _normalize(item, source):
    title = _text(item.get("title"))
    if not title:
        return None
    year = str(item.get("year"))
    doi = re.sub(r"^(?:https?://)?(?:dx\.)?doi\.org/", "", str(item.get("doi") or "").strip().lower())
    if not re.fullmatch(r"10\.[0-9]+/\S{1,500}", doi):
        doi = None
    url = item.get("url")
    if doi:
        url = "https://doi.org/" + quote(doi, safe="/")
    elif url:
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username
                or re.search(r"[\x00-\x20\\]", url)):
            url = None
    authors = [_text(a, 160) for a in (item.get("authors") or [])[:100]]
    return dict(title=title, authors=[a for a in authors if a],
                year=int(year) if re.fullmatch(r"[1-9][0-9]{3}", year) else None,
                abstract=_text(item.get("abstract"), 8000),
                venue=_text(item.get("venue"), 350), source=source,
                sourceId=_text(item.get("sourceId")) or doi or url, doi=doi, url=url)


def _results(source, rows, convert, q, field, start, end, limit):
    if not isinstance(rows, list):
        raise ValueError("文献来源响应格式错误")
    terms = q.casefold().split()
    result = []
    for row in rows[:limit]:
        try:
            item = _normalize(convert(row), source)
        except (ValueError, TypeError, AttributeError, IndexError, KeyError, AssertionError):
            continue
        if not item:
            continue
        year = item["year"]
        if (start and (not year or year < start)) or (end and (not year or year > end)):
            continue
        if field != "all":
            text = "\n".join(item["authors"]) if field == "authors" else item[field] or ""
            if not all(word in text.casefold() for word in terms):
                continue
        result.append(item)
    return result


def crossref(q, field, start, end, sort, limit, timeout):
    field_name = {"title": "query.title", "authors": "query.author"}.get(field, "query")
    params = {field_name: q, "rows": limit,
              "select": "DOI,title,author,published,container-title,abstract,URL"}
    # Prefer research papers over book chapters, grants and datasets with generic titles.
    filters = ["type:journal-article", "type:proceedings-article", "type:posted-content"]
    if start:
        filters.append(f"from-pub-date:{start}")
    if end:
        filters.append(f"until-pub-date:{end}")
    if field == "abstract":
        filters.append("has-abstract:true")
    if filters:
        params["filter"] = ",".join(filters)
    if sort in ("year", "oldest"):
        params.update(sort="published", order="asc" if sort == "oldest" else "desc")
    data = _request("https://api.crossref.org/works", params, timeout=timeout)
    return _results("Crossref", data["message"]["items"], _crossref_item, q, field, start, end, limit)


def _openalex_item(row):
    location = row.get("primary_location") or {}
    # Rebuild a bounded sequence instead of allocating a list up to an external index.
    words = {}
    for word, indexes in (row.get("abstract_inverted_index") or {}).items():
        for i in indexes:
            if isinstance(i, int) and 0 <= i < 2400:
                words[i] = word
    return dict(sourceId=row["id"], title=row.get("title"), year=row.get("publication_year"),
                abstract=" ".join(words[i] for i in sorted(words)),
                authors=[(a.get("author") or {}).get("display_name") or a.get("raw_author_name")
                         for a in (row.get("authorships") or [])],
                venue=(location.get("source") or {}).get("display_name"), doi=row.get("doi"),
                url=location.get("landing_page_url") or row["id"])


def openalex(q, field, start, end, sort, limit, timeout):
    params = {"per_page": limit,
              "select": "id,title,authorships,publication_year,primary_location,doi,abstract_inverted_index"}
    filters = []
    if field in ("authors", "abstract"):
        key = "raw_author_name.search" if field == "authors" else "abstract.search"
        filters.append(key + ":" + q.replace(",", " ").replace("|", " "))
    else:
        params["search.title" if field == "title" else "search.title_abstract_keywords"] = q
    if start:
        filters.append(f"from_publication_date:{start}-01-01")
    if end:
        filters.append(f"to_publication_date:{end}-12-31")
    if filters:
        params["filter"] = ",".join(filters)
    if sort in ("year", "oldest"):
        params["sort"] = "publication_date:" + ("asc" if sort == "oldest" else "desc")
    data = _request("https://api.openalex.org/works", params, os.getenv("OPENALEX_API_KEY"), timeout)
    return _results("OpenAlex", data["results"], _openalex_item, q, field, start, end, limit)


def _terms(q, prefix=""):
    words = (s.replace("\\", "\\\\").replace('"', '\\"') for s in q.split())
    return " AND ".join(prefix + '"' + w + '"' for w in words)


def _datacite_item(row):
    attr = row["attributes"]
    desc = next((v.get("description") for v in attr.get("descriptions", [])
                 if v.get("descriptionType") == "Abstract"), None)
    return dict(sourceId=row["id"], doi=row["id"], year=attr.get("publicationYear"),
                title=attr["titles"][0]["title"], abstract=desc,
                authors=[a.get("name") for a in attr.get("creators", [])],
                venue=attr.get("publisher"), url=attr.get("url"))


def datacite(q, field, start, end, sort, limit, timeout):
    name = {"title": "titles.title", "authors": "creators.name", "abstract": "descriptions.description"}
    query = "(" + _terms(q, name[field] + ":" if field in name else "") + ")"
    if field in ("all", "title") and len(q.split()) >= 3:
        phrase = q.replace("\\", "\\\\").replace('"', '\\"')
        query = f'(titles.title:"{phrase}"^8 OR {query})'
    query += " AND types.resourceTypeGeneral:(Preprint OR JournalArticle OR ConferencePaper OR Dissertation OR Text)"
    if start or end:
        query += f" AND publicationYear:[{start or 1000} TO {end or 9999}]"
    params = {"query": query, "page[size]": limit, "sort": "relevance",
              "fields[dois]": "titles,creators,publicationYear,publisher,descriptions,url,doi"}
    if sort in ("year", "oldest"):
        params["sort"] = "published" if sort == "oldest" else "-published"
    data = _request("https://api.datacite.org/dois", params, timeout=timeout)
    return _results("DataCite", data["data"], _datacite_item, q, field, start, end, limit)


def _pmc_item(row):
    ident = row["source"] + "/" + row["id"]
    journal = ((row.get("journalInfo") or {}).get("journal") or {}).get("title")
    return dict(title=row.get("title"), authors=(row.get("authorString") or "").rstrip(".").split(", "),
                year=row.get("pubYear"), venue=journal or row.get("journalTitle"), doi=row.get("doi"),
                abstract=row.get("abstractText"), sourceId=ident, url="https://europepmc.org/article/" + ident)


def europepmc(q, field, start, end, sort, limit, timeout):
    name = {"title": "TITLE:", "authors": "AUTH:", "abstract": "ABSTRACT:", "all": "TITLE_ABS:"}
    query = _terms(q, name[field])
    if start or end:
        query += f" AND PUB_YEAR:[{start or 1000} TO {end or 9999}]"
    params = {"query": query, "format": "json", "pageSize": limit,
              "resultType": "core" if field == "abstract" else "lite"}
    if sort in ("year", "oldest"):
        params["sort"] = "P_PDATE_D " + ("asc" if sort == "oldest" else "desc")
    data = _request("https://www.ebi.ac.uk/europepmc/webservices/rest/search", params, timeout=timeout)
    return _results("Europe PMC", data["resultList"]["result"], _pmc_item, q, field, start, end, limit)


PROVIDERS = {"Crossref": crossref, "OpenAlex": openalex, "DataCite": datacite, "Europe PMC": europepmc}
